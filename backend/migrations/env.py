import logging

import psycopg
from alembic import context
from sqlalchemy import create_engine, pool

from app.config import Settings


def run_migrations() -> None:
    config = Settings()
    if not config.database_url:
        raise RuntimeError("Set DATABASE_URL to a PostgreSQL connection string")
    engine = create_engine(
        "postgresql+psycopg://",
        creator=lambda: psycopg.connect(config.database_url, connect_timeout=5),
        poolclass=pool.NullPool,
    )
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, include_schemas=True)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
run_migrations()
