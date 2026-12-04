"""NextPay end-to-end workflow in a real browser (Playwright) - 29 steps (v2.0).

Prerequisites: backend on :8000, frontend on :5173, PostgreSQL running.
Run it against a COPY of your database: it creates users, predictions and an Admin account.

    pip install playwright "psycopg[binary]"
    python -m playwright install chromium        # or set E2E_BROWSER_PATH to Chrome/Edge
    set E2E_DB=postgresql://creditshield:creditshield@localhost:5432/creditshield_e2e      (Windows cmd)
    python e2e\\e2e_workflow.py

Environment variables (all optional):
    APP_URL             default http://localhost:5173
    API_URL             default http://localhost:8000
    E2E_DB              database the backend is using (psycopg URL)
    E2E_BROWSER_PATH    path to a Chrome/Chromium/Edge executable
    E2E_BACKEND_PYTHON  Python of the backend venv (used to provision the Admin)
    E2E_HEADLESS        "0" to watch the browser
Screenshots: e2e/screenshots/. Downloads: e2e/downloads/.
"""
import csv
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parent
SHOTS = ROOT / "screenshots"
DOWNLOADS = ROOT / "downloads"
for d in (SHOTS, DOWNLOADS):
    d.mkdir(exist_ok=True)
APP = os.environ.get("APP_URL", "http://localhost:5173")
API = os.environ.get("API_URL", "http://localhost:8000")
DB = os.environ.get("E2E_DB", "postgresql://creditshield:creditshield@localhost:5432/creditshield")
MIXED_CSV = PROJECT / "sample_data" / "sample_unseen_customers.csv"
VALID_CSV = DOWNLOADS / "e2e_valid_customers.csv"
RUN = int(time.time())
USER_EMAIL, USER2_EMAIL, ADMIN_EMAIL = f"e2e.{RUN}@nextpay.dev", f"e2e.other.{RUN}@nextpay.dev", f"e2e.admin.{RUN}@nextpay.dev"
PASSWORD, ADMIN_PASSWORD = "E2ePassword123", "E2e-Admin-Passw0rd!"
HIGH = dict(LIMIT_BAL=80000, AGE=31, SEX=2, EDUCATION=2, MARRIAGE=1, PAY_0=2, PAY_2=2, PAY_3=0, PAY_4=0, PAY_5=0, PAY_6=-1,
            BILL_AMT1=76500, BILL_AMT2=74100, BILL_AMT3=70250, BILL_AMT4=52000, BILL_AMT5=48900, BILL_AMT6=10200,
            PAY_AMT1=0, PAY_AMT2=3000, PAY_AMT3=2500, PAY_AMT4=2000, PAY_AMT5=1800, PAY_AMT6=1500)
LOW = {**HIGH, "PAY_0": -1, "PAY_2": -1, "PAY_6": 0, "BILL_AMT1": 12000, "PAY_AMT1": 12000, "AGE": 45}
results, state = [], {}


def launch_browser(pw):
    """Portable browser discovery: explicit path -> Playwright's bundled Chromium -> installed Chrome -> Edge."""
    headless = os.environ.get("E2E_HEADLESS", "1") != "0"
    path = os.environ.get("E2E_BROWSER_PATH")
    if path:
        return pw.chromium.launch(executable_path=path, headless=headless)
    errors = []
    for kwargs in ({}, {"channel": "chrome"}, {"channel": "msedge"}):
        try:
            return pw.chromium.launch(headless=headless, **kwargs)
        except Exception as exc:  # try the next option
            errors.append(f"{kwargs or 'bundled chromium'}: {str(exc).splitlines()[0]}")
    raise RuntimeError("No browser found. Run 'python -m playwright install chromium' or set E2E_BROWSER_PATH.\n" + "\n".join(errors))


def backend_python() -> str:
    if os.environ.get("E2E_BACKEND_PYTHON"):
        return os.environ["E2E_BACKEND_PYTHON"]
    for p in (PROJECT / "backend" / "venv" / "Scripts" / "python.exe", PROJECT / "backend" / "venv" / "bin" / "python"):
        if p.exists():
            return str(p)
    return sys.executable


def _is_mysql_db(url: str) -> bool:
    return url.startswith("mysql")


