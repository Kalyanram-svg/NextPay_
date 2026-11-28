"""Generates synthetic (invented) customers for testing bulk upload.

Values follow the dataset's coding conventions but are randomly generated -
they are NOT rows from the training data and NOT real people.
Three deliberately invalid rows are appended to demonstrate validation.
"""
import csv
import random

random.seed(2026)
COLS = ["customer_reference", "LIMIT_BAL", "SEX", "EDUCATION", "MARRIAGE", "AGE",
        "PAY_0", "PAY_2", "PAY_3", "PAY_4", "PAY_5", "PAY_6",
        *[f"BILL_AMT{i}" for i in range(1, 7)], *[f"PAY_AMT{i}" for i in range(1, 7)]]


def customer(i):
    limit = random.choice([20, 30, 50, 80, 100, 150, 200, 300, 500]) * 1000
    risky = random.random() < 0.3
    status = [random.choice([1, 2, 2, 3]) if risky else random.choice([-2, -1, 0, 0]) for _ in range(6)]
    util = random.uniform(0.6, 1.05) if risky else random.uniform(0.0, 0.6)
    bills = [int(limit * util * random.uniform(0.85, 1.05)) for _ in range(6)]
    pays = [0 if risky and random.random() < 0.5 else int(b * random.uniform(0.03, 0.15 if risky else 1.0)) for b in bills]
    return dict(zip(COLS, [f"SYN-{i:04d}", limit, random.choice([1, 2]), random.choice([1, 2, 2, 3]),
                           random.choice([1, 2]), random.randint(21, 65), *status, *bills, *pays]))


rows = [customer(i) for i in range(1, 41)]
bad = [dict(rows[0], customer_reference="BAD-SEX", SEX=7), dict(rows[1], customer_reference="BAD-AGE", AGE=""),
       dict(rows[2], customer_reference="BAD-LIMIT", LIMIT_BAL="abc")]
with open("sample_unseen_customers.csv", "w", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=COLS)
    w.writeheader()
    w.writerows(rows + bad)
print("wrote sample_unseen_customers.csv:", len(rows), "valid +", len(bad), "invalid rows")
