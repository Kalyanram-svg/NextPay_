import csv
import io

from app.ml.feature_engineering import RAW_FEATURES
from tests.conftest import GOOD, SAMPLE


def make_csv(rows, columns=None):
    columns = columns or ["customer_reference", *RAW_FEATURES]
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=columns, extrasaction="ignore")
    w.writeheader()
    for r in rows:
        w.writerow(r)
    return buf.getvalue().encode()


def upload(client, auth, content, name="customers.csv"):
    return client.post("/api/predict/bulk", headers=auth, files={"file": (name, content, "text/csv")})


def test_template_has_exactly_the_input_columns(client):
    header = client.get("/api/predict/bulk/template").text.strip().split(",")
    assert header == ["customer_reference", *RAW_FEATURES]


def test_bulk_valid_and_invalid_rows(client, auth):
    rows = [{**SAMPLE, "customer_reference": "B-1"}, {**GOOD, "customer_reference": "B-2"},
            {**GOOD, "SEX": 7}, {**GOOD, "AGE": ""}, {**GOOD, "LIMIT_BAL": "abc"}]
    r = upload(client, auth, make_csv(rows))
    assert r.status_code == 201, r.text
    b = r.json()
    assert (b["total_records"], b["valid_records"], b["invalid_records"]) == (5, 2, 3)
    assert (b["default_count"], b["non_default_count"]) == (1, 1)
    assert sum(b["risk_distribution"].values()) == 2
    errs = {e["row_number"]: " ".join(e["errors"]) for e in b["error_rows"]}
    assert "SEX" in errs[4] and "AGE is missing" in errs[5] and "LIMIT_BAL" in errs[6]
    # bulk predictions equal single predictions from the same artifact
    preds = client.get("/api/predictions", headers=auth, params={"bulk_upload_id": b["id"], "search": "B-1"}).json()["items"]
    single = client.post("/api/predict", headers=auth, json=SAMPLE).json()["default_probability"]
    assert abs(preds[0]["default_probability"] - single) < 1e-12
    err_csv = client.get(f"/api/bulk-uploads/{b['id']}/errors.csv", headers=auth).text
    assert len(err_csv.strip().splitlines()) == 4
    res_csv = client.get("/api/predictions/export", headers=auth, params={"bulk_upload_id": b["id"]}).text
    assert len(res_csv.strip().splitlines()) == 3


def test_bulk_explanation_on_demand(client, auth):
    b = upload(client, auth, make_csv([SAMPLE])).json()
    pid = client.get("/api/predictions", headers=auth, params={"bulk_upload_id": b["id"]}).json()["items"][0]["id"]
    assert client.get(f"/api/predictions/{pid}", headers=auth).json()["explanation"] is None
    assert len(client.post(f"/api/predictions/{pid}/explain", headers=auth).json()["explanation"]["contributions"]) == 8


def test_bulk_file_level_errors(client, auth):
    assert upload(client, auth, b"a,b\n1,2\n").status_code == 422  # missing columns
    assert upload(client, auth, make_csv([GOOD], ["ID", *RAW_FEATURES])).status_code == 422  # unexpected ID column
    assert upload(client, auth, make_csv([])).status_code == 422  # no rows
    assert upload(client, auth, make_csv([GOOD]), name="x.txt").status_code == 415
    assert upload(client, auth, b"x" * (6 * 1024 * 1024)).status_code == 413


def test_bulk_isolation_and_history(client, auth):
    from tests.conftest import register_and_login
    b = upload(client, auth, make_csv([GOOD])).json()
    other = register_and_login(client, "eve@example.com")
    assert client.get(f"/api/bulk-uploads/{b['id']}", headers=other).status_code == 404
    assert client.get(f"/api/bulk-uploads/{b['id']}/errors.csv", headers=other).status_code == 404
    assert client.get("/api/bulk-uploads", headers=other).json() == []
    assert len(client.get("/api/bulk-uploads", headers=auth).json()) == 1
