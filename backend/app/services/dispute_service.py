"""NextPay - Customer Credit Data Dispute & Correction Tracker service.

Handles dispute creation, investigation notes, resolution status transitions,
and customer profile dispute summaries while preserving all original prediction data.
"""
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import CustomerDataDispute, Prediction, User
from app.schemas import (
    CustomerDisputeOverview,
    DisputeCreate,
    DisputeOut,
    DisputeSummary,
    DisputeUpdate,
)
from app.services.audit_service import log_activity


def _to_dispute_out(d: CustomerDataDispute) -> DisputeOut:
    reviewer_email = d.reviewer.email if d.reviewer else None
    reviewer_name = d.reviewer.full_name if d.reviewer else None
    return DisputeOut(
        id=d.id,
        user_id=d.user_id,
        prediction_id=d.prediction_id,
        customer_reference=d.customer_reference,
        disputed_field=d.disputed_field,
        original_value=d.original_value,
        reported_value=d.reported_value,
        dispute_category=d.dispute_category,
        description=d.description,
        status=d.status,
        review_notes=d.review_notes,
        verified_value=d.verified_value,
        reviewed_by=d.reviewed_by,
        reviewer_email=reviewer_email,
        reviewer_name=reviewer_name,
        resolved_at=d.resolved_at,
        created_at=d.created_at,
        updated_at=d.updated_at,
    )


def create_dispute(db: Session, user: User, payload: DisputeCreate) -> DisputeOut:
    """Create a new dispute for an existing customer prediction.
    
    Validates that the disputed financial field exists on the recorded prediction,
    extracts the original stored value, and initializes the dispute with 'Received' status.
    The original customer prediction inputs are strictly unmodified.
    """
    ref = payload.customer_reference.strip()

    if payload.prediction_id:
        pred_q = select(Prediction).where(Prediction.id == payload.prediction_id)
        if user.role != "ADMIN":
            pred_q = pred_q.where(Prediction.user_id == user.id)
        prediction = db.scalar(pred_q)
        if not prediction:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Customer prediction record not found.",
            )
        if prediction.customer_reference != ref:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Customer reference '{ref}' does not match prediction {payload.prediction_id}.",
            )
    else:
        pred_q = select(Prediction).where(Prediction.customer_reference == ref)
        if user.role != "ADMIN":
            pred_q = pred_q.where(Prediction.user_id == user.id)
        pred_q = pred_q.order_by(Prediction.created_at.desc(), Prediction.id.desc()).limit(1)
        prediction = db.scalar(pred_q)
        if not prediction:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"No customer records found for reference '{ref}'.",
            )

    original_inputs = prediction.original_input_data or {}
    field = payload.disputed_field.upper().strip()
    if field not in original_inputs:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Financial field '{field}' is not recorded for customer '{ref}'.",
        )

    try:
        orig_val = float(original_inputs[field])
    except (TypeError, ValueError):
        orig_val = 0.0

    dispute = CustomerDataDispute(
        user_id=user.id,
        prediction_id=prediction.id,
        customer_reference=prediction.customer_reference,
        disputed_field=field,
        original_value=orig_val,
        reported_value=payload.reported_value,
        dispute_category=payload.dispute_category,
        description=payload.description.strip(),
        status="Received",
    )
    db.add(dispute)
    db.commit()
    db.refresh(dispute)

    log_activity(
        db,
        user.id,
        "DISPUTE_RAISED",
        f"DSP-{dispute.id:04d}",
        {
            "dispute_id": dispute.id,
            "customer_reference": dispute.customer_reference,
            "disputed_field": dispute.disputed_field,
            "original_value": orig_val,
            "reported_value": payload.reported_value,
            "category": dispute.dispute_category,
        },
    )

    return _to_dispute_out(dispute)


def list_disputes(
    db: Session,
    user: User,
    search: str | None = None,
    category: str | None = None,
    status_filter: str | None = None,
    customer_reference: str | None = None,
    page: int = 1,
    page_size: int = 25,
) -> tuple[list[DisputeOut], int]:
    """Retrieve dispute records with filtering and pagination.
    Users see their own disputes; administrators can review all disputes.
    """
    q = select(CustomerDataDispute)
    if user.role != "ADMIN":
        q = q.where(CustomerDataDispute.user_id == user.id)

    if customer_reference:
        q = q.where(CustomerDataDispute.customer_reference == customer_reference.strip())

    if category:
        q = q.where(CustomerDataDispute.dispute_category == category.strip())

    if status_filter:
        q = q.where(CustomerDataDispute.status == status_filter.strip())

    if search:
        st = search.strip()
        if st.upper().startswith("DSP-"):
            try:
                dsp_id = int(st[4:])
                q = q.where(
                    (CustomerDataDispute.id == dsp_id)
                    | (CustomerDataDispute.customer_reference.ilike(f"%{st}%"))
                    | (CustomerDataDispute.description.ilike(f"%{st}%"))
                )
            except ValueError:
                q = q.where(
                    (CustomerDataDispute.customer_reference.ilike(f"%{st}%"))
                    | (CustomerDataDispute.description.ilike(f"%{st}%"))
                )
        elif st.isdigit():
            q = q.where(
                (CustomerDataDispute.id == int(st))
                | (CustomerDataDispute.customer_reference.ilike(f"%{st}%"))
                | (CustomerDataDispute.description.ilike(f"%{st}%"))
            )
        else:
            q = q.where(
                (CustomerDataDispute.customer_reference.ilike(f"%{st}%"))
                | (CustomerDataDispute.description.ilike(f"%{st}%"))
            )

    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    q = q.order_by(CustomerDataDispute.created_at.desc(), CustomerDataDispute.id.desc())
    q = q.offset((page - 1) * page_size).limit(page_size)

    rows = db.scalars(q).all()
    return [_to_dispute_out(r) for r in rows], total


