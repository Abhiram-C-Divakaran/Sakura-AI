# Sakura AI — 6-Minute Recorded Demonstration Video Storyboard

> **Important Note:** This document is a production-ready recording script, shot list, and pre-recording checklist for filming a **6-minute engineering walkthrough video** (for GitHub README embedding, LinkedIn, or portfolio submissions). No pre-recorded video file is claimed or fabricated in this repository.

---

## 1. Pre-Recording Checklist

- [ ] Recording resolution set to **`1920×1080` (1080p, 60 fps)**, browser zoom at **`110%`**, dark theme enabled, desktop notifications muted (`Do Not Disturb`).
- [ ] Run `python docs/demo_assets/preflight_check.py` and confirm **`PRE-FLIGHT RESULT: READY FOR DEMO`**.
- [ ] Ensure `.env` file is **closed in all editor tabs**; zero API keys or tokens visible anywhere on screen.
- [ ] Have five browser tabs pre-opened in order:
  1. `http://localhost:3000/` (Landing Page)
  2. `http://127.0.0.1:8000/readiness` & `http://127.0.0.1:8000/docs` (Backend Readiness & OpenAPI)
  3. `http://localhost:3000/login` (Clean dedicated `demo_portfolio` account ready)
  4. GitHub PR `#1` & Actions Run #41 (`https://github.com/Abhiram-C-Divakaran/Sakura-AI/actions/runs/46173060230`)
  5. `docs/architecture/SYSTEM_ARCHITECTURE.md` (Rendered Mermaid architecture diagram on GitHub)
- [ ] Keep `docs/demo_assets/sample_knowledge_base.md` (`Project Horizon` canary doc) ready in your Downloads/Desktop folder for quick drag-and-drop upload.

---

## 2. Scene-by-Scene Storyboard (Total Target: `06:00`)

### Scene 1 — Opening Introduction (`0:00 – 0:30` | `30s`)
- **Screen Content:** Tab 1 — Sakura AI Landing Page (`http://localhost:3000/`).
- **Actions:** Smooth scroll from hero section through capability cards (`Sakura Code`, `Hybrid Knowledge Base`, `Durable Media`).
- **Narration:** *"Hi, I'm [Your Name], and this is Sakura AI—a full-stack, multi-tenant AI workspace built with FastAPI, Next.js, PostgreSQL 15 with pgvector, Redis 7, and an isolated Docker coding sandbox."*
- **Technical Explanation:** Introduces the unified platform scope right away.
- **Expected Result:** Crisp landing UI renders smoothly at 60 fps with zero layout shift.

### Scene 2 — The Engineering Problem Being Solved (`0:30 – 1:05` | `35s`)
- **Screen Content:** Tab 5 (`SYSTEM_ARCHITECTURE.md` Mermaid diagram) + Tab 2 (`/readiness` JSON).
- **Actions:** Highlight the 4 standalone workers and `sandbox-executor` box in the architecture diagram, then switch to `/readiness`.
- **Narration:** *"Most open-source AI wrappers run background jobs in web-server memory, rely on vector-only search, and execute code on the host OS. Sakura AI solves those gaps with PostgreSQL-authoritative lease-fenced workers, Hybrid pgvector plus BM25 search, and a separate remote Docker executor—with `/readiness` verifying exact Alembic schema parity (`j9f7a263b56c`)."*
- **Technical Explanation:** Establishes systems-engineering depth before showing UI features.
- **Expected Result:** `/readiness` displays `schema_migrated: true`, `schema_revision: "j9f7a263b56c"`, and zero secret leakage.

### Scene 3 — Application Overview, Auth & Security Hygiene (`1:05 – 1:45` | `40s`)
- **Screen Content:** Tab 3 (`/login` -> `/chat`).
- **Actions:** Sign in as `demo_portfolio`, land on `/chat`, hit browser refresh (`F5`) to show session persistence, and briefly point out sidebar sections (`Chat`, `Library`, `Projects`, `Scheduled`, `Plugins`) and top-bar `WorkspaceSelector`.
- **Narration:** *"Authentication uses PyJWT HS256 and pbkdf2_sha256 password hashing. Notice there are zero tokens in URLs—file downloads enforce header-only Bearer auth, and real-time WebSockets exchange Bearer headers for 60-second single-use database tickets."*
- **Technical Explanation:** Demonstrates multi-tenant auth, session persistence, and credential hygiene.
- **Expected Result:** Instant login into `/chat`, clean reload persistence, `operational` status pill active.

