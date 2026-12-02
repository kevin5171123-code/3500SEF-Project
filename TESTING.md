# Testing and verification

**Recorded execution (2 December 2026):** 21/21 backend tests PASS; Chromium end-to-end browser workflow PASS. Detailed evidence is in [`test-results/`](test-results/).

## Run the tests

Requirements: Python 3.11+, internet on first install, and Chromium installed by Playwright. Run from the project root:

```sh
python -m venv .venv
# Activate: Windows PowerShell: .\.venv\Scripts\Activate.ps1
# Activate: macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements-test.txt
python -m playwright install chromium
python -m unittest discover -s tests -v
python tests/browser_demo.py
```

On Windows, `RUN_FULL_TESTS.bat` runs the automated setup and both suites. macOS/Linux may use `RUN_FULL_TESTS.sh`. Tests use temporary SQLite files and do not overwrite an existing demo database.

## Coverage

| Area | Representative assertions |
| --- | --- |
| Accounts and roles | Registration, authentication, CSRF, role and shop isolation |
| Orders and stock | Atomic stock updates, invalid orders, duplicate requests, cancellation and restoration |
| Delivery | One-winner concurrent claim, three-active-order limit, pickup deadlines and transitions |
| Data | Ownership restrictions, persistence after restart and legacy schema migration |
| End-to-end browser | Checkout → restaurant processing → driver pickup → Delivered, with browser-visible status |
| Responsive layout | 390px mobile deliverer UI and action-button size |

Recorded evidence: [`backend_unittest.log`](test-results/backend_unittest.log), [`browser_e2e.log`](test-results/browser_e2e.log), [`local_full_suite_results.json`](test-results/local_full_suite_results.json), and [14 browser screenshots](test-results/browser_screenshots/). These are the results from the recorded Windows run; this distribution changes only paths in the archived logs, not their test outcomes.

Chromium was tested; Firefox, WebKit/Safari and physical mobile devices were not. Mobile viewports are emulated. Pickup time boundary tests use an injected clock rather than waiting 15 real minutes. The app is a classroom demonstration, not a production service.

## Database diagrams

The current SQLite schema has six tables (`users`, `restaurants`, `menu`, `orders`, `order_items`, `events`). The overview and full ERDs are available in [`docs/ERD/`](docs/ERD/) as PNG, SVG, and DOT. `test-results/current_schema.json` records the schema examined during the archived run.
