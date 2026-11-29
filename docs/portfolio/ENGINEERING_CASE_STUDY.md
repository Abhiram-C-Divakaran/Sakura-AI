# Sakura AI — Engineering Case Study

**Repository:** `https://github.com/Abhiram-C-Divakaran/Sakura-AI`  
**Release Candidate Branch:** `hardening/outbox-pgvector-staging-readiness` (PR `#1`)  
**Latest Verified CI Run:** Run #41 ([`46173060230`](https://github.com/Abhiram-C-Divakaran/Sakura-AI/actions/runs/46173060230) on `9d89370`) — **4/4 Required Jobs Passed**

---

## 1. Project Overview

**Sakura AI** is a full-stack, multi-tenant AI workspace engineered to combine conversational reasoning, document intelligence (Hybrid RAG), multimodal asset generation, scheduled automation, and autonomous repository-level code execution inside a single web platform.

Most open-source AI assistants stop at the HTTP boundary between a React chat box and a commercial LLM endpoint. Sakura AI was built to solve the **systems engineering problems underneath that boundary**:
- How do multiple stateless API workers and background workers coordinate jobs, daily usage quotas, and object-storage deletions without lost updates or split-brain overwrites?
- How do you ground LLM answers in user-uploaded PDFs and codebases with high accuracy on both conceptual paraphrases and exact identifiers—without leaking chunks across tenants or fabricating random vectors when embedding APIs are absent?
- How do you let an autonomous coding agent run compilers, linters, and test suites on untrusted code without exposing `/var/run/docker.sock`, host environment secrets, sibling user workspaces, or internal networks?

The resulting platform comprises a **Next.js 14 (TypeScript)** frontend, a modular **FastAPI (Python 3.11+)** backend, **PostgreSQL 15 + `pgvector` (`vector(1536)`)** across **32 normalized ORM tables** and **11 Alembic migrations**, **Redis 7** (`appendonly yes`, `noeviction`), **four standalone background worker processes**, and a **dedicated HTTP `sandbox-executor` service** managing ephemeral non-root Docker containers.

---

## 2. Concrete Engineering Challenges

1. **Multi-Provider LLM Integration & Privacy Boundaries:** Upstream LLM APIs experience rate limits (`429`), transient `502`/`503` errors, and hanging streams. Worse, naive fallback chains can silently send sensitive local-only prompts to external cloud APIs when a local model is unreachable.
2. **Durable AI Conversations & Uncorrupted Streaming:** SSE streams can drop mid-generation when a browser tab refreshes or an upstream socket times out; partial streams must not corrupt conversation history or leave orphaned state.
3. **Hybrid Vector + Lexical Retrieval:** Dense embeddings (`text-embedding-3-small`) capture semantic intent well but underperform on exact identifiers (`ORCHID-ALPHA-42`, `j9f7a263b56c`, function names). Conversely, unconfigured local setups lack OpenAI API keys entirely.
4. **PostgreSQL 15 `pgvector` & SQLite Dual-Dialect Parity:** Production requires native PostgreSQL `vector(1536)` cosine distance (`<=>`), while contributors and evaluators need zero-Docker local onboarding via SQLite—without maintaining two divergent codebases or letting schema drift slip through migrations.
5. **Multi-Worker Task Execution & Split-Brain Races:** Running document indexing, image generation, exports, and coding tasks inside FastAPI `BackgroundTasks` loses jobs on process restart. Scaling out to multiple worker replicas introduces double-claim races and stale-worker overwrites after GC/network pauses.
6. **Crash-Safe Asynchronous Object Storage Deletion (Outbox):** Synchronously deleting S3 objects inside `DELETE` HTTP handlers blocks requests and leaks orphaned S3 objects if S3 times out after the DB commit—or hangs a worker thread indefinitely on a stalled socket.
7. **Job Leases, Fencing & Re-Indexing Races:** If a user re-indexes or deletes a document while an older worker is mid-embedding, the stale worker must be fenced from inserting obsolete `document_chunks` or resurrecting a `DELETING` document.
8. **Multi-Tenant Security & Credential Hygiene:** Preventing IDOR across 32 tables, eliminating JWTs from URLs (`<img src="...?token=">` and WebSocket query strings), and preventing spoofed `X-Forwarded-For` headers from bypassing auth rate limits.
9. **Defense-in-Depth Docker Sandbox Isolation:** Giving a web API or coding worker direct access to `/var/run/docker.sock` is root-equivalent on the host. Untrusted child processes also risk fork bombs, memory exhaustion, path traversal, env-var secret scraping, and unauthorized network egress.
10. **Frontend/Backend Operational Truthfulness:** Avoiding deceptive UI placeholders—ensuring `/readiness` and `/api/v1/capabilities` report genuine runtime state (`DEGRADED` when Redis is absent, `HTTP 501` for unimplemented connectors, `image_conditioned_edit: false` for prompt-context variations).

