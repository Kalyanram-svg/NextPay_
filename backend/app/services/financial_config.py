"""NextPay financial analytics: every threshold in one place (transparent and configurable).

These are illustrative APPLICATION thresholds chosen for this college project. They are not official
banking, credit-scoring or fraud standards, and none of them feeds into the ML model.
"""

# Month labels of the UCI dataset (BILL_AMT1/PAY_0 = September 2005 ... BILL_AMT6/PAY_6 = April 2005).
# Index 0 = most recent. CHRONOLOGICAL = oldest -> newest, for charts.
MONTHS = ["September", "August", "July", "June", "May", "April"]
SHORT = ["Sep", "Aug", "Jul", "Jun", "May", "Apr"]
PAY_STATUS = ["PAY_0", "PAY_2", "PAY_3", "PAY_4", "PAY_5", "PAY_6"]
BILLS = [f"BILL_AMT{i}" for i in range(1, 7)]
PAYS = [f"PAY_AMT{i}" for i in range(1, 7)]
CHRONOLOGICAL = [5, 4, 3, 2, 1, 0]
OBSERVATION_PERIOD = ("Six monthly statements labelled April-September, as in the original UCI dataset (2005). "
                      "Historical statement data, not live banking data.")

# Repayment status codes (UCI dataset). Only -1 is DOCUMENTED on-time payment.
# 0 (revolving credit / minimum paid) and -2 (no consumption) are NOT counted as on-time.
STATUS_ON_TIME = -1

# Credit utilisation bands (percent of credit limit used by the latest POSITIVE statement balance).
UTILISATION_BANDS = [(30, "Low"), (60, "Moderate"), (80, "High"), (float("inf"), "Very high")]

# Behaviour profiles
CONSISTENT_MIN_ON_TIME_MONTHS = 4      # no delays AND at least 4 of 6 months documented as paid duly (-1)
OCCASIONAL_MAX_DELAY_MONTHS = 2        # 1-2 delayed months
HIGH_UTILISATION_PCT = 80              # latest utilisation strictly above 80% ("Very high" band)
VARIABLE_PAYMENT_CV = 1.0              # coefficient of variation of the six payment amounts
VARIABLE_PAYMENT_MIN_MEAN = 1000       # ignore customers who pay almost nothing every month (NT$)

# Anomaly monitor (tuned on the 30,000-row dataset so that flags stay the exception, not the rule)
BILL_INCREASE_PCT = 150                # month-on-month bill increase that is flagged ...
BILL_INCREASE_SIGNIFICANT_PCT = 300    # ... and marked "Significant Change" from this level
BILL_CHANGE_MIN_AMOUNT = 10000         # ignore increases smaller than NT$ 10,000
PAYMENT_DROP_PCT = 90                  # payment fell by at least 90% ...
PAYMENT_DROP_MIN_PREVIOUS = 10000      # ... from a previous payment of at least NT$ 10,000
ZERO_PAYMENT_MIN_MONTHS = 3            # positive bill + zero payment in 3+ months (4+ -> Needs Review)
REPEATED_DELAY_MONTHS = 3              # delayed in 3+ months -> Needs Review
REPEATED_DELAY_SIGNIFICANT_MONTHS = 5  # delayed in 5+ months -> Significant Change
BILL_FLUCTUATION_CV = 0.75             # coefficient of variation of positive bills
BILL_FLUCTUATION_MIN_MEAN = 10000      # ignore very small balances (NT$)

SEVERITY_INFO, SEVERITY_REVIEW, SEVERITY_SIGNIFICANT = "Information", "Needs Review", "Significant Change"
