"""Analytics over stored application predictions.

Every function takes a user_id; user_id=None means application-wide and is only reachable
from Admin endpoints. Date boundaries are computed in the caller's time zone (`tz`).
"""
from collections import defaultdict
from datetime import date, timedelta
from zoneinfo import ZoneInfo

import numpy as np
from sqlalchemy import Select, case, func, select
from sqlalchemy.orm import Session

from app.models import Prediction
from app.utils.timezones import DEFAULT_TZ, previous_period, utc_bounds


def scoped(query: Select, user_id: int | None, start: date | None, end: date | None,
           tz: str = DEFAULT_TZ) -> Select:
    if user_id is not None:
        query = query.where(Prediction.user_id == user_id)
    lo, hi = utc_bounds(start, end, tz)
    if lo:
        query = query.where(Prediction.created_at >= lo)
    if hi:
        query = query.where(Prediction.created_at < hi)
    return query


def summary(db: Session, user_id: int | None, start=None, end=None, tz: str = DEFAULT_TZ) -> dict:
    row = db.execute(scoped(select(
        func.count(Prediction.id),
        func.coalesce(func.sum(Prediction.predicted_class), 0),
        func.coalesce(func.sum(case((Prediction.risk_category == "Low", 1), else_=0)), 0),
        func.coalesce(func.sum(case((Prediction.risk_category == "Medium", 1), else_=0)), 0),
        func.coalesce(func.sum(case((Prediction.risk_category == "High", 1), else_=0)), 0),
        func.avg(Prediction.default_probability),
        func.max(Prediction.created_at),
    ), user_id, start, end, tz)).one()
    total, defaults, low, med, high, avg_prob, last = row
    total_i = int(total or 0)
    defaults_i = int(defaults or 0)
    return {
        "total": total_i, "predicted_default": defaults_i, "predicted_non_default": total_i - defaults_i,
        "risk": {"Low": int(low or 0), "Medium": int(med or 0), "High": int(high or 0)},
        "average_probability": float(avg_prob) if avg_prob is not None else None,
        "last_prediction_at": last,
    }


GRANULARITIES = ("day", "week", "month")


def trends(db: Session, user_id: int | None, start=None, end=None, tz: str = DEFAULT_TZ,
           granularity: str = "day") -> list[dict]:
    """Buckets are local calendar periods computed in the caller's IANA time zone.
    Weeks start on Monday (ISO)."""
    assert granularity in GRANULARITIES
    zone = ZoneInfo(tz)
    rows = db.execute(scoped(select(
        Prediction.created_at, Prediction.predicted_class, Prediction.default_probability,
    ), user_id, start, end, tz)).all()
    buckets: dict[date, list[int | float]] = defaultdict(lambda: [0, 0, 0.0])
    for created_at, predicted_class, prob in rows:
        local_date = created_at.astimezone(zone).date()
        if granularity == "day":
            bucket = local_date
        elif granularity == "week":
            bucket = local_date - timedelta(days=local_date.weekday())
        else:
            bucket = local_date.replace(day=1)
        agg = buckets[bucket]
        agg[0] += 1
        agg[1] += int(predicted_class)
        agg[2] += float(prob)
    return [
        {
            "date": bucket.isoformat(),
            "total": total,
            "defaults": defaults,
            "non_defaults": total - defaults,
            "avg_probability": prob_sum / total,
        }
        for bucket, (total, defaults, prob_sum) in sorted(buckets.items())
    ]


def probability_histogram(db: Session, user_id: int | None, start=None, end=None, tz: str = DEFAULT_TZ) -> list[dict]:
    probs = db.scalars(scoped(select(Prediction.default_probability), user_id, start, end, tz)).all()
    counts, edges = np.histogram(probs, bins=10, range=(0, 1))
    return [{"bin": f"{edges[i]:.1f}-{edges[i+1]:.1f}", "count": int(c)} for i, c in enumerate(counts)]


