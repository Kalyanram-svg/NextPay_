"""Portfolio Financial Insights (NextPay).

A "customer" is a customer reference; each customer is counted ONCE, using their LATEST stored
prediction record (simulations are never stored, so they can never be counted). Only the caller's
own records are used. Every figure and sentence is calculated from those records.
"""
import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Prediction
from app.services import financial_config as cfg
from app.services.financial_service import financial_health, utilisation
from app.services.profiling_service import REPAYMENT_PROFILES, TAGS, profile

DELAY_CATEGORIES = {"none": "No delayed months", "1-2": "1-2 delayed months", "3+": "3 or more delayed months"}
BAND_ORDER = [name for _, name in cfg.UTILISATION_BANDS]


def latest_records(db: Session, user_id: int | None = None) -> list[Prediction]:
    ranked_q = select(
        Prediction.id,
        func.row_number().over(
            partition_by=Prediction.customer_reference,
            order_by=(Prediction.created_at.desc(), Prediction.id.desc()),
        ).label("rn"),
    )
    if user_id is not None:
        ranked_q = ranked_q.where(Prediction.user_id == user_id)
    ranked = ranked_q.subquery()
    ids = select(ranked.c.id).where(ranked.c.rn == 1)
    return db.scalars(select(Prediction).where(Prediction.id.in_(ids)).order_by(Prediction.customer_reference)).unique().all()


def customer_frame(records: list[Prediction]) -> pd.DataFrame:
    rows = []
    for p in records:
        d = p.original_input_data
        h, u, pr = financial_health(d), utilisation(d), profile(d)
        delayed = h["repayment"]["delayed_months"]
        rows.append({
            "prediction_id": p.id, "customer_reference": p.customer_reference, "risk_category": p.risk_category,
            "default_probability": p.default_probability, "created_at": p.created_at,
            "delayed_months": delayed, "delay_category": "none" if delayed == 0 else "1-2" if delayed <= 2 else "3+",
            "utilisation_pct": u["utilisation_pct"], "band": u["band"] or "N/A",
            "repayment_profile": pr["repayment_profile"], "tags": [l["name"] for l in pr["labels"] if l["kind"] == "tag"],
            "avg_bill": h["average_monthly_bill"], "avg_payment": h["average_monthly_payment"],
        })
    return pd.DataFrame(rows)


def insights(db: Session, user_id: int | None = None, risk_category=None, profile_name=None, band=None, delay_category=None) -> dict:
    df = customer_frame(latest_records(db, user_id))
    all_customers = len(df)
    if not df.empty:
        if risk_category:
            df = df[df["risk_category"] == risk_category]
        if profile_name:
            df = df[(df["repayment_profile"] == profile_name) | df["tags"].apply(lambda t: profile_name in t)]
        if band:
            df = df[df["band"] == band]
        if delay_category:
            df = df[df["delay_category"] == delay_category]
    n = len(df)
    filters = {"risk_category": risk_category, "profile": profile_name, "band": band, "delay_category": delay_category}
    base = {"customers_in_portfolio": all_customers, "filtered_customers": n, "filters": filters,
            "period": cfg.OBSERVATION_PERIOD,
            "notes": ["Each customer is counted once, using their latest stored prediction.",
                      "Every customer has exactly one repayment profile; High Credit Utilization and Variable Payment "
                      "Behaviour are extra tags, so a customer can also appear in those counts.",
                      "Utilisation bands and behaviour profiles are illustrative application categories, not banking standards.",
                      "Figures describe the stored historical records only and do not guarantee future payment behaviour."]}
    if n == 0:
        return {**base, "empty": True, "metrics": None, "insights": [],
                "message": "No customer records match." if all_customers else "No customer records are available yet."}

    util = df["utilisation_pct"].dropna()
    high_util = int((util > cfg.HIGH_UTILISATION_PCT).sum())
    with_delay = int((df["delayed_months"] > 0).sum())
    three_plus = int((df["delayed_months"] >= 3).sum())
    profile_counts = {p: int((df["repayment_profile"] == p).sum()) for p in REPAYMENT_PROFILES}
    tag_counts = {t: int(df["tags"].apply(lambda x, t=t: t in x).sum()) for t in TAGS}
    band_counts = {b: int((df["band"] == b).sum()) for b in BAND_ORDER}
    if (df["band"] == "N/A").any():
        band_counts["N/A"] = int((df["band"] == "N/A").sum())
    delay_dist = [{"delayed_months": k, "customers": int((df["delayed_months"] == k).sum())} for k in range(7)]
    metrics = {
        "total_customers": n, "with_payment_delays": with_delay, "with_three_plus_delays": three_plus,
        "high_utilisation": high_util, "utilisation_eligible": int(len(util)),
        "average_utilisation_pct": round(float(util.mean()), 2) if len(util) else None,
        "average_monthly_bill": round(float(df["avg_bill"].mean()), 2),
        "average_monthly_payment": round(float(df["avg_payment"].mean()), 2),
        "profile_distribution": profile_counts, "tag_counts": tag_counts,
        "utilisation_distribution": band_counts, "delay_distribution": delay_dist,
        "risk_distribution": {r: int((df["risk_category"] == r).sum()) for r in ("Low", "Medium", "High")},
    }

    def share(k):
        return f"{k / n:.0%}"
    text = [
        f"{three_plus} of {n} customers ({share(three_plus)}) have recorded three or more delayed-payment months.",
        f"{with_delay} of {n} customers ({share(with_delay)}) have at least one recorded payment delay.",
        f"{high_util} of {len(util)} customers with a valid utilisation have latest statement utilisation above {cfg.HIGH_UTILISATION_PCT}%."
        if len(util) else "Utilisation could not be calculated for any customer.",
    ]
    if metrics["average_utilisation_pct"] is not None:
        text.append(f"Average latest credit utilisation across {len(util)} eligible customers is {metrics['average_utilisation_pct']:.0f}%.")
    c, i = profile_counts["Consistent Payer"], profile_counts["Insufficient Data"]
    text.append(f"{c} {'customer is a Consistent Payer' if c == 1 else 'customers are Consistent Payers'}; {i} "
                f"{'has' if i == 1 else 'have'} too few documented on-time months to be profiled.")
    text.append(f"On average customers were billed NT$ {metrics['average_monthly_bill']:,.0f} and paid "
                f"NT$ {metrics['average_monthly_payment']:,.0f} per month.")
    customers = df.sort_values("default_probability", ascending=False).head(200)
    return {**base, "empty": False, "metrics": metrics, "insights": text,
            "customers": [{"prediction_id": int(r.prediction_id), "customer_reference": r.customer_reference,
                           "risk_category": r.risk_category, "default_probability": float(r.default_probability),
                           "repayment_profile": r.repayment_profile, "tags": r.tags, "delayed_months": int(r.delayed_months),
                           "utilisation_pct": None if pd.isna(r.utilisation_pct) else float(r.utilisation_pct), "band": r.band}
                          for r in customers.itertuples()]}
