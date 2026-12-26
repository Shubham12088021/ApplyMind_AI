"""Add searchable application fields and owner-scoped FAISS snapshots."""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = depends_on = None


def upgrade():
    for name in ("interview_feedback", "responsibilities", "eligibility_criteria"):
        op.add_column("applications", sa.Column(name, sa.Text()))
    op.add_column("applications", sa.Column("search_dirty", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("document_chunks", sa.Column("content_hash", sa.String(64)))
    op.add_column("document_chunks", sa.Column("embedding", sa.LargeBinary()))
    op.create_table("search_indexes",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("payload", sa.LargeBinary()), sa.Column("checksum", sa.String(64)),
        sa.Column("signature", sa.Text()), sa.Column("pending", sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade():
    op.drop_table("search_indexes")
    for name in ("embedding", "content_hash"):
        op.drop_column("document_chunks", name)
    for name in ("search_dirty", "interview_feedback", "responsibilities", "eligibility_criteria"):
        op.drop_column("applications", name)
