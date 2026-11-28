"""NextPay: financial health, payment trends, utilisation, profiling, anomalies, watchlist, portfolio."""
import pytest
from sqlalchemy import func, select

from app.config import get_settings
from app.database import SessionLocal
from app.models import AuditLog, Prediction
from app.services.anomaly_service import detect
from app.services.financial_service import financial_health, utilisation, utilisation_pct
from app.services.profiling_service import profile
from app.services.repayment_service import payment_trend
from tests.conftest import GOOD, SAMPLE, register_and_login
from tests.helpers import make_prediction

FLAT = {**SAMPLE, **{f"PAY_{i}": -1 for i in (0, 2, 3, 4, 5, 6)},
        **{f"BILL_AMT{i}": 20000 for i in range(1, 7)}, **{f"PAY_AMT{i}": 20000 for i in range(1, 7)}}


def pred_count():
    with SessionLocal() as db:
        return db.scalar(select(func.count(Prediction.id)))


# ---------------------------------------------------------------- financial accuracy rules
def test_months_are_chronological_april_to_september():
    assert [m["month"] for m in utilisation(SAMPLE)["monthly"]] == ["Apr", "May", "Jun", "Jul", "Aug", "Sep"]
    t = payment_trend(SAMPLE)["months"]
    assert t[0]["status_code"] == SAMPLE["PAY_6"] and t[-1]["status_code"] == SAMPLE["PAY_0"]


@pytest.mark.parametrize("code,kind", [(-1, "on_time"), (0, "neutral"), (-2, "neutral"), (1, "delayed"), (8, "delayed")])
def test_only_minus_one_counts_as_documented_on_time(code, kind):
    d = {**SAMPLE, **{f"PAY_{i}": code for i in (0, 2, 3, 4, 5, 6)}}
    r = financial_health(d)["repayment"]
    assert r["on_time_months"] == (6 if kind == "on_time" else 0)
    assert r["delayed_months"] == (6 if kind == "delayed" else 0)


def test_missing_values_are_unknown_not_on_time():
    d = {k: v for k, v in SAMPLE.items() if k != "PAY_3"}
    assert financial_health(d)["repayment"]["unknown_months"] == 1


def test_utilisation_avoids_division_by_zero_and_negative_balances():
    assert utilisation_pct(5000, 0) is None and utilisation_pct(5000, None) is None
    assert utilisation_pct(-3000, 10000) == 0
    u = utilisation({**SAMPLE, "BILL_AMT1": -2500})
    assert u["utilisation_pct"] == 0 and u["monthly"][-1]["credit_balance"] is True
    assert utilisation({**SAMPLE, "LIMIT_BAL": 0})["band"] is None


def test_utilisation_values_and_bands():
    u = utilisation(SAMPLE)
    assert u["utilisation_pct"] == pytest.approx(76500 / 80000 * 100, abs=0.01) and u["band"] == "Very high"
    assert utilisation({**SAMPLE, "BILL_AMT1": 8000})["band"] == "Low"
    assert utilisation({**SAMPLE, "BILL_AMT1": 40000})["band"] == "Moderate"


def test_payment_trend_directions():
    assert payment_trend(FLAT)["observation"] == "Customer maintained documented on-time payments throughout the available period."
    assert payment_trend(SAMPLE)["direction"] == "deteriorating"
    improving = {**SAMPLE, "PAY_6": 3, "PAY_5": 2, "PAY_4": 2, "PAY_3": -1, "PAY_2": -1, "PAY_0": -1}
    assert payment_trend(improving)["direction"] == "improving"


@pytest.mark.parametrize("delays,expected", [(0, "Consistent Payer"), (2, "Occasional Late Payer"), (4, "Repeated Late Payer")])
def test_repayment_profiles(delays, expected):
    codes = [2] * delays + [-1] * (6 - delays)
    d = {**FLAT, **{f"PAY_{i}": c for i, c in zip((0, 2, 3, 4, 5, 6), codes)}}
    assert profile(d)["repayment_profile"] == expected


def test_insufficient_data_and_extra_tags():
    assert profile(GOOD)["repayment_profile"] == "Insufficient Data"
    names = [l["name"] for l in profile(SAMPLE)["labels"]]
    assert names == ["Occasional Late Payer", "High Credit Utilization"]
    variable = {**FLAT, "PAY_AMT1": 0, "PAY_AMT2": 60000, "PAY_AMT3": 0, "PAY_AMT4": 0, "PAY_AMT5": 50000, "PAY_AMT6": 0}
    assert "Variable Payment Behaviour" in [l["name"] for l in profile(variable)["labels"]]
    assert all(l["explanation"] for l in profile(SAMPLE)["labels"])