### Scene 4 — Live Multi-Provider AI Conversation & Sharing (`1:45 – 2:30` | `45s`)
- **Screen Content:** `/chat` Conversation View.
- **Actions:** Submit prompt: *"Explain in 3 concise bullet points why lease fencing prevents split-brain bugs in distributed job queues."* Watch live SSE tokens stream in, pin the chat, and click **Share** to open the read-only `/share/[token]` link (then revoke it).
- **Narration:** *"Chat streams over unbuffered Server-Sent Events via our provider-neutral LLMRouter, which supports Groq, OpenAI, Anthropic, and local Ollama—failing over only on transient 429 or 5xx errors, while failing closed if a local-private prompt is requested without Ollama."*
- **Technical Explanation:** Proves real live LLM streaming, DB persistence, and revocable sharing.
- **Expected Result:** Sub-second first-token latency via Groq, persisted message turns, working share/revoke flow.

### Scene 5 — Document Intelligence, Upload & Outbox Lifecycle (`2:30 – 3:15` | `45s`)
- **Screen Content:** `/chat` -> **Library** view (`LibraryView.tsx`).
- **Actions:** Click **Upload a file**, select `docs/demo_assets/sample_knowledge_base.md` (`Project Horizon`), open the in-browser preview modal (`FilePreviewModal.tsx`), then trigger knowledge-base indexing.
- **Narration:** *"Files land in a pluggable StorageBackend scoped under `users/<user_id>/...` and render via authenticated Blob streams. When a user deletes a document, the API marks `deletion_status='DELETING'`, writes to our `StorageDeletionOutbox`, and returns HTTP 202 while a killable subprocess worker purges storage safely."*
- **Technical Explanation:** Shows tenant-isolated storage, header-only previewing, and crash-safe outbox deletion.
- **Expected Result:** `sample_knowledge_base.md` uploads cleanly and previews the exact synthetic canary text (`Quantum Orchid`, port `7741`, `Sapphire-7`).

### Scene 6 — Hybrid RAG Demonstration (`3:15 – 4:00` | `45s`)
- **Screen Content:** Split view or switch between `/chat` (asking about `Quantum Orchid port 7741`) and terminal/code showing `HybridRetriever` (`rag/retrieval.py`).
- **Actions:** Query the unique synthetic facts from `Project Horizon` (`TCP port 7741` and `Sapphire-7 cooling`) that cannot exist in any LLM's pretraining weights.
- **Narration:** *"Because `Quantum Orchid port 7741` and `Sapphire-7` are synthetic facts from our uploaded runbook, accurate retrieval proves real grounding. Sakura AI fuses PostgreSQL pgvector 1536-dimensional cosine similarity with Okapi BM25 via Reciprocal Rank Fusion—and if OpenAI embeddings aren't configured, it honestly stores NULL vectors and falls back cleanly to BM25."*
- **Technical Explanation:** Proves factual grounding, RRF rank fusion, and zero-fake-embedding integrity.
- **Expected Result:** Exact `7741` and `Sapphire-7` facts surfaced with strict per-user scoping.

### Scene 7 — Sakura Coding Engine & Sandbox Isolation (`4:00 – 4:55` | `55s`)
- **Screen Content:** `/chat` top-bar `WorkspaceSelector` + Swagger `/docs#/coding` (creating workspace, writing `calculator.py`, showing `../../.env` path traversal rejection, and queueing/cancelling a durable coding task).
- **Actions:** Create/select a coding workspace, demonstrate path-traversal rejection (`Path traversal detected`), enqueue a durable coding task (`taskId`), and show sequential `coding_task_events`.
- **Narration:** *"Sakura Code runs repository tasks through a standalone `coding-worker` that never touches `docker.sock`. Instead, shell and test commands cross an authenticated HTTP boundary to `sandbox-executor`, which launches ephemeral non-root UID 1001 containers with `--network none`, `--cap-drop ALL`, 2 CPUs, 512 MB RAM, 64 PIDs, and single-use Redis-consumed HMAC capability tokens for approved network commands."*
- **Technical Explanation:** Highlights the strongest systems-security boundary in the repository.
- **Expected Result:** Live workspace creation, path traversal blocked cleanly, durable job queued & event stream queryable.

