# Sakura AI

[![CI Pipeline](https://github.com/Abhiram-C-Divakaran/Sakura-AI/actions/workflows/ci.yml/badge.svg?branch=hardening%2Foutbox-pgvector-staging-readiness)](https://github.com/Abhiram-C-Divakaran/Sakura-AI/actions/workflows/ci.yml?query=branch%3Ahardening%2Foutbox-pgvector-staging-readiness)
![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Async_API-009688?logo=fastapi&logoColor=white)
![Next.js 14](https://img.shields.io/badge/Next.js-14_(TypeScript)-000000?logo=next.js&logoColor=white)
![PostgreSQL 15 + pgvector](https://img.shields.io/badge/PostgreSQL_15-pgvector(1536)-4169E1?logo=postgresql&logoColor=white)
![Redis 7](https://img.shields.io/badge/Redis_7-AOF_%2B_PubSub-DC382D?logo=redis&logoColor=white)
![Docker Sandbox](https://img.shields.io/badge/Sandbox-Non--Root_Docker-2496ED?logo=docker&logoColor=white)

Sakura AI is a self-hostable, multi-tenant full-stack AI workspace built with FastAPI, Next.js 14, PostgreSQL (`pgvector`), Redis, and an isolated Docker coding sandbox. Unlike thin chat wrappers that run background tasks in web-server memory or execute agent commands directly on the host, Sakura AI pairs streaming multi-provider LLM reasoning with Hybrid Semantic + Lexical RAG, lease-fenced durable worker queues, crash-safe S3/local storage cleanup, encrypted external service connectors, and non-root (`UID 1001`) container execution.

---

## Main Capabilities

- **Multi-Provider Streaming Chat & Private Mode:** Real-time SSE chat routing across Groq, OpenAI, Anthropic, and local Ollama with transient-only failover, fail-closed `local_private` routing (never leaks private prompts to cloud APIs), conversation search, pinning, revocable share snapshots (`/share/[token]`), and long-term user memories.
- **Hybrid RAG & Document Library:** Tenant-isolated library (`users/<user_id>/...`) supporting PDF, Markdown, text, code, and data files; `pgvector(1536)` cosine similarity fused with Okapi BM25 via Reciprocal Rank Fusion (RRF); automatic BM25 fallback when embedding keys are unconfigured; `index_generation` fencing; and asynchronous `HTTP 202` deletion via `StorageDeletionOutbox`.
- **Sakura Code & Isolated Docker Sandbox:** Interactive workspace creation and GitHub repository cloning in the UI, backed by a 21-tool autonomous coding agent, sequential `coding_task_events` SSE replay (`after_sequence`), task cancellation, and an isolated `sandbox-executor` service running ephemeral `--network none`, `--cap-drop ALL` containers.
- **Multimodal Image & Audio Workflows:** Durable worker-backed text-to-image generation and idempotent prompt-lineage variation batches (`HTTP 202` / `409` conflict / `429` quota) persisted to the Library, plus Whisper speech-to-text (`Groq` `whisper-large-v3` or `OpenAI` `whisper-1`) with explicit `400` / `502` / `503` error handling.
- **Projects, Scheduled Automation & Account Governance:** Multi-conversation Projects with custom instructions, IANA timezone-aware cron scheduled tasks, self-service profile/email/password management (`GET/PATCH /api/v1/auth/me`), UTC daily quota telemetry, portable ZIP data exports, and password-verified account deletion (`DELETE /api/v1/auth/me`).
- **Six Verified External Connectors:** Live-validated, Fernet-encrypted per-user integrations for **GitHub**, **Google Drive**, **Notion**, **Slack**, **PostgreSQL** (read-only analytical SQL), and **Jira Cloud**.

---

## Screenshots

*Captured directly from the running Next.js (`:3000`) and FastAPI (`:8000`) application.*

| Landing Page (`/`) | Authentication (`/login`) |
| --- | --- |
| ![Sakura AI Landing Page](docs/assets/screenshots/01_landing.png) | ![Sakura AI Login](docs/assets/screenshots/02_login.png) |

| AI Chat Workspace (`/chat`) | Coding Workspace (`WorkspaceSelector` & Live Stream) |
| --- | --- |
| ![Sakura AI Chat Workspace](docs/assets/screenshots/03_chat_workspace.png) | ![Sakura AI Coding Workspace](docs/assets/screenshots/07_coding_workspace.png) |

| Document Library (`LibraryView`) | OpenAPI Specification (`/docs`) |
| --- | --- |
| ![Sakura AI Library View](docs/assets/screenshots/05_library_view.png) | ![FastAPI OpenAPI Docs](docs/assets/screenshots/04_api_docs.png) |

---

## System Architecture

```mermaid
flowchart LR
    Browser["Browser (Next.js 14 / React 18 / TS)"] --> Proxy["Nginx TLS 1.2/1.3 Reverse Proxy"]
    Proxy -->|"/ (UI)"| FE["Next.js Server (:3000)"]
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

---

## Technology Stack

| Layer | Technologies | Purpose |
| --- | --- | --- |
| **Frontend** | Next.js 14, React 18, TypeScript 5, Tailwind CSS | Responsive workspace (`/chat`), SSE/WebSocket state sync, authenticated Blob previews |
| **Backend API** | Python 3.11+, FastAPI, Pydantic v2, Uvicorn | REST API, SSE streaming, WebSocket hub, rate limiting, and quota enforcement |
| **Database & RAG** | PostgreSQL 15, `pgvector`, SQLAlchemy 2, Alembic | 32 relational tables, `vector(1536)` embeddings, `FOR UPDATE SKIP LOCKED` job queues |
| **Queues & Realtime** | Redis 7 (`AOF`), 4 standalone Python workers | Sliding-window auth limits, single-use WS/sandbox nonces, durable background execution |
| **Coding Sandbox** | Docker Engine, isolated `sandbox-executor` (`:9000`) | Ephemeral non-root (`1001:1001`) containers with CPU/memory/PID caps and network isolation |
| **AI & Media** | Groq, OpenAI, Anthropic, Ollama, Pollinations, Whisper | Multi-model chat, 1536-d dense embeddings, speech-to-text, and image generation |
| **Security** | `PyJWT` (`HS256`), Passlib (`pbkdf2_sha256`), Cryptography (`Fernet`) | Stateless JWT auth, password hashing, and decoupled `INTEGRATION_ENCRYPTION_KEY` envelopes |

---

## How Key Features Work

1. **Durable Lease-Fenced Workers (`tasks/`, `media/`, `coding/`):** Four separate worker processes (`worker`, `image-worker`, `coding-worker`, `scheduler`) claim due rows using `FOR UPDATE SKIP LOCKED` (with atomic CAS fallback on SQLite) and stamp an `execution_attempt_id` + `lease_expires_at`. Stale workers whose leases expire are fenced off from overwriting recovered jobs.
2. **Hybrid RAG (`rag/`):** Uploaded files are parsed (`pdfplumber` / UTF-8) into 800-character chunks (150-char overlap), embedded with `text-embedding-3-small` when `OPENAI_API_KEY` is present, and queried via a tenant-scoped join (`user_id` + `deletion_status = 'ACTIVE'`) combining `pgvector` cosine distance (`<=>`) and Okapi BM25 (`k1=1.5, b=0.75`) with Reciprocal Rank Fusion.
3. **External Service Connectors (`api/integrations.py`):**
   - **GitHub:** Validates PAT/OAuth token against `/user` and lists repositories (`/integrations/github/repos`) for one-click workspace cloning.
   - **Google Drive:** Verifies `/drive/v3/about`, lists files (`/integrations/google_drive/files`), and auto-refreshes expired tokens via `GOOGLE_CLIENT_ID`/`GOOGLE_CLIENT_SECRET`.
   - **Notion:** Verifies `/v1/users/me` and searches accessible pages/databases (`/integrations/notion/pages`).
   - **Slack:** Verifies `auth.test`, lists channels (`/integrations/slack/channels`), and supports OAuth token rotation via `SLACK_CLIENT_ID`/`SLACK_CLIENT_SECRET`.
   - **Jira Cloud:** Enforces public HTTPS SSRF validation on `site_url`, verifies `/rest/api/3/myself`, and queries issues (`/integrations/jira/issues`).
   - **PostgreSQL:** Blocks loopback/private/internal hosts and the platform's own `DATABASE_URL`, opens connections with `default_transaction_read_only=on` and `statement_timeout=5000`, inspects schemas (`/integrations/postgres/schema`), and restricts `/integrations/postgres/query` to single-statement `SELECT`/`WITH` queries (max 200 rows).

---

## Getting Started

### Prerequisites
- **Local Development (SQLite):** Python 3.11+, Node.js 20+ (`npm`)
- **Full Production Topology:** Docker Engine + Docker Compose v2

### 1. Local Setup (Backend + Frontend)

**Backend (`http://127.0.0.1:8000`):**
```bash
cd anime-ai/backend
python -m venv venv
# Windows PowerShell: .\venv\Scripts\Activate.ps1  |  Linux/macOS: source venv/bin/activate
pip install -r requirements.txt
```

Create `anime-ai/backend/.env` (never commit `.env` files):
```env
ENVIRONMENT=development
DATABASE_URL=sqlite:///./anime_ai.db
JWT_SECRET=replace-with-a-random-local-dev-secret-at-least-32-chars
INTEGRATION_ENCRYPTION_KEY=replace-with-independent-32-char-integration-key

# Configure at least one LLM provider for chat streaming:
GROQ_API_KEY=
OPENAI_API_KEY=
ANTHROPIC_API_KEY=
OLLAMA_BASE_URL=
```

Apply database migrations and start the API server:
```bash
python -m alembic upgrade head
python -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

**Frontend (`http://localhost:3000`):**
```bash
cd anime-ai/frontend
npm ci
# Windows PowerShell:
$env:SAKURA_API_PROXY_TARGET="http://127.0.0.1:8000"
$env:NEXT_PUBLIC_API_URL="http://127.0.0.1:8000"
# Linux/macOS: export SAKURA_API_PROXY_TARGET=http://127.0.0.1:8000 NEXT_PUBLIC_API_URL=http://127.0.0.1:8000
npm run dev
```

### 2. Environment Variables Reference

| Variable | Required | Description |
| --- | --- | --- |
| `DATABASE_URL` | **Yes** | `postgresql+psycopg2://...` in production; `sqlite:///./anime_ai.db` supported locally |
| `JWT_SECRET` | **Yes** | `>= 32`-character secret for `HS256` access tokens |
| `INTEGRATION_ENCRYPTION_KEY` | **Prod** | `>= 32`-character key for Fernet connector credential encryption (independent of `JWT_SECRET`) |
| `REDIS_URL` | **Prod** | `redis://...` for rate limits, Pub/Sub, worker wakeups, and single-use capability nonces |
| `SAKURA_SANDBOX_SERVICE_TOKEN` | **Prod** | `>= 24`-character shared token between API/workers and `sandbox-executor` |
| `SAKURA_SANDBOX_CAPABILITY_SIGNING_KEY` | **Prod** | `>= 32`-character HMAC key signing single-use sandbox network capabilities |
| `GROQ_API_KEY` / `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` | At least 1 | Cloud LLM inference; `GROQ_API_KEY` or `OPENAI_API_KEY` also enables Whisper audio STT |
| `OLLAMA_BASE_URL` / `OLLAMA_MODEL` | Optional | Local inference required for `local_private` privacy-locked chat requests |
| `SAKURA_STORAGE_BACKEND` | Optional | `local` (default) or `s3` (with `SAKURA_STORAGE_BUCKET`, `ACCESS_KEY`, `SECRET_KEY`) |
| `SMTP_HOST` + `PUBLIC_APP_URL` | Optional | Enables password reset email delivery (fails closed with `HTTP 503` when unset) |
| `GOOGLE_CLIENT_ID` / `SLACK_CLIENT_ID` (+ `_SECRET`) | Optional | Enables automatic OAuth refresh-token renewal for Google Drive and Slack connectors |

### 3. Docker Compose Setup (10-Service Production Topology)

Validate your environment configuration and launch PostgreSQL 15 (`pgvector`), Redis 7 (`AOF`), migrations, `sandbox-executor`, FastAPI, all 4 workers, Next.js, and Nginx:
```bash
python anime-ai/ops/scripts/validate_env.py
docker compose -f anime-ai/docker-compose.prod.yml config -q
docker compose -f anime-ai/docker-compose.prod.yml up -d --build
```

### 4. Database Migrations

Alembic manages **11 sequential revisions** across **32 tables** (`HEAD` = `j9f7a263b56c`), automatically installing `CREATE EXTENSION IF NOT EXISTS vector` on PostgreSQL:
```bash
cd anime-ai/backend
python -m alembic upgrade head
python -m alembic current
```

---

## Testing & CI Pipeline

```bash
# 1. Backend compilation + full unit/integration/security suite
cd anime-ai/backend
python -m compileall -q . ../ops/scripts
DATABASE_URL=sqlite:///./tmp_test.db ENVIRONMENT=test python -m unittest discover -s tests -p "test_*.py" -v

# 2. Frontend TypeScript, ESLint, and production Next.js build
cd ../frontend
npm run typecheck && npm run lint && npm run build

# 3. Playwright browser E2E smoke tests (requires running frontend on :3000)
PLAYWRIGHT_BASE_URL=http://127.0.0.1:3000 npm run test:e2e
```

**GitHub Actions CI (`.github/workflows/ci.yml`)** enforces four required Linux jobs on every push and pull request:
1. **Backend Tests & Schema Verification:** PostgreSQL 15 (`pgvector`) + Redis 7, all 11 Alembic migrations, 32-table ORM parity, `pgvector` + outbox concurrency tests, and `pg_dump`/`pg_restore` checksum & corruption tamper checks.
2. **Frontend Typecheck & Build:** `tsc --noEmit`, `next lint`, `next build`, Playwright desktop/mobile smoke suite, and production Docker image build.
3. **Docker Sandbox E2E Integration:** Live `sakura-sandbox` + `sandbox-executor` + `coding-worker` verification (`UID 1001`, `--network none`, HMAC capability enforcement, and `0` orphaned child containers).
4. **Full-Stack Integration Tests:** Unmocked Chromium E2E across Next.js, FastAPI, PostgreSQL 15, Redis 7, `sandbox-executor`, and standalone durable workers.

---

## Security Highlights

- **Zero Docker Socket Exposure to App/Workers:** Only `sandbox-executor` mounts `/var/run/docker.sock`; child containers run non-root (`1001:1001`) with `--cap-drop ALL`, `no-new-privileges`, `--network none` by default, and single-workspace mounts.
- **SSRF & Read-Only Database Protections:** Git workspace clones, Jira site URLs, and PostgreSQL connectors block loopback, RFC1918 private networks, link-local metadata (`169.254.169.254`), and internal Docker hostnames; external PostgreSQL queries enforce read-only transactions and single-statement `SELECT`/`WITH` validation.
- **Credential & Token Hygiene:** Connector secrets are encrypted at rest with Fernet (`INTEGRATION_ENCRYPTION_KEY`) and wiped on disconnect or marked `ERROR` on `401`/`403` revocation; file downloads require `Authorization: Bearer` headers (`?token=` rejected `401`); WebSockets use single-use 60-second tickets.

---

## Known Limitations & External Configuration Requirements

- **External Cloud Hosting Pending:** Docker Compose, Nginx TLS templates, env validation, and backup/restore scripts are implemented and CI-verified, but live cloud infrastructure (public domain/TLS, managed PostgreSQL/Redis/S3, and SMTP server) must be provisioned by the operator before public deployment.
- **Provider API Keys:** Dense `1536`-d vector embeddings require `OPENAI_API_KEY` (otherwise RAG uses Okapi BM25 lexical retrieval); Whisper transcription requires `GROQ_API_KEY` or `OPENAI_API_KEY`; `local_private` mode requires a reachable `OLLAMA_BASE_URL`; password reset emails require `SMTP_HOST` and an HTTPS `PUBLIC_APP_URL`.
- **Image Variations vs. Pixel Inpainting:** Image variations perform prompt-lineage regeneration preserving parent metadata (`/api/v1/capabilities` reports `editing_available: false` and `upscale_available: false` rather than claiming pixel-mask inpainting or super-resolution).
- **Additional Repository Documentation:** Detailed architecture diagrams, operational runbooks, and governance policies are available in [`anime-ai/PRODUCTION_READINESS.md`](anime-ai/PRODUCTION_READINESS.md), [`CONTRIBUTING.md`](CONTRIBUTING.md), and [`SECURITY.md`](SECURITY.md).