def test_anomaly_rules():
    assert detect(FLAT) == []
    flags = {f["type"]: f for f in detect(SAMPLE)}
    assert flags["BILL_INCREASE"]["month"] == "May" and flags["BILL_INCREASE"]["severity"] == "Significant Change"
    zero = {**FLAT, "PAY_AMT1": 0, "PAY_AMT2": 0, "PAY_AMT3": 0}
    assert "ZERO_PAYMENT" in {f["type"] for f in detect(zero)}
    drop = {**FLAT, "PAY_AMT2": 30000, "PAY_AMT1": 500}
    assert "PAYMENT_DECREASE" in {f["type"] for f in detect(drop)}
    delays = {**FLAT, **{f"PAY_{i}": 2 for i in (0, 2, 3)}}
    assert "REPEATED_DELAYS" in {f["type"] for f in detect(delays)}
    for f in detect(SAMPLE):
        assert {"previous_amount", "current_amount", "explanation", "rule", "severity", "key"} <= set(f)


# ---------------------------------------------------------------- customer analysis endpoint
def test_financial_analysis_endpoint_is_read_only_and_owned(client, auth):
    p = make_prediction(client, auth, "FA-1")
    before = pred_count()
    r = client.get(f"/api/predictions/{p['id']}/financial-analysis", headers=auth)
    assert r.status_code == 200
    body = r.json()
    assert body["currency"] == "NT$" and "April" in body["period"] and "September" in body["period"]
    assert body["prediction"]["default_probability"] == p["default_probability"]
    assert {"health", "utilisation", "trend", "profile", "anomalies", "watchlisted"} <= set(body)
    assert pred_count() == before
    other = register_and_login(client, "fa-other@example.com")
    assert client.get(f"/api/predictions/{p['id']}/financial-analysis", headers=other).status_code == 404
    assert client.get(f"/api/predictions/{p['id']}/financial-analysis").status_code == 401


# ---------------------------------------------------------------- anomaly monitor
def test_anomaly_monitor_filters_and_review(client, auth):
    make_prediction(client, auth, "AN-1")
    r = client.get("/api/financial/anomalies", headers=auth).json()
    assert r["customers_checked"] == 1 and r["flags"]
    flag = r["flags"][0]
    assert flag["review_status"] == "Not reviewed" and "fraud" in r["note"]
    assert client.get("/api/financial/anomalies?type=ZERO_PAYMENT", headers=auth).json()["flags"] == []
    assert client.get("/api/financial/anomalies?type=BOGUS", headers=auth).status_code == 422
    body = {"prediction_id": flag["prediction_id"], "anomaly_key": flag["key"], "reviewed": True}
    assert client.put("/api/financial/anomalies/review", headers=auth, json=body).status_code == 200
    assert client.put("/api/financial/anomalies/review", headers=auth, json=body).status_code == 200  # idempotent
    reviewed = client.get("/api/financial/anomalies?review=reviewed", headers=auth).json()["flags"]
    assert len(reviewed) == 1 and reviewed[0]["review_status"] == "Reviewed"
    client.put("/api/financial/anomalies/review", headers=auth, json={**body, "reviewed": False})
    assert client.get("/api/financial/anomalies?review=reviewed", headers=auth).json()["flags"] == []
    bad = client.put("/api/financial/anomalies/review", headers=auth, json={**body, "anomaly_key": "NOPE:X"})
    assert bad.status_code == 404
    other = register_and_login(client, "an-other@example.com")
    assert client.put("/api/financial/anomalies/review", headers=other, json=body).status_code == 404
    with SessionLocal() as db:
        assert db.scalar(select(func.count(AuditLog.id)).where(AuditLog.activity_type == "ANOMALY_REVIEWED")) == 2


def test_anomaly_monitor_empty_message(client, auth):
    client.post("/api/predict", headers=auth, json={**FLAT, "customer_reference": "CALM"})
    r = client.get("/api/financial/anomalies", headers=auth).json()
    assert r["flags"] == [] and r["message"] == "No unusual financial behaviour detected in the available records."


def test_anomaly_monitor_uses_latest_record_per_customer(client, auth):
    make_prediction(client, auth, "AN-L")
    client.post("/api/predict", headers=auth, json={**FLAT, "customer_reference": "AN-L"})
    assert client.get("/api/financial/anomalies", headers=auth).json()["flags"] == []


