"""Database-backed fixed-window rate limits with pseudonymous IP buckets (TiDB/MySQL and PostgreSQL)."""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import logging
import math
import os
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request
from sqlalchemy import select
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import SessionLocal
from app.models import RateLimit

logger = logging.getLogger(__name__)


def client_ip(request: Request) -> str:
    """Return a normalized address, trusting proxy headers only in configured environments."""
    settings = get_settings()
    raw = None
    if os.getenv("VERCEL") == "1":
        # Vercel documents this platform-supplied header as the client address.
        raw = request.headers.get("x-vercel-forwarded-for")
    elif settings.TRUST_PROXY_HEADERS:
        raw = request.headers.get("x-forwarded-for")
    else:
        raw = request.client.host if request.client else None

    if not raw:
        return "unknown"
    candidate = raw.split(",", 1)[0].strip()
    try:
        address = ipaddress.ip_address(candidate)
    except ValueError:
        return "unknown"
    if isinstance(address, ipaddress.IPv6Address):
        return str(ipaddress.ip_network(f"{address}/64", strict=False))
    return str(address)


def _ip_bucket(address: str) -> str:
    secret = get_settings().RATE_LIMIT_HASH_SECRET
    normalized = secret.strip().lower()
    forbidden = ["replace", "placeholder", "change-me", "example-secret"]
    if os.getenv("VERCEL") == "1":
        forbidden.extend(("test-", "local-", "development", "dev-"))
    placeholder = any(word in normalized for word in forbidden)
    if len(secret) < 32 or len(set(secret)) < 16 or placeholder:
        raise RuntimeError("RATE_LIMIT_HASH_SECRET must be a strong, non-placeholder secret.")
    digest = hmac.new(secret.encode("utf-8"), address.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"ip:{digest}"


def _window(now: datetime, seconds: int) -> tuple[datetime, datetime]:
    start_epoch = int(now.timestamp()) // seconds * seconds
    start = datetime.fromtimestamp(start_epoch, timezone.utc)
    return start, start + timedelta(seconds=seconds)


def enforce_rate_limits(
    request: Request,
    limits: list[tuple[str, str, int, int]],
    db: Session | None = None,
) -> None:
    """Increment each independent bucket atomically; rejected increments are committed too.

    Each tuple is (scope, identifier, window_seconds, maximum). Every bucket has its own
    short transaction so a rejected request still consumes quota across serverless instances.
    """
    settings = get_settings()
    if not settings.RATE_LIMIT_ENABLED:
        return

    now = datetime.now(timezone.utc)
    address = client_ip(request)
    retry_after = 0
    try:
        if db is not None and (db.new or db.dirty or db.deleted):
            raise RuntimeError("Rate limits must be committed before request business changes.")
        for scope, identifier, seconds, maximum in limits:
            if maximum <= 0:
                continue
            if scope == "ip":
                bucket = f"{identifier}:{_ip_bucket(address)}:{seconds}"
            else:
                bucket = f"{identifier}:{scope}:{seconds}"
            start, end = _window(now, seconds)
            expires_at = end + timedelta(days=2)

            def _increment(session: Session) -> int:
                dialect = session.get_bind().dialect.name
                if dialect == "mysql":
                    stmt = mysql_insert(RateLimit).values(
                        bucket_key=bucket,
                        window_start=start,
                        request_count=1,
                        expires_at=expires_at,
                    ).on_duplicate_key_update(
                        request_count=RateLimit.request_count + 1,
                        expires_at=expires_at,
                    )
                    session.execute(stmt)
                    return int(
                        session.scalar(
                            select(RateLimit.request_count).where(
                                RateLimit.bucket_key == bucket,
                                RateLimit.window_start == start,
                            )
                        )
                    )
                stmt = pg_insert(RateLimit).values(
                    bucket_key=bucket,
                    window_start=start,
                    request_count=1,
                    expires_at=expires_at,
                ).on_conflict_do_update(
                    index_elements=[RateLimit.bucket_key, RateLimit.window_start],
                    set_={
                        "request_count": RateLimit.request_count + 1,
                        "expires_at": expires_at,
                    },
                ).returning(RateLimit.request_count)
                return int(session.execute(stmt).scalar_one())

            if db is None:
                with SessionLocal.begin() as counter_db:
                    count = _increment(counter_db)
            else:
                count = _increment(db)
                db.commit()
            if count > maximum:
                retry_after = max(retry_after, math.ceil((end - now).total_seconds()))
    except Exception as exc:
        if db is not None:
            db.rollback()
        logger.error("Rate-limit counter operation failed: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Rate limiting is temporarily unavailable.") from exc

    if retry_after:
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded. Please retry after the current time window.",
            headers={"Retry-After": str(retry_after)},
        )