---

## 3. Major Architecture Decisions

### Decision 1: Native PostgreSQL 15 + `pgvector` vs. Dedicated External Vector DB
- **Problem:** Store and query 1536-dimensional document chunk embeddings with strict per-user isolation and cascading cleanup on document/account deletion.
- **Alternatives:** Pinecone / Weaviate / Qdrant standalone vector service; local FAISS files on disk.
- **Chosen Approach:** PostgreSQL 15 with `pgvector` (`document_chunks.embedding vector(1536)`), paired with SQLAlchemy `.with_variant(JSON(), "sqlite")` for local development (`database/models.py`).
- **Reasoning:** Keeps `users`, `documents`, `document_chunks`, `deletion_status`, and `index_generation` inside one ACID database. Deleting a user or marking `deletion_status='DELETING'` filters or cascades atomically with zero cross-datastore drift.
- **Trade-Offs & Limitations:** At tens of millions of chunks, sequential vector scans require adding `pgvector` HNSW indexes and partitioning, whereas purpose-built vector engines shard horizontally earlier.

### Decision 2: PostgreSQL-Authoritative Queues + Redis Wakeups vs. Celery / RabbitMQ
- **Problem:** Coordinate four distinct asynchronous workloads (`worker`, `image-worker`, `coding-worker`, `scheduler`) without losing jobs on broker restarts.
- **Alternatives:** Celery + Redis/RabbitMQ; FastAPI in-memory `BackgroundTasks`.
- **Chosen Approach:** Authoritative job tables in PostgreSQL (`background_tasks`, `image_generation_jobs`, `coding_jobs`, `storage_deletion_outbox`) claimed via `FOR UPDATE SKIP LOCKED` (and CAS updates), using Redis lists strictly as low-latency wakeup hints with automatic DB-polling fallback.
- **Reasoning:** Eliminates dual-write bugs between relational state and an external message broker (enabling transactional outbox writes) and survives complete Redis restarts without losing a single queued job.
- **Trade-Offs & Limitations:** Higher PostgreSQL write amplification at thousands of jobs/second compared to an in-memory log broker; well within target multi-tenant workspace throughput.

### Decision 3: Dedicated HTTP `sandbox-executor` vs. Mounting `docker.sock` in Workers
- **Problem:** Execute untrusted shell, git, build, and test commands for Sakura Code safely.
- **Alternatives:** Subprocess on the backend container; mounting `/var/run/docker.sock` directly into `backend` or `coding-worker`.
- **Chosen Approach:** Separate `coding/sandbox_service.py` (`:9000`) as the **sole** service mounting `/var/run/docker.sock`, authenticated via constant-time `X-Sandbox-Token` + single-use Redis-consumed HMAC capability tokens (`coding/capabilities.py`).
- **Reasoning:** Removes Docker daemon root equivalence from the internet-facing API and LLM-driven coding worker. Allows deploying `sandbox-executor` onto a physically separate VM/host in staging/production.
- **Trade-Offs & Limitations:** Adds one internal HTTP hop per command execution and requires shared workspace volume topology between `coding-worker` and `sandbox-executor` (verified end-to-end in CI).

