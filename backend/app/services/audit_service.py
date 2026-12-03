"""Append-only audit logging. Never pass passwords, tokens or raw financial data here."""
from sqlalchemy.orm import Session

from app.models import AuditLog

# Activity type -> default entity type. Existing types are unchanged; new ones are appended.
ENTITY_TYPES = {
    "USER_REGISTERED": "user", "LOGIN": "user", "LOGIN_FAILED": "user", "LOGOUT": "user",
    "PASSWORD_CHANGED": "user", "SETTINGS_UPDATED": "user", "THRESHOLD_CHANGED": "user",
    "DEMO_SESSION_STARTED": "user",
    "PREDICTION_CREATED": "prediction", "RECORD_DELETED": "prediction",
    "BULK_UPLOAD": "bulk_upload", "BULK_UPLOAD_STARTED": "bulk_upload",
    "REPORT_GENERATED": "report", "REPORT_DOWNLOADED": "report",
    "EXPORT_CSV": "export",
    "CUSTOMER_COMPARED": "prediction",
    "MODEL_VERSION_REGISTERED": "model_version", "MODEL_INTEGRITY_VERIFIED": "model_version",
    "MODEL_CHECKSUM_FAILED": "model_version",
    "ADMIN_USER_ACTIVATED": "user", "ADMIN_USER_DEACTIVATED": "user", "ADMIN_PROVISIONED": "user",
    "ADMIN_ACCESS_DENIED": "user",
    # v1.2
    "SIMULATION_RUN": "prediction", "OUTCOME_UPDATED": "prediction",
    # NextPay
    "WATCHLIST_ADDED": "watchlist", "WATCHLIST_REMOVED": "watchlist", "ANOMALY_REVIEWED": "prediction",
    # Customer Credit Data Dispute Officer
    "DISPUTE_RAISED": "dispute", "DISPUTE_STATUS_UPDATED": "dispute", "DISPUTE_REVIEWED": "dispute",
}
ACTIVITY_TYPES = set(ENTITY_TYPES)

# Keys that must never appear in audit metadata, at any nesting level.
FORBIDDEN_KEYS = {"password", "password_hash", "new_password", "current_password", "token",
                  "access_token", "authorization", "jwt", "secret", "jwt_secret_key", "database_url"}


def _clean(meta: dict | None) -> dict:
    def walk(v):
        if isinstance(v, dict):
            return {k: walk(x) for k, x in v.items() if str(k).lower() not in FORBIDDEN_KEYS}
        if isinstance(v, list):
            return [walk(x) for x in v]
        return v
    return walk(meta or {})


def log_activity(db: Session, user_id: int | None, activity_type: str,
                 reference_id: str | int | None = None, meta: dict | None = None,
                 commit: bool = True, *, entity_type: str | None = None,
                 status: str = "SUCCESS") -> None:
    assert activity_type in ACTIVITY_TYPES, activity_type
    assert status in ("SUCCESS", "FAILURE"), status
    db.add(AuditLog(
        user_id=user_id,
        activity_type=activity_type,
        reference_id=str(reference_id) if reference_id is not None else None,
        entity_type=entity_type or ENTITY_TYPES.get(activity_type),
        status="FAILURE" if activity_type in ("LOGIN_FAILED", "MODEL_CHECKSUM_FAILED", "ADMIN_ACCESS_DENIED") else status,
        meta=_clean(meta),
    ))
    if commit:
        db.commit()


def audit_query(db: Session, *, user_id: int | None = None, only_user: bool = True, system_only: bool = False,
                search: str | None = None, activity_type: str | None = None, status: str | None = None,
                entity_type: str | None = None, start=None, end=None, tz: str | None = None,
                page: int = 1, page_size: int = 25, mask_actor: bool = False) -> dict:
    """Shared, filtered and paginated audit query.
    Regular users: only_user=True with their own id. Admins: only_user=False (optionally user_id / system_only)."""
    from sqlalchemy import desc, func, or_, select

    from app.models import User
    from app.utils.timezones import DEFAULT_TZ, utc_bounds

    q = select(AuditLog, User.email).outerjoin(User, User.id == AuditLog.user_id)
    if only_user or user_id is not None:
        q = q.where(AuditLog.user_id == user_id)
    if system_only:
        q = q.where(AuditLog.user_id.is_(None))
    if activity_type:
        q = q.where(AuditLog.activity_type == activity_type)
    if status:
        q = q.where(AuditLog.status == status)
    if entity_type:
        q = q.where(AuditLog.entity_type == entity_type)
    if search:
        like = f"%{search}%"
        q = q.where(or_(AuditLog.reference_id.ilike(like), AuditLog.activity_type.ilike(like), User.email.ilike(like)))
    lo, hi = utc_bounds(start, end, tz or DEFAULT_TZ)
    if lo:
        q = q.where(AuditLog.created_at >= lo)
    if hi:
        q = q.where(AuditLog.created_at < hi)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.execute(q.order_by(desc(AuditLog.created_at), desc(AuditLog.id))
                      .offset((page - 1) * page_size).limit(page_size)).all()
    items = []
    for log, email in rows:
        actor = "System" if log.user_id is None else ("Workspace" if mask_actor else email)
        items.append({"id": log.id, "activity_type": log.activity_type, "reference_id": log.reference_id,
                      "entity_type": log.entity_type, "status": log.status, "metadata": log.meta,
                      "created_at": log.created_at, "user_id": log.user_id,
                      "actor": actor})
    return {"items": items, "total": total, "page": page, "page_size": page_size}
