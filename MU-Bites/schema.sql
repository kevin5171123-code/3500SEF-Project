CREATE TABLE IF NOT EXISTS restaurants(id INTEGER PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users(
 id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('student','staff','restaurant','driver')),
 restaurant_id INTEGER REFERENCES restaurants(id), password_hash TEXT NOT NULL,
 verified INTEGER NOT NULL DEFAULT 0 CHECK(verified IN (0,1)));
CREATE TABLE IF NOT EXISTS menu(
 id INTEGER PRIMARY KEY, restaurant_id INTEGER NOT NULL REFERENCES restaurants(id),
 name TEXT NOT NULL, description TEXT NOT NULL, price_cents INTEGER NOT NULL CHECK(price_cents>0),
 emoji TEXT NOT NULL, available INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS orders(
 id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL REFERENCES users(id),
 restaurant_id INTEGER NOT NULL REFERENCES restaurants(id), driver_id INTEGER REFERENCES users(id),
 point TEXT NOT NULL CHECK(point IN ('main','jcc','jockey')),
 status TEXT NOT NULL CHECK(status IN ('placed','accepted','preparing','ready','claimed','delivering','delivered','cancelled')),
 total_cents INTEGER NOT NULL CHECK(total_cents>0), request_key TEXT NOT NULL,
 created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
 UNIQUE(customer_id,request_key));
CREATE TABLE IF NOT EXISTS order_items(
 id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL REFERENCES orders(id), name TEXT NOT NULL,
 price_cents INTEGER NOT NULL CHECK(price_cents>0), quantity INTEGER NOT NULL CHECK(quantity BETWEEN 1 AND 20));
CREATE TABLE IF NOT EXISTS events(
 id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL REFERENCES orders(id), status TEXT NOT NULL,
 actor_id INTEGER NOT NULL REFERENCES users(id),
 created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')));
CREATE INDEX IF NOT EXISTS users_restaurant ON users(restaurant_id);
CREATE INDEX IF NOT EXISTS orders_customer ON orders(customer_id);
CREATE INDEX IF NOT EXISTS orders_restaurant ON orders(restaurant_id);
CREATE INDEX IF NOT EXISTS events_order ON events(order_id);
