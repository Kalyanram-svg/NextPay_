"""Analytics over stored application predictions.

Every function takes a user_id; user_id=None means application-wide and is only reachable
from Admin endpoints. Date boundaries are computed in the caller's time zone (`tz`).
"""
from datetime import date

import numpy as np
from sqlalchemy import Float, Select, func, select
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
        func.count().filter(Prediction.risk_category == "Low"),
        func.count().filter(Prediction.risk_category == "Medium"),
        func.count().filter(Prediction.risk_category == "High"),
        func.avg(Prediction.default_probability),
        func.max(Prediction.created_at),
    ), user_id, start, end, tz)).one()
    total, defaults, low, med, high, avg_prob, last = row
    return {
        "total": total, "predicted_default": int(defaults), "predicted_non_default": total - int(defaults),
        "risk": {"Low": low, "Medium": med, "High": high},
        "average_probability": float(avg_prob) if avg_prob is not None else None,
        "last_prediction_at": last,
    }


GRANULARITIES = ("day", "week", "month")


def trends(db: Session, user_id: int | None, start=None, end=None, tz: str = DEFAULT_TZ,
           granularity: str = "day") -> list[dict]:
    """Buckets are local calendar periods: `timezone(tz, created_at)` converts the stored UTC
    instant to local wall-clock time before truncating. Weeks start on Monday (ISO)."""
    assert granularity in GRANULARITIES
    local = func.timezone(tz, Prediction.created_at)
    day = func.date_trunc(granularity, local).label("day")
    rows = db.execute(scoped(select(
        day, func.count(Prediction.id), func.coalesce(func.sum(Prediction.predicted_class), 0),
        func.avg(Prediction.default_probability),
    ), user_id, start, end, tz).group_by(day).order_by(day)).all()
    return [{"date": d.date().isoformat(), "total": t, "defaults": int(df), "non_defaults": t - int(df),
             "avg_probability": float(a)} for d, t, df, a in rows]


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
    """count/mean/median/min/max of stored inputs, computed in SQL. JSON nulls (undefined ratios) are skipped."""
    cols = []
    for source, key in INPUT_STAT_FIELDS:
        v = getattr(Prediction, source)[key].astext.cast(Float)
        cols += [func.count(v), func.avg(v), func.percentile_cont(0.5).within_group(v), func.min(v), func.max(v)]
    row = db.execute(scoped(select(*cols), user_id, start, end, tz)).one()
    out = []
    for i, (source, key) in enumerate(INPUT_STAT_FIELDS):
        n, mean, median, lo, hi = row[i * 5:(i + 1) * 5]
        out.append({"field": key, "source": "input" if source == "original_input_data" else "engineered",
                    "count": n, "mean": mean, "median": median, "min": lo, "max": hi})
    return out
