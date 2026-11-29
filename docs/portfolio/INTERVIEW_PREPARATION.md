# Sakura AI — Software Engineering Interview Preparation Guide

> Tailored for backend, full-stack, AI/ML systems, and infrastructure interviews. Every answer reflects Sakura AI's actual codebase and verified test/CI evidence—never claim unimplemented features or fabricated production traffic.

---

## 1. Project Elevator Pitches

### 30-Second Pitch (Recruiters & Hiring Managers)
> "Sakura AI is a full-stack multi-tenant AI workspace built with FastAPI, Next.js, PostgreSQL 15 with `pgvector`, Redis 7, and Docker. Beyond multi-provider streaming chat, it implements Hybrid RAG combining `pgvector` and Okapi BM25, four crash-safe lease-fenced background workers, an outbox pattern for S3 file deletions, and an autonomous coding engine that runs untrusted code inside non-root, network-disabled Docker containers—backed by 253 local tests and 4 automated GitHub Actions CI pipelines."

### 60-Second Pitch (Initial Technical Screen)
> "Most AI side projects wrap a single chat endpoint and store jobs in memory. I built Sakura AI to engineer the backend reliability and security layers required for multi-user AI workloads. On the data side, PostgreSQL 15 with `pgvector(1536)` holds 32 normalized tables across 11 Alembic migrations, powering per-user Hybrid RAG fused with Okapi BM25 via Reciprocal Rank Fusion. On the execution side, four standalone workers claim jobs via `FOR UPDATE SKIP LOCKED` with lease-expiration fencing and an asynchronous `StorageDeletionOutbox`. For code execution, neither the API nor the coding worker touches `docker.sock`—a dedicated HTTP `sandbox-executor` runs ephemeral UID `1001` containers with `--network none` and single-use Redis-consumed HMAC capability tokens."

### 2-Minute Explanation (Full-Stack / Backend Interview)
> "Sakura AI unifies five workflows in a Next.js 14 TypeScript workspace: multi-provider streaming chat, per-user document RAG, idempotent image generation, timezone-aware scheduled tasks, and repository-level coding.
>
> Architecturally, I separated the stateless FastAPI API from four standalone worker processes (`worker`, `image-worker`, `coding-worker`, `scheduler`). PostgreSQL 15 is the single authoritative state store—even if Redis restarts, zero queued jobs are lost because Redis only handles low-latency wakeups, sliding-window rate limits, WebSocket Pub/Sub fan-out, and single-use capability nonces.
>
> Two design choices stand out: first, **lease fencing**—every claimed job or storage-deletion outbox row stamps a unique `execution_attempt_id` and `lease_expires_at`, and terminal updates assert `lease_expires_at > NOW()`, making split-brain overwrites impossible. Second, **defense-in-depth sandboxing**—coding commands execute over HTTP on a separate `sandbox-executor` launching `--user 1001:1001`, `--network none`, `--cap-drop ALL` containers mounted strictly to a single workspace, verified in CI with zero orphaned containers."

