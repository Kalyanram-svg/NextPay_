"""Customer Financial Health and Credit Utilization calculations (NextPay).

Pure functions over a STORED prediction record's 23 inputs. No model call, nothing stored.
Negative statement balances are credit balances: they are never treated as debt.
"""
from app.services import financial_config as cfg


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def utilisation_band(pct: float | None) -> str | None:
    if pct is None:
        return None
    for upper, name in cfg.UTILISATION_BANDS:
        if pct <= upper:
            return name
    return None


def utilisation_pct(bill, limit) -> float | None:
    """Positive statement balance / credit limit x 100. N/A (None) when it can't be computed."""
    bill, limit = _num(bill), _num(limit)
    if bill is None or limit is None or limit <= 0:
        return None
    return max(bill, 0) / limit * 100


def status_label(code) -> str:
    code = _num(code)
    if code is None:
        return "Unknown"
    if code == -2:
        return "No consumption"
    if code == -1:
        return "Paid on time"
    if code == 0:
        return "Revolving credit (minimum paid)"
    if code == 1:
        return "Delayed by one month"
    if code == 2:
        return "Delayed by two months"
    if code >= 3:
        return f"Delayed by {code} months (multiple)"
    return "Unknown"


def status_kind(code) -> str:
    code = _num(code)
    if code is None or code not in range(-2, 9):
        return "unknown"
    if code == cfg.STATUS_ON_TIME:
        return "on_time"
    if code >= 1:
        return "delayed"
    return "neutral"  # 0 and -2: not documented on-time, not delayed


def repayment_counts(inputs: dict) -> dict:
    codes = [inputs.get(k) for k in cfg.PAY_STATUS]
    kinds = [status_kind(c) for c in codes]
    delays = [c for c in codes if status_kind(c) == "delayed"]
    return {"delayed_months": kinds.count("delayed"), "on_time_months": kinds.count("on_time"),
            "neutral_months": kinds.count("neutral"), "unknown_months": kinds.count("unknown"),
            "max_delay": max(delays) if delays else 0, "complete": kinds.count("unknown") == 0}


def consistency_summary(c: dict) -> str:
    if not c["complete"]:
        return "Based on incomplete repayment records."
    if c["delayed_months"] == 0 and c["on_time_months"] == 6:
        return "Paid on time in all six months."
    if c["delayed_months"] == 0:
        return (f"No payment delays recorded; {c['on_time_months']} of 6 months documented as paid on time "
                f"(other months show minimum payment or no consumption).")
    if c["delayed_months"] <= cfg.OCCASIONAL_MAX_DELAY_MONTHS:
        return f"Payment delays in {c['delayed_months']} of 6 months."
    return f"Payment delays in {c['delayed_months']} of 6 months; longest delay {c['max_delay']} months."


def utilisation(inputs: dict) -> dict:
    limit = _num(inputs.get("LIMIT_BAL"))
    latest_bill = _num(inputs.get("BILL_AMT1"))
    pct = utilisation_pct(latest_bill, limit)
    monthly = []
    for i in cfg.CHRONOLOGICAL:
        bill = _num(inputs.get(cfg.BILLS[i]))
        p = utilisation_pct(bill, limit)
        monthly.append({"month": cfg.SHORT[i], "bill": bill, "utilisation_pct": None if p is None else round(p, 2),
                        "credit_balance": bill is not None and bill < 0})
    valid = [m["utilisation_pct"] for m in monthly if m["utilisation_pct"] is not None]
    avg = sum(valid) / len(valid) if valid else None
    headroom = None if pct is None else limit - max(latest_bill, 0)
    band = utilisation_band(pct)
    if pct is None:
        obs = "Utilisation cannot be calculated because the credit limit or latest bill is missing or invalid."
    elif latest_bill is not None and latest_bill < 0:
        obs = (f"The latest statement shows a credit balance of NT$ {abs(latest_bill):,}, so no credit is currently used. "
               "A credit balance is not treated as debt.")
    elif pct > 100:
        obs = "The latest statement balance is above the credit limit."
    elif band == "Very high":
        obs = "The latest statement represents a very high proportion of the available credit limit."
    elif band == "High":
        obs = "The latest statement represents a high proportion of the available credit limit."
    elif band == "Moderate":
        obs = "Credit utilisation is moderate."
    else:
        obs = "Credit utilisation is relatively low."
    trend = None
    if len(valid) >= 2:
        first, last = monthly[0]["utilisation_pct"], monthly[-1]["utilisation_pct"]
        if first is not None and last is not None:
            trend = "rising" if last - first > 10 else "falling" if first - last > 10 else "stable"
    return {"credit_limit": limit, "latest_bill": latest_bill, "latest_positive_balance": None if latest_bill is None else max(latest_bill, 0),
            "utilisation_pct": None if pct is None else round(pct, 2), "band": band, "headroom": headroom,
            "average_utilisation_pct": None if avg is None else round(avg, 2), "monthly": monthly, "trend": trend,
            "observation": obs, "basis": "Statement-based indicator from historical monthly bills (illustrative bands, not a banking standard)."}


def financial_health(inputs: dict) -> dict:
    bills = [_num(inputs.get(k)) for k in cfg.BILLS]
    pays = [_num(inputs.get(k)) for k in cfg.PAYS]
    complete_bills = all(b is not None for b in bills)
    complete_pays = all(p is not None for p in pays)
    counts = repayment_counts(inputs)
    latest_code = _num(inputs.get("PAY_0"))
    return {
        "credit_limit": _num(inputs.get("LIMIT_BAL")),
        "latest_bill": bills[0],
        "average_monthly_bill": round(sum(bills) / 6, 2) if complete_bills else None,
        "average_monthly_payment": round(sum(pays) / 6, 2) if complete_pays else None,
        "total_payments": sum(pays) if complete_pays else None,
        "latest_repayment_status": {"code": latest_code, "label": status_label(latest_code)},
        "repayment": {**counts, "summary": consistency_summary(counts)},
        "notes": [
            "Average monthly bill includes all six statements; negative statements (credit balances) lower the average.",
            "The six bills are separate monthly snapshots - their total is not the customer's current debt.",
        ],
    }
