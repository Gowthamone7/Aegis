<p align="center">
  <img src="dashboard/public/aegis-logo.png" alt="AEGIS logo" width="200">
</p>

# AEGIS

**An AI assistant that finds out why a software update failed, suggests a fix, and asks a person before doing anything it isn’t sure about.**

[Try the live demo](https://aegis-application.vercel.app)

<!-- Add a screenshot or short GIF here -->

## The problem

Apps are updated all the time. Before an update reaches users, it goes through a series of automatic checks, a bit like quality control in a factory. Developers call this **CI/CD**.

When a check fails, the update stops. Someone then has to read long error messages, work out what broke and fix it. This takes time, and everyone waiting for the update is stuck.

## Our solution

AEGIS does the first round of detective work. It reads the failure, looks for the cause, writes a suggested fix and checks that the fix is safe to act on.

Think of it as a junior engineer who works quickly but has a strict supervisor.

## How it works

Five AI “agents” (helpers with one job each) pass the problem along:

1. **The Researcher** searches for information related to the failure.
2. **The Organiser** gathers the relevant project files.
3. **The Investigator** works out what went wrong and suggests a fix.
4. **The Guard** looks for tricks, leaked passwords, unsupported claims and missing permissions.
5. **The Doer** carries out the fix, but only as far as the rules allow.

You can watch each step happen live on screen.

## People stay in control

Each suggested fix gets a confidence score from 0 to 1, and that decides what happens next.

| Signal | Score | What happens |
|---|---|---|
| 🟢 Go | 0.85 or higher, and safety checks pass | AEGIS can act on its own |
| 🟡 Ask first | From 0.60 up to 0.85 | A manager must approve |
| 🔴 Stop | Below 0.60, or any threat found | AEGIS is blocked |

AEGIS also keeps a **logbook** of sign-ins, invites, AI actions and approvals. Each entry is linked to the one before it, so changes to past entries can be detected.

## An example

*This is an illustration.* An update fails late at night because a required software component is missing. AEGIS spots the error, traces it to the missing item and drafts the correction. It isn’t fully certain, so it waits. In the morning, a manager reads the explanation and clicks **Approve**.

## Who it helps

- **Developers** spend less time digging through error messages.
- **Managers** see what the AI wants to do and can say yes or no.
- **Organisations** get a record of who approved what.

## What’s next

- Sending invitation emails automatically
- Alerts in team chat tools such as Slack
- Handling fixes that span several files

## Team

Gowtham M S, Gowtham K C, Jayaprakash L, Ganesh Hugar (B.Tech CSE, REVA University)

**Supervisor:** Ravindra Kumar Agriya

---

## For developers

Everything below is technical detail for running the project.

### Architecture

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

### Tech stack

| Area | Technology |
|---|---|
| Frontend | React 18, Vite 5, Tailwind CSS 3, React Router 6 |
| Backend | Python 3.14, FastAPI, Pydantic v2, httpx |
| Data | PostgreSQL, SQLAlchemy 2.0, psycopg 3, Alembic |
| AI | Groq, Ollama (`qwen2.5:3b`, `nomic-embed-text`), `rank-bm25` |
| Security | bcrypt, PyJWT (HS256), OAuth 2.0, HMAC-signed webhooks |
| Delivery | GitHub Actions, Docker, GHCR, Render, Vercel |

### Quick start

#### Docker (recommended)

```bash
git clone <your-repo-url> aegis
cd aegis
cp .env.example .env    # fill in your secrets
docker compose up --build
```

Then open `http://localhost:8000`.

#### Without Docker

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

### Configuration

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

### Testing and maintenance

```bash
cd ai-service
python -m pytest tests -q      # uses a separate test database
python -m eka.maintenance      # removes expired, unused invites
```

On Windows, `.\scripts\backup_db.ps1` writes a timestamped database backup to `backups/`.

CI runs backend tests and the frontend build on pushes to `main`, and publishes `ghcr.io/gowthamone7/aegis` only if both pass.
