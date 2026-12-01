import tempfile
import unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from app import create_app


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.app = create_app({'TESTING': True, 'SECRET_KEY': 'test-only',
                               'DATABASE': str(Path(self.temp.name) / 'test.sqlite3')})
        self.student = self.client('student@live.hkmu.edu.hk')
        self.restaurant = self.client('restaurant@demo.test')
        self.driver = self.client('driver@demo.test')

    def tearDown(self):
        self.temp.cleanup()

    def post(self, client, path, data):
        token = client.get('/api/session').json['csrf']
        return client.post('/api/' + path, json=data, headers={'X-CSRF-Token': token})

    def client(self, email):
        client = self.app.test_client()
        self.assertEqual(self.post(client, 'login', {'email': email, 'password': 'Demo123!'}).status_code, 200)
        return client

    def verify(self, client=None):
        return self.post(client or self.student, 'mock-verify', {'acknowledge_mock': True})

    def order(self, client=None, **overrides):
        data = dict(items=[{'id': 1, 'quantity': 2}], point='main', request_key='unique-request-123')
        data.update(overrides)
        return self.post(client or self.student, 'orders', data)

    def advance(self, client, oid, status):
        return self.post(client, f'orders/{oid}/status', {'status': status})

    def test_complete_workflow_and_persistence(self):
        self.assertEqual(self.order().status_code, 403)
        self.verify()
        response = self.order()
        self.assertEqual(response.status_code, 201)
        oid = response.json['id']
        for state in ['accepted', 'preparing', 'ready']:
            self.assertEqual(self.advance(self.restaurant, oid, state).status_code, 200)
        self.assertEqual(len(self.driver.get('/api/orders').json['orders']), 1)
        for state in ['claimed', 'delivering', 'delivered']:
            self.assertEqual(self.advance(self.driver, oid, state).status_code, 200)
        order = self.student.get('/api/orders').json['orders'][0]
        self.assertEqual(order['status'], 'delivered')
        self.assertEqual(order['total_cents'], 8900)
        self.assertEqual(len(order['events']), 7)
        second = create_app(dict(self.app.config))
        with second.test_client() as client:
            self.post(client, 'login', {'email': 'student@live.hkmu.edu.hk', 'password': 'Demo123!'})
            self.assertEqual(client.get('/api/orders').json['orders'][0]['id'], oid)

    def test_authentication_csrf_and_logout(self):
        anonymous = self.app.test_client()
        self.assertEqual(anonymous.get('/api/orders').status_code, 401)
        self.assertEqual(self.student.post('/api/logout', json={}).status_code, 403)
        self.assertEqual(self.post(anonymous, 'login', {'email': 'student@live.hkmu.edu.hk', 'password': 'wrong'}).status_code, 401)
        self.assertEqual(self.post(anonymous, 'login', {'email': "' OR 1=1 --", 'password': 'wrong'}).status_code, 401)
        self.assertEqual(self.post(self.student, 'logout', {}).status_code, 200)
        self.assertEqual(self.student.get('/api/orders').status_code, 401)

    def test_authorization_and_state_machine(self):
        self.verify()
        oid = self.order().json['id']
        cafe = self.client('cafe@demo.test')
        staff = self.client('staff@hkmu.edu.hk')
        self.assertEqual(staff.get('/api/orders').json['orders'], [])
        self.assertEqual(cafe.get('/api/orders').json['orders'], [])
        self.assertEqual(self.advance(cafe, oid, 'accepted').status_code, 403)
        self.assertEqual(self.advance(self.student, oid, 'accepted').status_code, 403)
        self.assertEqual(self.advance(self.driver, oid, 'delivering').status_code, 409)
        self.assertEqual(self.advance(self.restaurant, oid, 'ready').status_code, 409)
        self.assertEqual(self.order(self.restaurant).status_code, 403)

    def test_validation_and_server_prices(self):
        self.verify()
        for items in [[], [{'id': 999, 'quantity': 1}], [{'id': 7, 'quantity': 1}],
                      [{'id': 1, 'quantity': -1}], [{'id': 1, 'quantity': 1.5}],
                      [{'id': 1, 'quantity': True}], [{'id': 1, 'quantity': 21}],
                      [{'id': 1, 'quantity': 1}, {'id': 5, 'quantity': 1}],
                      [{'id': 1, 'quantity': 1}, {'id': 1, 'quantity': 1}]]:
            self.assertEqual(self.order(items=items).status_code, 400, items)
        self.assertEqual(self.order(point='imaginary').status_code, 400)
        self.assertEqual(self.order(point=[]).status_code, 400)
        self.assertEqual(self.order(request_key='').status_code, 400)
        self.assertEqual(self.order(total_cents=1, items=[{'id': 1, 'quantity': 1, 'price_cents': 1}]).status_code, 201)
        self.assertEqual(self.student.get('/api/orders').json['orders'][0]['total_cents'], 4700)

    def test_duplicate_submissions(self):
        self.verify()
        first, second = self.order(), self.order()
        self.assertEqual(first.json['id'], second.json['id'])
        self.assertEqual(second.status_code, 200)
        self.assertEqual(len(self.student.get('/api/orders').json['orders']), 1)

    def test_driver_claim_race(self):
        self.verify()
        oid = self.order().json['id']
        for state in ['accepted', 'preparing', 'ready']:
            self.advance(self.restaurant, oid, state)
        driver2 = self.client('driver2@demo.test')
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda c: self.advance(c, oid, 'claimed').status_code, [self.driver, driver2]))
        self.assertEqual(sorted(results), [200, 409])
        winner, loser = (self.driver, driver2) if results[0] == 200 else (driver2, self.driver)
        self.assertEqual(loser.get('/api/orders').json['orders'], [])
        self.assertEqual(self.advance(loser, oid, 'delivered').status_code, 409)
        self.assertEqual(self.advance(winner, oid, 'delivering').status_code, 200)
        self.assertEqual(self.advance(winner, oid, 'delivered').status_code, 200)

    def test_staff_and_second_restaurant(self):
        staff = self.client('staff@hkmu.edu.hk')
        self.verify(staff)
        oid = self.order(staff, items=[{'id': 5, 'quantity': 1}], point='jcc').json['id']
        cafe = self.client('cafe@demo.test')
        self.assertEqual(self.advance(cafe, oid, 'accepted').status_code, 200)
        self.assertEqual(self.advance(self.restaurant, oid, 'preparing').status_code, 403)

    def test_password_hash_and_headers(self):
        import sqlite3
        connection = sqlite3.connect(self.app.config['DATABASE'])
        passwords = connection.execute('SELECT password_hash FROM users').fetchall()
        connection.close()
        self.assertTrue(all(p[0] != 'Demo123!' and p[0].startswith('scrypt:') for p in passwords))
        response = self.student.get('/')
        self.assertEqual(response.status_code, 200)
        self.assertIn("frame-ancestors 'none'", response.headers['Content-Security-Policy'])
        self.assertIn('HttpOnly', response.headers.get('Set-Cookie', '') or self.app.test_client().get('/api/session').headers['Set-Cookie'])

    def test_mock_requires_acknowledgement(self):
        self.assertEqual(self.post(self.student, 'mock-verify', {}).status_code, 400)
        self.assertEqual(self.student.get('/api/session').json['user']['verified'], 0)
        self.verify()
        self.assertEqual(self.student.get('/api/session').json['user']['verified'], 1)

    def test_registration_domains_and_roles(self):
        anonymous = self.app.test_client()
        data = dict(role='student', email='new@live.hkmu.edu.hk', password='NewPass123!', name='New Student', phone='1234 5678')
        for role, email in [('student','a@hkmu.edu.hk'), ('staff','a@live.hkmu.edu.hk'),
                            ('student','a@live.hkmu.edu.hk.evil.test'), ('staff','a@sub.hkmu.edu.hk'),
                            ('restaurant','a@hkmu.edu.hk'), ('driver','a@hkmu.edu.hk'),
                            ('student','bad@@live.hkmu.edu.hk')]:
            self.assertEqual(self.post(anonymous, 'register', dict(data, role=role, email=email)).status_code, 400)
        self.assertEqual(self.post(anonymous, 'register', dict(data, password='short')).status_code, 400)
        self.assertEqual(self.post(anonymous, 'register', dict(data, phone='bad')).status_code, 400)
        self.assertEqual(self.post(anonymous, 'register', dict(data, email=' NEW@LIVE.HKMU.EDU.HK ')).status_code, 201)
        self.assertEqual(anonymous.get('/api/session').json['user']['email'], 'new@live.hkmu.edu.hk')
        self.assertEqual(self.order(anonymous).status_code, 403)
        self.verify(anonymous)
        self.assertEqual(self.order(anonymous).status_code, 201)
        self.assertEqual(self.post(self.app.test_client(), 'register', data).status_code, 409)
        self.assertEqual(self.post(self.app.test_client(), 'register', dict(data, role='staff', email='new@hkmu.edu.hk')).status_code, 201)

    def test_provider_registration_and_restaurant_isolation(self):
        import sqlite3
        merchant = self.app.test_client()
        data = dict(role='restaurant', email='new-shop@demo.test', password='NewPass123!',
                    name='New Manager', phone='1234 5678', restaurant_name='New Campus Shop')
        self.assertEqual(self.post(merchant, 'register', dict(data, restaurant_name='')).status_code, 400)
        self.assertEqual(self.post(merchant, 'register', data).status_code, 201)
        shop = merchant.get('/api/merchant').json
        self.assertEqual(shop['restaurant']['name'], 'New Campus Shop')
        self.assertEqual(shop['items'], [])
        self.assertEqual(self.post(merchant, 'merchant/menu/1', self.merchant_item()).status_code, 403)
        self.assertEqual(self.post(merchant, 'merchant/menu', dict(name='Soup', description='Daily soup', stock=3, price_cents=2200)).status_code, 200)
        self.assertEqual(self.post(self.app.test_client(), 'register', data).status_code, 409)
        with closing(sqlite3.connect(self.app.config['DATABASE'])) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM restaurants WHERE name='New Campus Shop'").fetchone()[0], 1)
        driver = self.app.test_client()
        self.assertEqual(self.post(driver, 'register', dict(data, role='driver', email='new-driver@demo.test')).status_code, 201)
        self.assertEqual(driver.get('/api/session').json['user']['role'], 'driver')
        self.assertEqual(driver.get('/api/merchant').status_code, 403)
        self.assertEqual(driver.get('/api/orders').status_code, 200)

    def test_customer_cancel_own_placed_order_only(self):
        self.verify()
        initial = self.merchant_item()['stock']
        oid = self.order().json['id']
        self.assertEqual(self.merchant_item()['stock'], initial-2)
        staff = self.client('staff@hkmu.edu.hk')
        cancel = dict(status='cancelled', reason='Changed my mind.')
        self.assertEqual(self.post(staff, f'orders/{oid}/status', cancel).status_code, 403)
        self.assertEqual(self.post(self.student, f'orders/{oid}/status', cancel).status_code, 200)
        self.assertEqual(self.merchant_item()['stock'], initial)
        self.assertEqual(self.post(self.student, f'orders/{oid}/status', cancel).status_code, 409)
        self.assertEqual(self.merchant_item()['stock'], initial)
        self.assertEqual(self.student.get('/api/orders').json['orders'][0]['status'], 'cancelled')
        oid = self.order(request_key='accepted-order-test').json['id']
        self.assertEqual(self.advance(self.restaurant, oid, 'accepted').status_code, 200)
        self.assertEqual(self.post(self.student, f'orders/{oid}/status', cancel).status_code, 409)
        self.assertEqual(self.merchant_item()['stock'], initial-2)

    def merchant_item(self, mid=1):
        return next(i for i in self.restaurant.get('/api/merchant').json['items'] if i['id']==mid)

    def save_item(self, **changes):
        item = self.merchant_item()
        item.update(changes)
        return self.post(self.restaurant, 'merchant/menu/1', item)

    def test_stock_prices_and_merchant_permissions(self):
        self.verify()
        self.assertEqual(self.save_item(stock=2,price_cents=5000).status_code, 200)
        stale = self.merchant_item()
        oid = self.order().json['id']
        self.assertEqual(self.merchant_item()['stock'], 0)
        item = self.student.get('/api/menu').json['items'][0]
        self.assertFalse(item['available'])
        self.assertEqual(self.order(request_key='another-request-123').status_code, 400)
        self.assertEqual(self.post(self.restaurant,'merchant/menu/1',stale).status_code, 409)
        self.assertEqual(self.save_item(stock=5,price_cents=5500,name='Updated Rice').status_code, 200)
        order=self.student.get('/api/orders').json['orders'][0]
        self.assertEqual(order['id'],oid)
        self.assertEqual(order['total_cents'],10500)
        self.assertEqual(order['items'][0]['price_cents'],5000)
        self.assertEqual(order['items'][0]['name'],'Teriyaki Chicken Rice')
        cafe=self.client('cafe@demo.test')
        self.assertEqual(self.post(cafe,'merchant/menu/1',self.merchant_item()).status_code,403)
        self.assertEqual(self.student.get('/api/merchant').status_code,403)
        self.assertEqual(self.save_item(stock=-1).status_code,400)
        self.assertEqual(self.save_item(price_cents=0).status_code,400)
        self.assertEqual(self.post(self.restaurant,'merchant/menu',dict(name='New Soup',description='Daily soup',stock=3,price_cents=2200)).status_code,200)
        self.assertEqual(len(self.student.get('/api/menu').json['items']),8)

    def test_concurrent_last_stock(self):
        self.verify()
        staff=self.client('staff@hkmu.edu.hk')
        self.verify(staff)
        self.save_item(stock=1)
        with ThreadPoolExecutor(2) as pool:
            responses=list(pool.map(lambda c:self.order(c,items=[{'id':1,'quantity':1}]).status_code,[self.student,staff]))
        self.assertEqual(sorted(responses),[201,400])
        self.assertEqual(self.merchant_item()['stock'],0)

    def ready_order(self, key):
        oid=self.order(request_key=key).json['id']
        for state in ['accepted','preparing','ready']:
            self.assertEqual(self.advance(self.restaurant,oid,state).status_code,200)
        return oid

    def test_driver_capacity_timeout_and_pickup(self):
        self.verify()
        clock=[1000.0]
        self.app.config['NOW']=lambda:clock[0]
        self.app.config['PICKUP_TIMEOUT_SECONDS']=10
        ids=[self.ready_order(f'capacity-request-{i}') for i in range(4)]
        for oid in ids[:3]:
            self.assertEqual(self.advance(self.driver,oid,'claimed').status_code,200)
        self.assertEqual(self.advance(self.driver,ids[3],'claimed').status_code,409)
        self.assertEqual(self.advance(self.driver,ids[0],'delivering').status_code,200)
        clock[0]+=11
        result=self.driver.get('/api/orders').json
        self.assertEqual(result['active_deliveries'],1)
        own=next(o for o in result['orders'] if o['id']==ids[0])
        self.assertEqual(own['status'],'delivering')
        reopened=next(o for o in result['orders'] if o['id']==ids[1])
        self.assertEqual(reopened['status'],'ready')
        self.assertIsNone(reopened['driver_id'])
        self.assertIn('pickup_timeout',[e['status'] for e in reopened['events']])
        self.assertEqual(self.advance(self.driver,ids[1],'delivering').status_code,409)
        other=self.client('driver2@demo.test')
        self.assertEqual(self.advance(other,ids[1],'claimed').status_code,200)
        self.assertEqual(self.advance(self.driver,ids[1],'delivering').status_code,409)
        self.assertEqual(self.advance(other,ids[1],'delivering').status_code,200)

    def test_cancellation_restores_stock_once_and_releases_driver(self):
        self.verify()
        oid=self.ready_order('cancel-request-123')
        self.advance(self.driver,oid,'claimed')
        initial=self.merchant_item()['stock']
        self.assertEqual(self.advance(self.student,oid,'cancelled').status_code,409)
        self.assertEqual(self.advance(self.restaurant,oid,'cancelled').status_code,400)
        self.assertEqual(self.post(self.restaurant,f'orders/{oid}/status',dict(status='cancelled',reason='Customer contacted; item unavailable.')).status_code,200)
        self.assertEqual(self.merchant_item()['stock'],initial+2)
        self.assertEqual(self.driver.get('/api/orders').json['active_deliveries'],0)
        self.assertEqual(self.post(self.restaurant,f'orders/{oid}/status',dict(status='cancelled',reason='Again')).status_code,409)
        self.assertEqual(self.merchant_item()['stock'],initial+2)
        self.assertEqual(self.advance(self.driver,oid,'delivering').status_code,409)
        second=self.ready_order('after-pickup-request')
        self.advance(self.driver,second,'claimed')
        self.advance(self.driver,second,'delivering')
        self.assertEqual(self.post(self.restaurant,f'orders/{second}/status',dict(status='cancelled',reason='Too late')).status_code,409)

    def test_hours_enforced_in_hong_kong_time(self):
        from datetime import datetime, timezone
        self.verify()
        self.app.config['NOW']=lambda:datetime(2026,11,2,4,0,tzinfo=timezone.utc).timestamp() # Noon HKT
        self.assertEqual(self.post(self.restaurant,'merchant/hours',dict(opens_at='13:00',closes_at='17:00')).status_code,200)
        self.assertFalse(self.student.get('/api/menu').json['items'][0]['is_open'])
        self.assertEqual(self.order().status_code,400)
        self.assertEqual(self.post(self.restaurant,'merchant/hours',dict(opens_at='11:00',closes_at='13:00')).status_code,200)
        self.assertEqual(self.order().status_code,201)
        self.assertEqual(self.post(self.restaurant,'merchant/hours',dict(opens_at='25:00',closes_at='13:00')).status_code,400)
        self.app.config['NOW']=lambda:datetime(2026,11,1,16,30,tzinfo=timezone.utc).timestamp() # 00:30 HKT
        self.post(self.restaurant,'merchant/hours',dict(opens_at='23:00',closes_at='01:00'))
        self.assertTrue(self.student.get('/api/menu').json['items'][0]['is_open'])

    def test_phone_required_and_saved_as_order_snapshot(self):
        self.verify()
        self.assertEqual(self.order(phone='').status_code,400)
        self.assertEqual(self.order(phone='1234 5678').status_code,201)
        self.post(self.student,'profile',{'phone':'8765 4321'})
        order=self.restaurant.get('/api/orders').json['orders'][0]
        self.assertEqual(order['contact_phone'],'1234 5678')
        self.assertEqual(order['payment_method'],'Cash on delivery')

    def test_concurrent_capacity_limit(self):
        self.verify()
        ids=[self.ready_order(f'parallel-limit-{i}') for i in range(4)]
        drivers=[self.client('driver@demo.test') for _ in ids]
        with ThreadPoolExecutor(4) as pool:
            statuses=list(pool.map(lambda pair:self.advance(pair[0],pair[1],'claimed').status_code,zip(drivers,ids)))
        self.assertEqual(sorted(statuses),[200,200,200,409])
        self.assertEqual(self.driver.get('/api/orders').json['active_deliveries'],3)

    def test_default_pickup_timeout_is_fifteen_minutes(self):
        import os
        from unittest.mock import patch
        clock=[1000.0]
        with patch.dict(os.environ):
            os.environ.pop('PICKUP_TIMEOUT_SECONDS',None)
            self.app=create_app({'TESTING':True,'SECRET_KEY':'test-only','DATABASE':self.app.config['DATABASE'],'NOW':lambda:clock[0]})
        self.assertEqual(self.app.config['PICKUP_TIMEOUT_SECONDS'],900)
        self.student=self.client('student@live.hkmu.edu.hk')
        self.restaurant=self.client('restaurant@demo.test')
        self.driver=self.client('driver@demo.test')
        self.verify()
        oid=self.ready_order('fifteen-minute-test')
        self.assertEqual(self.advance(self.driver,oid,'claimed').status_code,200)
        order=self.driver.get('/api/orders').json['orders'][0]
        self.assertEqual(order['claim_deadline'],1900.0)
        clock[0]=1899.0
        self.assertEqual(self.driver.get('/api/orders').json['orders'][0]['status'],'claimed')
        clock[0]=1900.0
        self.assertEqual(self.driver.get('/api/orders').json['orders'][0]['status'],'ready')

    def test_upgrade_legacy_database_preserves_orders(self):
        import sqlite3
        from werkzeug.security import generate_password_hash
        path=Path(self.temp.name)/'legacy.db'
        old_schema=(Path(__file__).resolve().parents[1]/'schema.sql').read_text(encoding='utf-8').replace(
            "'ready','claimed','delivering','delivered','cancelled'", "'ready','delivering','delivered'")
        with sqlite3.connect(path) as legacy:
            legacy.executescript(old_schema)
            legacy.execute("INSERT INTO restaurants VALUES(1,'Legacy Canteen')")
            legacy.execute("INSERT INTO users(id,email,name,role,password_hash) VALUES(1,'legacy@live.hkmu.edu.hk','Legacy Student','student',?)",(generate_password_hash('Demo123!'),))
            legacy.execute("INSERT INTO menu VALUES(1,1,'Old Rice','Rice',4200,'x',1)")
            legacy.execute("INSERT INTO orders(id,customer_id,restaurant_id,point,status,total_cents,request_key) VALUES(1,1,1,'main','placed',4700,'legacy-request-123')")
            legacy.execute("INSERT INTO order_items(order_id,name,price_cents,quantity) VALUES(1,'Old Rice',4200,1)")
            legacy.execute("INSERT INTO events(order_id,status,actor_id) VALUES(1,'placed',1)")
        legacy.close()
        upgraded=create_app({'TESTING':True,'SECRET_KEY':'legacy','DATABASE':str(path)})
        with sqlite3.connect(path) as check:
            self.assertEqual(check.execute('PRAGMA foreign_key_check').fetchall(),[])
            self.assertEqual(check.execute('SELECT name FROM order_items').fetchone()[0],'Old Rice')
            check.execute("UPDATE orders SET status='claimed' WHERE id=1")
            check.execute("UPDATE orders SET status='cancelled' WHERE id=1")
            self.assertEqual(check.execute('SELECT COUNT(*) FROM events').fetchone()[0],1)
        check.close()
        client=upgraded.test_client()
        self.post(client,'login',dict(email='legacy@live.hkmu.edu.hk',password='Demo123!'))
        self.assertEqual(client.get('/api/orders').json['orders'][0]['status'],'cancelled')


if __name__ == '__main__':
    unittest.main(verbosity=2)
