"""Add durable conversation context without modifying existing messages or applications."""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("chat_sessions", sa.Column("title", sa.String(120), nullable=False, server_default="Conversation"))
    op.add_column("chat_sessions", sa.Column("memory_state", sa.JSON(none_as_null=True)))
    op.add_column("chat_sessions", sa.Column("summary", sa.Text()))
    op.add_column("chat_messages", sa.Column("turn_info", sa.JSON(none_as_null=True)))
    op.create_table("application_memory_keys",
        sa.Column("application_id", sa.Integer(), sa.ForeignKey("applications.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("identity", sa.String(32), nullable=False, unique=True))


def downgrade():
    op.drop_table("application_memory_keys")
    op.drop_column("chat_messages", "turn_info")
    for column in ("summary", "memory_state", "title"):
        op.drop_column("chat_sessions", column)
