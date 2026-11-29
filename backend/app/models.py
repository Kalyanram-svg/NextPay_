"""Database tables (SQLAlchemy ORM).

The five tables from the specification, plus three small, documented additions:
  * users.settings            - per-user risk bands / optional threshold override (JSONB)
  * predictions.bulk_upload_id - links bulk-generated predictions to their upload
  * bulk_uploads.error_rows   - invalid rows with error messages, for re-download
"""
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean, CheckConstraint, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow():
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('ADMIN','USER')", name="ck_users_role"),
        Index("ix_users_is_demo_last_activity_at", "is_demo", "last_activity_at"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    full_name: Mapped[str | None] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    role: Mapped[str] = mapped_column(String(10), default="USER", server_default="USER", nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    last_activity_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    settings: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class RateLimit(Base):
    __tablename__ = "rate_limits"
    bucket_key: Mapped[str] = mapped_column(String(128), primary_key=True)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    request_count: Mapped[int] = mapped_column(Integer, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)


class ModelVersion(Base):
    __tablename__ = "model_versions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    model_name: Mapped[str] = mapped_column(String(120), nullable=False)
    model_version: Mapped[str] = mapped_column(String(40), nullable=False)
    artifact_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    artifact_checksum: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    threshold: Mapped[float] = mapped_column(Float, nullable=False)
    meta: Mapped[dict] = mapped_column("metadata", JSONB, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    sklearn_version: Mapped[str | None] = mapped_column(String(20))
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_verification_status: Mapped[str | None] = mapped_column(String(20))


class BulkUpload(Base):
    __tablename__ = "bulk_uploads"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    total_records: Mapped[int] = mapped_column(Integer, default=0)
    valid_records: Mapped[int] = mapped_column(Integer, default=0)
    invalid_records: Mapped[int] = mapped_column(Integer, default=0)
    default_count: Mapped[int] = mapped_column(Integer, default=0)
    non_default_count: Mapped[int] = mapped_column(Integer, default=0)
    processing_status: Mapped[str] = mapped_column(String(20), default="processing")
    error_rows: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    processing_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Prediction(Base):
    __tablename__ = "predictions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    customer_reference: Mapped[str] = mapped_column(String(64), nullable=False)
    original_input_data: Mapped[dict] = mapped_column(JSONB, nullable=False)
    engineered_features: Mapped[dict] = mapped_column(JSONB, nullable=False)
    explanation: Mapped[dict | None] = mapped_column(JSONB)
    default_probability: Mapped[float] = mapped_column(Float, nullable=False)
    predicted_class: Mapped[int] = mapped_column(Integer, nullable=False)
    risk_category: Mapped[str] = mapped_column(String(10), nullable=False)
    threshold_used: Mapped[float] = mapped_column(Float, nullable=False)
    model_version_id: Mapped[int] = mapped_column(ForeignKey("model_versions.id"), nullable=False)
    bulk_upload_id: Mapped[int | None] = mapped_column(
        ForeignKey("bulk_uploads.id", ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    model_version = relationship("ModelVersion", lazy="joined")

    __table_args__ = (
        Index("ix_predictions_user_created", "user_id", "created_at"),
        Index("ix_predictions_user_risk", "user_id", "risk_category"),
        Index("ix_predictions_user_ref", "user_id", "customer_reference"),
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (CheckConstraint("status IN ('SUCCESS','FAILURE')", name="ck_audit_logs_status"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    activity_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    reference_id: Mapped[str | None] = mapped_column(String(64))
    entity_type: Mapped[str | None] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(10), default="SUCCESS", server_default="SUCCESS", nullable=False)
    meta: Mapped[dict] = mapped_column("metadata", JSONB, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )


class PredictionOutcome(Base):
    """v1.2: the actual outcome recorded by a user for one prediction record.
    Separate table, so the stored prediction (probability, class, risk) is never overwritten."""
    __tablename__ = "prediction_outcomes"
    __table_args__ = (
        CheckConstraint("outcome IN ('PENDING','DEFAULTED','PAID')", name="ck_prediction_outcomes_outcome"),
        UniqueConstraint("prediction_id", name="uq_prediction_outcomes_prediction_id"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    prediction_id: Mapped[int] = mapped_column(
        ForeignKey("predictions.id", ondelete="CASCADE"), nullable=False, index=True)
    outcome: Mapped[str] = mapped_column(String(10), nullable=False, default="PENDING")
    note: Mapped[str | None] = mapped_column(String(200))
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class WatchlistEntry(Base):
    """NextPay: a customer reference bookmarked by a user. One row per (user, customer)."""
    __tablename__ = "watchlist_entries"
    __table_args__ = (UniqueConstraint("user_id", "customer_reference", name="uq_watchlist_user_customer"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    customer_reference: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AnomalyReview(Base):
    """NextPay: a user's review status for one anomaly flag on one prediction record."""
    __tablename__ = "anomaly_reviews"
    __table_args__ = (UniqueConstraint("user_id", "prediction_id", "anomaly_key", name="uq_anomaly_review"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    prediction_id: Mapped[int] = mapped_column(ForeignKey("predictions.id", ondelete="CASCADE"), nullable=False)
    anomaly_key: Mapped[str] = mapped_column(String(60), nullable=False)
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CustomerDataDispute(Base):
    """NextPay: customer financial data dispute record managed by Customer Credit Data Dispute Officers."""
    __tablename__ = "customer_data_disputes"
    __table_args__ = (
        CheckConstraint(
            "status IN ('Received', 'Under Review', 'Resolved', 'Rejected')",
            name="ck_customer_data_disputes_status",
        ),
        CheckConstraint(
            "dispute_category IN ('Incorrect Bill Amount', 'Incorrect Payment Amount', 'Incorrect Repayment Status', 'Incorrect Credit Limit', 'Other Financial Data Discrepancy')",
            name="ck_customer_data_disputes_category",
        ),
        Index("ix_customer_data_disputes_status", "status"),
        Index("ix_customer_data_disputes_cust_ref", "customer_reference"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    prediction_id: Mapped[int | None] = mapped_column(ForeignKey("predictions.id", ondelete="CASCADE"), index=True)
    customer_reference: Mapped[str] = mapped_column(String(64), nullable=False)
    disputed_field: Mapped[str] = mapped_column(String(30), nullable=False)
    original_value: Mapped[float] = mapped_column(Float, nullable=False)
    reported_value: Mapped[float] = mapped_column(Float, nullable=False)
    dispute_category: Mapped[str] = mapped_column(String(60), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="Received", server_default="Received", nullable=False)
    review_notes: Mapped[str | None] = mapped_column(Text)
    verified_value: Mapped[float | None] = mapped_column(Float)
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    user = relationship("User", foreign_keys=[user_id], lazy="joined")
    reviewer = relationship("User", foreign_keys=[reviewed_by], lazy="joined")
    prediction = relationship("Prediction", foreign_keys=[prediction_id], lazy="joined")

