from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user
from app.models import Prediction, User
from app.routes.bulk_prediction import owned_upload
from app.routes.prediction import owned_prediction
from app.services.audit_service import log_activity
from app.services.report_service import bulk_report, customer_report
from app.utils.timezones import resolve_tz

router = APIRouter(prefix="/api/reports", tags=["reports"])


def _pdf(data: bytes, filename: str) -> Response:
    return Response(content=data, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/customer/{prediction_id}")
def customer_pdf(prediction_id: int, tz: str | None = None,
                 user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = owned_prediction(db, user, prediction_id)
    data = customer_report(p, resolve_tz(tz))
    log_activity(db, user.id, "REPORT_GENERATED", p.customer_reference, {"type": "customer", "prediction_id": p.id})
    return _pdf(data, f"nextpay_{p.customer_reference}.pdf")


@router.get("/bulk/{upload_id}")
def bulk_pdf(upload_id: int, tz: str | None = None,
             user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    upload = owned_upload(db, user, upload_id)
    preds = db.scalars(select(Prediction).where(Prediction.bulk_upload_id == upload.id,
                                                Prediction.user_id == user.id)).unique().all()
    data = bulk_report(upload, preds, resolve_tz(tz))
    log_activity(db, user.id, "REPORT_GENERATED", f"BU-{upload.id:05d}", {"type": "bulk", "upload_id": upload.id})
    return _pdf(data, f"nextpay_bulk_{upload.id}.pdf")