### Decision 4: Header-Only File Auth + Blob URLs + Single-Use WS Tickets vs. Query-String JWTs
- **Problem:** Browsers load `<img>` tags and native `WebSocket` connections without custom `Authorization` headers, tempting developers to pass `?token=<jwt>` in URLs.
- **Alternatives:** Long-lived `?token=` query parameters; cookies with complex cross-origin CSRF surfaces.
- **Chosen Approach:** Reject `?token=` on file endpoints with `HTTP 401` (`api/library.py`), render private media via `authFetch` -> `Blob` -> `URL.createObjectURL` (`AuthenticatedImage.tsx`), and exchange Bearer JWTs for 60-second single-use `websocket_tickets` (`POST /api/v1/auth/ws-ticket`).
- **Reasoning:** Prevents long-lived bearer credentials from ever appearing in Nginx access logs, browser history, or `Referer` headers.
- **Trade-Offs & Limitations:** Requires explicit `URL.revokeObjectURL` lifecycle management in React components and one lightweight ticket pre-flight call before opening a WebSocket.

---

## 4. Reliability Engineering

- **Lease Acquisition, Heartbeats & Fencing:** Every claimable record (`background_tasks`, `coding_jobs`, `image_generation_jobs`, `storage_deletion_outbox`) stamps `worker_id`, a fresh UUID (`execution_attempt_id` or `claim_token`), and `lease_expires_at`. Active workers renew leases periodically. Terminal writes execute conditional SQL predicates (`WHERE id = :id AND execution_attempt_id = :attempt AND lease_expires_at > NOW()`). If a worker stalls past lease expiry, its late terminal write affects `0` rows—preventing split-brain corruption even before stale-job recovery runs (`test_postgres_pgvector_and_concurrency.py`).
- **Killable Subprocess Outbox Runner:** `services/documents.py` delegates physical object deletion inside `process_storage_deletion_outbox` to `services/storage_delete_runner.py` in a child process with hard timeouts and process-tree termination so hung S3/network calls never wedge worker loops (`test_subprocess_hardening_regression.py`).
- **End-to-End Idempotency:** Image jobs deduplicate on `(user_id, idempotency_key)` (`UAT-D02`). Image variation batches (`image_variation_batches`) additionally store a SHA-256 `request_fingerprint`—replaying identical parameters returns `HTTP 202` with the original batch, while mutating parameters under the same key fails closed with `HTTP 409 Conflict` (`test_image_variation_idempotency_regression.py`).
- **Cron Occurrence Deduplication:** `tasks/scheduler.py` computes timezone-aware runs (IANA `ZoneInfo`) and enforces a unique constraint on `(task_id, scheduled_for)` in `scheduled_task_runs`.
- **Verified Backup & Tamper-Checked Restore:** `ops/scripts/backup_postgres.sh` writes custom-format `pg_dump` archives + `.sha256` digests; `verify_restore.sh` verifies checksums before `pg_restore` (both positive restore and tampered-digest rejection run on real `postgres:15` in CI).

---

## 5. Security Engineering

