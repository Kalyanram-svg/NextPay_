"""Customer Financial Behaviour Profiling (NextPay): simple, documented conditions - not an ML model.

Every customer gets exactly ONE repayment profile (Consistent Payer, Occasional Late Payer,
Repeated Late Payer or Insufficient Data) plus zero or more additional tags (High Credit Utilization,
Variable Payment Behaviour). Profiles are descriptive; they are not the model's risk category and
must not be used as automatic banking decisions.
"""
import statistics

from app.services import financial_config as cfg
from app.services.financial_service import repayment_counts, utilisation_pct

REPAYMENT_PROFILES = ["Consistent Payer", "Occasional Late Payer", "Repeated Late Payer", "Insufficient Data"]
TAGS = ["High Credit Utilization", "Variable Payment Behaviour"]


def profile(inputs: dict) -> dict:
    c = repayment_counts(inputs)
    labels = []
    if not c["complete"]:
        rep = ("Insufficient Data", "Some repayment statuses are missing or invalid, so a repayment profile cannot be established.")
    elif c["delayed_months"] > cfg.OCCASIONAL_MAX_DELAY_MONTHS:
        rep = ("Repeated Late Payer", f"Payment delays recorded in {c['delayed_months']} of 6 months "
                                      f"(rule: {cfg.OCCASIONAL_MAX_DELAY_MONTHS + 1} or more).")
    elif c["delayed_months"] >= 1:
        rep = ("Occasional Late Payer", f"Payment delays recorded in {c['delayed_months']} of 6 months (rule: 1-{cfg.OCCASIONAL_MAX_DELAY_MONTHS}).")
    elif c["on_time_months"] >= cfg.CONSISTENT_MIN_ON_TIME_MONTHS:
        rep = ("Consistent Payer", f"No delays and {c['on_time_months']} of 6 months documented as paid on time "
                                   f"(rule: no delays and at least {cfg.CONSISTENT_MIN_ON_TIME_MONTHS}).")
    else:
        rep = ("Insufficient Data", f"No delays recorded, but only {c['on_time_months']} of 6 months are documented as paid on time. "
                                    "Minimum payments (status 0) and no-consumption months (-2) are not counted as on-time.")
    labels.append({"name": rep[0], "kind": "repayment", "explanation": rep[1]})

    pct = utilisation_pct(inputs.get("BILL_AMT1"), inputs.get("LIMIT_BAL"))
    if pct is not None and pct > cfg.HIGH_UTILISATION_PCT:
        labels.append({"name": "High Credit Utilization", "kind": "tag",
                       "explanation": f"Latest statement uses {pct:.0f}% of the credit limit (rule: above {cfg.HIGH_UTILISATION_PCT}%)."})

    pays = [inputs.get(k) for k in cfg.PAYS]
    if all(isinstance(p, (int, float)) for p in pays):
        mean = statistics.fmean(pays)
        if mean >= cfg.VARIABLE_PAYMENT_MIN_MEAN:
            cv = statistics.pstdev(pays) / mean
            if cv > cfg.VARIABLE_PAYMENT_CV:
                labels.append({"name": "Variable Payment Behaviour", "kind": "tag",
                               "explanation": f"Monthly payments ranged from NT$ {min(pays):,} to NT$ {max(pays):,} "
                                              f"(variation {cv:.2f}; rule: above {cfg.VARIABLE_PAYMENT_CV})."})
    return {"repayment_profile": rep[0], "labels": labels,
            "note": "Descriptive groups from simple rules. They are separate from the model's predicted risk category "
                    "and are not banking decisions."}
