"""Optional browser acceptance test; run from project root: python tests/browser_demo.py."""
import logging
import re
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright, expect


def main():
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    screenshots = Path(__file__).resolve().parents[1] / 'test-results' / 'browser_screenshots'
    screenshots.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        app = create_app({'TESTING': True, 'SECRET_KEY': 'browser-test', 'DATABASE': str(Path(temp) / 'test.db')})
        server = make_server('127.0.0.1', 0, app, threaded=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        errors = []
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                print(f'Chromium {browser.version}; real Flask HTTP + temporary SQLite', flush=True)

                def watch(page):
                    page.on('pageerror', lambda e: errors.append(str(e)))
                    page.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)

                def page_for(email):
                    context = browser.new_context(viewport={'width': 1440, 'height': 1000})
                    page = context.new_page()
                    watch(page)
                    page.goto(f'http://127.0.0.1:{server.server_port}')
                    expect(page.locator('#login-view')).to_be_visible()
                    if email == 'student@live.hkmu.edu.hk':
                        page.screenshot(path=str(screenshots / '01-login.png'), full_page=True, animations='disabled')
                    page.locator('#email').fill(email)
                    page.locator('#password').fill('Demo123!')
                    page.get_by_role('button', name='Sign in').click()
                    expect(page.locator('#app-view')).to_be_visible()
                    return page

                student = page_for('student@live.hkmu.edu.hk')
                expect(student.locator('.meal')).to_have_count(7)
                expect(student.locator('[data-add="7"]')).to_be_disabled()
                student.locator('#verify').click()
                expect(student.locator('#verification')).to_be_hidden()
                restaurant = page_for('restaurant@demo.test')
                editor=restaurant.locator('[data-menu-id="1"]')
                editor.locator('[name="stock"]').fill('2')
                editor.get_by_role('button',name='Save item').click()
                expect(restaurant.locator('#message')).to_contain_text('Menu saved')
                student.locator('#search').fill('Teriyaki')
                expect(student.locator('.meal')).to_have_count(1)
                student.locator('#search').fill('')
                student.locator('[data-add="1"]').click()
                student.locator('[data-add="5"]').click()
                expect(student.locator('#message')).to_contain_text('One restaurant per order')
                student.locator('[data-quantity="1"][data-delta="1"]').click()
                expect(student.locator('#total')).to_have_text('HK$89.00')
                student.locator('#point').select_option('main')
                expect(student.locator('#message')).to_be_hidden(timeout=7000)
                student.evaluate('window.scrollTo(0, 0)')
                student.screenshot(path=str(screenshots / '02-menu-cart.png'), full_page=True, animations='disabled')
                student.locator('#place-order').click()
                expect(student.locator('#order-view')).to_be_visible()
                expect(student.locator('.status')).to_have_text('Placed')
                driver = page_for('driver@demo.test')
                for status, label in [('accepted', 'Accepted'), ('preparing', 'Preparing'), ('ready', 'Ready for pickup')]:
                    restaurant.locator(f'[data-status="{status}"]').click()
                    expect(restaurant.locator('.status')).to_have_text(label)
                    # No refresh click: verifies periodic polling in another session.
                    expect(student.locator('.status')).to_have_text(label, timeout=10000)
                restaurant.screenshot(path=str(screenshots / '03-restaurant.png'), full_page=True, animations='disabled')
                expect(driver.locator('[data-status="claimed"]')).to_be_visible(timeout=10000)
                driver.set_viewport_size({'width': 390, 'height': 844})
                assert driver.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), 'Deliverer mobile overflow'
                driver.screenshot(path=str(screenshots / '08-mobile-deliverer-available.png'), full_page=True, animations='disabled')
                driver.locator('[data-status="claimed"]').click()
                expect(driver.locator('.status')).to_have_text('Awaiting pickup')
                expect(driver.locator('#driver-capacity')).to_contain_text('1/3')
                expect(driver.locator('[data-status="delivering"]')).to_be_visible()
                assert driver.locator('[data-status="delivering"]').bounding_box()['height'] >= 44
                driver.screenshot(path=str(screenshots / '09-mobile-deliverer-pickup.png'), full_page=True, animations='disabled')
                driver.locator('[data-status="delivering"]').click()
                expect(driver.locator('.status')).to_have_text('Delivering')
                expect(student.locator('.status')).to_have_text('Delivering', timeout=10000)
                assert driver.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), 'Deliverer mobile overflow'
                driver.screenshot(path=str(screenshots / '10-mobile-deliverer-delivery.png'), full_page=True, animations='disabled')
                driver.set_viewport_size({'width': 1440, 'height': 1000})
                driver.screenshot(path=str(screenshots / '04-driver.png'), full_page=True, animations='disabled')
                driver.set_viewport_size({'width': 390, 'height': 844})
                driver.locator('[data-status="delivered"]').click()
                expect(student.locator('.status')).to_have_text('Delivered', timeout=10000)
                expect(student.locator('.step.done')).to_have_count(7)
                student.screenshot(path=str(screenshots / '05-delivered.png'), full_page=True, animations='disabled')
                student.reload()
                student.locator('#orders-tab').click()
                expect(student.locator('.status')).to_have_text('Delivered')
                student.set_viewport_size({'width': 390, 'height': 844})
                student.locator('#menu-tab').click()
                expect(student.locator('.meal')).to_have_count(7)
                expect(student.locator('[data-add="1"]')).to_have_text('Unavailable')
                expect(student.locator('[data-add="1"]')).to_be_disabled()
                assert student.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), 'Mobile horizontal overflow'
                student.screenshot(path=str(screenshots / '06-mobile.png'), full_page=True, animations='disabled')
                student.locator('#logout').click()
                expect(student.locator('#login-view')).to_be_visible()
                assert student.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), 'Login mobile overflow'
                # New customer registration: browser domain checks and separate order history.
                student.locator('#auth-toggle').click()
                student.locator('#register-name').fill('New Staff')
                student.locator('#register-phone').fill('1234 5678')
                student.locator('#register-password').fill('Register123!')
                student.locator('#register-email').fill('person@hkmu.edu.hk')
                assert not student.locator('#register-email').evaluate('(el)=>el.checkValidity()')
                student.locator('#register-role').select_option('staff')
                assert student.locator('#register-email').evaluate('(el)=>el.checkValidity()')
                student.locator('#register-email').fill('person@hkmu.edu.hk.evil.test')
                assert not student.locator('#register-email').evaluate('(el)=>el.checkValidity()')
                student.locator('#register-email').fill('person@hkmu.edu.hk')
                student.get_by_role('button',name='Create account',exact=True).click()
                expect(student.locator('#app-view')).to_be_visible()
                expect(student.locator('#verification')).to_be_visible()
                student.locator('#verify').click()
                expect(student.locator('#verification')).to_be_hidden()
                student.locator('#menu-tab').click()
                student.locator('[data-add="2"]').click()
                student.locator('#point').select_option('jcc')
                student.locator('#place-order').click()
                expect(student.locator('.status')).to_have_text('Placed')
                expect(student.locator('.order')).to_have_count(1)
                expect(restaurant.locator('.order')).to_have_count(2,timeout=10000)
                cancellation=restaurant.locator('[data-cancel]').first
                cancellation.locator('[name="reason"]').fill('Customer contacted by phone; meal unavailable.')
                cancellation.get_by_role('button',name='Cancel order').click()
                expect(student.locator('.status')).to_have_text('Cancelled',timeout=10000)
                expect(student.locator('.cancel-notice')).to_contain_text('Customer contacted')
                expect(student.locator('body')).not_to_contain_text(re.compile(r'[\u3400-\u9fff]'))
                student.screenshot(path=str(screenshots/'07-cancelled.png'),full_page=True,animations='disabled')
                # Customer self-cancellation before restaurant acceptance.
                student.locator('#menu-tab').click()
                student.locator('[data-add="2"]').click()
                student.locator('#point').select_option('main')
                student.locator('#place-order').click()
                own = student.locator('.order').first
                expect(own.locator('.status')).to_have_text('Placed')
                own.locator('[name="reason"]').fill('Changed my mind.')
                own.get_by_role('button', name='Cancel order').click()
                expect(own.locator('.status')).to_have_text('Cancelled')
                student.screenshot(path=str(screenshots/'11-customer-cancelled.png'), full_page=True)
                # Register fresh provider accounts through the browser UI.
                for role, email in [('student', 'new-student@live.hkmu.edu.hk'), ('restaurant', 'new-shop@demo.test'), ('driver', 'new-driver@demo.test')]:
                    provider = browser.new_page(viewport={'width':390,'height':844})
                    watch(provider)
                    provider.goto(f'http://127.0.0.1:{server.server_port}')
                    provider.locator('#auth-toggle').click()
                    provider.locator('#register-role').select_option(role)
                    if role == 'restaurant':
                        provider.locator('#register-shop-name').fill('New Campus Shop')
                    provider.locator('#register-name').fill('Demo Provider')
                    provider.locator('#register-email').fill(email)
                    provider.locator('#register-phone').fill('1234 5678')
                    provider.locator('#register-password').fill('Register123!')
                    provider.get_by_role('button', name='Create account', exact=True).click()
                    expect(provider.locator('#app-view')).to_be_visible()
                    if role == 'restaurant':
                        expect(provider.locator('#merchant-name')).to_contain_text('New Campus Shop')
                    elif role == 'driver':
                        expect(provider.locator('#driver-capacity')).to_contain_text('0/3')
                    else:
                        expect(provider.locator('#verification')).to_be_visible()
                        provider.locator('#verify').click()
                        expect(provider.locator('#verification')).to_be_hidden()
                    assert provider.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), f'{role} mobile overflow'
                    provider.screenshot(path=str(screenshots/f'registration-{role}.png'), full_page=True)
                    print(f'PASS: {role} registration through mobile UI', flush=True)
                    provider.close()
                browser.close()
                assert not errors, errors
                print('PASS: browser registration/domain checks, login, mock verification, merchant stock editor, stock-zero Unavailable, cart, cash checkout, 7-stage delivery, pickup, polling, merchant/customer cancellation, provider registration, order isolation, persistence, logout, customer and deliverer 390px layout; no JS/console errors.')
                print(f'Screenshots: {screenshots}')
        finally:
            server.shutdown()
            thread.join(timeout=5)


if __name__ == '__main__':
    main()
