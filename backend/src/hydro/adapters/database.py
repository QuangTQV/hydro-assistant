"""PostgreSQL access. Every transaction runs as role `hydro_app` with `app.tenant_id` set, so the
tenant row-level security policies apply even though the connection uses the admin URL."""

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Connection, Engine, create_engine, text

from hydro.config import Settings


class Database:
    def __init__(self, settings: Settings, engine: Engine | None = None) -> None:
        self._engine = engine or create_engine(
            settings.database_url.get_secret_value(), pool_pre_ping=True
        )

    @contextmanager
    def tenant(self, tenant_id: str) -> Iterator[Connection]:
        with self._engine.begin() as connection:
            connection.execute(text("SET LOCAL ROLE hydro_app"))
            connection.execute(
                text("SELECT set_config('app.tenant_id', :tenant, true)"), {"tenant": tenant_id}
            )
            yield connection
