"""Bulk CSV prediction: validate -> batch inference with the saved model -> store."""
import time

from sqlalchemy.orm import Session

from app.config import get_settings
from app.ml.model_loader import LoadedModel
from app.models import BulkUpload, User
from app.services.audit_service import log_activity
from app.services.prediction_service import build_prediction, get_or_create_model_version, predict_rows
from app.utils.csv_validation import parse_csv, source_line_numbers, validate_row_detailed


def process_bulk_upload(db: Session, user: User, model: LoadedModel, file_name: str, content: bytes) -> BulkUpload:
    settings = get_settings()
    started = time.perf_counter()
    df = parse_csv(content, settings.BULK_MAX_ROWS)  # raises CSVFileError for file-level problems

    valid, invalid = [], []
    line_numbers = source_line_numbers(content)  # original line numbers, even when the file has blank lines
    for i, row in zip(line_numbers, df.to_dict(orient="records")):
        clean, field_errors = validate_row_detailed(row)
        if clean is None:
            # "errors" keeps the original message list; "field_errors" adds field/code per problem.
            invalid.append({"row_number": i, "errors": [e["description"] for e in field_errors],
                            "field_errors": field_errors, "data": row})
        else:
            valid.append(clean)

    upload = BulkUpload(user_id=user.id, file_name=file_name[:255], total_records=len(df),
                        valid_records=len(valid), invalid_records=len(invalid),
                        error_rows=invalid, processing_status="processing")
    db.add(upload)
    db.flush()

    mv = get_or_create_model_version(db, model)
    defaults = 0
    try:
        # Explanations are computed on demand when a bulk record is opened (keeps uploads fast).
        for start in range(0, len(valid), settings.BULK_BATCH_SIZE):
            batch = valid[start:start + settings.BULK_BATCH_SIZE]
            results = predict_rows(model, batch, with_explanations=False)
            for raw, result in zip(batch, results):
                pred = build_prediction(user, model, mv, raw, result, raw.get("customer_reference"), upload.id)
                defaults += pred.predicted_class
                db.add(pred)
        upload.default_count = defaults
        upload.non_default_count = len(valid) - defaults
        upload.processing_status = "completed" if valid else "failed"
        upload.processing_ms = int((time.perf_counter() - started) * 1000)
        db.commit()  # one transaction: summary + all predictions
    except Exception:
        db.rollback()
        raise

    log_activity(db, user.id, "BULK_UPLOAD", upload.id, {
        "file_name": upload.file_name, "total": upload.total_records,
        "valid": upload.valid_records, "invalid": upload.invalid_records,
        "status": upload.processing_status, "processing_ms": upload.processing_ms,
    }, status="SUCCESS" if upload.processing_status == "completed" else "FAILURE")
    return upload