def provision_admin():
    """Uses the backend's own provisioning service (same code as scripts/create_admin.py)."""
    code = ("import os; from app.database import SessionLocal; from app.services.admin_service import provision_admin;"
            "db=SessionLocal(); provision_admin(db, os.environ['E2E_ADMIN_EMAIL'], os.environ['E2E_ADMIN_PASSWORD'], 'E2E Admin')")
    env = {**os.environ, "E2E_ADMIN_EMAIL": ADMIN_EMAIL, "E2E_ADMIN_PASSWORD": ADMIN_PASSWORD}
    if os.environ.get("E2E_DB"):
        raw_db = os.environ["E2E_DB"]
        if raw_db.startswith("postgresql://"):
            env["DATABASE_URL"] = raw_db.replace("postgresql://", "postgresql+psycopg://", 1)
        elif raw_db.startswith("mysql://"):
            env["DATABASE_URL"] = raw_db.replace("mysql://", "mysql+pymysql://", 1)
        else:
            env["DATABASE_URL"] = raw_db
    subprocess.run([backend_python(), "-c", code], cwd=PROJECT / "backend", env=env, check=True, capture_output=True, timeout=120)


def db_one(sql, *params):
    if _is_mysql_db(DB):
        import pymysql
        parsed = urlsplit(DB.replace("mysql+pymysql://", "mysql://", 1))
        conn = pymysql.connect(
            host=parsed.hostname or "localhost",
            port=parsed.port or 3306,
            user=parsed.username,
            password=parsed.password,
            database=parsed.path.lstrip("/"),
            charset="utf8mb4",
        )
        try:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                return cur.fetchone()
        finally:
            conn.close()
    import psycopg
    with psycopg.connect(DB) as c:
        return c.execute(sql, params).fetchone()


def step(n, name):
    def wrap(fn):
        def run(*a):
            fn(*a)
            results.append(f"{n:>2}. PASS  {name}")
            print(results[-1], flush=True)
        return run
    return wrap


def nav(page, label):
    page.get_by_role("navigation", name="Main navigation").get_by_role("link", name=label).click()


def login(page, email, password, *, admin_ui=False):
    """Authenticate an E2E account without restoring a public USER login page.

    Regular test users are authenticated through the existing API and their JWT is placed
    in the browser session. Administrator access is also covered through the explicit
    /admin-login route.
    """
    if admin_ui:
        page.goto(f"{APP}/admin-login")
        page.fill("#email", email)
        page.fill("#password", password)
        page.click("button:has-text('Sign in')")
    else:
        page.goto(APP)
        response = page.request.post(f"{API}/api/auth/login", data={"email": email, "password": password})
        assert response.status == 200, response.text()
        token = response.json()["access_token"]
        page.evaluate(
            "token => { sessionStorage.setItem('creditshield_token', token); sessionStorage.removeItem('nextpay_demo_session'); }",
            token,
        )
        page.reload()
    expect(page.get_by_role("heading", name="Overview", level=1)).to_be_visible()


def logout(page):
    """Return from a named account to the local automatic demo session.

    If already in demo mode, simply close the account menu.
    """
    page.get_by_role("button", name="User menu").click()
    return_button = page.get_by_role("button", name="Return to Demo Mode")
    if return_button.count():
        return_button.click()
    else:
        page.get_by_role("button", name="User menu").click()
    expect(page.get_by_role("heading", name="Overview", level=1)).to_be_visible()


def save_download(page, button_name) -> Path:
    with page.expect_download() as d:
        page.get_by_role("button", name=button_name).click()
    path = DOWNLOADS / d.value.suggested_filename
    d.value.save_as(path)
    return path


def predict_via_form(page, ref, values):
    nav(page, "Risk Assessment")
    page.fill("#customer_reference", ref)
    for k, v in values.items():
        el = page.locator(f"#{k}")
        el.select_option(str(v)) if el.evaluate("e => e.tagName") == "SELECT" else el.fill(str(v))
    page.click("button:has-text('Predict default')")
    expect(page.get_by_test_id("probability")).to_be_visible(timeout=20000)
    return page.get_by_test_id("probability").inner_text()


