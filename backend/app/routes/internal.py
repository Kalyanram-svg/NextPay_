"""Authenticated internal maintenance endpoints invoked by Vercel Cron."""
import hmac
import os

from fastapi import APIRouter, Header, HTTPException

from app.config import get_settings
from app.services.demo_cleanup_service import cleanup_demo_workspaces

router = APIRouter(prefix="/api/internal", tags=["internal"])


@router.get("/cron/demo-cleanup")
def demo_cleanup(authorization: str | None = Header(default=None)):
    secret = get_settings().CRON_SECRET
    normalized = secret.strip().lower()
    forbidden = ["replace", "placeholder", "change-me", "example-secret"]
    if os.getenv("VERCEL") == "1":
        forbidden.extend(("test-", "local-", "development", "dev-"))
    if (len(secret) < 32 or len(set(secret)) < 16
            or any(word in normalized for word in forbidden)):
        raise HTTPException(status_code=503, detail="Cron authentication is not configured.")
    supplied = ""
    if authorization:
        scheme, separator, token = authorization.partition(" ")
        if separator and scheme.lower() == "bearer":
            supplied = token.strip()
    try:
        valid = bool(supplied) and hmac.compare_digest(supplied, secret)
    except TypeError:
        valid = False
    if not valid:
        raise HTTPException(status_code=401, detail="Invalid cron credentials.")

    settings = get_settings()
    result = cleanup_demo_workspaces(
        retention_days=settings.DEMO_RETENTION_DAYS,
        batch_size=settings.DEMO_CLEANUP_BATCH_SIZE,
        max_batches=settings.DEMO_CLEANUP_MAX_BATCHES,
    )
    return {"status": "completed", "cleanup": result}
