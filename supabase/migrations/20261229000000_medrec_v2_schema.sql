-- ============================================================================
-- MedRec v2 — Supabase-Ready PostgreSQL Migration (pgvector + pg_trgm + RLS)
-- Apply to Supabase via `supabase db push` or SQL Editor when moving from local Docker.
-- ============================================================================

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- 1. Medicine Catalog (Public Read-Only Reference Data)
CREATE TABLE IF NOT EXISTS public.manufacturers (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name text NOT NULL UNIQUE,
    slug text NOT NULL UNIQUE,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS manufacturers_name_trgm_idx
    ON public.manufacturers USING gin (name gin_trgm_ops);

CREATE TABLE IF NOT EXISTS public.generics (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name text NOT NULL UNIQUE,
    slug text NOT NULL UNIQUE,
    therapeutic_class text NOT NULL DEFAULT '',
    indications text NOT NULL DEFAULT '',
    pharmacology text NOT NULL DEFAULT '',
    dosage_administration text NOT NULL DEFAULT '',
    side_effects text NOT NULL DEFAULT '',
    interaction text NOT NULL DEFAULT '',
    contraindications text NOT NULL DEFAULT '',
    pregnancy_lactation text NOT NULL DEFAULT '',
    precautions_warnings text NOT NULL DEFAULT '',
    special_populations text NOT NULL DEFAULT '',
    overdose_effects text NOT NULL DEFAULT '',
    storage_conditions text NOT NULL DEFAULT '',
    chemical_structure text NOT NULL DEFAULT '',
    description text NOT NULL DEFAULT '',
    reconstitution text NOT NULL DEFAULT '',
    common_questions jsonb NOT NULL DEFAULT '[]'::jsonb,
    innovators_monograph jsonb NOT NULL DEFAULT '[]'::jsonb,
    search_vector tsvector GENERATED ALWAYS AS (
        setweight(to_tsvector('english', coalesce(name, '')), 'A') ||
        setweight(to_tsvector('english', coalesce(therapeutic_class, '')), 'B') ||
        setweight(to_tsvector('english', coalesce(indications, '')), 'C') ||
        setweight(to_tsvector('english', coalesce(side_effects, '') || ' ' || coalesce(interaction, '')), 'D')
    ) STORED,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS generics_search_vector_idx ON public.generics USING gin (search_vector);
CREATE INDEX IF NOT EXISTS generics_name_trgm_idx ON public.generics USING gin (name gin_trgm_ops);

CREATE TABLE IF NOT EXISTS public.brands (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    medex_url text NOT NULL UNIQUE,
    name text NOT NULL,
    strength text NOT NULL DEFAULT '',
    dosage_form text NOT NULL DEFAULT '',
    medicine_type text NOT NULL DEFAULT 'Allopathic'
        CHECK (medicine_type IN ('Allopathic', 'Herbal', 'Unani', 'Ayurvedic', 'Other')),
    generic_id bigint NOT NULL REFERENCES public.generics(id) ON DELETE RESTRICT,
    manufacturer_id bigint NOT NULL REFERENCES public.manufacturers(id) ON DELETE RESTRICT,
    unit_price_bdt numeric(10, 2),
    unit_price_raw text NOT NULL DEFAULT '',
    strip_price_bdt numeric(10, 2),
    strip_price_raw text NOT NULL DEFAULT '',
    pack_size_info text NOT NULL DEFAULT '',
    pack_image_url text NOT NULL DEFAULT '',
    alternate_brands jsonb NOT NULL DEFAULT '[]'::jsonb,
    search_vector tsvector GENERATED ALWAYS AS (
        setweight(to_tsvector('english', coalesce(name, '')), 'A') ||
        setweight(to_tsvector('english', coalesce(strength, '') || ' ' || coalesce(dosage_form, '')), 'B')
    ) STORED,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS brands_generic_id_idx ON public.brands (generic_id);
CREATE INDEX IF NOT EXISTS brands_manufacturer_id_idx ON public.brands (manufacturer_id);
CREATE INDEX IF NOT EXISTS brands_generic_price_idx ON public.brands (generic_id, unit_price_bdt ASC NULLS LAST);
CREATE INDEX IF NOT EXISTS brands_search_vector_idx ON public.brands USING gin (search_vector);
CREATE INDEX IF NOT EXISTS brands_name_trgm_idx ON public.brands USING gin (name gin_trgm_ops);

CREATE TABLE IF NOT EXISTS public.clinical_chunks (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    generic_id bigint NOT NULL REFERENCES public.generics(id) ON DELETE CASCADE,
    section text NOT NULL,
    chunk_index integer NOT NULL DEFAULT 0,
    content text NOT NULL,
    search_vector tsvector GENERATED ALWAYS AS (to_tsvector('english', coalesce(content, ''))) STORED,
    embedding halfvec(1024),
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT clinical_chunks_generic_section_uidx UNIQUE (generic_id, section, chunk_index)
);
CREATE INDEX IF NOT EXISTS clinical_chunks_generic_id_idx ON public.clinical_chunks (generic_id);
CREATE INDEX IF NOT EXISTS clinical_chunks_search_vector_idx ON public.clinical_chunks USING gin (search_vector);
CREATE INDEX IF NOT EXISTS clinical_chunks_embedding_hnsw_idx
    ON public.clinical_chunks USING hnsw (embedding halfvec_cosine_ops)
    WITH (m = 16, ef_construction = 64);

-- 2. Application Auth & Chat Tables (Protected by RLS on Supabase)
CREATE TABLE IF NOT EXISTS public.users (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    email text NOT NULL UNIQUE,
    password_hash text,
    first_name text NOT NULL DEFAULT '',
    last_name text NOT NULL DEFAULT '',
    avatar_url text NOT NULL DEFAULT '',
    google_sub text UNIQUE,
    theme_preference text NOT NULL DEFAULT 'system' CHECK (theme_preference IN ('light', 'dark', 'system')),
    language_preference text NOT NULL DEFAULT 'auto' CHECK (language_preference IN ('auto', 'en', 'bn')),
    improve_model_opt_in boolean NOT NULL DEFAULT true,
    is_active boolean NOT NULL DEFAULT true,
    is_admin boolean NOT NULL DEFAULT false,
    token_version integer NOT NULL DEFAULT 1,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.otp_codes (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id uuid NOT NULL UNIQUE REFERENCES public.users(id) ON DELETE CASCADE,
    otp_hash text NOT NULL,
    attempts integer NOT NULL DEFAULT 0,
    expires_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS otp_codes_user_id_idx ON public.otp_codes (user_id);

CREATE TABLE IF NOT EXISTS public.chat_sessions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    title text NOT NULL DEFAULT 'New Chat',
    is_pinned boolean NOT NULL DEFAULT false,
    share_id text UNIQUE,
    shared_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS chat_sessions_user_order_idx ON public.chat_sessions (user_id, is_pinned DESC, updated_at DESC);
CREATE INDEX IF NOT EXISTS chat_sessions_share_id_partial_idx ON public.chat_sessions (share_id) WHERE share_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS public.chat_messages (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id uuid NOT NULL REFERENCES public.chat_sessions(id) ON DELETE CASCADE,
    parent_id uuid REFERENCES public.chat_messages(id) ON DELETE SET NULL,
    branch_group_id uuid,
    version_index integer NOT NULL DEFAULT 1,
    role text NOT NULL CHECK (role IN ('user', 'assistant')),
    content text NOT NULL,
    general_content text,
    dual_response boolean NOT NULL DEFAULT false,
    model_name text NOT NULL DEFAULT '',
    provider_name text NOT NULL DEFAULT '',
    tool_calls jsonb NOT NULL DEFAULT '[]'::jsonb,
    medicine_cards jsonb NOT NULL DEFAULT '[]'::jsonb,
    citations jsonb NOT NULL DEFAULT '[]'::jsonb,
    safety_flags jsonb NOT NULL DEFAULT '[]'::jsonb,
    latency_ms integer,
    trace_id text,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS chat_messages_session_created_idx ON public.chat_messages (session_id, created_at ASC);
CREATE INDEX IF NOT EXISTS chat_messages_parent_id_idx ON public.chat_messages (parent_id);
CREATE INDEX IF NOT EXISTS chat_messages_branch_group_idx ON public.chat_messages (branch_group_id);

CREATE TABLE IF NOT EXISTS public.message_feedback (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    message_id uuid NOT NULL REFERENCES public.chat_messages(id) ON DELETE CASCADE,
    user_id uuid NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    rating text NOT NULL CHECK (rating IN ('up', 'down')),
    comment text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT message_feedback_msg_user_uidx UNIQUE (message_id, user_id)
);
CREATE INDEX IF NOT EXISTS message_feedback_message_id_idx ON public.message_feedback (message_id);
CREATE INDEX IF NOT EXISTS message_feedback_user_id_idx ON public.message_feedback (user_id);

CREATE TABLE IF NOT EXISTS public.llm_providers (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name text NOT NULL UNIQUE CHECK (name IN ('Gemini', 'Groq', 'OpenRouter')),
    is_active boolean NOT NULL DEFAULT true,
    priority integer NOT NULL DEFAULT 0,
    default_model text NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now()
);

-- 3. Enable RLS on all exposed public tables (Supabase Security Best Practice)
-- Backend service role bypasses RLS; direct PostgREST anon/authenticated access is strictly locked down.
ALTER TABLE public.manufacturers ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.generics ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.brands ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.clinical_chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.users ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.otp_codes ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.chat_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.chat_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.message_feedback ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.llm_providers ENABLE ROW LEVEL SECURITY;

-- Public read-only policies for medicine reference catalog
CREATE POLICY manufacturers_public_read ON public.manufacturers FOR SELECT TO anon, authenticated USING (true);
CREATE POLICY generics_public_read ON public.generics FOR SELECT TO anon, authenticated USING (true);
CREATE POLICY brands_public_read ON public.brands FOR SELECT TO anon, authenticated USING (true);
CREATE POLICY clinical_chunks_public_read ON public.clinical_chunks FOR SELECT TO anon, authenticated USING (true);

-- Seed default LLM providers
INSERT INTO public.llm_providers (name, is_active, priority, default_model)
VALUES
    ('Gemini', true, 1, 'gemini-2.5-flash'),
    ('Groq', true, 2, 'llama-3.3-70b-versatile'),
    ('OpenRouter', true, 3, 'openrouter/free')
ON CONFLICT (name) DO NOTHING;
