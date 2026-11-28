"""Payment Behaviour Trend Analyzer (NextPay): six months in chronological order (April -> September)."""
from app.services import financial_config as cfg
from app.services.financial_service import repayment_counts, status_kind, status_label


def _severity(code):
    return code if status_kind(code) == "delayed" else 0


def payment_trend(inputs: dict) -> dict:
    months = []
    for i in cfg.CHRONOLOGICAL:
        code = inputs.get(cfg.PAY_STATUS[i])
        months.append({"month": cfg.SHORT[i], "month_name": cfg.MONTHS[i], "status_code": code,
                       "status_label": status_label(code), "status_kind": status_kind(code),
                       "bill": inputs.get(cfg.BILLS[i]), "payment": inputs.get(cfg.PAYS[i])})
    counts = repayment_counts(inputs)
    earlier = [_severity(m["status_code"]) for m in months[:3]]  # Apr, May, Jun
    recent = [_severity(m["status_code"]) for m in months[3:]]   # Jul, Aug, Sep
    e_avg, r_avg = sum(earlier) / 3, sum(recent) / 3
    if not counts["complete"]:
        direction, obs = "unknown", "Based on incomplete repayment records; the trend cannot be assessed reliably."
    elif counts["delayed_months"] == 0 and counts["on_time_months"] == 6:
        direction, obs = "stable", "Customer maintained documented on-time payments throughout the available period."
    elif counts["delayed_months"] == 0:
        direction, obs = "stable", ("No payment delays were recorded; some months show minimum payments or no consumption "
                                    "rather than documented on-time payment.")
    elif r_avg < e_avg:
        direction, obs = "improving", "Repayment status improved during the latest months."
    elif r_avg > e_avg:
        direction, obs = "deteriorating", "Repayment status deteriorated during the latest months."
    else:
        direction = "stable"
        obs = ("Customer experienced payment delays in multiple months." if counts["delayed_months"] > 1
               else "Customer experienced a payment delay in one month.")
    return {"months": months, "delayed_months": counts["delayed_months"], "on_time_months": counts["on_time_months"],
            "other_months": counts["neutral_months"], "max_delay": counts["max_delay"], "direction": direction,
            "observation": obs, "earlier_avg_delay": round(e_avg, 2), "recent_avg_delay": round(r_avg, 2),
            "period": cfg.OBSERVATION_PERIOD,
            "rule": "Compares the average months of delay in Jul-Sep with Apr-Jun. Status 0 and -2 count as no delay but not as on time."}