def financial_behaviour(db: Session, user_id: int | None, start=None, end=None, tz: str = DEFAULT_TZ) -> dict:
    rows = db.execute(scoped(select(Prediction.original_input_data, Prediction.engineered_features,
                                    Prediction.predicted_class), user_id, start, end, tz)).all()

    def bucket(values, edges, labels, classes):
        out = []
        for i, label in enumerate(labels):
            sel = [c for v, c in zip(values, classes) if v is not None and edges[i] <= v < edges[i + 1]]
            out.append({"group": label, "count": len(sel), "predicted_default": int(sum(sel))})
        return out

    if not rows:
        return {"count": 0}
    inp = [r[0] for r in rows]
    eng = [r[1] for r in rows]
    cls = [r[2] for r in rows]
    inf = float("inf")
    return {
        "count": len(rows),
        "age_groups": bucket([i["AGE"] for i in inp], [18, 26, 31, 36, 41, 51, 61, 200],
                             ["18-25", "26-30", "31-35", "36-40", "41-50", "51-60", "61+"], cls),
        "credit_limit": bucket([i["LIMIT_BAL"] for i in inp], [0, 50_001, 100_001, 200_001, 300_001, 500_001, inf],
                               ["<=50K", "50-100K", "100-200K", "200-300K", "300-500K", ">500K"], cls),
        "repayment_delay": bucket([e["MAX_REPAY_DELAY"] for e in eng], [-inf, 1, 2, 3, inf],
                                  ["On time / no delay", "1 month", "2 months", "3+ months"], cls),
        "credit_utilization": bucket([e["CREDIT_UTIL_RATIO"] for e in eng], [-inf, 0.25, 0.5, 0.75, 1.0, inf],
                                     ["<25%", "25-50%", "50-75%", "75-100%", ">100%"], cls),
        "avg_bill_by_class": _avg_by_class([e["AVG_BILL_AMT"] for e in eng], cls),
        "total_payment_by_class": _avg_by_class([e["TOTAL_PAY_AMT"] for e in eng], cls),
    }


def _avg_by_class(values, classes):
    out = []
    for c, label in [(0, "Predicted no default"), (1, "Predicted default")]:
        sel = [v for v, k in zip(values, classes) if k == c and v is not None]
        out.append({"group": label, "average": float(np.mean(sel)) if sel else 0.0, "count": len(sel)})
    return out


def _rates(s: dict) -> dict:
    t = s["total"]
    return {**s,
            "default_rate": s["predicted_default"] / t if t else None,
            "no_default_rate": s["predicted_non_default"] / t if t else None}


def period_comparison(db: Session, user_id: int | None, start, end, tz: str = DEFAULT_TZ) -> dict:
    """Current range vs. the equal-length range immediately before it."""
    current = _rates(summary(db, user_id, start, end, tz))
    prev_range = previous_period(start, end)
    previous = _rates(summary(db, user_id, *prev_range, tz)) if prev_range else None

    def change(key):
        if not previous or previous.get(key) in (None, 0) or current.get(key) is None:
            return None
        return (current[key] - previous[key]) / previous[key]

    return {
        "range": {"start": start, "end": end, "tz": tz},
        "previous_range": {"start": prev_range[0], "end": prev_range[1]} if prev_range else None,
        "current": current,
        "previous": previous,
        "change": {k: change(k) for k in ("total", "predicted_default", "average_probability")} if previous else None,
        "note": None if prev_range else "Select a date range to compare with the previous equivalent period.",
    }


# Inputs and engineered features summarised on the Analytics page.
INPUT_STAT_FIELDS = [
    ("original_input_data", "LIMIT_BAL"), ("original_input_data", "AGE"),
    ("original_input_data", "BILL_AMT1"), ("original_input_data", "PAY_AMT1"),
    ("engineered_features", "AVG_BILL_AMT"), ("engineered_features", "TOTAL_PAY_AMT"),
    ("engineered_features", "CREDIT_UTIL_RATIO"), ("engineered_features", "NUM_DELAYED_MONTHS"),
    ("engineered_features", "MAX_REPAY_DELAY"),
]


def input_statistics(db: Session, user_id: int | None, start=None, end=None, tz: str = DEFAULT_TZ) -> list[dict]:
    """count/mean/median/min/max of stored inputs, computed dialect-agnostically. JSON nulls are skipped."""
    rows = db.execute(
        scoped(select(Prediction.original_input_data, Prediction.engineered_features), user_id, start, end, tz)
    ).all()
    out = []
    for source, key in INPUT_STAT_FIELDS:
        idx = 0 if source == "original_input_data" else 1
        vals = [float(r[idx][key]) for r in rows if r[idx] and r[idx].get(key) is not None]
        if vals:
            arr = np.asarray(vals, dtype=float)
            n = int(arr.size)
            mean = float(np.mean(arr))
            median = float(np.median(arr))
            lo = float(np.min(arr))
            hi = float(np.max(arr))
        else:
            n, mean, median, lo, hi = 0, None, None, None, None
        out.append({"field": key, "source": "input" if source == "original_input_data" else "engineered",
                    "count": n, "mean": mean, "median": median, "min": lo, "max": hi})
    return out
