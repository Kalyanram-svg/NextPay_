"""Administrator endpoints. Every route depends on require_admin (401 not logged in, 403 for USER).

Admins see application-wide AGGREGATES, account information and system-wide audit logs.
They never receive another user's customer records, inputs, passwords or hashes.
"""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_admin
from app.models import AuditLog, BulkUpload, Prediction, User
from app.services import analytics_service as svc
from app.services.admin_service import ProvisioningError, set_user_active
from app.services.audit_service import audit_query
from app.utils.timezones import resolve_range, resolve_tz

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)])


class UserStatus(BaseModel):
    is_active: bool


@router.get("/overview")
def overview(request: Request, start: date | None = None, end: date | None = None, preset: str | None = None,
             tz: str | None = None, granularity: str = Query("day", pattern="^(day|week|month)$"),
             db: Session = Depends(get_db)):
    """Application-wide totals across all users (aggregates only)."""
    tz = resolve_tz(tz)
    start, end = resolve_range(preset, start, end, tz)
    integrity = getattr(request.app.state, "integrity", None) or {}
    return {
        "scope": "all_users",
        "predictions": svc.period_comparison(db, None, start, end, tz),
        "trends": svc.trends(db, None, start, end, tz, granularity),
        "probability_histogram": svc.probability_histogram(db, None, start, end, tz),
        "users": {
            "total": db.scalar(select(func.count()).select_from(User)),
            "active": db.scalar(select(func.count()).select_from(User).where(User.is_active.is_(True))),
            "admins": db.scalar(select(func.count()).select_from(User).where(User.role == "ADMIN")),
            "with_predictions": db.scalar(select(func.count(func.distinct(Prediction.user_id)))),
        },
        "bulk_uploads": db.scalar(select(func.count()).select_from(BulkUpload)),
        "model": {"loaded": getattr(request.app.state, "model", None) is not None,
                  "integrity_status": integrity.get("status")},
    }


@router.get("/users")
def list_users(search: str | None = Query(None, max_length=120), db: Session = Depends(get_db)):
    """Basic account information. No password hashes, settings or customer data."""
    preds = select(Prediction.user_id, func.count().label("n"), func.max(Prediction.created_at).label("last")) \
        .group_by(Prediction.user_id).subquery()
    logins = select(AuditLog.user_id, func.max(AuditLog.created_at).label("last_login")) \
        .where(AuditLog.activity_type == "LOGIN").group_by(AuditLog.user_id).subquery()
    q = (select(User, preds.c.n, preds.c.last, logins.c.last_login)
         .outerjoin(preds, preds.c.user_id == User.id).outerjoin(logins, logins.c.user_id == User.id))
    if search:
        q = q.where(User.email.ilike(f"%{search}%") | User.full_name.ilike(f"%{search}%"))
    rows = db.execute(q.order_by(User.created_at, User.id)).all()
    return [{"id": u.id, "email": u.email, "full_name": u.full_name, "role": u.role, "is_active": u.is_active,
             "created_at": u.created_at, "prediction_count": n or 0, "last_prediction_at": last,
             "last_login_at": last_login} for u, n, last, last_login in rows]


@router.patch("/users/{user_id}/status")
def update_user_status(user_id: int, body: UserStatus, admin: User = Depends(require_admin),
                       db: Session = Depends(get_db)):
    try:
        u = set_user_active(db, admin, user_id, body.is_active)
    except LookupError:
        raise HTTPException(status_code=404, detail="User not found.")
    except ProvisioningError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return {"id": u.id, "is_active": u.is_active}


@router.get("/audit-logs")
def admin_audit_logs(search: str | None = Query(None, max_length=120), activity_type: str | None = None,
                     status: str | None = Query(None, pattern="^(SUCCESS|FAILURE)$"),
                     entity_type: str | None = Query(None, max_length=30),
                     user_id: int | None = None, system_only: bool = False,
                     start: date | None = None, end: date | None = None, tz: str | None = None,
                     page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100),
                     db: Session = Depends(get_db)):
    """System-wide audit events. System events (no user) are labelled actor='System'."""
    return audit_query(db, user_id=user_id, only_user=False, system_only=system_only, search=search,
                       activity_type=activity_type, status=status, entity_type=entity_type,
                       start=start, end=end, tz=resolve_tz(tz), page=page, page_size=page_size)
