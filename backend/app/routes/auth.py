import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.dependencies import get_current_user
from app.models import User
from app.schemas import LoginRequest, PasswordChange, RegisterRequest, TokenResponse, UserOut
from app.security import create_access_token, hash_password, verify_password
from app.services.audit_service import log_activity
from app.services.rate_limit_service import enforce_rate_limits

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(body: RegisterRequest, db: Session = Depends(get_db)):
    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    user = User(email=email, full_name=body.full_name, password_hash=hash_password(body.password), settings={}, role="USER")  # never ADMIN from public registration
    db.add(user)
    db.commit()
    log_activity(db, user.id, "USER_REGISTERED", user.id)
    return user


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        if user is not None:
            log_activity(db, user.id, "LOGIN_FAILED")
        raise HTTPException(status_code=401, detail="Incorrect email or password.")
    token, expires_in = create_access_token(user.id)
    log_activity(db, user.id, "LOGIN")
    return TokenResponse(access_token=token, expires_in=expires_in)


@router.post("/demo-session", response_model=TokenResponse)
def create_demo_session(request: Request, db: Session = Depends(get_db)):
    """Create a fresh, isolated USER workspace for one browser session."""
    settings = get_settings()
    if not settings.DEMO_MODE_ENABLED:
        raise HTTPException(status_code=404, detail="Demo mode is disabled.")
    enforce_rate_limits(request, [
        ("ip", "demo", 60, settings.DEMO_SESSION_PER_IP_PER_MINUTE),
        ("ip", "demo", 3600, settings.DEMO_SESSION_PER_IP_PER_HOUR),
    ], db=db)

    # Every call creates a new unpredictable identity; neither configured nor legacy demo
    # accounts are consulted or reused.
    user = None
    for _ in range(3):
        visitor_id = secrets.token_hex(32)
        user = User(
            email=f"visitor-{visitor_id}@demo.nextpay.invalid",
            full_name=f"Demo Visitor {visitor_id[:8]}",
            password_hash=hash_password(secrets.token_urlsafe(48)),
            settings={},
            role="USER",
            is_active=True,
            is_demo=True,
            last_activity_at=datetime.now(timezone.utc),
        )
        db.add(user)
        try:
            db.commit()
            db.refresh(user)
            break
        except IntegrityError:
            db.rollback()
            user = None
    if user is None:
        raise HTTPException(status_code=503, detail="Unable to create an isolated demo workspace.")

    token, expires_in = create_access_token(user.id)
    log_activity(db, user.id, "DEMO_SESSION_STARTED", user.id, {"mode": "isolated_demo"})
    return TokenResponse(access_token=token, expires_in=expires_in)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@router.post("/logout", status_code=204)
def logout(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    # JWTs are stateless: the client discards the token. We record the event.
    log_activity(db, user.id, "LOGOUT")


@router.post("/change-password", status_code=204)
def change_password(body: PasswordChange, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    user.password_hash = hash_password(body.new_password)
    db.commit()
    log_activity(db, user.id, "PASSWORD_CHANGED")
