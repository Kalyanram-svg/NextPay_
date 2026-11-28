"""Enhancement 6 - detailed PDF reports (content, page numbers, large reports, ownership)."""
import io
from datetime import datetime, timezone

from pypdf import PdfReader

from tests.conftest import GOOD, SAMPLE, register_and_login
from tests.helpers import make_prediction
from tests.test_bulk_prediction import make_csv, upload


def pdf_text(content: bytes) -> tuple[str, int]:
    reader = PdfReader(io.BytesIO(content))
    return "\n".join(page.extract_text() for page in reader.pages), len(reader.pages)


def test_customer_pdf_contains_all_sections_and_real_values(client, auth):
    p = make_prediction(client, auth, "PDF-FULL", at=datetime(2026, 11, 17, 19, 0, tzinfo=timezone.utc))
    r = client.get(f"/api/reports/customer/{p['id']}", headers=auth, params={"tz": "Asia/Kolkata"})
    text, pages = pdf_text(r.content)
    for expected in ["NextPay", "Customer Credit Risk Report", "Generated", "PDF-FULL", "83.48%", "Default (1)", "High",
                     "Decision threshold used", "0.50", "Random Forest + SMOTENC v1.0.0", "18 Nov 2026, 00:30 IST",
                     "Customer and credit information", "80,000", "Female", "University",
                     "Repayment history", "Payment delayed 2 months", "Paid in full",
                     "Monthly bills and payments", "76,500", "Outstanding bill summary", "95.6%",
                     "Payment summary", "10,800", "Model explanation (SHAP)", "raises estimate", "Disclaimer"]:
        assert expected in text, expected
    assert f"Page 1 of {pages}" in text and f"Page {pages} of {pages}" in text


def test_customer_pdf_without_explanation(client, auth):
    b = upload(client, auth, make_csv([GOOD])).json()
    pid = client.get("/api/predictions", headers=auth, params={"bulk_upload_id": b["id"]}).json()["items"][0]["id"]
    text, _ = pdf_text(client.get(f"/api/reports/customer/{pid}", headers=auth).content)
    assert "No explanation is stored" in text and f"BU-{b['id']:05d}" in text


def test_bulk_pdf_contents(client, auth):
    b = upload(client, auth, make_csv([SAMPLE, GOOD, {**GOOD, "SEX": "7"}, {**GOOD, "AGE": ""}])).json()
    text, _ = pdf_text(client.get(f"/api/reports/bulk/{b['id']}", headers=auth).content)
    for expected in ["Bulk Prediction Report", "customers.csv", "Total uploaded rows", "Successful rows", "2 (50.0%)",
                     "Failed rows", "Predicted default", "Processing duration", "Random Forest + SMOTENC v1.0.0",
                     "Decision threshold", "0.50", "Mean default probability", "INVALID_CATEGORY", "MISSING_VALUE",
                     "Prediction records (2 of 2", "Disclaimer", "Page 1 of"]:
        assert expected in text, expected


def test_bulk_pdf_with_no_valid_rows(client, auth):
    b = upload(client, auth, make_csv([{**GOOD, "SEX": "7"}])).json()
    r = client.get(f"/api/reports/bulk/{b['id']}", headers=auth)
    text, _ = pdf_text(r.content)
    assert r.status_code == 200 and "No rows passed validation" in text and "Prediction records" not in text


def test_large_bulk_pdf_is_summarised_with_csv_pointer(client, auth):
    b = upload(client, auth, make_csv([{**GOOD, "customer_reference": f"BIG-{i}"} for i in range(1200)])).json()
    r = client.get(f"/api/reports/bulk/{b['id']}", headers=auth)
    text, pages = pdf_text(r.content)
    assert "Prediction records (200 of 1200" in text and "results CSV" in text
    assert 3 <= pages <= 12 and f"Page {pages} of {pages}" in text
    assert len(r.content) < 500_000


def test_report_ownership_and_audit(client, auth):
    p = make_prediction(client, auth, "OWN")
    b = upload(client, auth, make_csv([GOOD])).json()
    other = register_and_login(client, "pdfthief@example.com")
    assert client.get(f"/api/reports/customer/{p['id']}", headers=other).status_code == 404
    assert client.get(f"/api/reports/bulk/{b['id']}", headers=other).status_code == 404
    assert client.get(f"/api/reports/customer/{p['id']}").status_code == 401
    assert client.get(f"/api/reports/customer/{p['id']}", headers=auth, params={"tz": "Nowhere/City"}).status_code == 422
