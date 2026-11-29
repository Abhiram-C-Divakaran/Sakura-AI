# Sakura AI — Technical Architecture Deep Dive

This reference walks through the **12 core engineering subsystems** of Sakura AI with exact source files, classes, functions, data flows, failure handling, and regression test suites.

---

## Table of Contents
1. [FastAPI Request Lifecycle & Readiness Probes](#1-fastapi-request-lifecycle--readiness-probes)
2. [Next.js 14 Frontend Architecture](#2-nextjs-14-frontend-architecture)
3. [Authentication, Cryptography & Multi-Tenant Authorization](#3-authentication-cryptography--multi-tenant-authorization)
4. [Multi-Provider LLM Routing & Privacy Isolation](#4-multi-provider-llm-routing--privacy-isolation)
5. [Hybrid RAG Retrieval (`pgvector` + Okapi BM25 + RRF)](#5-hybrid-rag-retrieval-pgvector--okapi-bm25--rrf)
6. [PostgreSQL 15 `pgvector` & Dual-Dialect Schema Governance](#6-postgresql-15-pgvector--dual-dialect-schema-governance)
7. [Durable Background Task Orchestration & Cron Scheduling](#7-durable-background-task-orchestration--cron-scheduling)
8. [Asynchronous Storage Deletion Outbox & Subprocess Isolation](#8-asynchronous-storage-deletion-outbox--subprocess-isolation)
9. [Sakura Coding Engine (Repository-Level Agent)](#9-sakura-coding-engine-repository-level-agent)
10. [Remote Docker Sandbox Executor & HMAC Capabilities](#10-remote-docker-sandbox-executor--hmac-capabilities)
11. [Worker Crash Recovery & Lease Fencing](#11-worker-crash-recovery--lease-fencing)
12. [Defense-in-Depth Security Boundaries](#12-defense-in-depth-security-boundaries)

---

## 1. FastAPI Request Lifecycle & Readiness Probes
- **Source Files:** `anime-ai/backend/main.py`, `config/settings.py`, `api/routes.py`, `api/capabilities.py`
- **Key Functions:** `lifespan()`, `add_correlation_and_latency()`, `health_check()`, `get_packaged_alembic_head()`, `_probe_sandbox_executor_readiness()`, `readiness_check()`, `settings.validate_production_guards()`
- **Data Flow:**
  ```mermaid
  flowchart LR
      Req["HTTP Request"] --> MW["add_correlation_and_latency()\nAssign/propagate X-Request-ID"]
      MW --> RL["enforce_rate_limit()\n(CIDR-validated client IP)"]
      RL --> Auth["AuthManager.get_current_user()\n(PyJWT HS256)"]
      Auth --> Own["assert_*_owner()\n(UUID + user_id check)"]
      Own --> Handler["Router Endpoint + DB Session"]
      Handler --> Resp["JSON / StreamingResponse + X-Request-ID"]
  ```
- **Dependencies & Failure Handling:** In `production`, `lifespan()` runs `validate_production_guards()` before serving traffic and refuses `init_tables()` (`create_all`), requiring exact Alembic migration parity (`j9f7a263b56c`). `/readiness` probes DB connectivity, Alembic head match, Redis, storage backend, and remote sandbox executor readiness without leaking secrets.
- **Relevant Tests:** `tests/test_capabilities_truthfulness.py`, `tests/test_security_and_reliability_stabilization.py`, `tests/test_staging_readiness_hardening.py`

---

## 2. Next.js 14 Frontend Architecture
- **Source Files:** `anime-ai/frontend/next.config.js`, `lib/api.ts`, `pages/chat.tsx`, `pages/login.tsx`, `pages/share/[token].tsx`, `components/AuthenticatedImage.tsx`, `components/FilePreviewModal.tsx`, `hooks/{useRealtime,useTasks,useCodingTaskStream}.ts`
- **Key Functions & Components:** `apiUrl()`, `websocketUrl()`, `createIdempotencyKey()`, `AppShell`, `ConversationView`, `LibraryView`, `WorkspaceSelector`, `CodingActivity`, `DiffViewer`
- **Data Flow:** Browser components resolve endpoints via `apiUrl()` (supporting both direct dev ports and single-origin Nginx/Next.js rewrites). Binary media/previews fetch via `Authorization: Bearer` headers into `Blob` object URLs (`AuthenticatedImage`), revoking URLs on unmount. `useRealtime` acquires a single-use ticket (`POST /api/v1/auth/ws-ticket`) before connecting to `/api/v1/ws`, while `useCodingTaskStream` consumes SSE with `after_sequence` replay.
- **Failure Handling:** Unauthenticated visits to `/chat` redirect cleanly to `/login`; `next.config.js` disables `/_next/image` (`images: { unoptimized: true }`) and `X-Powered-By`.
- **Relevant Tests:** `anime-ai/frontend/tests/` (Playwright smoke & unmocked full-stack specs), `backend/tests/test_frontend_api_routing.py`

---

## 3. Authentication, Cryptography & Multi-Tenant Authorization
- **Source Files:** `anime-ai/backend/auth/manager.py`, `auth/authorization.py`, `auth/crypto.py`, `services/account.py`, `api/routes.py`, `api/library.py`
- **Key Classes & Functions:** `AuthManager`, `assert_workspace_owner()`, `assert_document_owner()`, `assert_conversation_owner()`, `encrypt_secret()`, `decrypt_secret()`, `authenticate_user_from_req()`
- **Data Flow:** Passwords (`>= 8` chars) hash via Passlib `pbkdf2_sha256`. `AuthManager.create_access_token()` mints `PyJWT` (`HS256`) tokens. File download/thumbnail handlers call `authenticate_user_from_req()`, which extracts Bearer headers exclusively and rejects `?token=` query strings with `HTTP 401`. `DELETE /api/v1/auth/me` verifies password + `confirm == "DELETE"`, cancels active jobs, reconciles storage deletions, cascades user rows, and writes an immutable `account_audit_events` record.
- **Failure Handling:** Tampered/expired tokens return `401`; malformed UUIDs return `400`; cross-user IDs return `404` without leaking existence.
- **Relevant Tests:** `tests/test_auth_security.py`, `tests/test_ws_ticket.py`, `tests/test_library_multiuser.py`, `tests/test_fail_closed_security_regression.py`

---

## 4. Multi-Provider LLM Routing & Privacy Isolation
- **Source Files:** `anime-ai/backend/llm/router.py`, `llm/agent.py`, `llm/providers/{base,groq,openai,anthropic,ollama,deterministic_test}.py`
- **Key Classes & Functions:** `LLMRouter`, `PrivateModelUnavailableError`, `is_transient_error()`, `Agent`
- **Data Flow:** `LLMRouter.get_ordered_providers(intent)` selects an intent-prioritized adapter list (`groq`, `openai`, `anthropic`, `ollama`). `Agent` assembles system persona, `user_memories`, RAG chunks, and conversation history, then streams SSE chunks.
- **Failure Handling:** `is_transient_error()` triggers failover to the next configured provider **only** on `429`, `5xx`, timeouts, or socket resets; `401`/`403` errors surface transparently. For `PRIVATE_INTENTS` (`local_private`, `private_data`), cloud providers are excluded; if Ollama is unavailable, `PrivateModelUnavailableError` fails closed.
- **Relevant Tests:** `tests/test_fail_closed_security_regression.py`, `tests/test_platform.py`

---

## 5. Hybrid RAG Retrieval (`pgvector` + Okapi BM25 + RRF)
- **Source Files:** `anime-ai/backend/rag/ingestion/parser.py`, `rag/embeddings/manager.py`, `rag/retrieval.py`
- **Key Classes & Methods:** `DocumentParser.parse_file()`, `DocumentParser.get_chunks()`, `EmbeddingManager`, `BM25Scorer.score_corpus()`, `HybridRetriever`
- **Data Flow:** `DocumentParser` extracts PDF pages via `pdfplumber` (or UTF-8 text) and slices 800-character windows with 150-character overlap. `EmbeddingManager` requests 1536-d `text-embedding-3-small` vectors (`30s` timeout) or returns `None` cleanly when unconfigured. At query time, `HybridRetriever` restricts candidates via `JOIN documents WHERE user_id = :uid AND deletion_status = 'ACTIVE'`, computes `pgvector` cosine distance (`<=>`) + `BM25Scorer` (`k1=1.5`, `b=0.75`), and merges rankings via Reciprocal Rank Fusion.
- **Failure Handling:** `documents.index_generation` guards against race conditions where a file is re-indexed or deleted while a worker is embedding; stale generation writes are aborted.
- **Relevant Tests:** `tests/test_rag_bm25.py`, `tests/test_rag_durable_integration.py`, `tests/test_kb_remove_index_race.py`

---

## 6. PostgreSQL 15 `pgvector` & Dual-Dialect Schema Governance
- **Source Files:** `anime-ai/backend/database/models.py`, `database/db.py`, `alembic/versions/*` (`8936a43c2fb5` -> `j9f7a263b56c`), `ops/scripts/{backup_postgres.sh,verify_restore.sh}`
- **Key Constructs:** `Vector(1536)` (`_PgVector(1536).with_variant(JSON(), "sqlite")`), 32 SQLAlchemy `Base` models
- **Data Flow:** Migration `j9f7a263b56c` executes `CREATE EXTENSION IF NOT EXISTS vector`, validates/converts historical embeddings safely, and types `document_chunks.embedding` as `vector(1536)` on PostgreSQL while preserving `JSON` compatibility on SQLite.
- **Failure Handling:** `test_schema_parity.py` inspects migrated database catalogs against SQLAlchemy metadata across all 32 tables; `verify_restore.sh` aborts immediately if `.sha256` verification fails.
- **Relevant Tests:** `tests/test_schema_parity.py`, `tests/test_postgres_pgvector_and_concurrency.py`

---

## 7. Durable Background Task Orchestration & Cron Scheduling
- **Source Files:** `anime-ai/backend/tasks/worker.py`, `tasks/scheduler.py`, `tasks/task_manager.py`, `media/image_worker.py`, `api/scheduled.py`
- **Key Classes & Functions:** `DurableTaskWorker`, `ImageJobWorker`, `TaskSchedulerService`, `compute_next_run()`, `create_batch_image_generation_jobs()`
- **Data Flow:** API handlers persist authoritative job rows (`background_tasks`, `image_generation_jobs`, `scheduled_tasks`) and push best-effort wakeup keys to Redis. Standalone workers pop Redis notifications or poll PostgreSQL using `FOR UPDATE SKIP LOCKED`. `TaskSchedulerService` evaluates cron expressions in each task's IANA timezone and records runs in `scheduled_task_runs`.
- **Failure Handling:** Unique `(task_id, scheduled_for)` prevents duplicate cron dispatches; `(user_id, idempotency_key)` + `request_fingerprint` prevents duplicate image batches (`IdempotencyConflictError` -> `HTTP 409`).
- **Relevant Tests:** `tests/test_durable_tasks.py`, `tests/test_scheduler_durable_queue.py`, `tests/test_scheduler_resilience.py`, `tests/test_image_variation_idempotency_regression.py`

---

## 8. Asynchronous Storage Deletion Outbox & Subprocess Isolation
- **Source Files:** `anime-ai/backend/services/documents.py`, `services/storage_delete_runner.py`, `services/storage.py`
- **Key Functions & Classes:** `request_document_deletion()`, `claim_storage_deletion_outbox_entries()`, `renew_outbox_claim_lease()`, `finalize_claimed_outbox_entry()`, `_run_leased_outbox_deletion_subprocess()`, `LocalFilesystemStorage`, `S3CompatibleStorage`
- **Data Flow:**
  ```mermaid
  sequenceDiagram
      participant Client
      participant API as DELETE /library/files/{id}
      participant DB as PostgreSQL (documents + storage_deletion_outbox)
      participant Worker as DurableTaskWorker
      participant Sub as storage_delete_runner.py
      participant S3 as StorageBackend (S3 / Local)

      Client->>API: DELETE (Bearer JWT)
      API->>DB: Mark deletion_status='DELETING' + upsert Outbox (PENDING)
      API-->>Client: HTTP 202 Accepted
      Worker->>DB: Claim Outbox (claim_token, lease_expires_at)
      Worker->>Sub: Spawn bounded subprocess
      Sub->>S3: Delete users/<uid>/... object
      Sub-->>Worker: Exit 0 (or timeout -> kill process tree)
      Worker->>DB: Fenced finalize (COMPLETED + remove doc) or retry/DELETE_FAILED
  ```
- **Failure Handling:** Never steals an active unexpired `PROCESSING` claim; kills hung subprocess trees cleanly on timeout; transitions exhausted retries to `DELETE_FAILED` rather than looping infinitely.
- **Relevant Tests:** `tests/test_document_atomicity.py`, `tests/test_subprocess_hardening_regression.py`, `tests/test_storage_persistence_integration.py`

---

## 9. Sakura Coding Engine (Repository-Level Agent)
- **Source Files:** `anime-ai/backend/api/coding.py`, `coding/agent.py`, `coding/job_worker.py`, `coding/tools.py`, `coding/patching.py`, `coding/code_search.py`, `coding/git_manager.py`, `coding/repository.py`
- **Key Classes & Functions:** `CodingAgent`, `CodingJobWorker`, `CodingToolchain`, `WorkspaceManager`, `create_and_enqueue_coding_job()`, `append_coding_task_event()`
- **Data Flow:** `POST /api/v1/coding/workspaces/{id}/tasks` creates a `CodingTask` + `CodingJob` (`QUEUED`). `CodingJobWorker` claims the job and runs `CodingAgent`, which executes iterative inspect -> patch -> test loops via `CodingToolchain`, persisting monotonic `sequence_number` rows in `coding_task_events` and broadcasting via Redis Pub/Sub / SSE (`/events/stream?after_sequence=...`).
- **Failure Handling:** Cooperative `cancel_requested` checks between and during tool invocations abort execution cleanly and preserve `CANCELLED` terminal state (`test_coding_stabilization.py`).
- **Relevant Tests:** `tests/test_coding_durable_jobs.py`, `tests/test_coding_stabilization.py`, `tests/test_coding_verification_semantics.py`, `tests/test_tool_call_model.py`

---

## 10. Remote Docker Sandbox Executor & HMAC Capabilities
- **Source Files:** `anime-ai/backend/coding/sandbox.py`, `coding/sandbox_service.py`, `coding/capabilities.py`, `coding/security.py`, `anime-ai/sandbox/Dockerfile`
- **Key Classes & Functions:** `RemoteHttpSandboxRuntime`, `DockerSandboxRuntime`, `StreamDrainer`, `verify_service_token()`, `execute_command()`, `mint_sandbox_capability()`, `verify_and_consume_capability()`, `WorkspaceSecurity`
- **Data Flow:** `CodingToolchain` delegates shell/test execution over HTTP (`X-Sandbox-Token`) to `sandbox_service.py` (`:9000`). The service validates UUID workspace paths, ensures `1001:1001` ownership, and runs ephemeral `sakura-sandbox` containers (`--user 1001:1001`, `--network none`, `--cap-drop ALL`, `no-new-privileges:true`, `--cpus=2.0`, `--memory=512m`, `--pids-limit=64`). Outbound network (`--network bridge`) requires `verify_and_consume_capability()` to validate an HMAC-SHA256 signature, workspace ID, command hash, expiry, and atomic single-use Redis nonce.
- **Failure Handling:** Production mode refuses fallback to `LocalRestrictedSandboxRuntime` (`SandboxUnavailableError`). Timeouts or cancellations invoke `docker kill` + `docker rm -f`, bounded at `100,000` output chars via `StreamDrainer`.
- **Relevant Tests:** `tests/test_sandbox_e2e_docker.py`, `tests/test_production_remote_coding_e2e.py`, `tests/test_sandbox_capabilities.py`, `tests/test_sandbox_fail_closed.py`, `tests/test_sandbox_output_limits_and_cleanup.py`, `tests/test_workspace_topology_e2e.py`

---

## 11. Worker Crash Recovery & Lease Fencing
- **Source Files:** `tasks/worker.py`, `coding/job_worker.py`, `media/image_worker.py`, `services/documents.py`
- **Mechanism:** Every worker table pairs an ownership token (`execution_attempt_id` or `claim_token`) with a wall-clock deadline (`lease_expires_at`).
  1. **Claim:** `SELECT ... FOR UPDATE SKIP LOCKED` claims `QUEUED`/`PENDING` rows, generating a new UUID token.
  2. **Heartbeat:** Background task extends `lease_expires_at` only `WHERE id = :id AND execution_attempt_id = :token`.
  3. **Recovery:** Periodic recovery sweeps rows `WHERE status = 'RUNNING' AND lease_expires_at < NOW()`, incrementing `retry_count` (or marking `FAILED` when `retry_count >= max_retries`).
  4. **Terminal Fence:** Final `COMPLETED`/`FAILED` writes assert `WHERE id = :id AND execution_attempt_id = :token AND lease_expires_at > NOW()`, guaranteeing zero stale overwrites.
- **Relevant Tests:** `tests/test_worker_fencing.py`, `tests/test_worker_leases_and_cancellation.py`, `tests/test_postgres_pgvector_and_concurrency.py`

---

## 12. Defense-in-Depth Security Boundaries
- **Source Files:** `config/settings.py`, `services/rate_limit.py`, `services/quotas.py`, `coding/security.py`, `realtime/manager.py`, `ops/nginx.conf.example`, `ops/scripts/validate_env.py`
- **Layered Controls:**
  - **Edge:** Nginx TLS 1.2/1.3, HSTS, unbuffered SSE, trusted proxy CIDR stripping (`get_client_ip()`).
  - **Auth & Abuse:** `PyJWT` (`HS256`), single-use WS tickets, Redis sliding-window rate limits (fail-closed `503` in prod), atomic daily `user_usage_quotas`.
  - **Tenant & Filesystem:** `assert_user_storage_key()` (`users/<uid>/...`), `WorkspaceSecurity` symlink/realpath containment, header-only Bearer file downloads.
  - **Execution:** Socket isolation (`sandbox-executor` only), non-root `1001:1001`, `--network none`, secret-stripped child environments, `redact_sensitive_text()` log scrubbing.
- **Relevant Tests:** `tests/test_fail_closed_security_regression.py`, `tests/test_staging_gate_closure.py`, `docs/testing/SECURITY_VERIFICATION.md`