### 5-Minute Technical Walkthrough (System Design / Deep Dive)
1. **Ingress & Auth (1 min):** Nginx TLS -> Next.js (`:3000`, `images.unoptimized: true`) & FastAPI (`:8000`, `X-Request-ID`). `PyJWT` (`HS256`) + `pbkdf2_sha256`. Header-only Bearer file downloads (`?token=` rejected `401`, React `Blob` previews) and 60s single-use DB `websocket_tickets`.
2. **AI Routing & Hybrid RAG (1 min):** `LLMRouter` prioritizes Groq/Anthropic/OpenAI/Ollama by intent, failing over only on transient errors (`429`/`5xx`/timeout) and failing closed on `local_private` when Ollama is absent. `HybridRetriever` joins `documents` (`user_id`, `deletion_status='ACTIVE'`), combining `pgvector` cosine distance (`<=>`) with `BM25Scorer` (`k1=1.5, b=0.75`) via RRF, guarded by `index_generation`.
3. **Durable Workers & Outbox (1.5 min):** PostgreSQL `FOR UPDATE SKIP LOCKED` + lease heartbeats + conditional terminal fencing across `background_tasks`, `image_generation_jobs` (with `idempotency_key` + `request_fingerprint` `409` conflict detection), and `storage_deletion_outbox` (executed inside killable child processes via `storage_delete_runner.py`).
4. **Sakura Code & Sandbox Boundary (1 min):** `CodingJobWorker` drives `CodingAgent` + `CodingToolchain`, streaming sequential `coding_task_events` (`after_sequence` SSE replay). Shell/test calls cross an HTTP boundary (`X-Sandbox-Token`) to `sandbox-executor`, running non-root containers (`2 CPU / 512 MB / 64 PIDs`, `--network none` unless a single-use HMAC capability nonce is atomically consumed in Redis).
5. **Verification & Honest Status (0.5 min):** 253 local unit tests, 49 live UAT checks, and 4/4 Linux CI jobs (Run #41 `46173060230`) on real PG15, Redis 7, Docker sandbox, and unmocked Playwright. Currently a verified Release Candidate; external staging hosting and Next.js 16 upgrade are next.

---

## 2. Twelve "Why Did You Choose X?" Engineering Decision Answers

| Question | Crisp, Defensible Answer |
| --- | --- |
| **Why FastAPI?** | Native `asyncio` for concurrent SSE token streams, WebSockets, and non-blocking HTTPX calls to LLM providers and `sandbox-executor`, plus strict Pydantic v2 validation and dependency-injected auth/DB scopes. |
| **Why PostgreSQL 15?** | Strong ACID transactions, `FOR UPDATE SKIP LOCKED` row-level job claiming, native `pgvector` support, and verifiable `pg_dump`/`pg_restore` disaster recovery. |
| **Why `pgvector` instead of Pinecone/Qdrant?** | Keeps vectors, `user_id` ownership, `deletion_status`, and `index_generation` inside one ACID transaction—zero orphaned vectors on document or account deletion. |
| **Why Hybrid RAG (`pgvector` + BM25)?** | Dense embeddings capture conceptual similarity while Okapi BM25 captures exact function names, error codes, and IDs; RRF merges ranks without score-scale calibration, and BM25 works cleanly even when `OPENAI_API_KEY` is unconfigured. |
| **Why Redis 7?** | Sub-millisecond sliding-window rate limits, cross-worker WebSocket Pub/Sub fan-out, instant worker wakeups, and atomic single-use `SET NX EX` nonce consumption for sandbox capabilities (`appendonly yes`, `noeviction`). |
| **Why standalone durable workers?** | In-process `BackgroundTasks` vanish on container restarts and starve HTTP event loops; standalone workers scale independently and recover expired leases from PostgreSQL. |
| **Why a `StorageDeletionOutbox`?** | Deleting S3 files synchronously inside `DELETE` routes risks slow responses or leaked S3 objects if storage fails post-commit; an outbox (`HTTP 202`) + killable subprocess runner guarantees eventual cleanup with bounded retries. |
| **Why lease fencing?** | Without `execution_attempt_id` and `lease_expires_at > NOW()` on terminal `UPDATE`s, a worker recovering from a long GC/network stall could overwrite a job already reclaimed by another worker. |
| **Why Docker container isolation?** | Running untrusted AI-generated code via host `subprocess` exposes backend secrets, host files, and runaway processes; ephemeral containers enforce UID `1001`, `--cap-drop ALL`, cgroup limits, and single-workspace mounts. |
| **Why a separate `sandbox-executor` service?** | Mounting `/var/run/docker.sock` inside the API or coding worker grants host-root equivalence if compromised; isolating `docker.sock` behind a dedicated HTTP service shrinks the blast radius to a single boundary. |
| **Why HMAC capability authorization?** | Default `--network none` blocks data exfiltration and SSRF, while explicit package installs use short-lived HMAC-SHA256 tokens bound to workspace ID, exact command hash, and a single-use Redis nonce. |
| **Why multiple LLM providers?** | Eliminates single-vendor downtime via transient-only failover (`429`/`5xx`/timeout) while enabling a hard fail-closed local privacy boundary (`Ollama` only) for sensitive prompts. |

---

## 3. Ten Difficult Senior-Interviewer Questions & Grounded Answers

1. **Scalability — *"What breaks first at 1,000 concurrent users?"***  
   Two bottlenecks: (a) Python-side `BM25Scorer` loads active user chunks into memory per query—at large corpora, lexical ranking should move into PostgreSQL `tsvector` + GIN indexes alongside `pgvector` HNSW indexes; (b) `sandbox-executor` spawns one cold `docker run` container per command—high concurrency requires a warm container pool or lightweight microVMs on dedicated autoscaled worker nodes.
2. **Failure Recovery — *"What happens if a coding worker crashes mid-patch?"***  
   Its `coding_jobs.lease_expires_at` expires, the recovery sweep atomically transitions the job back to `QUEUED` (incrementing `retry_count` up to `max_retries`), and sequential `coding_task_events` allow connected SSE clients (`after_sequence`) to resume without duplicate events. Any running container timed out on `sandbox-executor` is cleaned up via `docker kill` + `docker rm -f`.
3. **Database Consistency — *"How do you prevent schema drift between SQLite dev and PostgreSQL prod?"***  
   `Vector(1536)` uses `.with_variant(JSON(), "sqlite")`, production disables `create_all()`, `/readiness` verifies `alembic_version == j9f7a263b56c`, and `test_schema_parity.py` inspects every table, column, nullability, FK, and index on real PostgreSQL 15 in CI.
4. **Security Boundaries — *"Is Docker `--cap-drop ALL --user 1001` enough against kernel exploits?"***  
   For trusted/private staging, hardened non-root Docker behind an isolated `sandbox-executor` host is strong; for hostile anonymous multi-tenant SaaS, shared-kernel containers still share the Linux kernel, so `BaseSandboxRuntime` should be backed by gVisor (`runsc`) or Firecracker microVMs on dedicated hosts with cloud metadata (`169.254.169.254`) blocked at the firewall.
5. **Concurrency — *"Can a slow worker overwrite a job right before the recovery loop runs?"***  
   No. Terminal updates assert `WHERE id = :id AND execution_attempt_id = :attempt AND lease_expires_at > NOW()`. The instant wall-clock time passes `lease_expires_at`, the database itself rejects the stale worker's write (`0` rows updated), even if recovery hasn't swept the row yet (`test_postgres_pgvector_and_concurrency.py`).
6. **Resource Management — *"How do you stop a malicious test suite from printing 10 GB to stdout or fork-bombing?"***  
   `--pids-limit=64` stops fork bombs in the kernel cgroup, `--memory=512m` bounds RAM, `StreamDrainer` truncates output at `100,000` chars without deadlocking pipes, and timeouts execute process-tree / container kill-before-remove.
7. **AI Hallucinations — *"How does your system reduce hallucinated answers on uploaded documents?"***  
   First, Hybrid RRF surfaces exact identifier matches that vector-only search misses; second, chunks carry source filenames injected into prompt grounding; third, when `OPENAI_API_KEY` is absent, `EmbeddingManager` stores `NULL` rather than fabricating random vectors that would inject irrelevant chunks.
8. **RAG Quality — *"What happens if a user uploads a new version or deletes a file while indexing is in progress?"***  
   `documents.index_generation` increments on re-index/delete and `deletion_status` flips to `DELETING`. Before committing chunks, the worker verifies both `index_generation` match and `deletion_status == 'ACTIVE'`, discarding stale embeddings (`test_kb_remove_index_race.py`).
9. **Operational Reliability — *"What happens when Redis goes down in production?"***  
   Durable queues degrade gracefully to PostgreSQL polling (zero lost jobs), `/readiness` reports `DEGRADED`, and security-critical paths—auth sliding-window rate limits (`HTTP 503`) and single-use sandbox capability nonces (denied)—fail closed rather than silently weakening security across replicas.
10. **Technical Debt — *"What is the most important technical debt currently in the repo?"***  
    Upgrading `next@14.2.35` to Next.js 16 + React 19 (currently `/_next/image` is mitigated via `images.unoptimized: true`), resolving 10 non-blocking React hook/`<img>` ESLint warnings, adding `pip-audit`/`npm audit` CI gates, and provisioning a real external staging server for live TLS/S3/SMTP/load testing.

---

## 4. Candid Engineering Ownership Summary

- **Designed & Implemented:** Full 32-table SQLAlchemy/Alembic schema (`pgvector(1536)` + SQLite parity), FastAPI routers & fail-closed guards, `PyJWT` auth + single-use WS tickets + header-only file auth, `LLMRouter` with fail-closed local privacy, `HybridRetriever` (`pgvector` + Okapi BM25 + RRF), 4 lease-fenced workers + `StorageDeletionOutbox` subprocess runner, `CodingAgent` + remote `sandbox-executor` + HMAC capabilities, Next.js 14 workspace UI, and 4-job GitHub Actions CI.
- **Verified:** 253 passing local backend tests, 49/49 runnable live UAT journeys, restart persistence, desktop/mobile Playwright Chromium UX audit, and 4/4 green Linux CI jobs (Run #41 `46173060230`).
- **Incomplete / Next Steps:** External cloud staging deployment (TLS, managed PG15/Redis/S3/SMTP), Next.js 16 migration, non-GitHub third-party OAuth connectors (`HTTP 501`), and pixel-mask image inpainting (`image_conditioned_edit: false`).
