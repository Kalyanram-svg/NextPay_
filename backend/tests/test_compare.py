"""Enhancement 1 - customer comparison."""
import pytest

from tests.conftest import register_and_login
from tests.helpers import make_prediction


def test_compare_two_valid_records(client, auth):
    a = make_prediction(client, auth, "CMP-A", high=True)
    b = make_prediction(client, auth, "CMP-B", high=False)
    r = client.get("/api/predictions/compare", headers=auth, params={"ids": f"{a['id']},{b['id']}"})
    assert r.status_code == 200, r.text
    body = r.json()
    ca, cb = body["customers"]
    assert (ca["customer_reference"], cb["customer_reference"]) == ("CMP-A", "CMP-B")
    # stored values are returned unchanged - no new prediction
    assert ca["default_probability"] == a["default_probability"] and cb["default_probability"] == b["default_probability"]
    assert body["probability_difference"] == pytest.approx(b["default_probability"] - a["default_probability"])
    assert ca["original_input_data"]["AGE"] == 31 and ca["model_version_label"] == "1.0.0"
    assert {"PAY_0", "BILL_AMT1", "predicted_class", "risk_category"} <= set(body["differences"])
    assert "AGE" not in body["differences"]  # same age in both samples
    assert client.get("/api/predictions", headers=auth).json()["total"] == 2  # nothing new stored


def test_compare_identifies_which_record_of_a_repeated_reference(client, auth):
    first = make_prediction(client, auth, "SAME-REF")
    second = make_prediction(client, auth, "SAME-REF", high=False)
    body = client.get("/api/predictions/compare", headers=auth, params={"ids": f"{first['id']},{second['id']}"}).json()
    assert [c["reference_record"] for c in body["customers"]] == [{"index": 1, "count": 2}, {"index": 2, "count": 2}]


@pytest.mark.parametrize("ids", ["1", "1,1", "1,2,3", "a,b"])
def test_compare_requires_two_distinct_ids(client, auth, ids):
    assert client.get("/api/predictions/compare", headers=auth, params={"ids": ids}).status_code == 422


def test_compare_missing_record_is_404(client, auth):
    a = make_prediction(client, auth, "ONLY")
    assert client.get("/api/predictions/compare", headers=auth, params={"ids": f"{a['id']},999999"}).status_code == 404


def test_compare_enforces_ownership(client, auth):
    mine = make_prediction(client, auth, "MINE")
    other = register_and_login(client, "intruder@example.com")
    theirs = make_prediction(client, other, "THEIRS")
    assert client.get("/api/predictions/compare", headers=auth, params={"ids": f"{mine['id']},{theirs['id']}"}).status_code == 404
    assert client.get("/api/predictions/compare", headers=other, params={"ids": f"{mine['id']},{theirs['id']}"}).status_code == 404
    assert client.get("/api/predictions/compare", params={"ids": "1,2"}).status_code == 401


def test_compare_is_audited_without_financial_data(client, auth):
    a, b = make_prediction(client, auth, "AUD-A"), make_prediction(client, auth, "AUD-B")
    client.get("/api/predictions/compare", headers=auth, params={"ids": f"{a['id']},{b['id']}"})
    log = client.get("/api/audit-logs", headers=auth, params={"activity_type": "CUSTOMER_COMPARED"}).json()["items"][0]
    assert log["metadata"] == {"prediction_ids": [a["id"], b["id"]]}
    assert "76500" not in str(log) and "LIMIT_BAL" not in str(log)
