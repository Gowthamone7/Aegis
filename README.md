# AEGIS (DevGuard + CodeGuard)

**Multi-agent AI that diagnoses CI/CD failures and proposes fixes, with rules deciding what it is allowed to do.**

[Live demo](https://aegis-application.vercel.app) · [How it works](#how-it-works) · [Quick start](#quick-start) · [Configuration](#configuration)

<!-- Add a screenshot or short GIF of the incident drawer with the live agent trace here -->

## Why AEGIS

When a pipeline fails, someone has to read logs, find the cause, write a fix and get it approved. An LLM can speed this up, but it shouldn't get unchecked write access to your repository.

AEGIS investigates the failure, drafts a patch and then passes it through a policy gate before anything touches GitHub. Auth, invite, pipeline, approval and PR events are logged to a hash-chained audit ledger.

## How it works

Five agents run in sequence, and each step streams live to the dashboard.

| Step | Agent | What it does |
|---|---|---|
| 1 | **Research** | Hybrid retrieval: BM25 and vector search, merged with Reciprocal Rank Fusion (`k=60`) |
| 2 | **Context Builder** | Collects repository files, scoped against path traversal |
| 3 | **Reasoning** | Produces a structured diagnosis (Groq, Ollama or offline fallback) |
| 4 | **Security** | Scans for prompt injection, verifies citations, redacts secrets, checks permissions |
| 5 | **Executor** | Checks tenant ownership, applies the risk gate, opens the GitHub PR |

### Risk gate

| Decision | Condition | Result |
|---|---|---|
| `ALLOW` | score ≥ 0.85 and security checks pass | Remediation runs automatically |
| `CONFIRM` | 0.60 ≤ score < 0.85 | Waits for a manager or admin |
| `BLOCK` | score < 0.60, or any detected threat | Stopped, whatever the model's confidence |

## Features

- **Governed PR lifecycle:** create branches and PRs, track status, then approve and merge or reject and close from the UI.
- **Live investigation view:** root cause, patch, agent trace (with replay) and approval controls in one drawer.
- **Multi-tenant access control:** `viewer`, `developer`, `manager` and `admin` roles, enforced server-side on every request.
- **Sign-in:** GitHub and Google OAuth 2.0, plus single-use expiring invite links (only token hashes are stored).
- **Audit ledger:** each entry includes the previous entry's SHA-256 hash. Verify the chain at `GET /api/audit/verify`.

## Architecture

```mermaid
flowchart LR
    User([Browser]) --> UI[React dashboard<br/>Vercel]
    UI -->|REST + SSE| API[FastAPI<br/>Docker on Render]
    API --> Agents[5-agent pipeline]
    API --> DB[(PostgreSQL)]
    API --> OAuth[GitHub / Google OAuth]
    Agents --> LLM[Groq / Ollama / offline]
    Agents --> GH[GitHub API]
```

## Tech stack

| Area | Technology |
|---|---|
| Frontend | React 18, Vite 5, Tailwind CSS 3, React Router 6 |
| Backend | Python 3.14, FastAPI, Pydantic v2, httpx |
| Data | PostgreSQL, SQLAlchemy 2.0, psycopg 3, Alembic |
| AI | Groq, Ollama (`qwen2.5:3b`, `nomic-embed-text`), `rank-bm25` |
| Security | bcrypt, PyJWT (HS256), OAuth 2.0, HMAC-signed webhooks |
| Delivery | GitHub Actions, Docker, GHCR, Render, Vercel |

## Quick start

### Docker (recommended)

```bash
git clone <your-repo-url> aegis
cd aegis
cp .env.example .env    # fill in your secrets
docker compose up --build
```

Then open `http://localhost:8000`.

### Without Docker

You need Python 3.14, Node 20 and a running PostgreSQL, with `DATABASE_URL` set.

```bash
# Terminal 1: backend
cd ai-service
python -m pip install -r requirements.txt
python -m alembic upgrade head
python -m uvicorn eka.api:app --reload --port 8000

# Terminal 2: frontend
cd dashboard
npm ci
npm run dev             # http://localhost:5173
```

## Configuration

See `.env.example` for the full list.

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | `postgresql+psycopg://...` |
| `JWT_SECRET` | Signing secret, at least 32 bytes in staging and prod |
| `ENV` | `dev`, `staging` or `prod` |
| `LLM_PROVIDER` | `auto`, `groq`, `ollama` or `offline` |
| `GROQ_API_KEY`, `GROQ_MODEL` | Groq settings |
| `GITHUB_TOKEN`, `GITHUB_REPOS`, `WEBHOOK_SECRET` | Remediation and webhook verification |

<details>
<summary>Optional settings</summary>

| Variable | Purpose |
|---|---|
| `OLLAMA_BASE_URL`, `OLLAMA_MODEL`, `OLLAMA_EMBED_MODEL` | Local inference |
| `EMBEDDINGS` | `hashing`, `ollama` or `fastembed` |
| `SEED_DEMO_USERS` | Seed demo accounts (default `false`) |
| `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET` | GitHub sign-in |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Google sign-in |
| `OAUTH_REDIRECT_BASE_URL`, `OAUTH_DEFAULT_TENANT` | OAuth callback URL and default tenant |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_USE_TLS` | Invite email over SMTP |
| `RESEND_API_KEY` | Invite email over HTTPS |

</details>

## Testing and maintenance

```bash
cd ai-service
python -m pytest tests -q      # uses a separate test database
python -m eka.maintenance      # removes expired, unused invites
```

On Windows, `.\scripts\backup_db.ps1` writes a timestamped database backup to `backups/`.

CI runs backend tests and the frontend build on pushes to `main`, and publishes `ghcr.io/gowthamone7/aegis` only if both pass.

## Roadmap

- Automated invite emails in production (pending custom-domain DNS verification)
- Background and queued remediation runs
- Multi-file patches in CodeGuard
- Slack and alert webhooks
- Scheduled maintenance jobs

## Team

Gowtham M S, Gowtham K C, Jayaprakash L, Ganesh Hugar (B.Tech CSE, REVA University)

**Supervisor:** Ravindra Kumar Agriya
