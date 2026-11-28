"""Enhancement 2 - date presets, time zones, aggregation, previous period, input statistics."""
from datetime import date, datetime, timezone

import pytest

from app.utils.timezones import previous_period, preset_range, utc_bounds
from tests.helpers import make_prediction

UTC = timezone.utc
# 2026-11-18 10:00 IST
NOW = datetime(2026, 11, 18, 4, 30, tzinfo=UTC)


@pytest.mark.parametrize("preset,expected", [
    ("today", (date(2026, 11, 18), date(2026, 11, 18))),
    ("last_7_days", (date(2026, 11, 12), date(2026, 11, 18))),
    ("last_30_days", (date(2026, 10, 20), date(2026, 11, 18))),
    ("last_90_days", (date(2026, 8, 21), date(2026, 11, 18))),
    ("this_month", (date(2026, 11, 1), date(2026, 11, 18))),
    ("previous_month", (date(2026, 10, 1), date(2026, 10, 31))),
])
def test_presets(preset, expected):
    assert preset_range(preset, "Asia/Kolkata", NOW) == expected


def test_today_depends_on_time_zone():
    late_utc = datetime(2026, 11, 17, 19, 0, tzinfo=UTC)  # 00:30 IST on the 18th
    assert preset_range("today", "Asia/Kolkata", late_utc)[0] == date(2026, 11, 18)
    assert preset_range("today", "UTC", late_utc)[0] == date(2026, 11, 17)


def test_previous_month_in_january():
    assert preset_range("previous_month", "Asia/Kolkata", datetime(2026, 1, 10, tzinfo=UTC)) == (date(2025, 12, 1), date(2025, 12, 31))


def test_utc_bounds_and_previous_period():
    lo, hi = utc_bounds(date(2026, 11, 18), date(2026, 11, 18), "Asia/Kolkata")
    assert lo == datetime(2026, 11, 17, 18, 30, tzinfo=UTC) and hi == datetime(2026, 11, 18, 18, 30, tzinfo=UTC)
    assert previous_period(date(2026, 11, 12), date(2026, 11, 18)) == (date(2026, 11, 5), date(2026, 11, 11))
    assert previous_period(None, None) is None


def test_midnight_ist_prediction_counts_on_local_day(client, auth):
    # The bug being fixed: 00:30 IST on the 18th used to be counted on the 17th (UTC).
    make_prediction(client, auth, "MIDNIGHT", at=datetime(2026, 11, 17, 19, 0, tzinfo=UTC))
    day = {"start": "2026-11-18", "end": "2026-11-18"}
    assert client.get("/api/analytics/summary", headers=auth, params={**day, "tz": "Asia/Kolkata"}).json()["total"] == 1
    assert client.get("/api/analytics/summary", headers=auth, params={**day, "tz": "UTC"}).json()["total"] == 0
    assert client.get("/api/analytics/summary", headers=auth, params=day).json()["total"] == 1  # default tz = Asia/Kolkata
    trend = client.get("/api/analytics/trends", headers=auth, params={"tz": "Asia/Kolkata"}).json()
    assert trend[0]["date"] == "2026-11-18"
    assert client.get("/api/predictions", headers=auth, params=day).json()["total"] == 1


def test_range_boundaries_are_inclusive_of_whole_local_days(client, auth):
    make_prediction(client, auth, "START", at=datetime(2026, 11, 9, 18, 30, tzinfo=UTC))   # 10 Nov 00:00 IST
    make_prediction(client, auth, "END", at=datetime(2026, 11, 10, 18, 29, 59, tzinfo=UTC))  # 10 Nov 23:59:59 IST
    make_prediction(client, auth, "AFTER", at=datetime(2026, 11, 10, 18, 30, tzinfo=UTC))   # 11 Nov 00:00 IST
    r = client.get("/api/analytics/summary", headers=auth, params={"start": "2026-11-10", "end": "2026-11-10"}).json()
    assert r["total"] == 2


def test_daily_weekly_monthly_aggregation(client, auth):
    for ref, at, high in [("W1", datetime(2026, 11, 16, 5, 0, tzinfo=UTC), True),    # Mon 16 Nov
                          ("W2", datetime(2026, 11, 22, 17, 0, tzinfo=UTC), False),   # Sun 22 Nov 22:30 IST
                          ("W3", datetime(2026, 11, 22, 19, 0, tzinfo=UTC), True),    # Mon 23 Nov 00:30 IST
                          ("M1", datetime(2026, 10, 31, 19, 0, tzinfo=UTC), False)]:  # 1 Nov 00:30 IST
        make_prediction(client, auth, ref, high=high, at=at)
    p = {"tz": "Asia/Kolkata"}
    day = client.get("/api/analytics/trends", headers=auth, params={**p, "granularity": "day"}).json()
    assert [d["date"] for d in day] == ["2026-11-01", "2026-11-16", "2026-11-22", "2026-11-23"]
    week = client.get("/api/analytics/trends", headers=auth, params={**p, "granularity": "week"}).json()
    assert [(w["date"], w["total"], w["defaults"]) for w in week] == [("2026-10-26", 1, 0), ("2026-11-16", 2, 1), ("2026-11-23", 1, 1)]
    month = client.get("/api/analytics/trends", headers=auth, params={**p, "granularity": "month"}).json()
    assert [(m["date"], m["total"]) for m in month] == [("2026-11-01", 4)]
    assert client.get("/api/analytics/trends", headers=auth, params={"granularity": "year"}).status_code == 422


