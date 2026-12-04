"""Alembic migration environment - reads DATABASE_URL and TLS settings from app settings."""
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, event, pool

from app import models  # noqa: F401  (registers tables)
from app.config import get_settings
from app.database import Base, build_engine_kwargs, is_mysql_url

config = context.config
if config.config_file_name:
    fileConfig(config.config_file_name)
_settings = get_settings()
_db_url = _settings.DATABASE_URL
config.set_main_option("sqlalchemy.url", _db_url.replace("%", "%%"))
target_metadata = Base.metadata


def run_migrations_offline():
    context.configure(url=config.get_main_option("sqlalchemy.url"), target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    engine_kwargs = build_engine_kwargs(_db_url, _settings)
    engine_kwargs.pop("pool_size", None)
    engine_kwargs.pop("max_overflow", None)
    engine_kwargs.pop("future", None)
    engine = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        **engine_kwargs,
    )
    if is_mysql_url(_db_url):
        @event.listens_for(engine, "connect")
        def _set_mysql_session_utc(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            try:
                cursor.execute("SET time_zone = '+00:00'")
            finally:
                cursor.close()
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
