# MU Bites — HKMU Campus Food Delivery

MU Bites is a local classroom prototype built with **Python Flask**, **SQLite**, **HTML**, **CSS**, and **JavaScript**. It supports three roles: customers (students/staff), restaurant managers, and deliverers. No Node.js or separate database server is required.

## Requirements

- Python 3.11 or newer (with `pip`)
- Internet access for the first dependency installation
- A modern browser (Chrome, Edge, or Firefox)

## Install and run

**Windows:** Double-click `start.bat` in the project folder. It creates `.venv`, installs Flask, and starts the application. Then open **http://127.0.0.1:5000**.

**Manual setup (Windows PowerShell):**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

**macOS / Linux:**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

Keep the terminal open while using the app; press **Ctrl+C** to stop it. Open the website through Flask, not by double-clicking the HTML file. For a multi-role demonstration, use one server with separate browsers or independent browser profiles. Separate local installations do not share orders.

## Demo accounts

Password for all demo accounts: **`Demo123!`**.

| Role | Email |
| --- | --- |
| Student | `student@live.hkmu.edu.hk` |
| Staff | `staff@hkmu.edu.hk` |
| Campus Kitchen manager | `restaurant@demo.test` |
| Green Café manager | `cafe@demo.test` |
| Deliverer 1 | `driver@demo.test` |
| Deliverer 2 | `driver2@demo.test` |

New student and staff accounts use the matching HKMU email domains. Restaurant and deliverer registration uses classroom-only `@demo.test` addresses; new restaurant accounts are linked to their own shops. Verification is simulated and sends no real email.

## Main features

- **Customer:** browse/search menus, manage the basket, choose a campus drop-off point, place orders, track status, and cancel before restaurant acceptance.
- **Restaurant:** manage items, quantities, prices and opening hours; accept/prepare orders or cancel before pickup.
- **Deliverer:** view and claim ready orders, confirm pickup and delivery, with at most **3 active deliveries**.
- **Rules:** stock is deducted on a successful order and restored on eligible cancellation; order updates are polled every 4 seconds; uncollected claimed orders become available again after **15 minutes (900 seconds)**.
- **Payment:** cash on delivery. No real online payment, GPS, university login integration, or email service.

## Database

SQLite data is created automatically on first run at `instance/campus.sqlite3`. Database tables are defined in `schema.sql`, and legacy databases are upgraded on startup. To reset demo data, stop the server, back up or rename `instance/campus.sqlite3`, then restart. Do not delete a database while the server is running.

The `.gitignore` excludes local databases, virtual environments, generated test results, and private environment files. **Never commit a real password or personal data.**

## Run tests

**Backend tests:**

```sh
python -m unittest discover -s tests -v
```

**Full backend and browser test suite:**

On Windows, run `RUN_FULL_TESTS.bat`. On macOS/Linux, run `bash RUN_FULL_TESTS.sh`.

Alternatively:

```sh
python -m pip install -r requirements-test.txt
python -m playwright install chromium
python tests/run_full_suite.py
```

The browser suite uses a temporary SQLite database and captures test screenshots in `test-results/browser_screenshots/`. Test logs are generated under `test-results/`; this folder is not included in source control.

## Project structure

| Path | Purpose |
| --- | --- |
| `app.py` | Flask routes, authentication, business rules, and SQLite integration |
| `schema.sql` | SQLite database tables and relationships |
| `templates/index.html` | Browser interface |
| `static/` | JavaScript and responsive CSS |
| `tests/test_app.py` | Automated backend tests |
| `tests/browser_demo.py` | Chromium end-to-end browser tests |
| `tests/run_full_suite.py` | Test suite runner and log generation |
| `requirements*.txt` | Runtime and testing dependencies |

**Scope:** This is a classroom prototype, not an official HKMU service or a production deployment. Use demo credentials only.
