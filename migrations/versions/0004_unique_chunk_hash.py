"""Enforce uniqueness of managed chunk content per application."""
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = depends_on = None


def upgrade():
    op.create_index("ix_document_chunks_application_hash", "document_chunks",
                    ["application_id", "content_hash"], unique=True)


def downgrade():
    op.drop_index("ix_document_chunks_application_hash", table_name="document_chunks")
