"""Local classroom prototype. No university, email or payment integration."""
import os
import secrets
import sqlite3
import re
import time
from datetime import timedelta, datetime, timezone
from functools import wraps
from pathlib import Path

from flask import Flask, g, jsonify, render_template, request, session
from werkzeug.security import check_password_hash, generate_password_hash

POINTS = {"main": "Main Campus · Lobby", "jcc": "JCC · Ground floor", "jockey": "Jockey Club Campus · Entrance"}
STATES = ["placed", "accepted", "preparing", "ready", "claimed", "delivering", "delivered"]
ACCOUNTS = [("student@live.hkmu.edu.hk", "Student", "student", None),
            ("staff@hkmu.edu.hk", "Staff", "staff", None),
            ("restaurant@demo.test", "Campus Kitchen Manager", "restaurant", 1),
            ("cafe@demo.test", "Green Café Manager", "restaurant", 2),
            ("driver@demo.test", "Driver One", "driver", None),
            ("driver2@demo.test", "Driver Two", "driver", None)]


def migrate(connection):
    """Upgrade the original local demo database without dropping its records."""
    additions = {
        'users': {'phone': "TEXT NOT NULL DEFAULT ''"},
        'restaurants': {'opens_at': "TEXT NOT NULL DEFAULT '00:00'", 'closes_at': "TEXT NOT NULL DEFAULT '00:00'"},
        'menu': {'stock': 'INTEGER NOT NULL DEFAULT 50 CHECK(stock>=0)', 'version': 'INTEGER NOT NULL DEFAULT 1'},
        'orders': {'contact_phone': "TEXT NOT NULL DEFAULT ''", 'eta_at': 'REAL', 'claim_deadline': 'REAL', 'cancel_reason': "TEXT NOT NULL DEFAULT ''"},
        'order_items': {'menu_id': 'INTEGER REFERENCES menu(id)'}
    }
    for table, columns in additions.items():
        current = {r['name'] for r in connection.execute(f'PRAGMA table_info({table})')}
        for col, declaration in columns.items():
            if col not in current:
                connection.execute(f'ALTER TABLE {table} ADD COLUMN {col} {declaration}')
                if table == 'menu' and col == 'stock':
                    connection.execute('UPDATE menu SET stock=0 WHERE available=0')
    connection.commit()
    schema = connection.execute("SELECT sql FROM sqlite_master WHERE name='orders'").fetchone()[0]
    if "'claimed'" not in schema:
        connection.execute('PRAGMA foreign_keys=OFF')
        try:
            connection.execute('BEGIN IMMEDIATE')
            connection.execute('''CREATE TABLE orders_upgraded(
                id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL REFERENCES users(id),
                restaurant_id INTEGER NOT NULL REFERENCES restaurants(id), driver_id INTEGER REFERENCES users(id),
                point TEXT NOT NULL CHECK(point IN ('main','jcc','jockey')),
                status TEXT NOT NULL CHECK(status IN ('placed','accepted','preparing','ready','claimed','delivering','delivered','cancelled')),
                total_cents INTEGER NOT NULL CHECK(total_cents>0), request_key TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                contact_phone TEXT NOT NULL DEFAULT '', eta_at REAL, claim_deadline REAL,
                cancel_reason TEXT NOT NULL DEFAULT '', UNIQUE(customer_id,request_key))''')
            connection.execute('INSERT INTO orders_upgraded SELECT * FROM orders')
            connection.execute('DROP TABLE orders')
            connection.execute('ALTER TABLE orders_upgraded RENAME TO orders')
            connection.execute('CREATE INDEX orders_customer ON orders(customer_id)')
            connection.execute('CREATE INDEX orders_restaurant ON orders(restaurant_id)')
            if connection.execute('PRAGMA foreign_key_check').fetchone():
                raise RuntimeError('Database migration failed its foreign-key check.')
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.execute('PRAGMA foreign_keys=ON')