def test_preset_filter_on_api(client, auth):
    make_prediction(client, auth, "NOW")
    make_prediction(client, auth, "OLD", at=datetime(2020, 1, 1, tzinfo=UTC))
    for preset, expected in [("today", 1), ("last_7_days", 1), ("last_30_days", 1), ("last_90_days", 1), ("this_month", 1)]:
        assert client.get("/api/analytics/summary", headers=auth, params={"preset": preset}).json()["total"] == expected, preset
    assert client.get("/api/analytics/summary", headers=auth).json()["total"] == 2
    assert client.get("/api/analytics/summary", headers=auth, params={"preset": "yesterday"}).status_code == 422
    assert client.get("/api/analytics/summary", headers=auth, params={"tz": "Mars/Base"}).status_code == 422
    assert client.get("/api/analytics/summary", headers=auth, params={"start": "2026-11-10", "end": "2026-11-01"}).status_code == 422


def test_previous_period_comparison(client, auth):
    make_prediction(client, auth, "CUR1", high=True, at=datetime(2026, 11, 15, 6, tzinfo=UTC))
    make_prediction(client, auth, "CUR2", high=False, at=datetime(2026, 11, 16, 6, tzinfo=UTC))
    make_prediction(client, auth, "PREV", high=True, at=datetime(2026, 11, 10, 6, tzinfo=UTC))
    b = client.get("/api/analytics/period-comparison", headers=auth, params={"start": "2026-11-12", "end": "2026-11-18"}).json()
    assert b["previous_range"] == {"start": "2026-11-05", "end": "2026-11-11"}
    assert (b["current"]["total"], b["current"]["default_rate"], b["current"]["no_default_rate"]) == (2, 0.5, 0.5)
    assert (b["previous"]["total"], b["previous"]["default_rate"]) == (1, 1.0)
    assert b["change"]["total"] == pytest.approx(1.0)
    none = client.get("/api/analytics/period-comparison", headers=auth).json()
    assert none["previous"] is None and none["note"]


def test_input_statistics(client, auth):
    make_prediction(client, auth, "S1", high=True)   # LIMIT_BAL 80000, AGE 31
    client.post("/api/predict", headers=auth, json={**__import__("tests.conftest", fromlist=["GOOD"]).GOOD, "LIMIT_BAL": 200000, "AGE": 45})
    stats = {f["field"]: f for f in client.get("/api/analytics/input-statistics", headers=auth).json()["fields"]}
    assert stats["LIMIT_BAL"]["count"] == 2 and stats["LIMIT_BAL"]["min"] == 80000 and stats["LIMIT_BAL"]["max"] == 200000
    assert stats["LIMIT_BAL"]["mean"] == pytest.approx(140000) and stats["AGE"]["median"] == pytest.approx(38)
    assert stats["NUM_DELAYED_MONTHS"]["source"] == "engineered"
    empty = client.get("/api/analytics/input-statistics", headers=auth, params={"start": "2000-01-01", "end": "2000-01-02"}).json()
    assert empty["fields"][0]["count"] == 0 and empty["fields"][0]["mean"] is None


def test_historical_and_application_sources_are_separate(client, auth):
    make_prediction(client, auth, "APP")
    hist = client.get("/api/analytics/historical", headers=auth).json()
    assert hist["data_source"] == "historical_dataset" and hist["rows"] == 30000
    assert hist["evaluation_metrics"]["metrics"]["accuracy"] == pytest.approx(0.78217, abs=1e-4)
    assert client.get("/api/analytics/input-statistics", headers=auth).json()["source"] == "application_predictions"
    # one app prediction must not change the historical figures
    assert hist["default_distribution"] == {"no_default": 23364, "default": 6636}
    assert client.get("/api/analytics/summary", headers=auth).json()["total"] == 1


def test_legacy_browser_time_zone_names_work(client, auth):
    # Chrome reports "Asia/Calcutta" for India; it must behave exactly like Asia/Kolkata (found by the e2e run).
    make_prediction(client, auth, "LEGACY", at=datetime(2026, 11, 17, 19, 0, tzinfo=UTC))
    for endpoint in ("/api/analytics/summary", "/api/analytics/period-comparison", "/api/analytics/input-statistics"):
        r = client.get(endpoint, headers=auth, params={"start": "2026-11-18", "end": "2026-11-18", "tz": "Asia/Calcutta"})
        assert r.status_code == 200, (endpoint, r.text)
    assert client.get("/api/analytics/trends", headers=auth, params={"tz": "Asia/Calcutta"}).json()[0]["date"] == "2026-11-18"
    assert client.get("/api/analytics/summary", headers=auth, params={"start": "2026-11-18", "end": "2026-11-18", "tz": "Asia/Calcutta"}).json()["total"] == 1