- **Authentication & Cryptography:** `AuthManager` (`auth/manager.py`) signs `HS256` tokens using actively maintained `PyJWT` (migrated away from unmaintained `python-jose` in Phase 1) and hashes passwords with Passlib `pbkdf2_sha256`. Third-party integration tokens (e.g., GitHub) are encrypted at rest via Fernet (`auth/crypto.py` keyed by `INTEGRATION_ENCRYPTION_KEY`).
- **Startup Secret Guards:** In `ENVIRONMENT=production`, `settings.validate_production_guards()` refuses startup if `JWT_SECRET`, `INTEGRATION_ENCRYPTION_KEY`, `SAKURA_SANDBOX_SERVICE_TOKEN`, or `SAKURA_SANDBOX_CAPABILITY_SIGNING_KEY` are missing, shorter than 32 characters, match known dev defaults, or reuse values across distinct roles.
- **Tenant Isolation & Input Hardening:** Ownership helpers (`auth/authorization.py`) scope queries by `user_id` (`HTTP 404` on cross-tenant access; `HTTP 400` on malformed UUIDs). Public `POST /api/v1/tasks` enforces `ALLOWED_USER_TASK_TYPES`, blocking forged internal tasks like `storage_delete` (`HTTP 400`).
- **Proxy-Aware Fail-Closed Rate Limiting & Quotas:** `services/rate_limit.py` resolves client IPs right-to-left across `X-Forwarded-For` trusting only `TRUSTED_PROXY_CIDRS`, and returns `HTTP 503` on auth endpoints if Redis is unreachable in production. `services/quotas.py` enforces atomic UTC-day caps (`user_usage_quotas`).
- **Container & Subprocess Containment:** Child sandbox containers run `--rm --user 1001:1001 --network none --cap-drop ALL --security-opt no-new-privileges:true --cpus=2.0 --memory=512m --pids-limit=64`, mounting only `/workspaces/<workspace_uuid>:/workspace:rw` with allowlisted environment variables. Networked commands (`--network bridge`) require a single-use HMAC-SHA256 capability bound to `workspace_id`, exact command hash, scope, and TTL, consumed atomically in Redis.

---

## 6. AI Engineering

- **Intent-Ordered Routing & Transient Classification (`llm/router.py`):** `LLMRouter` maps task intents (`repository_coding`, `deep_research`, `general_chat`) to ordered provider chains across Groq, Anthropic, OpenAI, and Ollama. `is_transient_error()` retries across providers **only** on `429`, `5xx`, timeouts, and connection resets—never masking `401`/`403` credential errors.
- **Fail-Closed Local Privacy:** Intents in `PRIVATE_INTENTS = {"local_private", "private_data"}` restrict candidate providers exclusively to `["ollama"]`. When Ollama is unconfigured, `PrivateModelUnavailableError` aborts execution rather than leaking private data to cloud APIs.
- **Hybrid RAG with Reciprocal Rank Fusion (`rag/`):** `DocumentParser` extracts PDF (`pdfplumber`) and text files into 800-character chunks with 150-character overlap. `EmbeddingManager` generates 1536-d vectors via OpenAI `text-embedding-3-small` (30s timeout)—or stores `NULL` cleanly when unconfigured (zero fake/random embeddings). `HybridRetriever` (`rag/retrieval.py`) joins strictly on `Document.user_id == current_user.id AND deletion_status == 'ACTIVE'`, executes native `pgvector` cosine distance (`<=>`) alongside `BM25Scorer` (`k1=1.5`, `b=0.75`), and merges rankings via scale-invariant Reciprocal Rank Fusion:
  $$\text{RRF}(d) = \sum_{i \in \{\text{dense}, \text{bm25}\}} \frac{1}{k + \text{rank}_i(d)}$$

---

## 7. Testing Methodology & Verified Evidence

