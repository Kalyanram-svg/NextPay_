import ipaddress
import secrets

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

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(body: RegisterRequest, db: Session = Depends(get_db)):
    if not get_settings().PUBLIC_REGISTRATION_ENABLED:
        raise HTTPException(status_code=404, detail="Public registration is disabled.")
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
    """Disabled in public workspace mode (kept gated behind DEMO_MODE_ENABLED=true)."""
    settings = get_settings()
    if not settings.DEMO_MODE_ENABLED:
        raise HTTPException(status_code=404, detail="Demo mode is disabled.")

    client_host = request.client.host if request.client else ""
    is_loopback = False
    try:
        is_loopback = ipaddress.ip_address(client_host).is_loopback
    except ValueError:
        is_loopback = bool(settings.DEMO_MODE_ALLOW_TEST_CLIENTS and client_host == "testclient")
    if not is_loopback:
        raise HTTPException(status_code=404, detail="Demo mode is available only on this computer.")

    configured_email = (settings.DEMO_USER_EMAIL or "").strip().lower()
    default_email = "nextpay-demo@local.invalid"

    if configured_email:
        user = db.scalar(select(User).where(User.email == configured_email))
        if user is None:
            raise HTTPException(
                status_code=503,
                detail="The configured DEMO_USER_EMAIL does not exist.",
            )
    else:
        user = db.scalar(select(User).where(User.email == default_email))
        if user is None:
            user = User(
                email=default_email,
                full_name="NextPay Demo User",
                password_hash=hash_password(secrets.token_urlsafe(48)),
                settings={},
                role="USER",
                is_active=True,
            )
            db.add(user)
            try:
                db.commit()
                db.refresh(user)
            except IntegrityError:
                db.rollback()
                user = db.scalar(select(User).where(User.email == default_email))
                if user is None:
                    raise HTTPException(status_code=503, detail="Unable to initialize the local demo account.")

    if user.role != "USER" or not user.is_active:
        raise HTTPException(status_code=403, detail="The configured demo account must be an active USER account.")

    token, expires_in = create_access_token(user.id)
    log_activity(db, user.id, "DEMO_SESSION_STARTED", user.id, {"mode": "local_demo"})
    return TokenResponse(access_token=token, expires_in=expires_in)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@router.post("/logout", status_code=204)
def logout(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    log_activity(db, user.id, "LOGOUT")


@router.post("/change-password", status_code=204)
def change_password(body: PasswordChange, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    user.password_hash = hash_password(body.new_password)
    db.commit()
    log_activity(db, user.id, "PASSWORD_CHANGED")
