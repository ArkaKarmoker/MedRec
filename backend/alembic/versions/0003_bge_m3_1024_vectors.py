"""Upgrade clinical_chunks to halfvec(1024) for BAAI/bge-m3 and add innovators_monograph to generics.

Revision ID: 0003_bge_m3_1024_vectors
Revises: 0002_add_trace_id
Create Date: 2026-12-30
"""

from alembic import op

revision = "0003_bge_m3_1024_vectors"
down_revision = "0002_add_trace_id"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE generics ADD COLUMN IF NOT EXISTS innovators_monograph jsonb NOT NULL DEFAULT '[]'::jsonb"
    )
    op.execute("DROP INDEX IF EXISTS clinical_chunks_embedding_hnsw_idx")
    op.execute("UPDATE clinical_chunks SET embedding = NULL WHERE embedding IS NOT NULL")
    op.execute("ALTER TABLE clinical_chunks ALTER COLUMN embedding TYPE halfvec(1024)")
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS clinical_chunks_embedding_hnsw_idx
            ON clinical_chunks USING hnsw (embedding halfvec_cosine_ops)
            WITH (m = 16, ef_construction = 64)
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS clinical_chunks_embedding_hnsw_idx")
    op.execute("UPDATE clinical_chunks SET embedding = NULL WHERE embedding IS NOT NULL")
    op.execute("ALTER TABLE clinical_chunks ALTER COLUMN embedding TYPE vector(768)")
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS clinical_chunks_embedding_hnsw_idx
            ON clinical_chunks USING hnsw (embedding vector_cosine_ops)
            WITH (m = 16, ef_construction = 64)
        """
    )
    op.execute("ALTER TABLE generics DROP COLUMN IF EXISTS innovators_monograph")