Every claim in this repository is backed by reproducible automated suites and live Phase 3 UAT ([`docs/testing/UAT_TEST_RESULTS.md`](../testing/UAT_TEST_RESULTS.md)):
- **Backend Unit & Security Regression Suite:** **271 discovered -> 253 passed, 18 PG/Docker-gated skipped on local SQLite, 0 failed** (`test_fail_closed_security_regression.py`, `test_auth_security.py`, `test_subprocess_hardening_regression.py`, `test_schema_parity.py`).
- **Live Full-Stack & Browser UAT:** **49/49 runnable backend/WS/Groq-SSE/RAG/coding/restart-persistence checks passed** (`2` external-key dependent checks truthfully `BLOCKED`: SMTP & Whisper), plus **18/18 functional/responsive Playwright Chromium desktop (`1440×900`) & mobile (`390×844`) assertions passed** (`0` uncaught pageerrors, `0` horizontal overflow).
- **GitHub Actions CI (Run #41 — [`46173060230`](https://github.com/Abhiram-C-Divakaran/Sakura-AI/actions/runs/46173060230) on `9d89370`):** **4/4 required Linux jobs passed**:
  1. `Backend Tests & Schema Verification` (Real PostgreSQL 15 + `pgvector` with **0 skips**, Redis 7, 32-table parity, `backup_postgres.sh` + tampered `.sha256` `verify_restore.sh`).
  2. `Frontend Typecheck & Build` (`tsc --noEmit`, `next lint`, `next build`, Playwright smoke, production Docker image).
  3. `Docker Sandbox E2E Integration` (Real `sakura-sandbox` + `sandbox-executor` + separate `coding-worker`, non-root `1001:1001`, `--network none`, HMAC capability, **`0` orphaned containers**).
  4. `Full-Stack Integration Tests` (PG15 + Redis + Remote Executor + API + 3 separate workers + Next.js + unmocked Playwright browser E2E, **`0` orphaned containers**).

---

## 8. Non-Obvious Engineering Trade-Offs

| Trade-Off | Why It Was Worth It |
| --- | --- |
| **Dual SQLite Dev + PostgreSQL 15 Prod** | Keeps local setup frictionless (`< 5` min without Docker) while `test_schema_parity.py` and mandatory PG15 CI prevent dialect bugs. |
| **Honest `NULL` Embeddings + BM25 Fallback** | Refusing to generate synthetic/mock embeddings preserves retrieval integrity and lets RAG work offline on exact technical terms. |
| **Async `HTTP 202` Outbox vs. Sync `DELETE`** | Slightly more state (`DELETING` -> `COMPLETED`/`DELETE_FAILED`), but eliminates hung HTTP threads and orphaned S3 objects. |
| **Mitigating `/_next/image` (`unoptimized: true`) vs. Rushing Next 16** | Neutralized the `/_next/image` advisory immediately (`HTTP 404`) without destabilizing PR `#1` with a breaking React 19 upgrade. |

---

## 9. Genuine Limitations & Current Boundaries

- **Release Candidate Status (Not Publicly Deployed):** Staging/production Compose, Nginx TLS, env validation, and backup scripts are CI-verified, but external cloud hosting, live TLS/DNS, S3 credentials, and SMTP relay have not yet been provisioned.
- **Pending Next.js 16 Upgrade:** Frontend runs `next@14.2.35`; upgrading to Next.js 16 + React 19 and adding `pip-audit`/`npm audit` CI gates is tracked as the next dedicated engineering PR.
- **External Provider Dependencies:** Dense embeddings (`text-embedding-3-small`) and Whisper transcription (`api/audio.py`) require `OPENAI_API_KEY`; password reset email delivery requires `SMTP_HOST`.
- **Intentional Capability Boundaries:** GitHub integration is live; Google Drive, Notion, Slack, Jira, and Postgres connectors intentionally return `HTTP 501`. Image variations perform prompt-context regeneration (`image_conditioned_edit: false`), and video generation is not implemented.

---

## 10. Key Engineering Lessons

1. **Databases make better queues than memory when correctness matters:** Storing leases, attempt tokens, and outbox entries alongside domain foreign keys eliminated entire classes of crash-recovery and dual-write bugs.
2. **Fail-closed defaults beat optimistic fallbacks in security boundaries:** Whether Redis goes down during auth rate limiting, Ollama is offline during a `local_private` prompt, or a sandbox network nonce is replayed, refusing execution explicitly is far safer than degrading silently.
3. **Truthful introspection simplifies both debugging and UX:** Having `/readiness` and `/api/v1/capabilities` report exact migration revisions, sandbox runtime modes, and unconfigured providers made both automated E2E testing and live demonstrations predictable.
