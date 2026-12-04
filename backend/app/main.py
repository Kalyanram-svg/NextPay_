"""NextPay - FastAPI application entry point."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.database import SessionLocal
from app.middleware.rate_limit import PublicSecurityMiddleware
from app.routes import admin, analytics, auth, bulk_prediction, disputes, financial, insights, internal, prediction, reports, system
from app.services.integrity_service import initialize_model

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("creditshield")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Verify the artifact's SHA-256 against EXPECTED_MODEL_SHA256, then load it ONCE.
    # On failure prediction endpoints return 503; nothing is substituted.
    initialize_model(app, SessionLocal)
    yield


app = FastAPI(
    title="NextPay API",
    version=get_settings().APP_VERSION,
    lifespan=lifespan,
    telemetry={"tracing": False, "metrics": False, "logs": False},
)

app.add_middleware(PublicSecurityMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
    expose_headers=["Content-Disposition"],
)


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s", request.url.path)
    return JSONResponse(status_code=500, content={"detail": "An unexpected server error occurred."})


for r in (auth, insights, financial, prediction, bulk_prediction, analytics, reports, system, admin, disputes, internal):
    app.include_router(r.router)

app.include_router(disputes.customer_router)
