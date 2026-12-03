"""Bounded cleanup for expired rate-limit buckets and legacy inactive demo workspaces."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select, tuple_

from app.database import SessionLocal
from app.models import (
    AnomalyReview,
    AuditLog,
    BulkUpload,
    CustomerDataDispute,
    Prediction,
    PredictionOutcome,
    RateLimit,
    User,
    WatchlistEntry,
)
from app.services.workspace_service import PUBLIC_WORKSPACE_EMAIL


def _eligible(cutoff: datetime):
    return (
        User.is_demo.is_(True),
        User.role == "USER",
        User.email != PUBLIC_WORKSPACE_EMAIL,
        User.email.like("visitor-%@demo.nextpay.invalid"),
        User.last_activity_at.is_not(None),
        User.last_activity_at < cutoff,
    )


def cleanup_demo_workspaces(
    *,
    dry_run: bool = False,
    retention_days: int = 30,
    batch_size: int = 100,
    max_batches: int = 10,
    now: datetime | None = None,
) -> dict:
    if retention_days < 1 or batch_size < 1 or batch_size > 500 or max_batches < 1 or max_batches > 100:
        raise ValueError("retention_days must be positive; batch_size must be 1-500 and max_batches 1-100.")
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=retention_days)
    totals = {
        "dry_run": dry_run,
        "retention_days": retention_days,
        "batches": 0,
        "eligible_users": 0,
        "users_deleted": 0,
        "records_deleted": {},
        "rate_limits_pruned": 0,
    }

    for _ in range(max_batches):
        with SessionLocal.begin() as db:
            ids = list(db.scalars(
                select(User.id)
                .where(*_eligible(cutoff))
                .order_by(User.id)
                .limit(batch_size)
                .with_for_update(skip_locked=True)
            ).all())
            if not ids:
                break
            totals["batches"] += 1
            totals["eligible_users"] += len(ids)
            if dry_run:
                break

            for user_id in ids:
                # Re-read and re-check eligibility under the row lock immediately before delete.
                user = db.scalar(
                    select(User).where(User.id == user_id, *_eligible(cutoff)).with_for_update()
                )
                if user is None:
                    continue

                prediction_ids = select(Prediction.id).where(Prediction.user_id == user_id)
                deletions = (
                    ("prediction_outcomes", delete(PredictionOutcome).where(
                        PredictionOutcome.prediction_id.in_(prediction_ids))),
                    ("anomaly_reviews", delete(AnomalyReview).where(
                        (AnomalyReview.user_id == user_id)
                        | AnomalyReview.prediction_id.in_(prediction_ids))),
                    ("customer_data_disputes", delete(CustomerDataDispute).where(
                        (CustomerDataDispute.user_id == user_id)
                        | CustomerDataDispute.prediction_id.in_(prediction_ids))),
                    ("watchlist_entries", delete(WatchlistEntry).where(WatchlistEntry.user_id == user_id)),
                    ("audit_logs", delete(AuditLog).where(AuditLog.user_id == user_id)),
                    ("predictions", delete(Prediction).where(Prediction.user_id == user_id)),
                    ("bulk_uploads", delete(BulkUpload).where(BulkUpload.user_id == user_id)),
                )
                for table, statement in deletions:
                    count = db.execute(statement).rowcount or 0
                    totals["records_deleted"][table] = totals["records_deleted"].get(table, 0) + count

                # Remaining references to this user use ON DELETE SET NULL by schema design.
                db.delete(user)
                totals["users_deleted"] += 1

            # Prune a bounded number of expired rate-limit buckets in the same committed batch.
            expired = select(RateLimit.bucket_key, RateLimit.window_start).where(
                RateLimit.expires_at < now
            ).order_by(RateLimit.expires_at).limit(batch_size).with_for_update(skip_locked=True)
            pruned = db.execute(delete(RateLimit).where(
                tuple_(RateLimit.bucket_key, RateLimit.window_start).in_(expired)
            )).rowcount or 0
            totals["rate_limits_pruned"] += pruned

    # Even when no eligible user is found, make one bounded pass at expired bucket pruning.
    if totals["batches"] == 0 and not dry_run:
        with SessionLocal.begin() as db:
            expired = select(RateLimit.bucket_key, RateLimit.window_start).where(
                RateLimit.expires_at < now
            ).order_by(RateLimit.expires_at).limit(batch_size).with_for_update(skip_locked=True)
            totals["rate_limits_pruned"] = db.execute(delete(RateLimit).where(
                tuple_(RateLimit.bucket_key, RateLimit.window_start).in_(expired)
            )).rowcount or 0

    return totals
