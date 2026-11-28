# Sakura AI

[![CI Pipeline](https://github.com/Abhiram-C-Divakaran/Sakura-AI/actions/workflows/ci.yml/badge.svg?branch=hardening%2Foutbox-pgvector-staging-readiness)](https://github.com/Abhiram-C-Divakaran/Sakura-AI/actions/runs/46173060230)
![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Async_API-009688?logo=fastapi&logoColor=white)
![Next.js 14](https://img.shields.io/badge/Next.js-14_(TypeScript)-000000?logo=next.js&logoColor=white)
![PostgreSQL 15 + pgvector](https://img.shields.io/badge/PostgreSQL_15-pgvector(1536)-4169E1?logo=postgresql&logoColor=white)
![Redis 7](https://img.shields.io/badge/Redis_7-AOF_%2B_PubSub-DC382D?logo=redis&logoColor=white)
![Docker Sandbox](https://img.shields.io/badge/Sandbox-Non--Root_Docker-2496ED?logo=docker&logoColor=white)

**A full-stack, multi-tenant AI workspace engineered with Hybrid Semantic + Lexical RAG (`pgvector` + Okapi BM25), lease-fenced durable worker queues, asynchronous S3 outbox cleanup, and an isolated non-root Docker coding sandbox.**

---

## Project Introduction

### What Sakura AI Is & What Problem It Solves
Most open-source AI assistants stop at wrapping a single chat completion API: background tasks live in volatile web-server memory, vector-only retrieval misses exact technical identifiers, authentication tokens leak into URL query parameters, and coding agents invoke `subprocess` directly on the application host.

**Sakura AI** addresses these distributed-systems and security challenges in a unified full-stack platform built for **developers, researchers, students, and engineering teams** who need conversational reasoning, grounded document Q&A, multimodal asset generation, scheduled automation, and repository-level coding in one self-hostable workspace.

### Major Technical Contributions
1. **Database-Authoritative Multi-Worker Orchestration:** Four standalone background processes (`worker`, `image-worker`, `coding-worker`, and IANA timezone-aware `scheduler`) claim jobs from PostgreSQL via `FOR UPDATE SKIP LOCKED` and enforce conditional lease fencing (`execution_attempt_id` + `lease_expires_at > NOW()`) so paused workers can never overwrite reclaimed jobs.
2. **Per-User Hybrid RAG (`pgvector` + Okapi BM25 + RRF):** Combines native PostgreSQL `vector(1536)` cosine distance (`<=>`) with Okapi BM25 (`k1=1.5`, `b=0.75`) via Reciprocal Rank Fusion, guarded by `index_generation` fencing and honest `NULL`-vector BM25 fallback when embedding keys are absent.
3. **Defense-in-Depth Coding Sandbox:** Neither the FastAPI API nor the `coding-worker` mounts `/var/run/docker.sock`. All shell/test tools cross an authenticated HTTP boundary (`X-Sandbox-Token`) to a dedicated `sandbox-executor` service running ephemeral, non-root (`UID 1001:1001`) containers with `--network none` by default, `--cap-drop ALL`, CPU/RAM/PID limits, and Redis-enforced single-use HMAC capability tokens.
4. **Crash-Safe Storage Outbox & Multi-Tenant Hygiene:** Asynchronous `HTTP 202` document deletion via `StorageDeletionOutbox` + killable subprocess runner (`storage_delete_runner.py`), `PyJWT` (`HS256`) header-only file downloads (`?token=` rejected `401`), single-use 60-second WebSocket tickets, CIDR-validated Redis rate limits, and atomic daily per-user quotas.

---

## Project Status (Transparent Assessment)

> **Current Stage: `Release Candidate` (Automated CI & Live UAT Verified — Private Staging Pending)**
> - **Verified:** **253 passing local backend unit/security tests**, **49/49 runnable live full-stack UAT workflows**, **18/18 Playwright Chromium desktop & mobile UX checks**, and **4/4 required Linux CI jobs** in Run #41 ([`46173060230`](https://github.com/Abhiram-C-Divakaran/Sakura-AI/actions/runs/46173060230) on `9d89370`).
> - **Not Yet Deployed Publicly:** Production Docker Compose, Nginx TLS, env validation, and `pg_dump`/`pg_restore` scripts are built and CI-verified, but external cloud hosting (live TLS/DNS, managed PG15/Redis/S3, SMTP relay) has not yet been provisioned.

---

## Documentation Navigator

| Section | Key Documents | Primary Audience |
| --- | --- | --- |
| **Engineering Portfolio** | [`ENGINEERING_CASE_STUDY.md`](docs/portfolio/ENGINEERING_CASE_STUDY.md) · [`TECHNICAL_DEEP_DIVE.md`](docs/portfolio/TECHNICAL_DEEP_DIVE.md) · [`INTERVIEW_PREPARATION.md`](docs/portfolio/INTERVIEW_PREPARATION.md) · [`DEMO_VIDEO_STORYBOARD.md`](docs/portfolio/DEMO_VIDEO_STORYBOARD.md) | Recruiters, Staff/Senior Engineers, Hiring Managers |
| **System Architecture (9 Diagrams)** | [`SYSTEM_ARCHITECTURE.md`](docs/architecture/SYSTEM_ARCHITECTURE.md) · [`DATABASE_ER_DIAGRAM.md`](docs/architecture/DATABASE_ER_DIAGRAM.md) · [`API_WORKFLOW.md`](docs/architecture/API_WORKFLOW.md) · [`AI_RAG_WORKFLOW.md`](docs/architecture/AI_RAG_WORKFLOW.md) · [`CODING_SANDBOX_WORKFLOW.md`](docs/architecture/CODING_SANDBOX_WORKFLOW.md) | Backend, AI/ML & Infrastructure Reviewers |
| **Testing & UAT Evidence** | [`UAT_TEST_RESULTS.md`](docs/testing/UAT_TEST_RESULTS.md) · [`FEATURE_VERIFICATION_MATRIX.md`](docs/testing/FEATURE_VERIFICATION_MATRIX.md) · [`SECURITY_VERIFICATION.md`](docs/testing/SECURITY_VERIFICATION.md) · [`DEMONSTRATION_TEST_REPORT.md`](docs/testing/DEMONSTRATION_TEST_REPORT.md) · [`DEMO_PLAYBOOK.md`](docs/DEMO_PLAYBOOK.md) | QA, Security Auditors & Live Evaluators |
| **Academic & Presentation** | [`PROJECT_REPORT.md`](docs/academic/PROJECT_REPORT.md) (12 Chapters) · [`VIVA_QUESTIONS_AND_ANSWERS.md`](docs/interview/VIVA_QUESTIONS_AND_ANSWERS.md) (50 Q&As) · [`Sakura_AI_Academic_Presentation.pptx`](presentation/Sakura_AI_Academic_Presentation.pptx) (19 Slides) | University Faculty & Viva Panels |
| **Operations & Governance** | [`PRODUCTION_READINESS.md`](anime-ai/PRODUCTION_READINESS.md) · [`SAKURA_CODING_ENGINE.md`](anime-ai/SAKURA_CODING_ENGINE.md) · [`CONTRIBUTING.md`](CONTRIBUTING.md) · [`SECURITY.md`](SECURITY.md) | DevOps & Contributors |

---

## Visual Introduction (Actual Application Captures)

*All screenshots below were captured directly from the running Next.js (`:3000`) and FastAPI (`:8000`) stack via Playwright Chromium.*

| Landing Page (`/`) | Authentication (`/login`) |
| --- | --- |
| ![Sakura AI Landing Page](docs/assets/screenshots/01_landing.png) | ![Sakura AI Login](docs/assets/screenshots/02_login.png) |

| AI Chat Workspace (`/chat`) | Coding Workspace & Live Stream (`WorkspaceSelector`) |
| --- | --- |
| ![Sakura AI Chat Workspace](docs/assets/screenshots/03_chat_workspace.png) | ![Sakura AI Coding Workspace](docs/assets/screenshots/07_coding_workspace.png) |

| Document Library (`LibraryView`) | Mobile Responsive (`390×844`) & OpenAPI (`/docs`) |
| --- | --- |
| ![Sakura AI Library View](docs/assets/screenshots/05_library_view.png) | ![FastAPI OpenAPI Docs](docs/assets/screenshots/04_api_docs.png) |

*(Additional mobile `390×844` drawer capture available at [`docs/assets/screenshots/06_mobile_chat.png`](docs/assets/screenshots/06_mobile_chat.png).)*

---

## Feature Overview (By Verification Tier)

### 1. Implemented & Verified (Local UAT + GitHub Actions CI)
- **Multi-Provider Streaming Chat (`llm/router.py`):** SSE streaming across Groq, OpenAI, Anthropic, and local Ollama with transient-only failover (`429`/`5xx`/timeout), fail-closed `local_private` mode, conversation search, pinning, archiving, revocable share links (`/share/[token]`), feedback, and extracted user memories.
- **Hybrid RAG & Document Library (`rag/`, `api/library.py`):** Upload/preview/download `PDF`, `MD`, `TXT`, and code files under `users/<uid>/...`; header-only Bearer auth (`?token=` rejected `401`); 800-char/150-overlap parsing; PostgreSQL `pgvector(1536)` + Okapi BM25 + RRF; `index_generation` fencing; async `HTTP 202` `StorageDeletionOutbox`.
- **Sakura Coding Engine & Docker Sandbox (`coding/`):** Isolated workspaces, 21-tool coding agent, sequential `coding_task_events` SSE replay (`after_sequence`), cancellation, path-traversal blocking, and remote non-root (`1001:1001`) Docker execution (`--network none`, `--cap-drop ALL`, single-use HMAC network capabilities, `0` orphaned containers).
- **Durable Workers, Quotas & Account Lifecycle:** 4 lease-fenced worker services, IANA timezone cron scheduler, `PyJWT` (`HS256`) auth, single-use WS tickets, Redis sliding-window rate limits, atomic UTC-day `user_usage_quotas`, idempotent image jobs/variations (`HTTP 400`/`202`/`409`), Projects, verified GitHub integration, async ZIP data export, and audited `DELETE /api/v1/auth/me`.

### 2. Implemented — Externally Dependent at Runtime
- **Dense OpenAI Embeddings (`text-embedding-3-small`) & Whisper Audio STT (`api/audio.py`):** Require `OPENAI_API_KEY`. Without it, RAG cleanly falls back to Okapi BM25 (`embedding = NULL`) and `/audio/transcribe` returns an explicit `HTTP 503`.
- **SMTP Password Reset Delivery (`services/email.py`):** Token hashing and single-use consumption are implemented and unit-tested; live email delivery requires `SMTP_HOST` + `PUBLIC_APP_URL` (otherwise fails closed with `HTTP 503`).
- **S3-Compatible Object Storage (`S3CompatibleStorage`):** Streaming Boto3 backend ready for AWS S3 / Cloudflare R2 / MinIO when `SAKURA_STORAGE_BACKEND=s3` is configured (defaults to `LocalFilesystemStorage` locally).

### 3. Partially Implemented
- **Image Editing & Variations (`media/image_engine.py`):** Performs prompt-context regeneration with parent-child lineage tracking rather than pixel-mask inpainting (`/api/v1/capabilities` truthfully reports `image_conditioned_edit: false`, `true_upscale: false`).
- **External Integrations (`api/integrations.py`):** GitHub repository connection is fully implemented with Fernet encryption and live API validation; other listed providers are intentionally stubbed as `501`.

### 4. Not Implemented
- **Non-GitHub Connectors:** Google Drive, Notion, Slack, Jira, and direct PostgreSQL connectors return `HTTP 501 Not Implemented`.
- **Video Generation & Native Pixel Inpainting:** Not part of the implemented media pipeline.

---

## Technology Stack & Responsibilities

| Technology | Role in Sakura AI | Why It Is Used |
| --- | --- | --- |
| **Python 3.11+ & FastAPI** | REST API, SSE streaming, WebSocket hub, async workers, and sandbox executor | Native `asyncio` concurrency, strict Pydantic v2 schemas, auto-generated OpenAPI (`/docs`) |
| **Next.js 14, React 18 & TypeScript 5** | Frontend workspace (`/chat`), marketing pages, Blob media previews, SSE/WS hooks | Strong static typing, clean route proxying, `images.unoptimized: true` attack-surface reduction |
| **PostgreSQL 15 + `pgvector`** | Authoritative store for **32 tables**, `vector(1536)` embeddings, job queues & outbox | Single ACID boundary for tenant FKs, `FOR UPDATE SKIP LOCKED` job claims, and vector search |
| **SQLAlchemy 2 & Alembic** | Dialect-aware ORM (`Vector(1536)` on PG / `JSON` on SQLite) + **11 migrations** | Zero-Docker local SQLite dev paired with CI-enforced 32-table PostgreSQL schema parity |
| **Redis 7 (`AOF`, `noeviction`)** | Rate-limit sliding windows, worker wakeups, WS Pub/Sub, single-use capability nonces | Sub-millisecond atomic counters (`INCR`/`SET NX EX`) and cross-process event fan-out |
| **Docker & Compose** | 10-service production topology + ephemeral non-root (`UID 1001`) coding containers | Reproducible multi-process deployment and cgroup/namespace isolation for untrusted code |
| **PyJWT, Passlib & Cryptography** | `HS256` access tokens, `pbkdf2_sha256` password hashes, Fernet token encryption | Actively maintained cryptographic primitives (migrated off unmaintained `python-jose`) |
| **Groq, OpenAI, Anthropic, Ollama** | Multi-provider LLM chat, 1536-d embeddings, Whisper STT, local private inference | Vendor resilience on transient errors plus air-gapped local privacy via Ollama |
| **Playwright & `unittest`** | 271 backend tests + desktop/mobile browser E2E across 4 GitHub Actions workflows | Continuous regression verification against real PG15, Redis 7, and Docker containers |

---

## System Architecture

Full architectural deep dives and all 9 Mermaid diagrams live in [`docs/portfolio/TECHNICAL_DEEP_DIVE.md`](docs/portfolio/TECHNICAL_DEEP_DIVE.md) and [`docs/architecture/`](docs/architecture/).

```mermaid
flowchart LR
    Browser["Browser (Next.js 14 / TS)"] --> Proxy["Nginx TLS 1.2/1.3 Proxy"]
    Proxy -->|"/ (SSR/Static)"| FE["Next.js Server (:3000)"]
    Proxy -->|"/api/* & /api/v1/ws"| API["FastAPI Backend (:8000)"]

    API --> PG[("PostgreSQL 15 + pgvector\n32 Tables · 11 Migrations\nvector(1536) · SKIP LOCKED")]
    API --> Redis[("Redis 7 (AOF / noeviction)\nRate Limits · Pub/Sub · Nonces")]
    API --> Storage[("S3-Compatible / Local FS\nusers/<user_id>/...")]

    Redis -.->|"Wakeups + Pub/Sub"| Workers["4 Standalone Workers\nworker · image-worker\ncoding-worker · scheduler"]
    Workers --> PG
    Workers --> Storage
    Workers -->|"X-Sandbox-Token +\nSingle-Use HMAC Capability"| Exec["Remote Sandbox Executor (:9000)\n(Sole /var/run/docker.sock Host)"]
    Exec -->|"docker run --rm"| Child["Ephemeral Container\nUID 1001:1001 · --network none\n--cap-drop ALL · 2 CPU / 512 MB / 64 PIDs"]
```

### Key Architectural Pillars
- **10-Service Production Topology (`anime-ai/docker-compose.prod.yml`):** Separates `nginx`, `frontend`, `backend`, `worker`, `image-worker`, `coding-worker`, `scheduler`, `sandbox-executor`, `postgres`, and `redis`.
- **32-Table Relational + Vector Schema (`database/models.py`):** Normalized across identity/quotas, conversations/shares/memories, documents/chunks/outbox, projects/integrations, media/idempotency batches, and coding jobs/events—audited down to `account_audit_events` surviving user deletion.
- **Hybrid RAG Pipeline (`rag/`):** `pdfplumber`/text extraction -> `text-embedding-3-small` (`1536-d`) -> strict `user_id` + `deletion_status='ACTIVE'` SQL join -> `pgvector` cosine (`<=>`) + `BM25Scorer` -> Reciprocal Rank Fusion.
- **Lease-Fenced Workers & Outbox (`tasks/`, `services/documents.py`):** Every claim stamps `execution_attempt_id` / `claim_token` + `lease_expires_at`; terminal commits fail closed if the lease expired, and S3 deletions run in bounded killable subprocesses.
- **Remote Sandbox Isolation (`coding/sandbox_service.py`):** Isolates `docker.sock` away from the API and coding worker, enforcing non-root execution, single-workspace mounts, stripped child environments, and single-use Redis-consumed HMAC tokens for approved network commands.

---

## Engineering Quality & Verification Evidence

| Verification Layer | Scope | Verified Result | Source / Link |
| --- | --- | --- | --- |
| **Backend Unit & Security Suite** | Auth, `PyJWT`, fail-closed guards, quotas, subprocess cleanup, schema parity | **253 passed**, 18 PG/Docker-gated skipped on SQLite, **0 failed** | `anime-ai/backend/tests/` |
| **Live Full-Stack UAT (A–H)** | Auth, live WS replay block, live Groq SSE, PDF/MD/TXT canary RAG, image idempotency, coding tools, cron CRUD, restart persistence | **49/49 runnable passed**, 2 external-key `BLOCKED`, **0 failed** | [`docs/testing/UAT_TEST_RESULTS.md`](docs/testing/UAT_TEST_RESULTS.md) |
| **Browser UX & Mobile (`390×844`)** | Playwright Chromium across routes, auth redirects, reload persistence, sidebar views, mobile overflow | **18/18 layout/functional passed**, `0` pageerrors, `0` overflow | [`docs/testing/DEMONSTRATION_TEST_REPORT.md`](docs/testing/DEMONSTRATION_TEST_REPORT.md) |
| **CI Job 1: Backend & PG15** | Real `pgvector:pg15` + Redis 7, 11 Alembic revs, 32-table parity, `pgvector` & outbox concurrency (`0` skips), `pg_dump`/`pg_restore` tamper check | **PASSED** (`141065570802`) | [Run #41 (`46173060230`)](https://github.com/Abhiram-C-Divakaran/Sakura-AI/actions/runs/46173060230/job/141065570802) |
| **CI Job 2: Frontend & Build** | `tsc --noEmit`, `next lint` (`0` errors), `next build` (`12` pages), Playwright smoke, Docker build | **PASSED** (`141065570776`) | [Run #41 (`46173060230`)](https://github.com/Abhiram-C-Divakaran/Sakura-AI/actions/runs/46173060230/job/141065570776) |
| **CI Job 3: Docker Sandbox E2E** | Real `sakura-sandbox` + `sandbox-executor` + `coding-worker`, `UID 1001`, `--network none`, HMAC capability, **`0` orphaned containers** | **PASSED** (`141065570531`) | [Run #41 (`46173060230`)](https://github.com/Abhiram-C-Divakaran/Sakura-AI/actions/runs/46173060230/job/141065570531) |
| **CI Job 4: Full-Stack Browser E2E** | PG15 + Redis + Remote Executor + API + 3 separate workers + Next.js + unmocked Playwright, **`0` orphaned containers** | **PASSED** (`141065570792`) | [Run #41 (`46173060230`)](https://github.com/Abhiram-C-Divakaran/Sakura-AI/actions/runs/46173060230/job/141065570792) |

---

## Developer Onboarding

### 1. Prerequisites
- **Quick Local Mode (SQLite):** Python 3.11+, Node.js 20/22 LTS + `npm`.
- **Full Production-Topology Mode:** Docker Engine + Docker Compose v2.

### 2. Local Development Setup (< 5 Minutes)

**Step A — Backend & Database Migrations (`http://127.0.0.1:8000`):**
```bash
cd anime-ai/backend
python -m venv venv
# Windows PowerShell: .\venv\Scripts\Activate.ps1  |  Linux/macOS: source venv/bin/activate
pip install -r requirements.txt
```

Create `anime-ai/backend/.env` (**never commit `.env` files**):
```env
ENVIRONMENT=development
DATABASE_URL=sqlite:///./anime_ai.db
JWT_SECRET=replace-with-a-random-local-dev-secret-at-least-32-chars
# Configure at least one LLM provider for live chat streaming:
GROQ_API_KEY=
OPENAI_API_KEY=
ANTHROPIC_API_KEY=
# Optional local private LLM & web search:
OLLAMA_BASE_URL=
TAVILY_API_KEY=
```

Run migrations to `HEAD` (`j9f7a263b56c`) and start FastAPI:
```bash
python -m alembic upgrade head
python -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

**Step B — Frontend Dev Server (`http://localhost:3000`):**
```bash
cd anime-ai/frontend
npm ci
# Windows PowerShell:
$env:SAKURA_API_PROXY_TARGET="http://127.0.0.1:8000"
$env:NEXT_PUBLIC_API_URL="http://127.0.0.1:8000"
npm run dev
```

**Step C — Verify Pre-Flight Health:**
```bash
python docs/demo_assets/preflight_check.py
```

### 3. Full Docker Production-Topology Environment
Provide independent `>= 32`-character secrets via your environment/secret manager, validate, and start all services:
```bash
python anime-ai/ops/scripts/validate_env.py
docker compose -f anime-ai/docker-compose.prod.yml config -q
docker compose -f anime-ai/docker-compose.prod.yml up -d --build
```

### 4. Running Automated Tests
```bash
# Backend compilation + 271-test suite on isolated temp SQLite DB
cd anime-ai/backend
python -m compileall -q . ../ops/scripts
DATABASE_URL=sqlite:///./tmp_test.db ENVIRONMENT=development python -m unittest discover -s tests -p "test_*.py" -v

# Frontend typecheck, lint & production build
cd ../frontend
npm run typecheck && npm run lint && npm run build
```

### 5. Troubleshooting Common Setup Issues
- **Login / Register returns `HTTP 500` (`no such column: users.email`):** Your local `anime_ai.db` predates newer migrations. Run `python -m alembic upgrade head` inside `anime-ai/backend` and restart `uvicorn`.
- **`/readiness` reports `status: "DEGRADED"` locally:** Expected in zero-Docker local dev when `REDIS_URL` is unset (`redis: "UNAVAILABLE"`). Durable tasks automatically fall back to database polling.
- **Audio transcription or password reset returns `HTTP 503`:** Expected fail-closed behavior when `OPENAI_API_KEY` or `SMTP_HOST` + HTTPS `PUBLIC_APP_URL` are not configured.
- **Docker Sandbox E2E tests skip locally:** Set `SAKURA_SANDBOX_E2E=1` with Docker Engine running, or inspect the Linux CI run logs.

---

## Known Limitations & Roadmap

- **External Staging Infrastructure Pending:** Live cloud VM/host provisioning, TLS certificates, S3 bucket credentials, and SMTP delivery are the next operational step prior to public deployment.
- **Frontend Framework Upgrade (`next@14.2.35` -> `16.x`):** Unused `/_next/image` is disabled (`images.unoptimized: true`, verified `HTTP 404`) to neutralize upstream image-optimizer advisories; full Next.js 16 + React 19 upgrade and CI `pip-audit`/`npm audit` gates are planned as a dedicated post-merge PR.
- **Scale Optimizations Next:** Add `pgvector` HNSW indexes, migrate Python-side per-user BM25 scoring to PostgreSQL `tsvector` + GIN indexes for large corpora, and evaluate Firecracker/gVisor microVMs for public untrusted multi-tenant code execution.

---

## Contributing, Security & License

- **Contributing Guidelines:** See [`CONTRIBUTING.md`](CONTRIBUTING.md) for PR requirements, schema parity rules, and verification commands.
- **Security Policy:** See [`SECURITY.md`](SECURITY.md) for private vulnerability reporting and verified security controls.
- **License:** No open-source license file has been applied yet (`All Rights Reserved` by default until the repository owner selects a license such as MIT or Apache-2.0).
