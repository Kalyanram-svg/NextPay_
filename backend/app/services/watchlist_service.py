"""Customer Watchlist (NextPay): shared public workspace bookmarks of customer references."""
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Prediction, WatchlistEntry
from app.services.financial_service import utilisation


def latest_for(db: Session, reference: str) -> Prediction | None:
    return db.scalar(
        select(Prediction)
        .where(Prediction.customer_reference == reference)
        .order_by(Prediction.created_at.desc(), Prediction.id.desc())
        .limit(1)
    )


def is_watched(db: Session, reference: str) -> WatchlistEntry | None:
    return db.scalar(
        select(WatchlistEntry)
        .where(WatchlistEntry.customer_reference == reference)
        .order_by(WatchlistEntry.created_at.desc(), WatchlistEntry.id.desc())
        .limit(1)
    )


def add(db: Session, user_id: int, reference: str) -> tuple[WatchlistEntry, bool]:
    """Returns (entry, created). Adding twice never creates a duplicate."""
    existing = is_watched(db, reference)
    if existing:
        return existing, False
    entry = WatchlistEntry(user_id=user_id, customer_reference=reference)
    db.add(entry)
    try:
        db.commit()
    except IntegrityError:  # concurrent double-click: the unique constraint wins
        db.rollback()
        return is_watched(db, reference), False
    db.refresh(entry)
    return entry, True


def remove(db: Session, reference: str) -> bool:
    entries = db.scalars(
        select(WatchlistEntry).where(WatchlistEntry.customer_reference == reference)
    ).all()
    if not entries:
        return False
    for entry in entries:
        db.delete(entry)
    db.commit()
    return True


def listing(db: Session) -> list[dict]:
    entries = db.scalars(
        select(WatchlistEntry).order_by(WatchlistEntry.created_at.desc(), WatchlistEntry.id.desc())
    ).all()
    seen: set[str] = set()
    out = []
    for e in entries:
        if e.customer_reference in seen:
            continue
        seen.add(e.customer_reference)
        p = latest_for(db, e.customer_reference)
        u = utilisation(p.original_input_data) if p else None
        out.append({
            "customer_reference": e.customer_reference,
            "watchlisted_at": e.created_at,
            "latest_prediction_id": p.id if p else None,
            "latest_prediction_at": p.created_at if p else None,
            "default_probability": p.default_probability if p else None,
            "risk_category": p.risk_category if p else None,
            "utilisation_pct": u["utilisation_pct"] if u else None,
        })
    return out
