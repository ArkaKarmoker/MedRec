"""Add medicine_reviews community rating table, directory filter index, and RLS policies.

Revision ID: 0004_add_medicine_reviews
Revises: 0003_bge_m3_1024_vectors
Create Date: 2026-12-30
"""

from alembic import op

revision = "0004_add_medicine_reviews"
down_revision = "0003_bge_m3_1024_vectors"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS public.medicine_reviews (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            brand_id bigint NOT NULL REFERENCES public.brands(id) ON DELETE CASCADE,
            user_id uuid NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
            rating numeric(2, 1) NOT NULL,
            comment text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT medicine_reviews_user_brand_uidx UNIQUE (user_id, brand_id),
            CONSTRAINT medicine_reviews_rating_half_star_check
                CHECK (rating >= 0.5 AND rating <= 5.0 AND mod((rating * 10)::int, 5) = 0),
            CONSTRAINT medicine_reviews_comment_min_len_check
                CHECK (length(trim(comment)) >= 3)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS medicine_reviews_brand_created_idx ON public.medicine_reviews (brand_id, created_at DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS medicine_reviews_user_created_idx ON public.medicine_reviews (user_id, created_at DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS brands_type_form_idx ON public.brands (medicine_type, dosage_form)"
    )
    op.execute("ALTER TABLE public.medicine_reviews ENABLE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS medicine_reviews_public_read ON public.medicine_reviews")
    op.execute(
        """
        CREATE POLICY medicine_reviews_public_read
            ON public.medicine_reviews
            FOR SELECT
            TO anon, authenticated
            USING (true)
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS medicine_reviews_public_read ON public.medicine_reviews")
    op.execute("DROP INDEX IF EXISTS brands_type_form_idx")
    op.execute("DROP INDEX IF EXISTS medicine_reviews_user_created_idx")
    op.execute("DROP INDEX IF EXISTS medicine_reviews_brand_created_idx")
    op.execute("DROP TABLE IF EXISTS public.medicine_reviews")
