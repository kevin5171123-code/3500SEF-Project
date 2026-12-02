# MU Bites — Test Results (2 December 2026)

The archived Windows test run recorded **21/21 backend tests passed** and a **successful Chromium browser end-to-end workflow**. These are original results from the project run, with local computer paths removed from the distributed logs.

| Test | Recorded result | Evidence |
| --- | --- | --- |
| Backend unittest/integration suite | PASS — 21 tests, 0 failures | `backend_unittest.log` |
| Browser E2E (Flask + SQLite + Chromium) | PASS | `browser_e2e.log` |
| Mobile deliverer (390px browser viewport) | PASS in Chromium | `browser_screenshots/08–10` |
| Extracted release smoke test | PASS | `package_smoke.log` |

The browser workflow includes registration for each role, placing and cancelling orders, restaurant preparation, driver claim/pickup/delivery, order history, security restrictions and a 390px mobile layout. Automated backend tests cover stock integrity, duplicate requests, access control, capacity, concurrent claims, 15-minute pickup rules, persistence, and migration.

**Scope:** Chromium browser testing used an emulated mobile viewport, not a physical phone. Firefox, WebKit/Safari and physical mobile devices were not tested. Browser tests are one comprehensive workflow; their assertions are not counted as separate backend tests.

To repeat the tests, see [`TESTING.md`](../TESTING.md). The actual test evidence images are in [`browser_screenshots/`](browser_screenshots/).
