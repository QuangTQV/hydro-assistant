"""Keep the uploaded original when it is converted to PDF (DOCX, XLSX, images).

Revision ID: 0004
Revises: 0003
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE document_versions ADD COLUMN original_sha256 char(64), "
        "ADD COLUMN original_filename text"
    )
    op.execute(
        "UPDATE document_versions SET original_sha256 = sha256, original_filename = filename "
        "WHERE original_sha256 IS NULL"
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE document_versions DROP COLUMN original_sha256, DROP COLUMN original_filename"
    )
