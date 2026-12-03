"""PostgreSQL-backed rate limiting and defensive HTTP security headers for NextPay API."""
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import get_settings
from app.services.rate_limit_service import enforce_rate_limits


def _bucket_and_limit(request: Request) -> tuple[str, int]:
    settings = get_settings()
    path = request.url.path
    method = request.method.upper()
    if path.startswith("/api/auth/"):
        return "auth", settings.RATE_LIMIT_AUTH_PER_MINUTE
    if method in ("POST", "PUT", "PATCH", "DELETE"):
        return "write", settings.RATE_LIMIT_WRITE_PER_MINUTE
    return "read", settings.RATE_LIMIT_READ_PER_MINUTE


def _apply_security_headers(response) -> None:
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")


class PublicSecurityMiddleware(BaseHTTPMiddleware):
    """Applies PostgreSQL-backed IP rate limiting and defensive HTTP security headers."""

    async def dispatch(self, request: Request, call_next):
        settings = get_settings()
        if settings.RATE_LIMIT_ENABLED and request.url.path.startswith("/api/") and request.method.upper() != "OPTIONS":
            bucket, limit = _bucket_and_limit(request)
            try:
                enforce_rate_limits(request, [("ip", bucket, 60, limit)])
            except HTTPException as exc:
                response = JSONResponse(
                    status_code=exc.status_code,
                    content={"detail": exc.detail},
                    headers=exc.headers or {},
                )
                _apply_security_headers(response)
                return response

        response = await call_next(request)
        _apply_security_headers(response)
        return response
