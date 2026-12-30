"""Add trace_id to chat_messages for Langfuse observability & feedback scoring.

Revision ID: 0002_add_trace_id
Revises: 0001_initial_schema
Create Date: 2026-12-29
"""

from alembic import op

revision = "0002_add_trace_id"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE chat_messages ADD COLUMN IF NOT EXISTS trace_id text")


def downgrade() -> None:
    op.execute("ALTER TABLE chat_messages DROP COLUMN IF EXISTS trace_id")
