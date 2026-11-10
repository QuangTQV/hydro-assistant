"""Alembic environment: the database URL comes from HYDRO_DATABASE_URL (admin role)."""

from alembic import context
from sqlalchemy import create_engine

from hydro.config import get_settings


def run_migrations_online() -> None:
    url = context.config.get_main_option("sqlalchemy.url") or (
        get_settings().database_url.get_secret_value()
    )
    engine = create_engine(url)
    with engine.connect() as connection:
        context.configure(connection=connection)
        with context.begin_transaction():
            context.run_migrations()


run_migrations_online()
