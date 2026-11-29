import csv
import io
from collections import Counter

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.dependencies import get_current_user, get_model
from app.ml.model_loader import LoadedModel
from app.models import BulkUpload, Prediction, User
from app.schemas import BulkUploadDetail, BulkUploadOut
from app.services.bulk_prediction import process_bulk_upload
from app.services.audit_service import log_activity
from app.services.rate_limit_service import enforce_rate_limits
from app.utils.csv_validation import CSVFileError, RAW_FEATURES, template_csv, validate_row_detailed

router = APIRouter(prefix="/api", tags=["bulk"])


def owned_upload(db: Session, user: User, upload_id: int) -> BulkUpload:
    u = db.get(BulkUpload, upload_id)
    if u is None or u.user_id != user.id:
        raise HTTPException(status_code=404, detail="Bulk upload not found.")
    return u


def _csv_response(text: str, filename: str):
    return StreamingResponse(iter([text]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/predict/bulk/template")
def download_template():
    return _csv_response(template_csv(), "nextpay_bulk_template.csv")


@router.post("/predict/bulk", response_model=BulkUploadDetail, status_code=201)
async def bulk_predict(request: Request, file: UploadFile = File(...), user: User = Depends(get_current_user),
                       model: LoadedModel = Depends(get_model), db: Session = Depends(get_db)):
    settings = get_settings()
    enforce_rate_limits(request, [
        ("user", f"bulk:user:{user.id}", 60, settings.BULK_PER_USER_PER_MINUTE),
        ("user", f"bulk:user:{user.id}", 3600, settings.BULK_PER_USER_PER_HOUR),
        ("ip", "bulk", 60, settings.BULK_PER_IP_PER_MINUTE),
        ("ip", "bulk", 3600, settings.BULK_PER_IP_PER_HOUR),
    ], db=db)
    name = (file.filename or "")[:255]
    log_activity(db, user.id, "BULK_UPLOAD_STARTED", None, {"file_name": name})

    def reject(code: int, detail: str):
        log_activity(db, user.id, "BULK_UPLOAD", None, {"file_name": name, "status": "rejected", "reason": detail},
                     status="FAILURE")
        raise HTTPException(status_code=code, detail=detail)

    if not name.lower().endswith(".csv"):
        reject(415, "Please upload a .csv file.")
    limit = int(settings.BULK_MAX_FILE_MB * 1024 * 1024)
    content = await file.read(limit + 1)
    if len(content) > limit:
        reject(413, f"File exceeds the {settings.BULK_MAX_FILE_MB:g} MB limit.")
    try:
        upload = process_bulk_upload(db, user, model, name, content)
    except CSVFileError as exc:
        reject(422, str(exc))
    return _detail(db, upload)


def _detail(db: Session, upload: BulkUpload) -> BulkUploadDetail:
    rows = db.execute(select(Prediction.risk_category, func.count()).where(Prediction.bulk_upload_id == upload.id)
                      .group_by(Prediction.risk_category)).all()
    detail = BulkUploadDetail.model_validate(upload)
    detail.risk_distribution = {k: 0 for k in ("Low", "Medium", "High")} | dict(rows)
    return detail


@router.get("/bulk-uploads", response_model=list[BulkUploadOut])
def list_uploads(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.scalars(select(BulkUpload).where(BulkUpload.user_id == user.id)
                      .order_by(BulkUpload.created_at.desc()).limit(100)).all()


@router.get("/bulk-uploads/{upload_id}", response_model=BulkUploadDetail)
def get_upload(upload_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _detail(db, owned_upload(db, user, upload_id))


@router.get("/bulk-uploads/{upload_id}/error-report.csv")
def download_error_report(upload_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """One line per invalid FIELD: original row number, field, error code, description, submitted value.
    Uploads made before field-level codes existed are re-checked with the same rules from the stored row values."""
    upload = owned_upload(db, user, upload_id)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["row_number", "customer_reference", "field", "error_code", "description", "submitted_value"])
    for e in upload.error_rows:
        data = e.get("data", {})
        field_errors = e.get("field_errors") or validate_row_detailed(data)[1]
        for fe in field_errors:
            w.writerow([e["row_number"], data.get("customer_reference", ""), fe["field"], fe["code"], fe["description"], fe["value"]])
    log_activity(db, user.id, "REPORT_DOWNLOADED", f"BU-{upload.id:05d}", {"type": "bulk_error_report", "upload_id": upload.id})
    return _csv_response(buf.getvalue(), f"bulk_{upload_id}_error_report.csv")


@router.get("/bulk-uploads/{upload_id}/errors.csv")
def download_errors(upload_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    upload = owned_upload(db, user, upload_id)
    log_activity(db, user.id, "REPORT_DOWNLOADED", f"BU-{upload.id:05d}", {"type": "bulk_invalid_rows", "upload_id": upload.id})
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["row_number", "errors", "customer_reference", *RAW_FEATURES])
    for e in upload.error_rows:
        d = e.get("data", {})
        w.writerow([e["row_number"], "; ".join(e["errors"]), d.get("customer_reference", ""), *[d.get(c, "") for c in RAW_FEATURES]])
    return _csv_response(buf.getvalue(), f"bulk_{upload_id}_invalid_rows.csv")
