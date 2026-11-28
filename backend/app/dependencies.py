"""Shared FastAPI dependencies: DB session, current user, loaded model."""
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.database import get_db
from app.ml.model_loader import LoadedModel
from app.models import User
from app.security import decode_access_token

bearer = HTTPBearer(auto_error=False)


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated or session expired. Please log in again.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if creds is None:
        raise unauthorized
    user_id = decode_access_token(creds.credentials)
    if user_id is None:
        raise unauthorized
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise unauthorized
    return user


def require_admin(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> User:
    """Role check for every Admin endpoint: 401 when not logged in (from get_current_user), 403 for USER.
    The role is read from the database on each request, so a change takes effect immediately."""
    if user.role != "ADMIN":
        from app.services.audit_service import log_activity
        log_activity(db, user.id, "ADMIN_ACCESS_DENIED", user.id, {"reason": "admin role required"})
        raise HTTPException(status_code=403, detail="Administrator access required.")
    return user


def get_model(request: Request) -> LoadedModel:
    """Returns the model loaded at startup, or 503 if it failed to load.

    Prediction endpoints depend on this, so prediction is disabled - never
    substituted - when the artifact is unavailable.
    """
    model: LoadedModel | None = getattr(request.app.state, "model", None)
    if model is None:
        error = getattr(request.app.state, "model_error", "Model is not loaded.")
        raise HTTPException(status_code=503, detail=f"Prediction unavailable: {error}")
    return model