def get_dispute(db: Session, user: User, dispute_id: int) -> DisputeOut:
    """Retrieve an individual dispute with ownership check."""
    dispute = db.get(CustomerDataDispute, dispute_id)
    if not dispute or (user.role != "ADMIN" and dispute.user_id != user.id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dispute not found.")
    return _to_dispute_out(dispute)


def update_dispute(
    db: Session,
    user: User,
    dispute_id: int,
    payload: DisputeUpdate,
) -> DisputeOut:
    """Update dispute resolution status, review notes, and optional verified correction value."""
    dispute = db.get(CustomerDataDispute, dispute_id)
    if not dispute or (user.role != "ADMIN" and dispute.user_id != user.id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dispute not found.")

    old_status = dispute.status
    status_changed = False

    if payload.status and payload.status != dispute.status:
        dispute.status = payload.status
        status_changed = True
        dispute.reviewed_by = user.id
        if payload.status in ("Resolved", "Rejected"):
            dispute.resolved_at = datetime.now(timezone.utc)
        elif payload.status in ("Received", "Under Review"):
            dispute.resolved_at = None

    if payload.review_notes is not None:
        dispute.review_notes = payload.review_notes.strip()

    if payload.verified_value is not None:
        dispute.verified_value = payload.verified_value

    dispute.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(dispute)

    if status_changed:
        log_activity(
            db,
            user.id,
            "DISPUTE_STATUS_UPDATED",
            f"DSP-{dispute.id:04d}",
            {
                "dispute_id": dispute.id,
                "customer_reference": dispute.customer_reference,
                "old_status": old_status,
                "new_status": dispute.status,
                "verified_value": dispute.verified_value,
            },
        )
    else:
        log_activity(
            db,
            user.id,
            "DISPUTE_REVIEWED",
            f"DSP-{dispute.id:04d}",
            {
                "dispute_id": dispute.id,
                "customer_reference": dispute.customer_reference,
                "status": dispute.status,
                "has_notes": bool(dispute.review_notes),
            },
        )

    return _to_dispute_out(dispute)


def get_dispute_summary(db: Session, user: User) -> DisputeSummary:
    """Aggregate dispute metrics across all records accessible to the current user."""
    base_q = select(CustomerDataDispute.status, func.count(CustomerDataDispute.id)).group_by(
        CustomerDataDispute.status
    )
    if user.role != "ADMIN":
        base_q = base_q.where(CustomerDataDispute.user_id == user.id)

    counts = dict(db.execute(base_q).all())
    received = counts.get("Received", 0)
    under_review = counts.get("Under Review", 0)
    resolved = counts.get("Resolved", 0)
    rejected = counts.get("Rejected", 0)
    total = sum(counts.values())

    return DisputeSummary(
        total=total,
        received=received,
        under_review=under_review,
        resolved=resolved,
        rejected=rejected,
    )


def get_customer_disputes(
    db: Session,
    user: User,
    customer_reference: str,
) -> CustomerDisputeOverview:
    """Retrieve chronological dispute history and summary for a customer profile."""
    ref = customer_reference.strip()
    q = select(CustomerDataDispute).where(CustomerDataDispute.customer_reference == ref)
    if user.role != "ADMIN":
        q = q.where(CustomerDataDispute.user_id == user.id)
    q = q.order_by(CustomerDataDispute.created_at.desc(), CustomerDataDispute.id.desc())

    rows = db.scalars(q).all()
    disputes = [_to_dispute_out(r) for r in rows]

    total = len(disputes)
    open_count = sum(1 for d in disputes if d.status in ("Received", "Under Review"))
    resolved = sum(1 for d in disputes if d.status == "Resolved")
    rejected = sum(1 for d in disputes if d.status == "Rejected")

    return CustomerDisputeOverview(
        customer_reference=ref,
        total=total,
        open=open_count,
        resolved=resolved,
        rejected=rejected,
        disputes=disputes,
    )
