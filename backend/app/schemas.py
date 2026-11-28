"""Pydantic request/response schemas."""
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, computed_field, EmailStr, Field, field_validator, model_validator

from app.ml.feature_engineering import ALLOWED_VALUES


# ---------------- auth ----------------
class RegisterRequest(BaseModel):
    """Public registration always creates a USER. Unknown fields such as "role" are ignored."""
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str | None = Field(default=None, max_length=120)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: str
    full_name: str | None
    role: str = "USER"
    created_at: datetime


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)


# ---------------- customer input ----------------
class CustomerInput(BaseModel):
    """The 23 original dataset inputs. Integer types match the dataset (int64)."""
    customer_reference: str | None = Field(default=None, max_length=64, pattern=r"^[A-Za-z0-9_\-\.]*$")
    LIMIT_BAL: int = Field(ge=1, le=10_000_000)
    SEX: int
    EDUCATION: int
    MARRIAGE: int
    AGE: int = Field(ge=18, le=100)
    PAY_0: int
    PAY_2: int
    PAY_3: int
    PAY_4: int
    PAY_5: int
    PAY_6: int
    BILL_AMT1: int = Field(ge=-10_000_000, le=10_000_000)
    BILL_AMT2: int = Field(ge=-10_000_000, le=10_000_000)
    BILL_AMT3: int = Field(ge=-10_000_000, le=10_000_000)
    BILL_AMT4: int = Field(ge=-10_000_000, le=10_000_000)
    BILL_AMT5: int = Field(ge=-10_000_000, le=10_000_000)
    BILL_AMT6: int = Field(ge=-10_000_000, le=10_000_000)
    PAY_AMT1: int = Field(ge=0, le=10_000_000)
    PAY_AMT2: int = Field(ge=0, le=10_000_000)
    PAY_AMT3: int = Field(ge=0, le=10_000_000)
    PAY_AMT4: int = Field(ge=0, le=10_000_000)
    PAY_AMT5: int = Field(ge=0, le=10_000_000)
    PAY_AMT6: int = Field(ge=0, le=10_000_000)

    @model_validator(mode="after")
    def check_categories(self):
        for col, allowed in ALLOWED_VALUES.items():
            value = getattr(self, col)
            if value not in allowed:
                raise ValueError(f"{col} must be one of {sorted(allowed)} (got {value}).")
        return self


class PredictionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    customer_reference: str
    original_input_data: dict
    engineered_features: dict
    explanation: dict | None
    default_probability: float
    predicted_class: int
    risk_category: str
    threshold_used: float
    model_version_id: int
    model_name: str | None = None
    model_version_label: str | None = None
    bulk_upload_id: int | None
    created_at: datetime


class PredictionSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    customer_reference: str
    default_probability: float
    predicted_class: int
    risk_category: str
    threshold_used: float
    bulk_upload_id: int | None
    created_at: datetime
    reference_record_count: int | None = None  # v1.2: filled when latest_only=true


class PredictionPage(BaseModel):
    items: list[PredictionSummary]
    total: int
    page: int
    page_size: int


class BulkUploadOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    file_name: str
    total_records: int
    valid_records: int
    invalid_records: int
    default_count: int
    non_default_count: int
    processing_status: str
    created_at: datetime
    processing_ms: int | None = None  # None for uploads made before durations were recorded

    @computed_field
    @property
    def success_rate(self) -> float | None:
        return self.valid_records / self.total_records if self.total_records else None

    @computed_field
    @property
    def failure_rate(self) -> float | None:
        return self.invalid_records / self.total_records if self.total_records else None


class BulkUploadDetail(BulkUploadOut):
    error_rows: list[Any]
    risk_distribution: dict[str, int] = {}


# ---------------- settings ----------------
class RiskBands(BaseModel):
    low_max: float = Field(gt=0, lt=1)
    medium_max: float = Field(gt=0, lt=1)

    @model_validator(mode="after")
    def ordered(self):
        if not self.low_max < self.medium_max:
            raise ValueError("Low-risk upper bound must be below the medium-risk upper bound.")
        return self


