"""Application configuration loaded from environment variables / .env file."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(BACKEND_DIR / ".env"), extra="ignore")

    APP_NAME: str = "NextPay"
    APP_VERSION: str = "2.0.0"

    DATABASE_URL: str = "postgresql+psycopg://creditshield:creditshield@localhost:5432/creditshield"
    DB_SSL_CA: str | None = None
    DB_SSL_CA_PEM: str | None = None
    DB_SSL_VERIFY: bool = True
    DB_POOL_RECYCLE: int = 300
    DB_CONNECT_TIMEOUT: int = 10
    JWT_SECRET_KEY: str = "change-me-in-.env"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30

    # Public workspace mode: visitor demo sessions and open self-registration are disabled.
    DEMO_MODE_ENABLED: bool = False
    DEMO_USER_EMAIL: str | None = None
    DEMO_MODE_ALLOW_TEST_CLIENTS: bool = False
    PUBLIC_REGISTRATION_ENABLED: bool = False

    MODEL_PATH: str = "artifacts/credit_default_best_model_final.pkl"
    METRICS_PATH: str = "artifacts/model_metrics.json"
    DATASET_PATH: str = "artifacts/default of credit card clients.xls"
    DATASET_SUMMARY_PATH: str = "artifacts/dataset_summary.json"

    # Human-facing model labels (the fitted estimator type is read from the artifact itself).
    MODEL_VERSION: str = "1.0.0"
    # Trusted SHA-256 of the model artifact. The model is loaded only if the file matches.
    EXPECTED_MODEL_SHA256: str = ""

    FRONTEND_URL: str = "http://localhost:5173"
    DEFAULT_ALLOWED_ORIGINS: str = (
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,"
        "https://nextpay-frontend.seelamkalyanram1622.workers.dev"
    )

    DEFAULT_RISK_LOW_MAX: float = 0.30
    DEFAULT_RISK_MEDIUM_MAX: float = 0.60

    BULK_MAX_FILE_MB: float = 4.0
    BULK_MAX_ROWS: int = 5000
    BULK_BATCH_SIZE: int = 500

    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_HASH_SECRET: str = ""
    TRUST_PROXY_HEADERS: bool = False
    RATE_LIMIT_READ_PER_MINUTE: int = 300
    RATE_LIMIT_WRITE_PER_MINUTE: int = 60
    RATE_LIMIT_AUTH_PER_MINUTE: int = 10
    DEMO_SESSION_PER_IP_PER_MINUTE: int = 20
    DEMO_SESSION_PER_IP_PER_HOUR: int = 100
    PREDICTION_PER_IP_PER_MINUTE: int = 60
    BULK_PER_IP_PER_MINUTE: int = 10
    BULK_PER_IP_PER_HOUR: int = 40
    DEMO_RETENTION_DAYS: int = 30
    DEMO_CLEANUP_BATCH_SIZE: int = 100
    DEMO_CLEANUP_MAX_BATCHES: int = 10
    CRON_SECRET: str = ""

    def cors_origins(self) -> list[str]:
        origins: list[str] = []
        for raw in (self.DEFAULT_ALLOWED_ORIGINS, self.FRONTEND_URL):
            for item in (raw or "").split(","):
                cleaned = item.strip().rstrip("/")
                if cleaned and cleaned != "*" and cleaned not in origins:
                    origins.append(cleaned)
        return origins

    def resolve(self, relative: str) -> Path:
        path = Path(relative)
        return path if path.is_absolute() else BACKEND_DIR / path


@lru_cache
def get_settings() -> Settings:
    return Settings()