def create_app(config=None):
    app = Flask(__name__)
    app.config.update(DATABASE=str(Path(app.instance_path) / "campus.sqlite3"),
                      SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                      PERMANENT_SESSION_LIFETIME=timedelta(hours=4), MAX_CONTENT_LENGTH=32768,
                      PICKUP_TIMEOUT_SECONDS=int(os.environ.get('PICKUP_TIMEOUT_SECONDS', '900')),
                      NOW=time.time)
    if config:
        app.config.update(config)
    Path(app.instance_path).mkdir(exist_ok=True)
    keyfile = Path(app.instance_path) / ".session-key"
    if not app.config.get("SECRET_KEY"):
        if not keyfile.exists():
            keyfile.write_text(secrets.token_hex(32), encoding="utf-8")
        app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or keyfile.read_text().strip()

    def db():
        if "db" not in g:
            g.db = sqlite3.connect(app.config["DATABASE"], timeout=10)
            g.db.row_factory = sqlite3.Row
            g.db.execute("PRAGMA foreign_keys=ON")
        return g.db

    @app.teardown_appcontext
    def close_db(_):
        if "db" in g:
            g.db.close()

    def fail(message, code=400):
        return jsonify(error=message), code

    def body():
        value = request.get_json(silent=True)
        return value if isinstance(value, dict) else {}

    @app.before_request
    def protect():
        session.setdefault("csrf", secrets.token_hex(24))
        g.user = db().execute("SELECT id,email,name,role,restaurant_id,verified,phone FROM users WHERE id=?", (session.get("uid"),)).fetchone()
        if request.path.startswith("/api/") and request.method != "GET":
            if not secrets.compare_digest(request.headers.get("X-CSRF-Token", ""), session["csrf"]):
                return fail("Security check failed. Please refresh the page.", 403)

    @app.after_request
    def headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
        return response

    def auth(*roles):
        def outer(fn):
            @wraps(fn)
            def inner(*args, **kwargs):
                if not g.user:
                    return fail("Please sign in.", 401)
                if g.user["role"] not in roles:
                    return fail("You do not have permission to do this.", 403)
                return fn(*args, **kwargs)
            return inner
        return outer

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/api/session")
    def current():
        return jsonify(user=dict(g.user) if g.user else None, csrf=session["csrf"], points=POINTS)

    @app.post("/api/login")
    def login():
        data = body()
        email = data.get("email", "")
        password = data.get("password", "")
        if not isinstance(email, str) or not isinstance(password, str):
            return fail("Invalid account details.")
        user = db().execute("SELECT * FROM users WHERE email=?", (email.lower().strip(),)).fetchone()
        if not user or not check_password_hash(user["password_hash"], password):
            return fail("Incorrect email or password.", 401)
        session.clear()
        session.update(uid=user["id"], csrf=secrets.token_hex(24), permanent=True)
        return jsonify(ok=True)

    @app.post("/api/logout")
    def logout():
        session.clear()
        return jsonify(ok=True)

    def valid_phone(value):
        return isinstance(value, str) and re.fullmatch(r"[0-9+() -]{8,24}", value) and len(re.sub(r'\D', '', value)) >= 8

    @app.post('/api/register')
    def register():
        data = body()
        role, email, password, name, phone = (data.get(k) for k in ['role', 'email', 'password', 'name', 'phone'])
        domains = {'student': 'live.hkmu.edu.hk', 'staff': 'hkmu.edu.hk',
                   'restaurant': 'demo.test', 'driver': 'demo.test'}
        if not isinstance(role, str) or role not in domains:
            return fail('Choose a valid account type.')
        if not isinstance(email, str):
            return fail('Please enter a valid email address.')
        email = email.strip().lower()
        if not re.fullmatch(r"[a-z0-9]+(?:[._+-][a-z0-9]+)*@" + re.escape(domains[role]), email):
            return fail(f'{role.title()} accounts must use @{domains[role]}.')
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 60 or not name.isascii():
            return fail('Please enter an English display name (1–60 characters).')
        if not isinstance(password, str) or not 8 <= len(password) <= 128:
            return fail('Password must be 8–128 characters.')
        if not valid_phone(phone):
            return fail('Please enter a valid contact phone number (at least 8 digits).')
        shop_name = data.get('restaurant_name')
        if role == 'restaurant' and not clean_text(shop_name, 80):
            return fail('Enter an English restaurant name (1–80 characters).')
        connection = db()
        password_hash = generate_password_hash(password)
        try:
            connection.execute('BEGIN IMMEDIATE')
            restaurant_id = None
            if role == 'restaurant':
                restaurant_id = connection.execute('INSERT INTO restaurants(name) VALUES(?)',
                                                   (shop_name.strip(),)).lastrowid
            cursor = connection.execute('INSERT INTO users(email,name,role,restaurant_id,password_hash,phone) VALUES(?,?,?,?,?,?)',
                                        (email, name.strip(), role, restaurant_id, password_hash, phone.strip()))
            connection.commit()
        except sqlite3.IntegrityError:
            connection.rollback()
            return fail('This email is already registered.', 409)
        except Exception:
            connection.rollback()
            raise
        session.clear()
        session.update(uid=cursor.lastrowid, csrf=secrets.token_hex(24), permanent=True)
        return jsonify(ok=True), 201

    @app.post('/api/profile')
    @auth('student', 'staff')
    def profile():
        phone = body().get('phone')
        if not valid_phone(phone):
            return fail('Please enter a valid contact phone number (at least 8 digits).')
        db().execute('UPDATE users SET phone=? WHERE id=?', (phone.strip(), g.user['id']))
        db().commit()
        return jsonify(ok=True)

    @app.post("/api/mock-verify")
    @auth("student", "staff")
    def verify():
        # Explicit mock: no email is sent and no university identity is checked.
        if body().get("acknowledge_mock") is not True:
            return fail("Please acknowledge this is mock verification.")
        db().execute("UPDATE users SET verified=1 WHERE id=?", (g.user["id"],))
        db().commit()
        return jsonify(ok=True, message="Mock verification complete. No email was sent.")

    @app.get("/api/menu")
    def menu():
        items = []
        for row in db().execute('SELECT m.*,r.name restaurant,r.opens_at,r.closes_at FROM menu m JOIN restaurants r ON r.id=m.restaurant_id ORDER BY m.id'):
            value = dict(row)
            value['is_open'] = is_open(row)
            value['available'] = bool(row['available'] and row['stock'] > 0)
            items.append(value)
        return jsonify(items=items)

    def is_open(restaurant):
        now = datetime.fromtimestamp(app.config['NOW'](), timezone(timedelta(hours=8))).strftime('%H:%M')
        start, end = restaurant['opens_at'], restaurant['closes_at']
        if start == end:
            return True  # Equal opening/closing times mean open 24 hours.
        return start <= now < end if start < end else now >= start or now < end

    def clean_text(value, maximum):
        return isinstance(value, str) and 1 <= len(value.strip()) <= maximum and value.isascii()

    @app.get('/api/merchant')
    @auth('restaurant')
    def merchant():
        restaurant = dict(db().execute('SELECT * FROM restaurants WHERE id=?', (g.user['restaurant_id'],)).fetchone())
        restaurant['is_open'] = is_open(restaurant)
        return jsonify(restaurant=restaurant, items=[dict(r) for r in db().execute('SELECT * FROM menu WHERE restaurant_id=? ORDER BY id', (g.user['restaurant_id'],))])

    @app.post('/api/merchant/hours')
    @auth('restaurant')
    def hours():
        data = body()
        start, end = data.get('opens_at'), data.get('closes_at')
        if not all(isinstance(x, str) and re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', x) for x in [start, end]):
            return fail('Enter opening and closing times in HH:MM format.')
        db().execute('UPDATE restaurants SET opens_at=?,closes_at=? WHERE id=?', (start, end, g.user['restaurant_id']))
        db().commit()
        return jsonify(ok=True)

    @app.post('/api/merchant/menu')
    @app.post('/api/merchant/menu/<int:mid>')
    @auth('restaurant')
    def edit_menu(mid=None):
        data = body()
        name, description, price, stock = (data.get(k) for k in ['name', 'description', 'price_cents', 'stock'])
        if not clean_text(name, 80) or not clean_text(description, 200):
            return fail('Use English for item names (1–80 characters) and descriptions (1–200).')
        if type(price) is not int or not 1 <= price <= 100000 or type(stock) is not int or not 0 <= stock <= 10000:
            return fail('Price must be HK$0.01–1,000.00 and stock must be a whole number from 0 to 10,000.')
        connection = db()
        connection.execute('BEGIN IMMEDIATE')
        if mid is not None:
            row = connection.execute('SELECT * FROM menu WHERE id=?', (mid,)).fetchone()
            if not row or row['restaurant_id'] != g.user['restaurant_id']:
                connection.rollback()
                return fail('You cannot edit this menu item.', 403)
            # Compare inventory version so a stale manager form cannot overwrite a new order's stock deduction.
            if type(data.get('version')) is not int or data['version'] != row['version']:
                connection.rollback()
                return fail('Stock or menu changed. Reload the menu before saving.', 409)
            connection.execute('UPDATE menu SET name=?,description=?,price_cents=?,stock=?,available=?,version=version+1 WHERE id=?', (name.strip(), description.strip(), price, stock, int(stock > 0), mid))
        else:
            connection.execute("INSERT INTO menu(restaurant_id,name,description,price_cents,stock,available,emoji) VALUES(?,?,?,?,?,?, '🍽️')", (g.user['restaurant_id'], name.strip(), description.strip(), price, stock, int(stock > 0)))
        connection.commit()
        return jsonify(ok=True)

    def release_expired():
        connection = db()
        connection.execute('BEGIN IMMEDIATE')
        expired = connection.execute("SELECT id,driver_id FROM orders WHERE status='claimed' AND claim_deadline<=?", (app.config['NOW'](),)).fetchall()
        for row in expired:
            connection.execute("UPDATE orders SET status='ready',driver_id=NULL,claim_deadline=NULL WHERE id=?", (row['id'],))
            connection.execute("INSERT INTO events(order_id,status,actor_id) VALUES(?,'pickup_timeout',?)", (row['id'], row['driver_id']))
        connection.commit()

    def order_json(row):
        value = dict(row)
        value["items"] = [dict(r) for r in db().execute("SELECT name,quantity,price_cents FROM order_items WHERE order_id=?", (row["id"],))]
        value["events"] = [dict(r) for r in db().execute("SELECT status,created_at FROM events WHERE order_id=? ORDER BY id", (row["id"],))]
        value["point_name"] = POINTS[value["point"]]
        if g.user['role'] in ('restaurant', 'driver'):
            contact = db().execute('SELECT name FROM users WHERE id=?', (row['customer_id'],)).fetchone()
            value['customer_name'] = contact['name']
        value['payment_method'] = 'Cash on delivery'
        return value

    @app.get("/api/orders")
    @auth("student", "staff", "restaurant", "driver")
    def orders():
        release_expired()
        role = g.user["role"]
        clause, params = ("o.customer_id=?", (g.user["id"],))
        if role == "restaurant":
            clause, params = "o.restaurant_id=?", (g.user["restaurant_id"],)
        if role == "driver":
            clause, params = "(o.status='ready' AND o.driver_id IS NULL) OR o.driver_id=?", (g.user["id"],)
        rows = db().execute(f"SELECT o.*,r.name restaurant FROM orders o JOIN restaurants r ON r.id=o.restaurant_id WHERE {clause} ORDER BY o.id DESC", params).fetchall()
        active = db().execute("SELECT COUNT(*) FROM orders WHERE driver_id=? AND status IN ('claimed','delivering')", (g.user['id'],)).fetchone()[0]
        return jsonify(orders=[order_json(r) for r in rows], active_deliveries=active, server_time=app.config['NOW']())

    @app.post("/api/orders")
    @auth("student", "staff")
    def place():
        if not g.user["verified"]:
            return fail("Please complete mock email verification first.", 403)
        data = body()
        items, point, key = data.get("items"), data.get("point"), data.get("request_key")
        if not isinstance(point, str) or point not in POINTS:
            return fail("Please choose a valid drop-off.")
        if not isinstance(key, str) or not 16 <= len(key) <= 80:
            return fail("A valid order request key is required.")
        if not isinstance(items, list) or not 1 <= len(items) <= 20:
            return fail("Your basket must contain 1–20 different items.")
        connection = db()
        connection.execute("BEGIN IMMEDIATE")
        existing = connection.execute("SELECT id FROM orders WHERE customer_id=? AND request_key=?", (g.user["id"], key)).fetchone()
        if existing:
            connection.rollback()
            return jsonify(id=existing["id"], duplicate=True)
        phone = data.get('phone', g.user['phone'])
        if not valid_phone(phone):
            connection.rollback()
            return fail('Add a contact phone number before placing your order.')
        selected, seen = [], set()
        for item in items:
            if not isinstance(item, dict) or type(item.get("id")) is not int or type(item.get("quantity")) is not int or not 1 <= item["quantity"] <= 20:
                connection.rollback()
                return fail("Each quantity must be a whole number from 1 to 20.")
            row = connection.execute("SELECT * FROM menu WHERE id=? AND available=1", (item["id"],)).fetchone()
            if not row or item["id"] in seen or row['stock'] < item['quantity']:
                connection.rollback()
                return fail('An item is unavailable, duplicated or has insufficient stock. Refresh the menu.')
            seen.add(item["id"])
            selected.append((row, item["quantity"]))
        if len({r["restaurant_id"] for r, _ in selected}) != 1:
            connection.rollback()
            return fail("Each order must contain items from one restaurant.")
        restaurant = connection.execute('SELECT * FROM restaurants WHERE id=?', (selected[0][0]['restaurant_id'],)).fetchone()
        if not is_open(restaurant):
            connection.rollback()
            return fail('This restaurant is closed. Please check its opening hours.')
        subtotal = sum(r["price_cents"] * q for r, q in selected)
        cursor = connection.execute("INSERT INTO orders(customer_id,restaurant_id,point,status,total_cents,request_key) VALUES(?,?,?,'placed',?,?)", (g.user["id"], selected[0][0]["restaurant_id"], point, subtotal + 500, key))
        oid = cursor.lastrowid
        connection.execute('UPDATE orders SET contact_phone=?,eta_at=? WHERE id=?', (phone.strip(), app.config['NOW']()+25*60, oid))
        connection.execute('UPDATE users SET phone=? WHERE id=?', (phone.strip(), g.user['id']))
        connection.executemany('INSERT INTO order_items(order_id,name,price_cents,quantity,menu_id) VALUES(?,?,?,?,?)', [(oid, r['name'], r['price_cents'], q, r['id']) for r, q in selected])
        for row, quantity in selected:
            connection.execute('UPDATE menu SET stock=stock-?,available=CASE WHEN stock-?>0 THEN 1 ELSE 0 END,version=version+1 WHERE id=?', (quantity, quantity, row['id']))
        connection.execute("INSERT INTO events(order_id,status,actor_id) VALUES(?,'placed',?)", (oid, g.user["id"]))
        connection.commit()
        return jsonify(id=oid), 201

    @app.post("/api/orders/<int:oid>/status")
    @auth("student", "staff", "restaurant", "driver")
    def advance(oid):
        release_expired()
        target = body().get("status")
        connection = db()
        connection.execute("BEGIN IMMEDIATE")
        order = connection.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()
        if not order:
            connection.rollback()
            return fail("Order not found.", 404)
        role = g.user["role"]
        if role == "restaurant" and order["restaurant_id"] != g.user["restaurant_id"]:
            connection.rollback()
            return fail("You cannot manage another restaurant's orders.", 403)
        customer = role in ('student', 'staff')
        if customer and (order['customer_id'] != g.user['id'] or target != 'cancelled'):
            connection.rollback()
            return fail('You can only cancel your own orders.', 403)
        if target == 'cancelled' and (customer or role == 'restaurant'):
            reason = body().get('reason')
            cancellable_states = ('placed',) if customer else ('placed', 'accepted', 'preparing', 'ready', 'claimed')
            if order['status'] not in cancellable_states:
                connection.rollback()
                return fail('Customers can only cancel before restaurant acceptance.' if customer else
                            'Orders cannot be cancelled after pickup or completion.', 409)
            if not clean_text(reason, 200):
                connection.rollback()
                return fail('Enter an English cancellation reason (1–200 characters).')
            for item in connection.execute('SELECT menu_id,quantity FROM order_items WHERE order_id=?', (oid,)).fetchall():
                if item['menu_id']:
                    connection.execute('UPDATE menu SET stock=stock+?,available=1,version=version+1 WHERE id=?', (item['quantity'], item['menu_id']))
            connection.execute("UPDATE orders SET status='cancelled',cancel_reason=?,claim_deadline=NULL WHERE id=?", (reason.strip(), oid))
            connection.execute("INSERT INTO events(order_id,status,actor_id) VALUES(?,'cancelled',?)", (oid, g.user['id']))
            connection.commit()
            return jsonify(ok=True)
        allowed = {'placed': 'accepted', 'accepted': 'preparing', 'preparing': 'ready'} if role == 'restaurant' else {'ready': 'claimed', 'claimed': 'delivering', 'delivering': 'delivered'}
        if role == "driver" and order["driver_id"] not in (None, g.user["id"]):
            connection.rollback()
            return fail("Another driver has already claimed this order.", 409)
        if allowed.get(order["status"]) != target or target is None:
            connection.rollback()
            return fail("The order has changed or this action is not allowed. Please refresh.", 409)
        if role == 'driver' and target == 'claimed':
            active = connection.execute("SELECT COUNT(*) FROM orders WHERE driver_id=? AND status IN ('claimed','delivering')", (g.user['id'],)).fetchone()[0]
            if active >= 3:
                connection.rollback()
                return fail('You can handle a maximum of 3 active deliveries.', 409)
        if role == 'driver' and target in ('delivering', 'delivered') and order['driver_id'] != g.user['id']:
            connection.rollback()
            return fail('Only the assigned driver can update this order.', 403)
        driver_id = g.user["id"] if role == "driver" else order["driver_id"]
        connection.execute("UPDATE orders SET status=?,driver_id=? WHERE id=?", (target, driver_id, oid))
        if target == 'claimed':
            connection.execute('UPDATE orders SET claim_deadline=?,eta_at=? WHERE id=?', (app.config['NOW']()+app.config['PICKUP_TIMEOUT_SECONDS'], app.config['NOW']()+15*60, oid))
        elif target == 'delivering':
            connection.execute('UPDATE orders SET claim_deadline=NULL,eta_at=? WHERE id=?', (app.config['NOW']()+8*60, oid))
        connection.execute("INSERT INTO events(order_id,status,actor_id) VALUES(?,?,?)", (oid, target, g.user["id"]))
        connection.commit()
        return jsonify(ok=True)

    with app.app_context():
        db().executescript((Path(__file__).parent / "schema.sql").read_text(encoding="utf-8"))
        migrate(db())
        if not db().execute("SELECT id FROM users LIMIT 1").fetchone():
            db().executemany("INSERT INTO restaurants(id,name) VALUES(?,?)", [(1, "Campus Kitchen"), (2, "Green Café")])
            db().executemany("INSERT INTO users(email,name,role,restaurant_id,password_hash,phone) VALUES(?,?,?,?,?,?)", [(e, n, r, rid, generate_password_hash("Demo123!"), '0000 0000') for e, n, r, rid in ACCOUNTS])
            meals = [(1, "Teriyaki Chicken Rice", "Teriyaki sauce, vegetables and rice", 4200, "🍱", 1), (1, "Tomato Beef Pasta", "Rich tomato sauce and slow-cooked beef", 4600, "🍝", 1), (1, "Mushroom Veggie Rice", "Vegetarian, mushrooms and seasonal vegetables", 3600, "🥗", 1), (1, "Iced Lemon Tea", "Refreshing lemon tea, regular sweetness", 1200, "🍋", 1), (2, "Avocado Sandwich", "Wholemeal bread and fresh salad", 3800, "🥪", 1), (2, "Oat Latte", "Espresso with oat milk", 2800, "☕", 1), (2, "Daily Pastry", "Sold out today. Back tomorrow.", 2400, "🥐", 0)]
            db().executemany("INSERT INTO menu(restaurant_id,name,description,price_cents,emoji,available) VALUES(?,?,?,?,?,?)", meals)
            db().execute('UPDATE menu SET stock=0 WHERE available=0')
            db().commit()
    return app


if __name__ == "__main__":
    import socket
    port = int(os.environ.get('PORT', '5000'))
    # Windows can otherwise allow two development servers to bind the same port.
    try:
        existing = socket.create_connection(('127.0.0.1', port), timeout=0.5)
    except OSError:
        existing = None
    if existing:
        existing.close()
        raise SystemExit(f'Port {port} is already in use. Stop the previous server before starting this version.')
    create_app().run(host='127.0.0.1', port=port, debug=False)
