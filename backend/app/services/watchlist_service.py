"""Customer Watchlist (NextPay): per-user bookmarks of customer references."""
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Prediction, WatchlistEntry
from app.services.financial_service import utilisation


def latest_for(db: Session, user_id: int, reference: str) -> Prediction | None:
    return db.scalar(select(Prediction).where(Prediction.user_id == user_id, Prediction.customer_reference == reference)
                     .order_by(Prediction.created_at.desc(), Prediction.id.desc()).limit(1))


def is_watched(db: Session, user_id: int, reference: str) -> WatchlistEntry | None:
    return db.scalar(select(WatchlistEntry).where(WatchlistEntry.user_id == user_id,
                                                  WatchlistEntry.customer_reference == reference))


def add(db: Session, user_id: int, reference: str) -> tuple[WatchlistEntry, bool]:
    """Returns (entry, created). Adding twice never creates a duplicate."""
    existing = is_watched(db, user_id, reference)
    if existing:
        return existing, False
    entry = WatchlistEntry(user_id=user_id, customer_reference=reference)
    db.add(entry)
    try:
        db.commit()
    except IntegrityError:  # concurrent double-click: the unique constraint wins
        db.rollback()
        return is_watched(db, user_id, reference), False
    db.refresh(entry)
    return entry, True


def remove(db: Session, user_id: int, reference: str) -> bool:
    entry = is_watched(db, user_id, reference)
    if not entry:
        return False
    db.delete(entry)
    db.commit()
    return True


def listing(db: Session, user_id: int) -> list[dict]:
    entries = db.scalars(select(WatchlistEntry).where(WatchlistEntry.user_id == user_id)
                         .order_by(WatchlistEntry.created_at.desc(), WatchlistEntry.id.desc())).all()
    out = []
    for e in entries:
        p = latest_for(db, user_id, e.customer_reference)
        u = utilisation(p.original_input_data) if p else None
        out.append({"customer_reference": e.customer_reference, "watchlisted_at": e.created_at,
                    "latest_prediction_id": p.id if p else None, "latest_prediction_at": p.created_at if p else None,
                    "default_probability": p.default_probability if p else None,
                    "risk_category": p.risk_category if p else None,
                    "utilisation_pct": u["utilisation_pct"] if u else None})
    return out
