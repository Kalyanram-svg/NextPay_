from tests.conftest import SAMPLE
from tests.test_bulk_prediction import make_csv, upload


def test_customer_pdf(client, auth):
    pid = client.post("/api/predict", headers=auth, json={**SAMPLE, "customer_reference": "PDF-1"}).json()["id"]
    r = client.get(f"/api/reports/customer/{pid}", headers=auth)
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF") and len(r.content) > 2000
    logs = client.get("/api/audit-logs", headers=auth, params={"activity_type": "REPORT_GENERATED"}).json()
    assert logs["total"] == 1


def test_bulk_pdf(client, auth):
    b = upload(client, auth, make_csv([SAMPLE, SAMPLE])).json()
    r = client.get(f"/api/reports/bulk/{b['id']}", headers=auth)
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
