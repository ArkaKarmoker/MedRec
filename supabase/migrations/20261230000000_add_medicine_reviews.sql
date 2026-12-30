-- MedRev integration: Half-star community medicine reviews & directory filter index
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
);

CREATE INDEX IF NOT EXISTS medicine_reviews_brand_created_idx
    ON public.medicine_reviews (brand_id, created_at DESC);

CREATE INDEX IF NOT EXISTS medicine_reviews_user_created_idx
    ON public.medicine_reviews (user_id, created_at DESC);

CREATE INDEX IF NOT EXISTS brands_type_form_idx
    ON public.brands (medicine_type, dosage_form);

ALTER TABLE public.medicine_reviews ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS medicine_reviews_public_read ON public.medicine_reviews;
CREATE POLICY medicine_reviews_public_read
    ON public.medicine_reviews
    FOR SELECT
    TO anon, authenticated
    USING (true);
