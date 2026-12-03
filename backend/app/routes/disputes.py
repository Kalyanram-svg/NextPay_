"""FastAPI routes for Credit Data Dispute & Correction Tracker (shared public workspace)."""
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_workspace_user_dep
from app.models import User
from app.schemas import (
    CustomerDisputeOverview,
    DISPUTE_CATEGORIES,
    DISPUTE_STATUSES,
    DisputeCreate,
    DisputeOut,
    DisputePage,
    DisputeSummary,
    DisputeUpdate,
    SUPPORTED_DISPUTE_FIELDS,
)
from app.services import dispute_service as svc

router = APIRouter(prefix="/api/disputes", tags=["disputes"])


@router.get("/meta/fields")
def get_dispute_meta():
    """Retrieve supported financial fields, complaint categories, and statuses."""
    return {
        "supported_fields": SUPPORTED_DISPUTE_FIELDS,
        "categories": DISPUTE_CATEGORIES,
        "statuses": DISPUTE_STATUSES,
    }


@router.get("/summary", response_model=DisputeSummary)
def dispute_summary(
    user: User = Depends(get_workspace_user_dep),
    db: Session = Depends(get_db),
):
    """Dashboard KPIs: total, received, under review, resolved, and rejected dispute counts."""
    return svc.get_dispute_summary(db, user)


@router.get("", response_model=DisputePage)
def list_disputes(
    search: str | None = Query(None, max_length=120),
    category: str | None = Query(None, max_length=60),
    status: str | None = Query(None, max_length=20),
    customer_reference: str | None = Query(None, max_length=64),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    user: User = Depends(get_workspace_user_dep),
    db: Session = Depends(get_db),
):
    """Retrieve paginated disputes with optional search and category/status filters."""
    items, total = svc.list_disputes(
        db,
        user,
        search=search,
        category=category,
        status_filter=status,
        customer_reference=customer_reference,
        page=page,
        page_size=page_size,
    )
    return DisputePage(items=items, total=total, page=page, page_size=page_size)


@router.post("", response_model=DisputeOut, status_code=status.HTTP_201_CREATED)
def create_dispute(
    payload: DisputeCreate,
    user: User = Depends(get_workspace_user_dep),
    db: Session = Depends(get_db),
):
    """Raise a new financial data dispute for an existing customer prediction."""
    return svc.create_dispute(db, user, payload)


@router.get("/{dispute_id}", response_model=DisputeOut)
def get_dispute(
    dispute_id: int,
    user: User = Depends(get_workspace_user_dep),
    db: Session = Depends(get_db),
):
    """Retrieve details for a specific dispute record."""
    return svc.get_dispute(db, user, dispute_id)


@router.patch("/{dispute_id}", response_model=DisputeOut)
def update_dispute(
    dispute_id: int,
    payload: DisputeUpdate,
    user: User = Depends(get_workspace_user_dep),
    db: Session = Depends(get_db),
):
    """Update dispute investigation notes, review status, or verified correction value."""
    return svc.update_dispute(db, user, dispute_id, payload)


# Customer profile sub-router for clean REST access to customer disputes
customer_router = APIRouter(prefix="/api/customers", tags=["disputes"])


@customer_router.get("/{customer_reference}/disputes", response_model=CustomerDisputeOverview)
def customer_disputes(
    customer_reference: str,
    user: User = Depends(get_workspace_user_dep),
    db: Session = Depends(get_db),
):
    """Retrieve chronological dispute history and summary for a customer profile."""
    return svc.get_customer_disputes(db, user, customer_reference)
