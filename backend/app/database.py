"""SQLAlchemy engine and session management (PostgreSQL and MySQL/TiDB Cloud)."""
from __future__ import annotations

import ssl
from pathlib import Path

import certifi
from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import BACKEND_DIR, Settings, get_settings

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def is_mysql_url(database_url: str) -> bool:
    return make_url(database_url).get_backend_name() == "mysql"


def build_mysql_ssl_context(settings: Settings, database_url: str) -> ssl.SSLContext | None:
    """Build an SSLContext for TiDB Cloud / MySQL TLS connections without requiring local files."""
    if not is_mysql_url(database_url) or not settings.DB_SSL_VERIFY:
        return None

    url = make_url(database_url)
    host = (url.host or "").lower()

    pem_raw = (settings.DB_SSL_CA_PEM or "").strip()
    if pem_raw:
        pem = pem_raw.replace("\\n", "\n")
        ctx = ssl.create_default_context(cadata=pem)
    elif settings.DB_SSL_CA:
        ca_path = settings.resolve(settings.DB_SSL_CA)
        if not ca_path.exists():
            raise FileNotFoundError(f"Configured DB_SSL_CA file not found: {ca_path}")
        ctx = ssl.create_default_context(cafile=str(ca_path))
    elif (BACKEND_DIR / "certs" / "ca.pem").exists() and host not in _LOCAL_HOSTS:
        ctx = ssl.create_default_context(cafile=str(BACKEND_DIR / "certs" / "ca.pem"))
    elif host not in _LOCAL_HOSTS:
        ctx = ssl.create_default_context(cafile=certifi.where())
    else:
        return None

    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx


def build_engine_kwargs(database_url: str, settings: Settings | None = None) -> dict:
    """Construct dialect-appropriate SQLAlchemy create_engine keyword arguments."""
    cfg = settings or get_settings()
    kwargs: dict = {
        "pool_pre_ping": True,
        "pool_size": 3,
        "max_overflow": 2,
        "future": True,
    }
    if is_mysql_url(database_url):
        kwargs["pool_recycle"] = cfg.DB_POOL_RECYCLE
        connect_args: dict = {
            "connect_timeout": cfg.DB_CONNECT_TIMEOUT,
            "charset": "utf8mb4",
        }
        ssl_ctx = build_mysql_ssl_context(cfg, database_url)
        if ssl_ctx is not None:
            connect_args["ssl"] = ssl_ctx
        kwargs["connect_args"] = connect_args
    return kwargs


def create_configured_engine(database_url: str | None = None, settings: Settings | None = None):
    cfg = settings or get_settings()
    url = database_url or cfg.DATABASE_URL
    eng = create_engine(url, **build_engine_kwargs(url, cfg))
    if is_mysql_url(url):
        @event.listens_for(eng, "connect")
        def _set_mysql_session_utc(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            try:
                cursor.execute("SET time_zone = '+00:00'")
            finally:
                cursor.close()
    return eng


engine = create_configured_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    """FastAPI dependency: one session per request, always closed."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
