"""Operations data: monthly plans and repair progress for the dashboard and briefing.

Revision ID: 0002
Revises: 0001
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE metric_plans (
            tenant_id text NOT NULL,
            metric text NOT NULL,
            month date NOT NULL CHECK (extract(day FROM month) = 1),
            value numeric NOT NULL,
            source_file text NOT NULL,
            source_sha256 char(64) NOT NULL,
            source_location text NOT NULL,
            loaded_by text NOT NULL,
            loaded_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (tenant_id, metric, month)
        );
        CREATE TABLE repair_tasks (
            tenant_id text NOT NULL,
            id text NOT NULL,
            title text NOT NULL,
            unit text NOT NULL,
            due_date date NOT NULL,
            percent_done numeric NOT NULL CHECK (percent_done BETWEEN 0 AND 100),
            note text NOT NULL DEFAULT '',
            report_day date NOT NULL,
            source_file text NOT NULL,
            source_sha256 char(64) NOT NULL,
            source_location text NOT NULL,
            loaded_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (tenant_id, id)
        );
        """
    )
    for table in ("metric_plans", "repair_tasks"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} "
            "USING (tenant_id = current_setting('app.tenant_id', true)) "
            "WITH CHECK (tenant_id = current_setting('app.tenant_id', true))"
        )
        op.execute(f"GRANT SELECT, INSERT, UPDATE ON {table} TO hydro_app")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS repair_tasks, metric_plans")
