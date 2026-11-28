# Contributing to Sakura AI

Thank you for your interest in contributing to **Sakura AI**.

---

## 1. Development Workflow & Branch Governance

- **`main` is protected:** Direct pushes to `main` are disabled. Every change requires a pull request with at least **1 approving review** and **4/4 passing required GitHub Actions CI checks**:
  1. `Backend Tests & Schema Verification`
  2. `Frontend Typecheck & Build`
  3. `Docker Sandbox E2E Integration`
  4. `Full-Stack Integration Tests`
- **Schema Changes:** Never rely on `Base.metadata.create_all()` for production schemas. Every SQLAlchemy model change in `anime-ai/backend/database/models.py` must include an Alembic migration in `anime-ai/backend/alembic/versions/` and pass `tests/test_schema_parity.py` on both SQLite and PostgreSQL 15.
- **Security Invariants:**
  - Never commit `.env` files, API keys, JWTs, or database credentials.
  - Maintain strict `user_id` ownership checks (`auth/authorization.py`) on all tenant resources.
  - Never pass JWTs in URL query strings (`?token=`); use `Authorization: Bearer` headers or single-use tickets.
  - Never mount `/var/run/docker.sock` into `backend` or worker containers outside `sandbox-executor`.

---

## 2. Local Verification Before Opening a PR

### Backend Checks
```bash
cd anime-ai/backend
python -m compileall -q . ../ops/scripts
DATABASE_URL=sqlite:///./tmp_test.db ENVIRONMENT=development python -m unittest discover -s tests -p "test_*.py" -v
```

### Frontend Checks
```bash
cd anime-ai/frontend
npm run typecheck
npm run lint
npm run build
```

### Live Pre-Flight Smoke Check (When Running Local Servers)
```bash
python docs/demo_assets/preflight_check.py
```

---

## 3. Pull Request Checklist

- [ ] Code compiles cleanly and passes backend unit tests + frontend `typecheck`, `lint`, and `build`.
- [ ] New security boundaries or bug fixes include deterministic regression tests.
- [ ] Documentation (`README.md`, `docs/portfolio/`, or `docs/architecture/`) is updated if public APIs, capabilities, or schemas changed.
- [ ] Capabilities and readiness endpoints remain truthful (no mock fallbacks masquerading as live integrations).
