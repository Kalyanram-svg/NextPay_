"""CSV parsing and row-level validation for bulk prediction."""
import csv
import io

import pandas as pd

from app.ml.feature_engineering import ALLOWED_VALUES, NUMERIC_RANGES, RAW_FEATURES

OPTIONAL_COLUMNS = ["customer_reference"]


class CSVFileError(ValueError):
    """Raised when the file as a whole cannot be processed."""


def template_csv() -> str:
    return ",".join(OPTIONAL_COLUMNS + RAW_FEATURES) + "\n"


def source_line_numbers(content: bytes) -> list[int]:
    """Physical line number (1-based, as shown in Excel/Notepad) of every non-blank data record.
    The parser skips blank lines, so position k in the DataFrame is the k-th entry here."""
    reader = csv.reader(io.StringIO(content.decode("utf-8-sig")))
    lines = []
    for i, record in enumerate(reader):
        if i == 0:
            continue  # header
        if record:
            lines.append(reader.line_num)
    return lines


def parse_csv(content: bytes, max_rows: int) -> pd.DataFrame:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise CSVFileError("File is not UTF-8 encoded text.") from exc
    try:
        df = pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False, nrows=max_rows + 1)
    except Exception as exc:
        raise CSVFileError(f"Could not parse CSV: {exc}") from exc
    header = next(csv.reader(io.StringIO(text)), [])
    names = [h.strip() for h in header]
    duplicates = sorted({n for n in names if names.count(n) > 1})
    if duplicates:
        raise CSVFileError(f"Duplicate column names: {', '.join(duplicates)}. Each column may appear only once.")
    df.columns = [c.strip() for c in df.columns]
    case_hints = [f"'{c}' should be '{c.upper()}'" for c in df.columns
                  if c not in RAW_FEATURES and c.upper() in RAW_FEATURES]
    if case_hints:
        raise CSVFileError(f"Column names are case-sensitive: {'; '.join(case_hints)}.")
    missing = [c for c in RAW_FEATURES if c not in df.columns]
    if missing:
        raise CSVFileError(f"Missing required columns: {', '.join(missing)}")
    unexpected = [c for c in df.columns if c not in RAW_FEATURES + OPTIONAL_COLUMNS]
    if unexpected:
        raise CSVFileError(
            f"Unexpected columns: {', '.join(unexpected)}. Remove ID/target columns; use the template."
        )
    if len(df) == 0:
        raise CSVFileError("The CSV has no data rows.")
    if len(df) > max_rows:
        raise CSVFileError(f"Too many rows: the limit is {max_rows} per upload.")
    return df


# Error codes for field-level validation (same rules as before; codes added for structured reports).
MISSING_VALUE = "MISSING_VALUE"
INVALID_TYPE = "INVALID_TYPE"
NOT_INTEGER = "NOT_INTEGER"
INVALID_CATEGORY = "INVALID_CATEGORY"
OUT_OF_RANGE = "OUT_OF_RANGE"
INVALID_REFERENCE = "INVALID_REFERENCE"


def validate_row_detailed(row: dict) -> tuple[dict | None, list[dict]]:
    """Returns (clean_row, field_errors). Each error: {field, code, description, value}.
    A row with several bad fields yields several errors. clean_row is None if any error."""
    errors: list[dict] = []
    clean: dict = {}

    def err(field, code, description, value):
        errors.append({"field": field, "code": code, "description": description, "value": value})

    for col in RAW_FEATURES:
        value = str(row.get(col, "")).strip()
        if value == "":
            err(col, MISSING_VALUE, f"{col} is missing", value)
            continue
        try:
            number = float(value)
        except ValueError:
            err(col, INVALID_TYPE, f"{col} must be a number (got '{value}')", value)
            continue
        if not number.is_integer():
            err(col, NOT_INTEGER, f"{col} must be a whole number (got '{value}')", value)
            continue
        number = int(number)
        if col in ALLOWED_VALUES and number not in ALLOWED_VALUES[col]:
            err(col, INVALID_CATEGORY, f"{col} must be one of {sorted(ALLOWED_VALUES[col])} (got {number})", value)
            continue
        if col in NUMERIC_RANGES:
            lo, hi = NUMERIC_RANGES[col]
            if not lo <= number <= hi:
                err(col, OUT_OF_RANGE, f"{col} must be between {lo} and {hi} (got {number})", value)
                continue
        clean[col] = number
    ref = str(row.get("customer_reference", "") or "").strip()
    if ref:
        if len(ref) > 64 or not all(ch.isalnum() or ch in "-_." for ch in ref):
            err("customer_reference", INVALID_REFERENCE,
                "customer_reference may only contain letters, digits, '-', '_' or '.' (max 64)", ref)
        else:
            clean["customer_reference"] = ref
    return (None, errors) if errors else (clean, [])


def validate_row(row: dict) -> tuple[dict | None, list[str]]:
    """Original interface: (clean_row, error messages). Messages are unchanged."""
    clean, errors = validate_row_detailed(row)
    return clean, [e["description"] for e in errors]
