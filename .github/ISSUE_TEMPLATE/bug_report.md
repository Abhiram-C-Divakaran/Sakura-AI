---
name: Bug Report
about: Report a reproducible defect in Sakura AI backend, frontend, workers, or sandbox
title: "[BUG] "
labels: bug
---

## Summary
A clear, concise description of the defect.

## Component
- [ ] Backend API (`anime-ai/backend/api/`)
- [ ] Durable Workers / Scheduler / Outbox (`tasks/`, `media/`, `services/`)
- [ ] Hybrid RAG / `pgvector` (`rag/`, `database/`)
- [ ] Sakura Coding Engine / Docker Sandbox (`coding/`, `sandbox/`)
- [ ] Next.js Frontend (`anime-ai/frontend/`)
- [ ] Docker Compose / CI (`.github/workflows/ci.yml`)

## Steps to Reproduce
1. Environment (`SQLite local dev` or `PostgreSQL 15 + Docker`):
2. Command or HTTP request:
3. Observed result:
4. Expected result:

## Logs / Evidence
*(Ensure all API keys, JWTs, and `.env` secrets are redacted before pasting logs.)*
