# AEGIS (DevGuard + CodeGuard)

**Trustworthy Multi-Agent AI for Automated CI/CD Incident Diagnosis, Security Governance & Remediation**

Detect CI/CD failures, investigate root causes with grounded Hybrid RAG, enforce deterministic risk governance, open/merge/close real GitHub Pull Requests, and record every action in a tamper-evident SHA-256 audit ledger.

---

## 1. Live Deployment (Phase 1 Production)

| Layer | Platform | Details |
|---|---|---|
| **Frontend** | Vercel | React 18 + Vite 5 + Tailwind CSS — [https://aegis-application.vercel.app](https://aegis-application.vercel.app) |
| **Backend API** | Render (`aegis-api`) | FastAPI + Uvicorn container (`ghcr.io/gowthamone7/aegis:latest`) — proxied via `dashboard/vercel.json` (`https://aegis-api-xyx4.onrender.com/api/*`) |
| **Database** | Render PostgreSQL | `aegis_db` (SQLAlchemy 2.0 + `psycopg` 3 + Alembic migrations) |
| **Container Registry** | GHCR | `ghcr.io/gowthamone7/aegis:latest` & `sha-<commit>` (published automatically by GitHub Actions on push to `main`) |

---

## 2. Architecture

```text
                                 ┌─────────────────────────────────────────┐
                                 │         User Browser (SPA)              │
                                 └───────────────────┬─────────────────────┘
                                                     │ HTTPS
                                                     ▼
                                 ┌─────────────────────────────────────────┐
                                 │   Vercel (dashboard/)                   │
                                 │   React 18 + Vite + Tailwind CSS        │
                                 │   vercel.json rewrite: /api/* ────────┐ │
                                 └───────────────────────────────────────┼─┘
                                                                         │ REST + SSE
                                                                         ▼
┌────────────────────────────────────────────────────────────────────────────────────────┐
│              Render `aegis-api` — Docker (`ghcr.io/gowthamone7/aegis:latest`)          │
│              FastAPI + Uvicorn (`ai-service/eka/api.py`, port 8000)                    │
│                                                                                        │
│  ┌──────────────────────┐  ┌──────────────────────────┐  ┌──────────────────────────┐  │
│  │ Auth & Multi-Tenant  │  │ 3-Tier Risk Policy Gate  │  │ SHA-256 Forward-Chained  │  │
│  │ RBAC + Invites +     │  │ ALLOW >= 0.85            │  │ Audit Ledger             │  │
│  │ OAuth 2.0 (HS256 JWT)│  │ CONFIRM 0.60 - 0.85      │  │ H_i = SHA256(H_{i-1}||d) │  │
│  │                      │  │ BLOCK < 0.60 / threat    │  │                          │  │
│  └──────────────────────┘  └──────────────────────────┘  └──────────────────────────┘  │
│                                                                                        │
│  ┌──────────────────────────────────────────────────────────────────────────────────┐  │
│  │                   5-Agent Remediation Pipeline (Live SSE Trace)                  │  │
│  │  1. Research (Hybrid RAG) → 2. Context Builder → 3. Reasoning (LLM)              │  │
│  │  → 4. Security (Injection / Citations / RBAC) → 5. Executor (Policy & GitHub PR) │  │
│  └──────────────────────────────────────────────────────────────────────────────────┘  │
└──────┬─────────────────────┬──────────────────────┬───────────────────────┬────────────┘
       │ psycopg 3           │ HTTPS                │ REST API              │ OAuth 2.0
       ▼                     ▼                      ▼                       ▼
┌─────────────┐     ┌──────────────────┐   ┌─────────────────┐   ┌───────────────────────┐
│ PostgreSQL  │     │ Groq / Ollama    │   │ GitHub API      │   │ GitHub & Google       │
│ (`aegis_db`)│     │ LLMs & Embeds    │   │ (Branches, PRs, │   │ OAuth 2.0 Providers   │
│ on Render   │     │ (+ Offline Mode) │   │ Merge / Close)  │   │ (Verified Email SSO)  │
└─────────────┘     └──────────────────┘   └─────────────────┘   └───────────────────────┘
```

---

## System Architecture

AEGIS uses a decoupled 3-tier cloud architecture separating the React frontend, the containerized FastAPI agent backend, and PostgreSQL storage:

```mermaid
flowchart TB
    User(["Developer / Manager Browser"])
    
    subgraph Frontend ["Frontend (Vercel)"]
        UI["React + Vite + Tailwind CSS\n(aegis-application.vercel.app)"]
    end

    subgraph Backend ["Backend (Render — Docker Container)"]
        API["FastAPI + Uvicorn\nREST API + SSE Live Trace Stream"]
        Auth["OAuth 2.0 & RBAC\n(developer / manager)"]
        Pipeline["5-Agent Remediation Pipeline"]
    end

    subgraph Data ["Data Layer (Render)"]
        DB[("PostgreSQL\n(aegis_db)")]
    end

    subgraph External ["External Services & LLMs"]
        Groq["Groq Cloud API\n(openai/gpt-oss-20b)"]
        Ollama["Ollama Local Fallback\n(qwen2.5:3b)"]
        GH["GitHub REST API\n(Branches & Pull Requests)"]
        OAuth["GitHub / Google OAuth 2.0"]
    end

    User -->|HTTPS| UI
    UI -->|REST + SSE| API
    API --> Auth
    Auth <--> OAuth
    API --> Pipeline
    API <--> DB
    Pipeline <--> Groq
    Pipeline -.->|Fallback| Ollama
    Pipeline <--> GH
```

---

## 3. Key Phase 1 Features

- **Multi-Tenant RBAC & OAuth 2.0 SSO:**
  - Tenant-isolated roles (`viewer`, `developer`, `manager`, `admin`) enforced server-side from the database on every request via HS256 JWTs (`ai-service/eka/auth.py`).
  - Verified **GitHub** (`/user` + `/user/emails`) and **Google** (`/v1/userinfo`) OAuth 2.0 sign-in (`ai-service/eka/oauth.py`) with `HttpOnly`, `SameSite=Lax` CSRF state cookies. Existing users keep their stored tenant and role; new SSO users default to `OAUTH_DEFAULT_TENANT` with role `developer`.
- **One-Time Expiring Invite Links:**
  - Managers and admins generate single-use invite links saved to PostgreSQL (`user_invites`) via `POST /api/invites` (only SHA-256 `token_hash` is persisted; raw tokens are returned once).
  - Supports preview (`GET /api/invites/preview/{token}`), revocation (`DELETE /api/invites/{invite_id}`), atomic consumption during `POST /api/auth/signup`, and cleanup via `python -m eka.maintenance`.
- **5-Agent Remediation Pipeline with Live SSE Trace Streaming:**
  1. **Research Agent** — Parallel Hybrid RAG (`BM25Okapi` + dense vector cosine similarity via `nomic-embed-text` / `HashingEmbedder` + Reciprocal Rank Fusion `k=60`).
  2. **Context Builder** — Safe repository/file context retrieval scoped against path traversal.
  3. **Reasoning Agent** — Structured diagnosis through the unified LLM provider interface (`Groq`, `Ollama`, or deterministic `offline` fallback).
  4. **Security Agent** — Prompt-injection scanning, citation verification, output secret redaction (`sanitize_for_output`), and RBAC/tool policy checks.
  5. **Executor Agent** — Validates incident existence & tenant ownership, enforces risk gating, queues approvals, or executes GitHub remediation.
  - Streams live step events over Server-Sent Events (`GET /api/incidents/{incident_id}/stream`, consumed via `fetch` + `ReadableStream` so JWTs stay in the `Authorization` header).
- **3-Tier Risk Governance Gate:**
  - **`ALLOW` (`>= 0.85`):** Permitted to execute remediation automatically when security invariants pass.
  - **`CONFIRM` (`0.60 – 0.85`):** Paused in `AWAITING_APPROVAL` for explicit manager/admin authorization.
  - **`BLOCK` (`< 0.60` or prompt injection / security threat):** Hard-blocked deterministically regardless of LLM confidence score.
- **Full-Height Incident Investigation Drawer:**
  - Rendered via React `createPortal` in `dashboard/src/pages/IncidentsPage.jsx` with four tabs:
    - **Overview & Root Cause**
    - **CodeGuard Patch**
    - **5-Agent Trace** (live SSE stream + replay)
    - **Governance & Approval**
- **GitHub PR Lifecycle & SHA-256 Audit Ledger:**
  - Creates branches/PRs (`Gowthamone7/EKA-DevGuard`), fetches live PR status, and provides in-UI **Approve & Merge PR** (`POST /api/incidents/{id}/pr/merge`) and **Reject & Close PR** (`POST /api/incidents/{id}/pr/reject`) controls for managers/admins.
  - Every auth, invite, pipeline, approval, and PR event is written to the forward-chained SHA-256 `audit_log` and verifiable via `GET /api/audit/verify`.

---

## 4. Tech Stack

| Category | Technology |
|---|---|
| **Frontend** | React 18, Vite 5, Tailwind CSS 3, React Router 6, Lucide React |
| **Backend** | Python 3.14, FastAPI, Uvicorn, Pydantic v2 (`pydantic-settings`), `httpx` |
| **Database & Migrations** | PostgreSQL (`postgres:16-alpine` in Docker / Render PostgreSQL), SQLAlchemy 2.0, `psycopg` 3, Alembic |
| **AI & Retrieval** | Groq API, Ollama (`qwen2.5:3b`, `nomic-embed-text`), `rank-bm25` (`BM25Okapi`) + RRF Hybrid RAG, deterministic offline fallback |
| **Security & Auth** | `bcrypt`, `PyJWT` (HS256), GitHub & Google OAuth 2.0, HMAC SHA-256 webhooks, SHA-256 audit hash chain |
| **CI/CD & Packaging** | GitHub Actions (`.github/workflows/ci.yml`), multi-stage `Dockerfile`, `docker-compose.yml`, GHCR, Vercel, Render |

### Why Docker?

- **Environment Parity:** Runs the exact same Python 3.14 + Node 20 multi-stage Linux image locally, in CI, and on Render — eliminating "works on Windows, breaks on Linux" issues (e.g., native wheels, line endings, path resolution, and static dashboard serving).
- **Automated CI/CD to GHCR:** Every push to `main` runs `backend-tests` (against a `postgres:16` service container) and `frontend-build`; only when both pass does GitHub Actions build and push `ghcr.io/gowthamone7/aegis:latest` and `sha-<commit>`.
- **Portability:** A single container serves both the FastAPI REST/SSE API and the compiled `dashboard/dist` bundle, making AEGIS deployable unchanged to Render, Docker Compose, Fly.io, Cloud Run, or any Kubernetes cluster.

---

## 5. Local Development (Windows PowerShell)

### Backend (`ai-service/`)

```powershell
cd C:\RIO\engineering-knowledge-agent\ai-service
python -m pip install -r requirements.txt
python -m alembic upgrade head
python -m uvicorn eka.api:app --reload --host 127.0.0.1 --port 8000
```

### Frontend (`dashboard/`)

In a second PowerShell window (Vite proxies `/api` and `/webhooks` to `http://localhost:8000`):

```powershell
cd C:\RIO\engineering-knowledge-agent\dashboard
npm ci
npm run dev
```

Open **`http://localhost:5173`** (or run `npm run build` to have FastAPI serve `dashboard/dist/` directly at `http://127.0.0.1:8000`).

### Docker Compose (Full Local Stack)

```powershell
cd C:\RIO\engineering-knowledge-agent
Copy-Item .env.example .env   # Fill in secrets before production use
docker compose up --build
```

### Tests & Database Maintenance

```powershell
# Backend pytest suite (isolated onto aegis_test_db)
cd C:\RIO\engineering-knowledge-agent\ai-service
python -m pytest tests -q

# Clean up expired unused invites
python -m eka.maintenance
# (Or inside Docker Compose)
docker compose exec aegis python -m eka.maintenance

# Timestamped local PostgreSQL backup (writes to gitignored backups/)
cd C:\RIO\engineering-knowledge-agent
.\scripts\backup_db.ps1
```

### Key Environment Variables (see `.env.example`)

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | PostgreSQL connection URL (`postgresql+psycopg://...`) |
| `JWT_SECRET` | HS256 signing secret (required `>= 32` bytes when `ENV` is `staging`/`prod`) |
| `ENV` | `dev`, `staging`, or `prod` |
| `SEED_DEMO_USERS` | `false` by default; `true` enables demo user seeding |
| `LLM_PROVIDER`, `GROQ_API_KEY`, `GROQ_MODEL` | LLM routing (`auto`, `groq`, `ollama`, `offline`) |
| `OLLAMA_BASE_URL`, `OLLAMA_MODEL`, `OLLAMA_EMBED_MODEL` | Local Ollama inference and embedding config |
| `EMBEDDINGS` | `hashing`, `ollama`, or `fastembed` |
| `GITHUB_TOKEN`, `GITHUB_REPOS`, `WEBHOOK_SECRET` | GitHub REST API remediation & HMAC webhook verification |
| `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET` | Optional GitHub OAuth 2.0 SSO |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Optional Google OAuth 2.0 SSO |
| `OAUTH_REDIRECT_BASE_URL`, `OAUTH_DEFAULT_TENANT` | OAuth callback base URL & default tenant for new SSO users |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_USE_TLS` | Optional SMTP email delivery for invites |
| `RESEND_API_KEY` | Optional Resend HTTPS API key (port `443`) for invite emails |

---

## 6. Phase 2 Roadmap

- **Automated Invite Email Delivery (Resend HTTPS API):** `ai-service/eka/mailer.py` already supports the **Resend HTTPS API** (`https://api.resend.com/emails`, port `443`) via `RESEND_API_KEY` (or `SMTP_HOST=smtp.resend.com`) alongside generic `smtplib` SMTP — because Render blocks outbound SMTP ports `465`/`587`. Phase 2 will finalize custom-domain DNS verification and enable fully automated transactional invite emails in production.
- **Additional Enhancements:** Async/queued background remediation runs, expanded CodeGuard multi-file patch synthesis, Slack/alert webhook routing, and scheduled invite/audit maintenance jobs.

---

## Academic Context

- **Team:** Gowtham M S, Gowtham K C, Jayaprakash L, Ganesh Hugar (B.Tech CSE, REVA University)
- **Supervisor:** Ravindra Kumar Agriya
