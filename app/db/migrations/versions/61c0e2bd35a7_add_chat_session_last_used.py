"""Lưu model và cấu hình suy luận gần nhất của từng chat."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "61c0e2bd35a7"
down_revision = "40a659c3ee52"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("chat_sessions", sa.Column("last_used", JSONB(), nullable=True))
    op.execute(
        """
        UPDATE chat_sessions AS session
        SET last_used = jsonb_build_object(
            'model', btrim(latest.metadata ->> 'model'),
            'reasoning', latest.metadata -> 'reasoning',
            'used_at', latest.created_at
        )
        FROM (
            SELECT DISTINCT ON (session_id) session_id, metadata, created_at
            FROM messages
            WHERE jsonb_typeof(metadata -> 'model') = 'string'
              AND btrim(metadata ->> 'model') <> ''
            ORDER BY session_id, created_at DESC, id DESC
        ) AS latest
        WHERE session.id = latest.session_id
        """
    )


def downgrade() -> None:
    op.drop_column("chat_sessions", "last_used")
