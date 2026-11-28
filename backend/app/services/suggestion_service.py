"""Risk Improvement Suggestions (v1.2).

Plain, transparent if-then rules over the customer's STORED inputs and engineered features.
They are not produced by the ML model and are not model explanations (that is SHAP).
They never change the prediction, and following them does not guarantee lower default risk.

Each rule fires only when its condition holds for THIS customer, and states the evidence it used,
so different customers get different suggestions.
"""

MONTHS = ["September", "August", "July", "June", "May", "April"]
PAY_STATUS = ["PAY_0", "PAY_2", "PAY_3", "PAY_4", "PAY_5", "PAY_6"]

# Rule thresholds (documented in the README). Chosen as simple, explainable cut-offs.
HIGH_UTILISATION = 0.80     # September bill >= 80% of the credit limit
LOW_PAYMENT_RATIO = 0.10    # paid < 10% of total positive billed amount over 6 months
RISING_BALANCE_MONTHS = 3   # bill rose in each of the last 3 month-to-month steps

DISCLAIMER = ("These suggestions are rule-based observations of the entered values. They are separate from the "
              "model's explanation, do not change the prediction, and following them does not guarantee lower risk.")


def suggestions_for(inputs: dict, engineered: dict) -> dict:
    s = []
    status = [inputs[k] for k in PAY_STATUS]
    bills = [inputs[f"BILL_AMT{i}"] for i in range(1, 7)]
    pays = [inputs[f"PAY_AMT{i}"] for i in range(1, 7)]
    limit = inputs["LIMIT_BAL"]

    delayed = [MONTHS[i] for i, v in enumerate(status) if v > 0]
    if delayed:
        worst = max(status)
        s.append({
            "code": "REPAYMENT_DELAYS", "icon": "clock", "severity": "high" if status[0] >= 2 or worst >= 3 else "medium",
            "title": "Repayment delays",
            "text": "Review recent repayment delays and ensure outstanding dues are addressed on time.",
            "evidence": f"Payment was late in {len(delayed)} of 6 months ({', '.join(delayed)}); longest delay {worst} month{'s' if worst > 1 else ''}.",
        })

    util = engineered.get("CREDIT_UTIL_RATIO")
    if util is not None and util >= HIGH_UTILISATION:
        over = util > 1
        s.append({
            "code": "HIGH_UTILISATION", "icon": "gauge", "severity": "high" if over else "medium",
            "title": "Credit limit nearly used" if not over else "Balance above credit limit",
            "text": "Review the customer's outstanding balance in relation to their available credit limit.",
            "evidence": f"September bill NT$ {bills[0]:,} is {util:.0%} of the NT$ {limit:,} credit limit.",
        })

    billed = sum(b for b in bills if b > 0)
    paid = sum(pays)
    if billed > 0 and paid / billed < LOW_PAYMENT_RATIO:
        s.append({
            "code": "LOW_PAYMENTS", "icon": "wallet", "severity": "medium",
            "title": "Low payments compared with bills",
            "text": "Review the customer's payment pattern and outstanding balance.",
            "evidence": f"NT$ {paid:,} was paid against NT$ {billed:,} billed over 6 months ({paid / billed:.0%}).",
        })

    if bills[0] > 0 and pays[0] == 0 and not any(x["code"] == "LOW_PAYMENTS" for x in s):
        s.append({
            "code": "NO_RECENT_PAYMENT", "icon": "wallet", "severity": "medium",
            "title": "No payment in the latest month",
            "text": "Check whether the most recent bill has been paid.",
            "evidence": f"September bill NT$ {bills[0]:,} with no payment recorded for September.",
        })

    # bills are stored most-recent-first: BILL_AMT1 (Sep) ... BILL_AMT6 (Apr)
    steps = [bills[i] > bills[i + 1] for i in range(RISING_BALANCE_MONTHS)]
    if all(steps) and bills[0] > 0:
        s.append({
            "code": "RISING_BALANCE", "icon": "trending-up", "severity": "low",
            "title": "Balance has been rising",
            "text": "Monitor the growing outstanding balance over the coming months.",
            "evidence": f"Bill rose each month from NT$ {bills[RISING_BALANCE_MONTHS]:,} ({MONTHS[RISING_BALANCE_MONTHS]}) "
                        f"to NT$ {bills[0]:,} (September).",
        })

    positive = None
    if not s:
        positive = ("No significant risk indicators were found in the repayment history, credit utilisation or "
                    "payment amounts entered for this customer.")
    return {"suggestions": s, "positive_message": positive, "disclaimer": DISCLAIMER, "source": "rule_based"}