### Scene 8 — Deep Architecture & 32-Table Schema Tour (`4:55 – 5:25` | `30s`)
- **Screen Content:** `docs/architecture/DATABASE_ER_DIAGRAM.md` & `anime-ai/docker-compose.prod.yml`.
- **Actions:** Briefly scroll the 32-table ER diagram and 10-service production Compose file.
- **Narration:** *"Under the hood, 11 sequential Alembic migrations manage 32 tables—including `user_usage_quotas`, `image_variation_batches` with SHA-256 request fingerprints, and `account_audit_events` that survive self-service account deletion."*
- **Technical Explanation:** Demonstrates schema rigor and operational completeness.
- **Expected Result:** Clean visual confirmation of relational and container topology.

### Scene 9 — Automated Testing & CI Evidence (`5:25 – 5:50` | `25s`)
- **Screen Content:** Tab 4 — GitHub Actions Run #41 (`46173060230`) showing all 4 green required jobs.
- **Actions:** Expand `Backend Tests & Schema Verification`, `Docker Sandbox E2E Integration`, and `Full-Stack Integration Tests` (`Verify Zero Orphaned Sandbox Child Containers`).
- **Narration:** *"Every push runs 253 local unit tests plus four required Linux CI pipelines testing real PostgreSQL 15 pgvector with zero skips, tamper-checked pg_restore backups, real non-root Docker sandbox execution, and unmocked Playwright browser E2E—verifying zero orphaned containers."*
- **Technical Explanation:** Anchors all claims in third-party verifiable GitHub Actions logs.
- **Expected Result:** All 4 CI checkmarks and step logs clearly visible.

### Scene 10 — Closing Summary & Honest Next Steps (`5:50 – 6:15` | `25s`)
- **Screen Content:** Root GitHub `README.md`.
- **Actions:** Show the Engineering Case Study link and Project Status (`Release Candidate`).
- **Narration:** *"Sakura AI is currently an automated-CI and UAT-verified Release Candidate; next on the roadmap are controlled private staging deployment and upgrading Next.js 14 to 16. All source code, architecture deep dives, and UAT evidence are linked in the repository README—thanks for watching."*
- **Technical Explanation:** Leaves interviewers with high trust via transparent engineering maturity.
- **Expected Result:** Clean fade-out on repository header.

---

## 3. Quick Shot List Summary

| Shot # | Timestamp | View / Tab | Core Proof Point |
| --- | --- | --- | --- |
| 1 | `0:00–0:30` | Landing (`/`) | Product scope & UI polish |
| 2 | `0:30–1:05` | Architecture Mermaid + `/readiness` | 10-service split & `j9f7a263b56c` parity |
| 3 | `1:05–1:45` | `/login` -> `/chat` + reload | `PyJWT` HS256, header-only auth, WS tickets |
| 4 | `1:45–2:30` | `/chat` SSE stream + `/share/[token]` | Multi-provider routing & revocable shares |
| 5 | `2:30–3:15` | `LibraryView` + `FilePreviewModal` | Scoped storage, Blob preview, `HTTP 202` outbox |
| 6 | `3:15–4:00` | Canary RAG (`7741`, `Sapphire-7`) | `pgvector` + Okapi BM25 + RRF grounding |
| 7 | `4:00–4:55` | Workspace tools + traversal block | `sandbox-executor`, `UID 1001`, `--network none` |
| 8 | `4:55–5:25` | 32-table ER + `docker-compose.prod.yml` | ACID schema & multi-worker topology |
| 9 | `5:25–5:50` | GitHub Actions Run #41 (`46173060230`) | Real PG15, Docker E2E, Playwright, `0` orphans |
| 10 | `5:50–6:15` | Root `README.md` | Release candidate status & documentation links |
