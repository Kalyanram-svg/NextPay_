"""Shared public workspace identity for NextPay.

Instead of per-visitor accounts or demo sessions, all public dashboard operations
persist into a single shared workspace backed by the configured SQL database.
"""
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import User

PUBLIC_WORKSPACE_EMAIL = "public-workspace@nextpay.local"
LEGACY_DEMO_EMAIL = "nextpay-demo@local.invalid"
# Non-Argon2 sentinel ensures verify_password() always rejects login attempts.
NON_LOGIN_PASSWORD_HASH = "!public-workspace-no-login!"


def get_workspace_user(db: Session) -> User:
    """Return the canonical shared workspace user, creating it idempotently if needed."""
    user = db.scalar(select(User).where(User.email == PUBLIC_WORKSPACE_EMAIL))
    if user is not None:
        return user

    # Preserve custom threshold/band settings if migrating from a prior demo account.
    legacy = db.scalar(select(User).where(User.email == LEGACY_DEMO_EMAIL))
    initial_settings = dict(legacy.settings or {}) if legacy else {}

    user = User(
        email=PUBLIC_WORKSPACE_EMAIL,
        full_name="NextPay Public Workspace",
        password_hash=NON_LOGIN_PASSWORD_HASH,
        role="USER",
        is_active=True,
        settings=initial_settings,
    )
    db.add(user)
    try:
        db.commit()
        db.refresh(user)
        return user
    except IntegrityError:
        db.rollback()
        existing = db.scalar(select(User).where(User.email == PUBLIC_WORKSPACE_EMAIL))
        if existing is None:
            raise
        return existing
