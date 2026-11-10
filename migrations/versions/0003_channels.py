"""Messaging channels: Zalo account links, one-time link codes, processed message ids.

Revision ID: 0003
Revises: 0002
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

TABLES = ("channel_links", "channel_link_codes", "channel_messages")


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE channel_links (
            tenant_id text NOT NULL,
            channel text NOT NULL CHECK (channel IN ('zalo')),
            external_id text NOT NULL,
            user_id text NOT NULL,
            roles text[] NOT NULL,
            employee_id text,
            pending_suggestion jsonb,
            linked_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (tenant_id, channel, external_id)
        );
        CREATE TABLE channel_link_codes (
            tenant_id text NOT NULL,
            code_hash char(64) NOT NULL,
            user_id text NOT NULL,
            roles text[] NOT NULL,
            employee_id text,
            expires_at timestamptz NOT NULL,
            used_at timestamptz,
            PRIMARY KEY (tenant_id, code_hash)
        );
        CREATE TABLE channel_messages (
            tenant_id text NOT NULL,
            channel text NOT NULL,
            message_id text NOT NULL,
            received_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (tenant_id, channel, message_id)
        );
        """
    )
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} "
            "USING (tenant_id = current_setting('app.tenant_id', true)) "
            "WITH CHECK (tenant_id = current_setting('app.tenant_id', true))"
        )
        op.execute(f"GRANT SELECT, INSERT, UPDATE ON {table} TO hydro_app")
    op.execute("GRANT DELETE ON channel_links TO hydro_app")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS channel_messages, channel_link_codes, channel_links")
