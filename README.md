# MedRec

[![Live Demo](https://img.shields.io/badge/Live_Demo-medrec.vercel.app-0F766E)](https://medrec.vercel.app)
[![CI](https://github.com/ArkaKarmoker/MedRec/actions/workflows/ci.yml/badge.svg)](https://github.com/ArkaKarmoker/MedRec/actions/workflows/ci.yml)
[![Next.js](https://img.shields.io/badge/Next.js-16-000000?logo=nextdotjs&logoColor=white)](https://nextjs.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![LangGraph](https://img.shields.io/badge/LangGraph-Agentic_RAG-1C3C3C)](https://www.langchain.com/langgraph)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16_+_pgvector-4169E1?logo=postgresql&logoColor=white)](https://github.com/pgvector/pgvector)
[![TypeScript](https://img.shields.io/badge/TypeScript-5-3178C6?logo=typescript&logoColor=white)](https://www.typescriptlang.org/)

**MedRec** is a full-stack AI medicine assistant and Bangladesh medicine directory backed by **25,481 products**, **1,950 generics**, and **288 manufacturers**. It combines a streaming LangGraph hybrid-RAG assistant with an interactive medicine directory, price comparison engine, drug interaction checker, and community half-star review system.

**Live App:** [medrec.vercel.app](https://medrec.vercel.app) *(includes 1-click Demo Sandbox with auto-reset every 6h)* · **API Docs:** [medrec-bd.onrender.com/docs](https://medrec-bd.onrender.com/docs)

---

## Core Features

- **Agentic Hybrid RAG & Real-Time Streaming:** LangGraph workflow combining `pgvector` (`BAAI/bge-m3` 1024-dim `halfvec` HNSW), PostgreSQL `tsvector` full-text search, and `pg_trgm` fuzzy matching with automatic LLM failover (`Gemini -> Groq -> OpenRouter`).
- **Generative UI & Branching Conversations:** Streams structured Medicine Cards, cheapest Bangladesh alternate tables, verified citations, clickable follow-ups, inline user message editing, and model-switch response regeneration.
- **Medicine Directory & Community Reviews:** Searchable, URL-synced directory across 25,481 medicines with 29-field clinical monographs, server-side pagination, and authenticated 0.5-5.0 half-star reviews.
- **Multimodal & Bilingual Support:** Prescription and medicine strip photo scanning (Gemini 2.5 Flash Vision), voice input (Groq Whisper `whisper-large-v3-turbo`), and auto-detected English, Bangla, and Banglish responses.
- **Production Security, Anti-Abuse & Observability:** Argon2id password hashing, HttpOnly JWT cookies with `token_version` logout-all revocation, Double-Submit CSRF, proxy-aware Redis/in-memory rate limiting, per-user AI quotas, magic-bytes upload validation, curated Demo Sandbox with 6-hour auto-reset, Supabase RLS, and Langfuse v5 tracing.

---

## Architecture

```mermaid
flowchart LR
  UI["Next.js 16 Frontend (Streamdown, Radix UI)"] -->|HTTPS + SSE| API["FastAPI Async API (Auth, CSRF, Rate Limit)"]
  API --> Agent["LangGraph Medical Agent (Planner, Tools, Guardrails)"]
  Agent --> DB["PostgreSQL 16 / Supabase (pgvector halfvec, FTS, pg_trgm)"]
  Agent --> Cache["Redis / Upstash (Cache, Rate Limits)"]
  Agent --> LLM["LLM & Media (Gemini, Groq, OpenRouter, Cloudflare AI)"]
  Agent -.-> Obs["Langfuse v5 (Tracing & Feedback)"]
```

---

## Tech Stack

| Layer | Technologies |
|---|---|
| **Frontend** | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS v4, Radix UI, Streamdown, Motion, `cmdk` |
| **Backend** | FastAPI (Python 3.12+, `uv`), SQLAlchemy 2.0 (asyncpg), Alembic, LangGraph, Pydantic v2 |
| **AI & Search** | Gemini 2.5 Flash (chat + vision), Groq (`gpt-oss-120b`, `whisper-large-v3-turbo`), OpenRouter, Cloudflare Workers AI (`@cf/baai/bge-m3`) |
| **Data & Infra** | PostgreSQL 16 + `pgvector` (Supabase / Docker), Redis 7 (Upstash / Docker), Langfuse v5, Resend / SMTP |

---

## Project Structure

```text
MedRec/
├── backend/
│   ├── alembic/                 # Database migrations
│   ├── app/
│   │   ├── api/v1/              # Auth, Chat (SSE), Sessions, Medicines, Reviews, Media
│   │   ├── core/                # Config, DB pool, Redis, Security, Email, Langfuse
│   │   ├── models/ & schemas/   # SQLAlchemy models & Pydantic contracts
│   │   └── services/            # LangGraph agent, hybrid search, LLM router, vision, voice
│   ├── scripts/                 # MedEx ingestion & BGE-M3 embedding generators
│   └── tests/                   # Async pytest integration suite
├── frontend/
│   └── src/
│       ├── app/                 # /chat, /medicines, /medicines/[id], /share/[id], auth
│       ├── components/          # Chat UI, Directory, Modals, shadcn/Radix primitives
│       └── lib/                 # API client, SSE parser, branch tree, auth context
├── supabase/migrations/         # SQL migrations with RLS policies
├── postman/openapi.json         # OpenAPI 3.1 contract snapshot
└── docker-compose.yml           # Local PostgreSQL (pgvector) + Redis
```

---

## Quick Start

### Prerequisites
- Python 3.12+ with [`uv`](https://docs.astral.sh/uv/)
- Node.js 20+
- Docker (for local Postgres + Redis) or cloud Supabase + Upstash credentials

### 1. Configure Environment Variables
```bash
cp .env.example backend/.env
cp frontend/.env.example frontend/.env.local
```
Fill in at least one LLM key (`GEMINI_API_KEY`, `GROQ_API_KEY`, or `OPENROUTER_API_KEY`), a random 64-char `JWT_SECRET_KEY`, and your Cloudflare Workers AI credentials for `bge-m3` embeddings.

### 2. Start Local Postgres & Redis (Skip if using Supabase + Upstash)
```bash
docker compose up -d
```

### 3. Run Backend Migrations, Ingest Data & Start API
```bash
cd backend
uv sync --python 3.12
uv run alembic upgrade head

# Ingest medicine dataset & generate 1024-dim BGE-M3 embeddings
uv run python scripts/ingest_medex.py
uv run python scripts/embed_cloudflare_bge_m3.py

# Start FastAPI on http://127.0.0.1:8001
uv run uvicorn app.main:app --host 127.0.0.1 --port 8001 --reload
```
Interactive OpenAPI docs: `http://127.0.0.1:8001/docs`

### 4. Start Frontend
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:3001`.

---

## Cloud Production Setup (Supabase + Upstash)

1. Apply both SQL migrations in `supabase/migrations/` (enables `pgvector`, HNSW indexes, and RLS policies on all `public.*` tables).
2. Update `backend/.env` for production:
   ```env
   APP_ENV=production
   DATABASE_URL=postgresql+asyncpg://postgres.YOUR_REF:YOUR_PASSWORD@aws-0-REGION.pooler.supabase.com:6543/postgres
   DATABASE_USE_PGBOUNCER=true
   REDIS_URL=rediss://default:YOUR_UPSTASH_TOKEN@your-db.upstash.io:6379
   COOKIE_SECURE=true
   ```
3. Run `uv run python scripts/ingest_medex.py` followed by `uv run python scripts/embed_cloudflare_bge_m3.py` once against your cloud database.

---

## Testing & Verification

```bash
# Backend lint & async integration tests
cd backend
uv run ruff check app scripts tests
uv run pytest -q

# Frontend typecheck, unit tests & production build
cd frontend
npm run typecheck
npm run test
npm run build
```

---

## Disclaimer

MedRec is an independent educational AI platform and is **not affiliated with, endorsed by, or officially connected to MedEx Bangladesh**. All medicine listings, prices, and clinical monographs are provided for informational reference only. MedRec does not diagnose medical conditions or prescribe medication. Always consult a registered doctor or licensed pharmacist before starting, changing, or stopping any medicine.