# ---------------------------------------------------------------- watchlist
def test_watchlist_add_list_remove_no_duplicates(client, auth):
    make_prediction(client, auth, "WL-1")
    assert client.get("/api/watchlist", headers=auth).json()["items"] == []
    assert client.post("/api/watchlist", headers=auth, json={"customer_reference": "WL-1"}).status_code == 201
    again = client.post("/api/watchlist", headers=auth, json={"customer_reference": "WL-1"})
    assert again.status_code == 200 and again.json()["created"] is False
    items = client.get("/api/watchlist", headers=auth).json()["items"]
    assert len(items) == 1 and items[0]["risk_category"] and items[0]["latest_prediction_id"]
    assert client.delete("/api/watchlist/WL-1", headers=auth).status_code == 204
    assert client.delete("/api/watchlist/WL-1", headers=auth).status_code == 404
    with SessionLocal() as db:
        actions = db.scalars(select(AuditLog.activity_type).where(AuditLog.activity_type.like("WATCHLIST_%"))).all()
    assert sorted(actions) == ["WATCHLIST_ADDED", "WATCHLIST_REMOVED"]


def test_watchlist_is_per_user_and_owned(client, auth):
    make_prediction(client, auth, "WL-2")
    other = register_and_login(client, "wl-other@example.com")
    assert client.post("/api/watchlist", headers=other, json={"customer_reference": "WL-2"}).status_code == 404
    client.post("/api/watchlist", headers=auth, json={"customer_reference": "WL-2"})
    assert client.get("/api/watchlist", headers=other).json()["items"] == []
    assert client.delete("/api/watchlist/WL-2", headers=other).status_code == 404
    assert client.post("/api/watchlist", headers=auth, json={"customer_reference": ""}).status_code == 422


def test_analysis_reports_watchlist_state(client, auth):
    p = make_prediction(client, auth, "WL-3")
    client.post("/api/watchlist", headers=auth, json={"customer_reference": "WL-3"})
    assert client.get(f"/api/predictions/{p['id']}/financial-analysis", headers=auth).json()["watchlisted"] is True


# ---------------------------------------------------------------- portfolio
def test_portfolio_counts_each_customer_once_and_only_own_data(client, auth):
    make_prediction(client, auth, "PF-1")
    make_prediction(client, auth, "PF-1", high=False)  # latest record for PF-1 = GOOD
    make_prediction(client, auth, "PF-2")
    other = register_and_login(client, "pf-other@example.com")
    make_prediction(client, other, "PF-9")
    before = pred_count()
    r = client.get("/api/financial/portfolio", headers=auth).json()
    assert r["customers_in_portfolio"] == 2 and r["metrics"]["total_customers"] == 2
    assert {c["customer_reference"] for c in r["customers"]} == {"PF-1", "PF-2"}
    assert r["metrics"]["with_payment_delays"] == 1  # only PF-2 (SAMPLE) has delays; PF-1 latest is GOOD
    assert sum(r["metrics"]["profile_distribution"].values()) == 2
    assert r["insights"] and all(isinstance(s, str) for s in r["insights"])
    assert pred_count() == before


def test_portfolio_filters_and_empty_state(client, auth):
    assert client.get("/api/financial/portfolio", headers=auth).json()["empty"] is True
    make_prediction(client, auth, "PF-A")
    make_prediction(client, auth, "PF-B", high=False)
    assert client.get("/api/financial/portfolio?delay_category=none", headers=auth).json()["filtered_customers"] == 1
    assert client.get("/api/financial/portfolio?band=Very%20high", headers=auth).json()["filtered_customers"] == 1
    tag = client.get("/api/financial/portfolio?profile=High%20Credit%20Utilization", headers=auth).json()
    assert [c["customer_reference"] for c in tag["customers"]] == ["PF-A"]
    assert client.get("/api/financial/portfolio?profile=Nope", headers=auth).status_code == 422
    assert client.get("/api/financial/portfolio?risk_category=Extreme", headers=auth).status_code == 422


def test_simulations_are_never_counted(client, auth):
    p = make_prediction(client, auth, "PF-S")
    r = client.post("/api/predict/simulate", headers=auth, json={"prediction_id": p["id"], "inputs": {**FLAT, "PAY_0": 3}})
    assert r.status_code == 200 and r.json()["stored"] is False
    assert client.get("/api/financial/portfolio", headers=auth).json()["customers_in_portfolio"] == 1


def test_app_is_branded_nextpay(client):
    assert get_settings().APP_NAME == "NextPay"
    assert client.get("/openapi.json").json()["info"]["title"] == "NextPay API"
