"""Admin provisioning and user-status management.

Admins are created ONLY by the command-line script (scripts/create_admin.py), which needs direct
database access. There is no HTTP endpoint that creates an Admin or changes a role.
"""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import User
from app.security import hash_password
from app.services.audit_service import log_activity

MIN_PASSWORD = 12


class ProvisioningError(ValueError):
    pass


def provision_admin(db: Session, email: str, password: str | None = None, full_name: str | None = None,
                    promote_existing: bool = False) -> User:
    email = email.strip().lower()
    if "@" not in email:
        raise ProvisioningError("Enter a valid email address.")
    user = db.scalar(select(User).where(User.email == email))
    if user is not None:
        if not promote_existing:
            raise ProvisioningError(f"{email} already exists. Use --promote-existing to make that account an Admin.")
        if user.role == "ADMIN":
            raise ProvisioningError(f"{email} is already an Admin.")
        user.role = "ADMIN"  # password is NOT changed when promoting
        db.commit()
        action = "promoted"
    else:
        if not password or len(password) < MIN_PASSWORD:
            raise ProvisioningError(f"Admin passwords must be at least {MIN_PASSWORD} characters.")
        user = User(email=email, full_name=full_name, password_hash=hash_password(password), role="ADMIN", settings={})
        db.add(user)
        db.commit()
        action = "created"
    log_activity(db, None, "ADMIN_PROVISIONED", user.id, {"admin_user_id": user.id, "action": action, "via": "cli"})
    return user


def set_user_active(db: Session, admin: User, target_id: int, active: bool) -> User:
    target = db.get(User, target_id)
    if target is None:
        raise LookupError("User not found.")
    if target.id == admin.id and not active:
        raise ProvisioningError("You cannot deactivate your own account.")
    if not active and target.role == "ADMIN":
        admins = db.scalar(select(func.count()).select_from(User).where(User.role == "ADMIN", User.is_active.is_(True)))
        if admins <= 1:
            raise ProvisioningError("You cannot deactivate the last active Admin.")
    target.is_active = active
    db.commit()
    log_activity(db, admin.id, "ADMIN_USER_ACTIVATED" if active else "ADMIN_USER_DEACTIVATED", target.id,
                 {"target_user_id": target.id})
    return target
