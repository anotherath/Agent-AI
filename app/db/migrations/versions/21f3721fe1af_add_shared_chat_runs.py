"""Lưu quyền chạy và lịch sử SSE của lượt chat."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "21f3721fe1af"
down_revision = "g8c2e9f0b345"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "chat_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "session_id",
            sa.Uuid(),
            sa.ForeignKey("chat_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_message_id",
            sa.Uuid(),
            sa.ForeignKey("messages.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("owner", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("lease_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("last_sequence", sa.Integer(), nullable=False),
    )
    for name in ("session_id", "lease_until", "finished_at"):
        op.create_index(f"ix_chat_runs_{name}", "chat_runs", [name])
    op.create_table(
        "chat_run_events",
        sa.Column(
            "run_id",
            sa.Uuid(),
            sa.ForeignKey("chat_runs.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("sequence", sa.Integer(), primary_key=True),
        sa.Column("event", sa.String(32), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
    )


def downgrade():
    op.drop_table("chat_run_events")
    op.drop_table("chat_runs")
