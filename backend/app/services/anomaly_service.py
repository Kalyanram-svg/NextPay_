"""Financial Behaviour Anomaly Monitor (NextPay): simple month-on-month comparisons.

A flag means "unusual compared with the customer's own records - worth a look". It is NOT confirmed
fraud and NOT a model output. Every flag carries the rule and the actual values that triggered it.
"""
import statistics

from app.services import financial_config as cfg
from app.services.financial_service import repayment_counts

TYPES = {
    "BILL_INCREASE": "Unusual bill increase",
    "PAYMENT_DECREASE": "Unusual payment decrease",
    "ZERO_PAYMENT": "Zero payment with positive bill",
    "REPEATED_DELAYS": "Repeated payment delays",
    "BILL_FLUCTUATION": "Significant bill fluctuation",
}


def _flag(type_, month, previous, current, explanation, rule, severity, key_suffix=""):
    return {"type": type_, "type_label": TYPES[type_], "month": month, "previous_amount": previous,
            "current_amount": current, "explanation": explanation, "rule": rule, "severity": severity,
            "key": f"{type_}{':' + key_suffix if key_suffix else ''}"}


def detect(inputs: dict) -> list[dict]:
    flags = []
    order = cfg.CHRONOLOGICAL  # oldest -> newest
    for a, b in zip(order, order[1:]):
        prev_bill, bill = inputs.get(cfg.BILLS[a]), inputs.get(cfg.BILLS[b])
        prev_pay, pay = inputs.get(cfg.PAYS[a]), inputs.get(cfg.PAYS[b])
        month, prev_month = cfg.MONTHS[b], cfg.MONTHS[a]
        if isinstance(prev_bill, int) and isinstance(bill, int) and prev_bill > 0:
            pct = (bill - prev_bill) / prev_bill * 100
            if pct >= cfg.BILL_INCREASE_PCT and bill - prev_bill >= cfg.BILL_CHANGE_MIN_AMOUNT:
                flags.append(_flag("BILL_INCREASE", month, prev_bill, bill,
                                   f"Bill amount increased by {pct:.0f}% compared with {prev_month}.",
                                   f"Increase of at least {cfg.BILL_INCREASE_PCT}% and NT$ {cfg.BILL_CHANGE_MIN_AMOUNT:,}",
                                   cfg.SEVERITY_SIGNIFICANT if pct >= cfg.BILL_INCREASE_SIGNIFICANT_PCT else cfg.SEVERITY_REVIEW,
                                   cfg.BILLS[b]))
        if isinstance(prev_pay, int) and isinstance(pay, int) and prev_pay >= cfg.PAYMENT_DROP_MIN_PREVIOUS:
            drop = (prev_pay - pay) / prev_pay * 100
            if drop >= cfg.PAYMENT_DROP_PCT:
                flags.append(_flag("PAYMENT_DECREASE", month, prev_pay, pay,
                                   f"Payment fell by {drop:.0f}% compared with {prev_month}.",
                                   f"Drop of at least {cfg.PAYMENT_DROP_PCT}% from a payment of at least NT$ {cfg.PAYMENT_DROP_MIN_PREVIOUS:,}",
                                   cfg.SEVERITY_REVIEW, cfg.PAYS[b]))
    zero = [i for i in order if isinstance(inputs.get(cfg.BILLS[i]), int) and isinstance(inputs.get(cfg.PAYS[i]), int)
            and inputs[cfg.BILLS[i]] > 0 and inputs[cfg.PAYS[i]] == 0]
    if len(zero) >= cfg.ZERO_PAYMENT_MIN_MONTHS:
        for i in zero:
            bill = inputs[cfg.BILLS[i]]
            flags.append(_flag("ZERO_PAYMENT", cfg.MONTHS[i], None, bill,
                               f"Bill of NT$ {bill:,} with no payment recorded for {cfg.MONTHS[i]} "
                               f"({len(zero)} such months in total).",
                               f"Positive bill and zero payment in the same month, in at least {cfg.ZERO_PAYMENT_MIN_MONTHS} months",
                               cfg.SEVERITY_REVIEW if len(zero) >= 4 else cfg.SEVERITY_INFO, cfg.BILLS[i]))
    c = repayment_counts(inputs)
    if c["delayed_months"] >= cfg.REPEATED_DELAY_MONTHS:
        flags.append(_flag("REPEATED_DELAYS", "Apr-Sep", None, c["delayed_months"],
                           f"Payment delays recorded in {c['delayed_months']} of 6 months (longest {c['max_delay']} months).",
                           f"Delays in {cfg.REPEATED_DELAY_MONTHS} or more months",
                           cfg.SEVERITY_SIGNIFICANT if c["delayed_months"] >= cfg.REPEATED_DELAY_SIGNIFICANT_MONTHS else cfg.SEVERITY_REVIEW))
    positive = [inputs.get(k) for k in cfg.BILLS if isinstance(inputs.get(k), int) and inputs.get(k) > 0]
    if len(positive) >= 3:
        mean = statistics.fmean(positive)
        if mean >= cfg.BILL_FLUCTUATION_MIN_MEAN:
            cv = statistics.pstdev(positive) / mean
            if cv > cfg.BILL_FLUCTUATION_CV:
                flags.append(_flag("BILL_FLUCTUATION", "Apr-Sep", None, None,
                                   f"Statement amounts ranged from NT$ {min(positive):,} to NT$ {max(positive):,} (variation {cv:.2f}).",
                                   f"Coefficient of variation above {cfg.BILL_FLUCTUATION_CV} (mean at least NT$ {cfg.BILL_FLUCTUATION_MIN_MEAN:,})",
                                   cfg.SEVERITY_INFO))
    return flags
