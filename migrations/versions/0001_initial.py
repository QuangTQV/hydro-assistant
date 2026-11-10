"""Initial schema: documents, versions, audit log, tickets, metrics, briefings, with tenant RLS.

Revision ID: 0001
Revises:
"""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TENANT_TABLES = (
    "documents",
    "document_versions",
    "audit_events",
    "tickets",
    "ticket_events",
    "metric_values",
    "briefings",
)


def upgrade() -> None:
    op.execute(
        """
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hydro_app') THEN
                CREATE ROLE hydro_app NOLOGIN;
            END IF;
        END $$;
        """
    )
    op.execute(
        """
        CREATE TABLE documents (
            tenant_id text NOT NULL,
            id text NOT NULL,
            title text NOT NULL,
            doc_group text NOT NULL,
            classification text NOT NULL
                CHECK (classification IN ('allowed', 'redact_first', 'forbidden')),
            status text NOT NULL
                CHECK (status IN ('pending', 'indexing', 'indexed', 'failed', 'withdrawn')),
            current_version integer NOT NULL,
            created_by text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (tenant_id, id)
        );
        CREATE TABLE document_versions (
            tenant_id text NOT NULL,
            document_id text NOT NULL,
            version integer NOT NULL CHECK (version >= 1),
            sha256 text NOT NULL,
            filename text NOT NULL,
            size_bytes bigint NOT NULL,
            status text NOT NULL CHECK (status IN (
                'pending', 'approved', 'indexing', 'indexed', 'failed', 'rejected', 'withdrawn'
            )),
            uploaded_by text NOT NULL,
            uploaded_at timestamptz NOT NULL DEFAULT now(),
            approved_by text,
            approved_at timestamptz,
            report jsonb,
            error text,
            PRIMARY KEY (tenant_id, document_id, version),
            FOREIGN KEY (tenant_id, document_id) REFERENCES documents (tenant_id, id)
        );
        CREATE TABLE audit_events (
            seq bigserial PRIMARY KEY,
            tenant_id text NOT NULL,
            actor_id text NOT NULL,
            action text NOT NULL,
            resource text NOT NULL,
            at timestamptz NOT NULL,
            details jsonb NOT NULL,
            previous_hash char(64) NOT NULL,
            hash char(64) NOT NULL UNIQUE
        );
        CREATE INDEX audit_events_tenant_seq ON audit_events (tenant_id, seq);
        CREATE FUNCTION audit_events_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'audit_events is append-only';
        END $$;
        CREATE TRIGGER audit_events_no_change BEFORE UPDATE OR DELETE ON audit_events
            FOR EACH ROW EXECUTE FUNCTION audit_events_immutable();
        CREATE TABLE tickets (
            tenant_id text NOT NULL,
            id text NOT NULL,
            requester_id text NOT NULL,
            category text NOT NULL,
            department text NOT NULL,
            title text NOT NULL,
            description text NOT NULL,
            status text NOT NULL
                CHECK (status IN ('open', 'in_progress', 'resolved', 'rejected', 'cancelled')),
            assignee_id text,
            due_at timestamptz NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (tenant_id, id)
        );
        CREATE INDEX tickets_requester ON tickets (tenant_id, requester_id);
        CREATE INDEX tickets_department ON tickets (tenant_id, department, status);
        CREATE TABLE ticket_events (
            tenant_id text NOT NULL,
            ticket_id text NOT NULL,
            seq bigserial,
            actor_id text NOT NULL,
            kind text NOT NULL,
            note text NOT NULL DEFAULT '',
            at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (tenant_id, ticket_id, seq),
            FOREIGN KEY (tenant_id, ticket_id) REFERENCES tickets (tenant_id, id)
        );
        CREATE TABLE metric_values (
            tenant_id text NOT NULL,
            metric text NOT NULL,
            period date NOT NULL,
            value numeric NOT NULL,
            unit text NOT NULL,
            source_file text NOT NULL,
            source_sha256 char(64) NOT NULL,
            source_location text NOT NULL,
            loaded_by text NOT NULL,
            loaded_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (tenant_id, metric, period)
        );
        CREATE TABLE briefings (
            tenant_id text NOT NULL,
            day date NOT NULL,
            content jsonb NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            deliveries jsonb NOT NULL DEFAULT '[]'::jsonb,
            PRIMARY KEY (tenant_id, day)
        );
        """
    )
    for table in TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} "
            "USING (tenant_id = current_setting('app.tenant_id', true)) "
            "WITH CHECK (tenant_id = current_setting('app.tenant_id', true))"
        )
    op.execute("GRANT USAGE ON SCHEMA public TO hydro_app")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON documents, document_versions, tickets, metric_values, "
        "briefings TO hydro_app"
    )
    op.execute("GRANT SELECT, INSERT ON audit_events, ticket_events TO hydro_app")
    op.execute("GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO hydro_app")


def downgrade() -> None:
    op.execute(
        "DROP TABLE IF EXISTS briefings, metric_values, ticket_events, tickets, audit_events, "
        "document_versions, documents CASCADE"
    )
    op.execute("DROP FUNCTION IF EXISTS audit_events_immutable")