class ThresholdUpdate(BaseModel):
    """Changing the decision threshold requires an explicit acknowledgement.
    threshold=None restores the model's saved threshold."""
    threshold: float | None = Field(default=None, gt=0, lt=1)
    acknowledge: bool

    @field_validator("acknowledge")
    @classmethod
    def must_acknowledge(cls, v):
        if not v:
            raise ValueError("You must acknowledge that changing the threshold changes predicted classes.")
        return v


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    activity_type: str
    reference_id: str | None
    entity_type: str | None = None
    status: str = "SUCCESS"
    meta: dict = Field(serialization_alias="metadata")
    created_at: datetime


# ---------------- disputes ----------------
SUPPORTED_DISPUTE_FIELDS: tuple[str, ...] = (
    "LIMIT_BAL",
    "PAY_0",
    "PAY_2",
    "PAY_3",
    "PAY_4",
    "PAY_5",
    "PAY_6",
    "BILL_AMT1",
    "BILL_AMT2",
    "BILL_AMT3",
    "BILL_AMT4",
    "BILL_AMT5",
    "BILL_AMT6",
    "PAY_AMT1",
    "PAY_AMT2",
    "PAY_AMT3",
    "PAY_AMT4",
    "PAY_AMT5",
    "PAY_AMT6",
)

DISPUTE_CATEGORIES: tuple[str, ...] = (
    "Incorrect Bill Amount",
    "Incorrect Payment Amount",
    "Incorrect Repayment Status",
    "Incorrect Credit Limit",
    "Other Financial Data Discrepancy",
)

DISPUTE_STATUSES: tuple[str, ...] = (
    "Received",
    "Under Review",
    "Resolved",
    "Rejected",
)


class DisputeCreate(BaseModel):
    customer_reference: str = Field(min_length=1, max_length=64)
    prediction_id: int | None = None
    disputed_field: str
    reported_value: float
    dispute_category: str
    description: str = Field(min_length=3, max_length=1000)

    @field_validator("disputed_field")
    @classmethod
    def validate_field(cls, v: str) -> str:
        field = v.strip().upper()
        if field not in SUPPORTED_DISPUTE_FIELDS:
            raise ValueError(f"Field '{v}' is not supported. Supported fields: {', '.join(SUPPORTED_DISPUTE_FIELDS)}")
        return field

    @field_validator("dispute_category")
    @classmethod
    def validate_category(cls, v: str) -> str:
        cat = v.strip()
        if cat not in DISPUTE_CATEGORIES:
            raise ValueError(f"Invalid category '{v}'. Allowed categories: {', '.join(DISPUTE_CATEGORIES)}")
        return cat


class DisputeUpdate(BaseModel):
    status: str | None = None
    review_notes: str | None = Field(default=None, max_length=2000)
    verified_value: float | None = None

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str | None) -> str | None:
        if v is not None and v not in DISPUTE_STATUSES:
            raise ValueError(f"Invalid status '{v}'. Allowed statuses: {', '.join(DISPUTE_STATUSES)}")
        return v


class DisputeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    user_id: int
    prediction_id: int | None
    customer_reference: str
    disputed_field: str
    original_value: float
    reported_value: float
    dispute_category: str
    description: str
    status: str
    review_notes: str | None = None
    verified_value: float | None = None
    reviewed_by: int | None = None
    reviewer_email: str | None = None
    reviewer_name: str | None = None
    resolved_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    @computed_field
    @property
    def dispute_reference(self) -> str:
        return f"DSP-{self.id:04d}"


class DisputeSummary(BaseModel):
    total: int
    received: int
    under_review: int
    resolved: int
    rejected: int


class DisputePage(BaseModel):
    items: list[DisputeOut]
    total: int
    page: int
    page_size: int


class CustomerDisputeOverview(BaseModel):
    customer_reference: str
    total: int
    open: int
    resolved: int
    rejected: int
    disputes: list[DisputeOut]

