"""Bulk CSV preview (v1.2): inspect a file BEFORE it is submitted for prediction.

Uses the SAME file-level and row-level rules as the bulk prediction itself
(utils.csv_validation.parse_csv and validate_row_detailed). Nothing is predicted or stored.
"""
import csv
import io
from collections import Counter

from app.ml.feature_engineering import RAW_FEATURES
from app.utils.csv_validation import OPTIONAL_COLUMNS, CSVFileError, parse_csv, source_line_numbers, validate_row_detailed

PREVIEW_ROWS = 10


def preview_csv(file_name: str, content: bytes, max_rows: int) -> dict:
    out = {"file_name": file_name, "size_bytes": len(content), "readable": True, "total_rows": 0, "total_columns": 0,
           "columns": [], "preview_rows": [], "blank_lines": 0, "empty_rows": 0, "missing_columns": [],
           "unexpected_columns": [], "file_errors": [], "valid_rows": 0, "invalid_rows": 0,
           "error_summary": [], "sample_errors": [], "can_proceed": False}
    if not content.strip():
        out["file_errors"].append("The file is empty. Add a header row and at least one customer row.")
        return out
    try:
        text = content.decode("utf-8-sig")
        rows = list(csv.reader(io.StringIO(text)))
    except (UnicodeDecodeError, csv.Error) as exc:
        out["readable"] = False
        out["file_errors"].append("The file could not be read as UTF-8 CSV text. Save it as 'CSV UTF-8' and try again."
                                  if isinstance(exc, UnicodeDecodeError) else f"The file could not be read as CSV: {exc}")
        return out

    header = [h.strip() for h in rows[0]] if rows else []
    body = rows[1:]
    out["blank_lines"] = sum(1 for r in body if len(r) == 0)
    data = [r for r in body if len(r) > 0]
    out["empty_rows"] = sum(1 for r in data if all(not c.strip() for c in r))
    out.update(columns=header, total_columns=len(header), total_rows=len(data),
               missing_columns=[c for c in RAW_FEATURES if c not in header],
               unexpected_columns=[c for c in header if c not in RAW_FEATURES + OPTIONAL_COLUMNS])
    out["preview_rows"] = [dict(zip(header, r)) for r in data[:PREVIEW_ROWS]]

    try:
        df = parse_csv(content, max_rows)  # the exact checks used by the real upload
    except CSVFileError as exc:
        out["file_errors"].append(str(exc))
        return out

    counts = Counter()
    for i, row in zip(source_line_numbers(content), df.to_dict(orient="records")):
        clean, errors = validate_row_detailed(row)
        if clean is None:
            out["invalid_rows"] += 1
            for e in errors:
                counts[(e["field"], e["code"])] += 1
                if len(out["sample_errors"]) < 15:
                    out["sample_errors"].append({"row_number": i, **e})
        else:
            out["valid_rows"] += 1
    out["error_summary"] = [{"field": f, "code": c, "count": n} for (f, c), n in counts.most_common()]
    out["can_proceed"] = out["valid_rows"] > 0
    if not out["can_proceed"]:
        out["file_errors"].append("No row passed validation, so there is nothing to predict. Fix the listed problems and try again.")
    return out
