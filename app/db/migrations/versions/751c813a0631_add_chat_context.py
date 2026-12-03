"""Lưu ngữ cảnh chat theo trình duyệt và từng tin nhắn."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "751c813a0631"
down_revision = "g8c2e9f0b345"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "location_enabled", sa.Boolean(), nullable=False, server_default=sa.true()
        ),
    )
    op.add_column("messages", sa.Column("context_snapshot", JSONB()))
    op.create_table(
        "chat_browser_contexts",
        sa.Column(
            "session_id",
            UUID(),
            sa.ForeignKey("chat_sessions.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("browser_id", sa.String(128), primary_key=True),
        sa.Column("timezone", sa.String(128)),
        sa.Column("location", JSONB()),
        sa.Column("location_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "chat_context_receipts",
        sa.Column(
            "user_id",
            UUID(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("browser_id", sa.String(128), primary_key=True),
        sa.Column("update_id", sa.String(128), primary_key=True),
        sa.Column(
            "created_session_id",
            UUID(),
            sa.ForeignKey("chat_sessions.id", ondelete="CASCADE"),
        ),
    )

    op.create_index(
        "ix_chat_context_receipts_created_session_id",
        "chat_context_receipts",
        ["created_session_id"],
    )


def downgrade() -> None:
    op.drop_table("chat_context_receipts")
    op.drop_table("chat_browser_contexts")
    op.drop_column("messages", "context_snapshot")
    op.drop_column("users", "location_enabled")