def write_valid_csv():
    with open(MIXED_CSV, newline="") as src, open(VALID_CSV, "w", newline="") as dst:
        rows = [r for r in csv.DictReader(src) if not r["customer_reference"].startswith("BAD-")]
        w = csv.DictWriter(dst, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return len(rows)


def main():
    valid_rows = write_valid_csv()
    with sync_playwright() as pw:
        browser = launch_browser(pw)
        ctx = browser.new_context(viewport={"width": 1440, "height": 960}, accept_downloads=True)
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        @step(1, "Create a regular demo USER through the existing registration API")
        def s1():
            response = page.request.post(f"{API}/api/auth/register", data={
                "email": USER_EMAIL, "password": PASSWORD, "full_name": "E2E Tester",
            })
            assert response.status == 201, response.text()
            assert db_one("SELECT role FROM users WHERE email=%s", USER_EMAIL)[0] == "USER"

        @step(2, "Open NextPay directly in the dashboard using a local demo session")
        def s2():
            page.goto(APP)
            expect(page.get_by_role("heading", name="Overview", level=1)).to_be_visible()
            expect(page.get_by_role("link", name="Administration")).to_have_count(0)
            page.get_by_role("button", name="User menu").click()
            expect(page.get_by_text("Local demo session")).to_be_visible()
            expect(page.get_by_role("button", name="Admin sign in")).to_be_visible()
            page.get_by_role("button", name="User menu").click()
            page.goto(f"{APP}/login")
            expect(page.get_by_role("heading", name="Overview", level=1)).to_be_visible()
            expect(page.get_by_test_id("auth-shell")).to_have_count(0)
            page.goto(f"{APP}/register")
            expect(page.get_by_role("heading", name="Overview", level=1)).to_be_visible()
            page.screenshot(path=SHOTS / "00_demo_dashboard.png", full_page=True)

        @step(3, "Generate real ML predictions (2 customers via the form)")
        def s3():
            state["high"] = predict_via_form(page, "E2E-HIGH", HIGH)
            expect(page.get_by_test_id("risk-suggestions")).to_contain_text("Review recent repayment delays")
            expect(page.get_by_text("The maximum amount of credit available to the customer", exact=False)).to_be_visible()
            page.screenshot(path=SHOTS / "01_risk_assessment.png", full_page=True)
            state["low"] = predict_via_form(page, "E2E-LOW", LOW)
            assert state["high"] == "83.5%", state  # verified sample from the original verification gate

        @step(4, "Predictions stored in PostgreSQL with model version and threshold")
        def s4():
            row = db_one("""SELECT p.default_probability, p.predicted_class, p.threshold_used, m.model_version, m.last_verification_status
                            FROM predictions p JOIN users u ON u.id=p.user_id JOIN model_versions m ON m.id=p.model_version_id
                            WHERE u.email=%s AND p.customer_reference='E2E-HIGH'""", USER_EMAIL)
            assert abs(row[0] - 0.83479) < 1e-4 and row[1] == 1 and row[2] == 0.5 and row[3] == "1.0.0" and row[4] == "VERIFIED", row

        @step(5, "View customer history")
        def s5():
            nav(page, "Customers")
            expect(page.get_by_text("E2E-HIGH")).to_be_visible()
            page.get_by_text("E2E-HIGH").click()
            expect(page.get_by_role("heading", name="E2E-HIGH")).to_be_visible()
            state["high_id"] = int(page.url.rstrip("/").split("/")[-1])

        @step(6, "Compare two customers (search picker, stored records only)")
        def s6():
            before = db_one("SELECT count(*) FROM predictions p JOIN users u ON u.id=p.user_id WHERE u.email=%s", USER_EMAIL)[0]
            nav(page, "Customers")
            page.get_by_role("button", name="Compare customers").click()
            # picker results are <li><button> items; scoped so table buttons (e.g. "Delete E2E-HIGH") never match
            page.get_by_label("Search customer A").fill("E2E-HIGH")
            page.locator("ul li button", has_text="E2E-HIGH").first.click()
            page.get_by_label("Search customer B").fill("E2E-LOW")
            page.locator("ul li button", has_text="E2E-LOW").first.click()
            expect(page.get_by_text("compared fields differ", exact=False)).to_be_visible(timeout=15000)
            page.wait_for_timeout(800)
            page.screenshot(path=SHOTS / "02_customer_comparison.png", full_page=True)
            after = db_one("SELECT count(*) FROM predictions p JOIN users u ON u.id=p.user_id WHERE u.email=%s", USER_EMAIL)[0]
            assert before == after == 2

        @step(7, "Apply analytics date filters (presets, weekly view)")
        def s7():
            nav(page, "Analytics")
            page.get_by_label("Date range").select_option("today")
            expect(page.get_by_text("Default predicted", exact=True)).to_be_visible()
            expect(page.locator("p.num", has_text="50.0%").first).to_be_visible()  # 1 of 2 predicted default today
            page.get_by_label("Date range").select_option("previous_month")
            expect(page.get_by_text("No predictions in this period")).to_be_visible()
            page.get_by_label("Date range").select_option("last_7_days")
            page.get_by_role("button", name="Weekly").click()
            page.wait_for_timeout(800)
            page.screenshot(path=SHOTS / "03_analytics.png", full_page=True)

        @step(8, f"Upload a valid CSV ({valid_rows} synthetic rows)")
        def s8():
            nav(page, "Bulk Prediction")
            page.set_input_files("[data-testid=csv-input]", str(VALID_CSV))
            preview = page.get_by_test_id("csv-preview")
            expect(preview).to_contain_text("All 23 required columns are present")
            expect(preview).to_contain_text(str(valid_rows))
            assert page.get_by_test_id("preview-table").locator("tbody tr").count() == 10
            page.screenshot(path=SHOTS / "04a_csv_preview.png", full_page=True)
            page.get_by_role("button", name="Confirm and Run Prediction").click()
            expect(page.get_by_text(f"Results · {VALID_CSV.name}")).to_be_visible(timeout=30000)
            expect(page.get_by_test_id("processing-summary")).to_contain_text("Success rate: 100.0%")

        @step(9, "Upload a CSV containing invalid rows")
        def s9():
            bad = DOWNLOADS / "e2e_missing_columns.csv"
            bad.write_text("LIMIT_BAL,SEX\n50000,1\n")
            page.set_input_files("[data-testid=csv-input]", str(bad))
            expect(page.get_by_role("alert")).to_contain_text("Missing required columns")
            expect(page.get_by_role("button", name="Confirm and Run Prediction")).to_be_disabled()
            page.get_by_role("button", name="Cancel Upload").click()
            page.set_input_files("[data-testid=csv-input]", str(MIXED_CSV))
            expect(page.get_by_test_id("preview-checks")).to_contain_text("3 row(s) have invalid values and will NOT be predicted")
            page.get_by_role("button", name="Confirm and Run Prediction").click()
            expect(page.get_by_text(f"Results · {MIXED_CSV.name}")).to_be_visible(timeout=30000)
            expect(page.get_by_test_id("upload-stage")).to_contain_text("Processing completed")
            expect(page.get_by_text("INVALID_CATEGORY")).to_be_visible()
            total, valid, invalid = db_one("""SELECT total_records, valid_records, invalid_records FROM bulk_uploads b JOIN users u
                                              ON u.id=b.user_id WHERE u.email=%s ORDER BY b.id DESC LIMIT 1""", USER_EMAIL)
            assert (total, valid, invalid) == (43, 40, 3)
            n = db_one("SELECT count(*) FROM bulk_uploads b JOIN users u ON u.id=b.user_id WHERE u.email=%s", USER_EMAIL)[0]
            assert n == 2  # the rejected missing-columns file never reached the prediction step
            page.wait_for_timeout(600)
            page.screenshot(path=SHOTS / "04_bulk_errors.png", full_page=True)

        @step(10, "Download detailed error reports (results, invalid rows, field-level report)")
        def s10():
            assert len(save_download(page, "Download results CSV").read_text().strip().splitlines()) == 41
            assert len(save_download(page, "Download invalid rows").read_text().strip().splitlines()) == 4
            report = save_download(page, "Download error report").read_text().strip().splitlines()
            assert report[0].startswith("row_number,customer_reference,field,error_code") and len(report) == 4
            assert any("INVALID_CATEGORY" in l for l in report) and any("MISSING_VALUE" in l for l in report)

        @step(11, "Generate an individual PDF report")
        def s11():
            page.goto(f"{APP}/customers/{state['high_id']}")
            path = save_download(page, "Download PDF")
            data = path.read_bytes()
            assert data.startswith(b"%PDF") and len(data) > 4000

        @step(12, "Generate a bulk PDF report")
        def s12():
            nav(page, "Bulk Prediction")
            page.locator("ul li button", has_text=MIXED_CSV.name).first.click()  # pick it from the upload history
            expect(page.get_by_role("button", name="PDF report")).to_be_visible()
            data = save_download(page, "PDF report").read_bytes()
            assert data.startswith(b"%PDF")

        @step(13, "Review audit events")
        def s13():
            nav(page, "Audit Logs")
            for t in ["User registered", "Login", "Prediction created", "Customer compared", "Bulk upload started",
                      "Bulk upload completed", "Report generated", "Report downloaded"]:
                expect(page.get_by_role("cell", name=t, exact=True).first).to_be_visible()
            page.get_by_role("cell", name="Customer compared", exact=True).first.click()
            expect(page.get_by_test_id("audit-detail")).to_contain_text("prediction_ids")
            page.screenshot(path=SHOTS / "05_audit_detail.png")
            page.get_by_role("dialog").get_by_role("button", name="Close").click()

        @step(14, "Verify model artifact integrity")
        def s14():
            nav(page, "Model Insights")
            expect(page.get_by_test_id("integrity")).to_contain_text("VERIFIED")
            expect(page.get_by_test_id("about-metrics")).to_contain_text("not live accuracy measurements")
            expect(page.get_by_text("Model version history")).to_be_visible()
            page.wait_for_timeout(600)
            page.screenshot(path=SHOTS / "06_model_integrity.png", full_page=True)

        @step(15, "Review application health (each component checked separately)")
        def s15():
            nav(page, "Settings")
            panel = page.get_by_test_id("health-panel")
            for comp, word in [("Backend API", "Available"), ("PostgreSQL", "Connected"), ("ML model", "Loaded"),
                               ("Model artifact", "Available"), ("Artifact integrity", "Verified"), ("Prediction service", "Operational")]:
                expect(panel.locator(f"[data-component='{comp}']")).to_contain_text(word)
            expect(page.get_by_test_id("threshold-explanation")).to_contain_text("Lower threshold")
            page.screenshot(path=SHOTS / "07_health.png", full_page=True)
            state["user_token"] = page.evaluate("sessionStorage.getItem('creditshield_token')")

        @step(16, "v1.2 What-if simulator uses the model and stores nothing")
        def s16a():
            count = lambda: db_one("SELECT count(*) FROM predictions p JOIN users u ON u.id=p.user_id WHERE u.email=%s", USER_EMAIL)[0]  # noqa: E731
            before = count()
            page.goto(f"{APP}/customers/{state['high_id']}")
            page.get_by_role("button", name="Simulate changes").click()
            expect(page.get_by_test_id("original-card")).to_contain_text("83.5%")
            page.locator("#sim_PAY_0").select_option("-1")
            page.locator("#sim_PAY_2").select_option("-1")
            page.get_by_role("button", name="Simulate", exact=True).click()
            sim = page.get_by_test_id("simulated-card")
            expect(sim).to_contain_text("not saved")
            simulated = float(sim.locator("p.num").first.inner_text().rstrip("%"))
            assert simulated < 83.5, simulated
            page.wait_for_timeout(1500)  # let the chart animation finish before the screenshot
            page.screenshot(path=SHOTS / "12_what_if.png", full_page=True)
            assert count() == before
            if _is_mysql_db(DB):
                row = db_one("SELECT JSON_UNQUOTE(JSON_EXTRACT(original_input_data, '$.PAY_0')), default_probability FROM predictions WHERE id=%s", state["high_id"])
            else:
                row = db_one("SELECT original_input_data->>'PAY_0', default_probability FROM predictions WHERE id=%s", state["high_id"])
            assert str(row[0]) == "2" and abs(row[1] - 0.83479) < 1e-4  # original record untouched

        @step(17, "v1.2 Actual outcome, prediction history, latest-per-customer view, risk summary PDF")
        def s16b():
            predict_via_form(page, "E2E-HIGH", {**HIGH, "PAY_0": 3})  # a later assessment of the same customer
            page.goto(f"{APP}/customers/{state['high_id']}")
            card = page.get_by_test_id("outcome-tracker")
            expect(card.get_by_test_id("actual-outcome")).to_contain_text("Pending")
            card.get_by_label("Update actual outcome").select_option("DEFAULTED")
            card.get_by_role("button", name="Save outcome").click()
            expect(card).to_contain_text("Prediction correct")
            history = page.get_by_test_id("prediction-history")
            expect(history.locator("li")).to_have_count(2)
            expect(history).to_contain_text("Actual: Actually defaulted")
            page.wait_for_timeout(1500)
            page.screenshot(path=SHOTS / "13_customer_details_v12.png", full_page=True)
            pdf = save_download(page, "Download Customer Risk Summary").read_bytes()
            assert pdf.startswith(b"%PDF") and len(pdf) > 4000
            nav(page, "Customers")
            expect(page.get_by_text("2 predictions")).to_be_visible()
            page.screenshot(path=SHOTS / "14_customers_latest.png", full_page=True)
            nav(page, "Analytics")
            outcome = page.get_by_test_id("outcome-summary")
            expect(outcome).to_contain_text("100.0%")  # 1 verified, correctly predicted
            assert db_one("""SELECT o.outcome FROM prediction_outcomes o WHERE o.prediction_id=%s""", state["high_id"])[0] == "DEFAULTED"
            assert db_one("SELECT predicted_class FROM predictions WHERE id=%s", state["high_id"])[0] == 1
            logout(page)

        @step(18, "Another user cannot access the first user's private data (and sees the empty state)")
        def s16():
            response = page.request.post(f"{API}/api/auth/register", data={
                "email": USER2_EMAIL, "password": PASSWORD, "full_name": "Other User",
            })
            assert response.status == 201, response.text()
            login(page, USER2_EMAIL, PASSWORD)
            expect(page.get_by_text("No prediction data available yet.")).to_be_visible()
            page.goto(f"{APP}/customers/{state['high_id']}")
            expect(page.get_by_text("Prediction not found.")).to_be_visible()
            nav(page, "Customers")
            expect(page.get_by_text("No matching records")).to_be_visible()
            logout(page)

        @step(19, "Authenticate as Admin (provisioned with the backend's provisioning service)")
        def s17():
            provision_admin()
            login(page, ADMIN_EMAIL, ADMIN_PASSWORD, admin_ui=True)
            expect(page.get_by_role("link", name="Administration")).to_be_visible()

        @step(20, "Review application-wide monitoring")
        def s18():
            nav(page, "Administration")
            expect(page.get_by_text("Registered users")).to_be_visible()
            expect(page.get_by_text("integrity VERIFIED")).to_be_visible()
            page.wait_for_timeout(800)
            page.screenshot(path=SHOTS / "08_admin_overview.png", full_page=True)
            page.get_by_role("tab", name="Health, model & integrity").click()
            expect(page.get_by_test_id("health-panel")).to_contain_text("(all users)")

        @step(21, "Review system-wide audit logs (including System events)")
        def s19():
            page.get_by_role("tab", name="System audit log").click()
            page.get_by_label("Filter by user").select_option("system")
            expect(page.get_by_role("cell", name="System", exact=True).first).to_be_visible()
            page.get_by_label("Filter by user").select_option("")
            page.get_by_label("Search logs").fill(USER_EMAIL)
            expect(page.get_by_role("cell", name=USER_EMAIL).first).to_be_visible()
            page.screenshot(path=SHOTS / "09_admin_audit.png", full_page=True)

        @step(22, "Review registered users")
        def s20():
            page.get_by_role("tab", name="Users").click()
            for e in (USER_EMAIL, USER2_EMAIL, ADMIN_EMAIL):
                expect(page.get_by_role("table").get_by_text(e, exact=True)).to_be_visible()
            page.screenshot(path=SHOTS / "10_admin_users.png", full_page=True)
            logout(page)

        @step(23, "A regular user cannot access administrative endpoints")
        def s21():
            login(page, USER_EMAIL, PASSWORD)
            page.goto(f"{APP}/administration")
            expect(page.get_by_role("heading", name="Overview", level=1)).to_be_visible()
            token = page.evaluate("sessionStorage.getItem('creditshield_token')")
            for path in ("/api/admin/users", "/api/admin/overview", "/api/admin/audit-logs"):
                assert page.request.get(f"{API}{path}", headers={"Authorization": f"Bearer {token}"}).status == 403, path
            assert page.request.get(f"{API}/api/admin/users").status == 401


        # ------------------------------------------------------------------ NextPay (v2.0)
        def api_get(path):
            token = page.evaluate("sessionStorage.getItem('creditshield_token')")
            return page.request.get(f"{API}{path}", headers={"Authorization": f"Bearer {token}"})

        @step(24, "NextPay branding: title, logo, grouped sidebar, no old brand in the UI")
        def n1():
            page.goto(f"{APP}/")
            expect(page.get_by_role("heading", name="Overview", level=1)).to_be_visible()
            assert page.title() == "NextPay", page.title()
            sidebar = page.get_by_role("navigation", name="Main navigation")
            for group in ("Dashboard", "Customers", "Financial Analytics", "Data & Reports", "Account"):
                expect(sidebar.locator("p", has_text=group).first).to_be_visible()
            expect(page.get_by_role("link", name="NextPay home")).to_be_visible()
            for path in ("/", "/settings", "/model-insights"):
                page.goto(f"{APP}{path}"); page.wait_for_timeout(600)
                assert "CreditShield" not in page.inner_text("body"), path
            assert page.request.get(f"{API}/openapi.json").json()["info"]["title"] == "NextPay API"

        @step(25, "Customer financial tabs: health, payment trends, utilisation, behaviour profile")
        def n2():
            page.goto(f"{APP}/customers/{state['high_id']}")
            page.get_by_role("tab", name="Financial Health").click()
            panel = page.get_by_role("tabpanel", name="Financial Health")
            expect(panel.get_by_text("NT$ 80,000")).to_be_visible()
            expect(panel.get_by_text("Payment delays in 2 of 6 months.")).to_be_visible()
            expect(panel.get_by_text("NT$ 55,325")).to_be_visible()  # (76500+74100+70250+52000+48900+10200)/6
            page.screenshot(path=SHOTS / "15_financial_health.png", full_page=True)
            page.get_by_role("tab", name="Payment Trends").click()
            items = page.get_by_role("list", name="Monthly repayment status").get_by_role("listitem")
            expect(items).to_have_count(6)
            months = items.all_inner_texts()
            assert [m.split()[0] for m in months] == ["Apr", "May", "Jun", "Jul", "Aug", "Sep"], months
            assert "Paid on time" in months[0] and "Delayed" in months[5], months
            expect(page.get_by_text("Repayment status deteriorated during the latest months.")).to_be_visible()
            page.screenshot(path=SHOTS / "16_payment_trends.png", full_page=True)
            page.get_by_role("tab", name="Credit Utilization").click()
            expect(page.get_by_text("95.6%").first).to_be_visible()  # 76,500 / 80,000
            page.screenshot(path=SHOTS / "17_credit_utilisation.png", full_page=True)
            page.get_by_role("tab", name="Behaviour Profile").click()
            panel = page.get_by_role("tabpanel", name="Behaviour Profile")
            expect(panel.get_by_text("Occasional Late Payer", exact=True)).to_be_visible()
            expect(panel.get_by_text("High Credit Utilization", exact=True)).to_be_visible()
            expect(panel.get_by_text("Bill amount increased by 379% compared with April.")).to_be_visible()
            page.screenshot(path=SHOTS / "18_behaviour_profile.png", full_page=True)
            page.reload()
            expect(page.get_by_role("tab", name="Behaviour Profile")).to_have_attribute("aria-selected", "true")

        @step(26, "Watchlist: bookmark, persists after reload, listed, no duplicates, remove, empty state")
        def n3():
            count = lambda: db_one("""SELECT count(*) FROM watchlist_entries w JOIN users u ON u.id=w.user_id
                                      WHERE u.email=%s AND w.customer_reference='E2E-HIGH'""", USER_EMAIL)[0]
            page.goto(f"{APP}/customers/{state['high_id']}")
            page.get_by_role("button", name="Add to watchlist").click()
            expect(page.get_by_role("button", name="On watchlist")).to_be_visible()
            page.reload()
            expect(page.get_by_role("button", name="On watchlist")).to_be_visible()
            token = page.evaluate("sessionStorage.getItem('creditshield_token')")
            dup = page.request.post(f"{API}/api/watchlist", headers={"Authorization": f"Bearer {token}"}, data={"customer_reference": "E2E-HIGH"})
            assert dup.status == 200 and dup.json()["created"] is False
            assert count() == 1
            nav(page, "Watchlist")
            expect(page.get_by_role("cell", name="E2E-HIGH", exact=True)).to_be_visible()
            page.screenshot(path=SHOTS / "19_watchlist.png", full_page=True)
            page.get_by_role("button", name="Remove E2E-HIGH from watchlist").click()
            expect(page.get_by_text("Your watchlist is empty.")).to_be_visible()
            assert count() == 0
            page.goto(f"{APP}/customers/{state['high_id']}")
            page.get_by_role("button", name="Add to watchlist").click()
            expect(page.get_by_role("button", name="On watchlist")).to_be_visible()

        @step(27, "Anomaly Monitor: flags, type filter, review status persists")
        def n4():
            nav(page, "Anomaly Monitor")
            flag = page.get_by_role("button", name="Mark as reviewed: Unusual bill increase for E2E-HIGH")
            expect(flag).to_be_visible()
            page.get_by_label("Anomaly type").select_option("BILL_INCREASE")
            page.wait_for_timeout(800)
            types = {f["type"] for f in api_get("/api/financial/anomalies?type=BILL_INCREASE").json()["flags"]}
            assert types == {"BILL_INCREASE"}, types
            page.get_by_role("button", name="Mark as reviewed: Unusual bill increase for E2E-HIGH").click()
            expect(page.get_by_role("button", name="Mark as not reviewed: Unusual bill increase for E2E-HIGH")).to_be_visible()
            page.screenshot(path=SHOTS / "20_anomaly_monitor.png", full_page=True)
            page.reload()
            expect(page.get_by_role("button", name="Mark as not reviewed: Unusual bill increase for E2E-HIGH")).to_be_visible()
            assert db_one("""SELECT count(*) FROM anomaly_reviews r JOIN users u ON u.id=r.user_id
                             WHERE u.email=%s AND r.anomaly_key='BILL_INCREASE:BILL_AMT5'""", USER_EMAIL)[0] == 1

        @step(28, "Portfolio Insights: each customer once, user's own data, filters")
        def n5():
            nav(page, "Portfolio Insights")
            distinct = db_one("""SELECT count(DISTINCT customer_reference) FROM predictions p JOIN users u ON u.id=p.user_id
                                 WHERE u.email=%s""", USER_EMAIL)[0]
            expect(page.get_by_text(f"Showing {distinct} of {distinct} customers.")).to_be_visible()
            page.screenshot(path=SHOTS / "21_portfolio_insights.png", full_page=True)
            page.get_by_label("Payment delays").select_option("none")
            expect(page.get_by_role("cell", name="E2E-LOW", exact=True)).to_be_visible()
            expect(page.get_by_role("cell", name="E2E-HIGH", exact=True)).to_have_count(0)
            page.get_by_label("Payment delays").select_option("")
            body = api_get("/api/financial/portfolio").json()
            assert body["customers_in_portfolio"] == distinct
            assert sum(body["metrics"]["profile_distribution"].values()) == distinct

        @step(29, "Dark mode: toggle, persists on reload, charts readable, sign-in stays blue")
        def n6():
            page.get_by_role("button", name="Switch to dark mode").click()
            assert page.evaluate("document.documentElement.classList.contains('dark')")
            assert page.evaluate("localStorage.getItem('nextpay_theme')") == "dark"
            page.reload()
            expect(page.get_by_role("button", name="Switch to light mode")).to_be_visible()
            assert page.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(15, 23, 42)"
            nav(page, "Analytics")
            page.wait_for_timeout(1500)
            page.screenshot(path=SHOTS / "22_dark_analytics.png", full_page=True)
            page.goto(f"{APP}/customers/{state['high_id']}#trends"); page.wait_for_timeout(1200)
            page.screenshot(path=SHOTS / "23_dark_payment_trends.png", full_page=True)
            logout(page)
            page.goto(f"{APP}/admin-login")
            assert not page.evaluate("document.documentElement.classList.contains('dark')")
            card_bg = page.evaluate("getComputedStyle(document.querySelector('.np-auth-card')).backgroundColor")
            assert card_bg == "rgb(255, 255, 255)", card_bg
            page.screenshot(path=SHOTS / "24_sign_in_while_dark.png")
            page.goto(APP)
            expect(page.get_by_role("heading", name="Overview", level=1)).to_be_visible()
            assert page.evaluate("document.documentElement.classList.contains('dark')")
            page.get_by_role("button", name="Switch to light mode").click()
            assert page.evaluate("localStorage.getItem('nextpay_theme')") == "light"

        for fn in (s1, s2, s3, s4, s5, s6, s7, s8, s9, s10, s11, s12, s13, s14, s15, s16a, s16b, s16, s17, s18, s19, s20, s21,
                   n1, n2, n3, n4, n5, n6):
            fn()

        mobile = browser.new_context(viewport={"width": 390, "height": 844})
        mp = mobile.new_page()
        mp.goto(APP)
        expect(mp.get_by_role("heading", name="Overview", level=1)).to_be_visible()
        mp.click("button[aria-label='Open menu']"); mp.wait_for_timeout(300)
        mp.screenshot(path=SHOTS / "11_mobile_drawer.png")
        results.append("    PASS  Responsive: mobile drawer at 390px")
        assert not errors, errors
        browser.close()
    print(f"\nAll {len(results)} checks passed. No uncaught browser errors.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("E2E FAILED:", repr(exc))
        sys.exit(1)
