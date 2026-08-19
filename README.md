# AI Student Video Assessment & Project Evaluation Tracker

An AI-powered application that evaluates students' project-explanation video
transcripts against **their own project**, question by question, and produces a
defensible, evidence-based score plus A1/A2 routing.

Two logical AI agents power the system (both live in the same backend):

- **Agent 1 – Project Context Agent** — statically analyzes each student's GitHub
  repository and produces a structured project profile (cached by commit SHA).
- **Agent 2 – Evaluation Agent** — scores each answer using three sources of
  evidence: the transcript, the student's project context, and the
  question-specific rubric.

> Neon PostgreSQL is the **primary datastore and source of truth**. Google Sheets
> is an **input source only** (CSV/XLSX upload).

---

## 1. Architecture

```
 React + TypeScript (Vite)          <-- browser only talks to the backend
        │  HTTP /api/*
        ▼
 FastAPI backend  ──────────────────────────────────────────────
   routers/      REST endpoints
   services/     importer · project_agent (Agent 1) · evaluation_agent (Agent 2)
                 assessment (orchestration) · gemini_client · github_client
   scoring.py    pure routing logic (A1/A2/INCOMPLETE)
   question_bank data-driven questions + rubric
        │              │                    │
        ▼              ▼                    ▼
 Neon PostgreSQL   Google Gemini      GitHub REST API
 (source of truth) (AI evaluation)    (static repo read)
```

Full detail in [ARCHITECTURE.md](ARCHITECTURE.md),
[DATABASE.md](DATABASE.md), and [EVALUATION.md](EVALUATION.md).

## 2. Technology stack

| Layer     | Choice                                             |
|-----------|----------------------------------------------------|
| Backend   | Python 3.11+, FastAPI, SQLAlchemy 2.0, psycopg 3   |
| Database  | Neon PostgreSQL (JSONB for structured AI output)   |
| AI        | Google Gemini (`google-generativeai`)              |
| Repo read | GitHub REST API (static, sandbox-free)             |
| Frontend  | React 18 + TypeScript, Vite, React Router          |
| Tests     | pytest (run on SQLite, no live credentials needed) |

## 3. Environment variables

Copy `backend/.env.example` to `.env` **in the project root** (`D:\project tracker\.env`)
and fill in values. The backend reads the root `.env` automatically.

| Variable | Required | Description |
|----------|----------|-------------|
| `DATABASE_URL` | **Yes** | Neon PostgreSQL connection string |
| `GEMINI_API_KEY` | **Yes (for AI)** | Google Gemini API key |
| `GEMINI_MODEL` | No | Default `gemini-2.5-flash` |
| `GITHUB_TOKEN` | No | Raises GitHub rate limits / private repos |
| `MAX_CONCURRENT_EVALUATIONS` | No | Batch concurrency (default 3) |
| `EVALUATOR_VERSION` | No | Bump to force re-evaluation (default `v1`) |
| `CORS_ORIGINS` | No | Allowed frontend origins |
| `MAX_UPLOAD_MB` | No | Upload size limit (default 10) |

**Secrets are never logged, printed, committed, or sent to the frontend or Gemini.**

## 4. Neon PostgreSQL setup

1. Create a project at <https://console.neon.tech>.
2. Copy the connection string (it looks like
   `postgresql://user:pass@ep-xxx.region.aws.neon.tech/neondb?sslmode=require`).
3. Paste it as `DATABASE_URL` in `.env`. The app rewrites the driver prefix to
   `postgresql+psycopg://` automatically.

## 5. Database migration

Tables are created automatically on backend startup (`init_db()` runs
`Base.metadata.create_all`). No manual migration step is required for first run.
For schema evolution you can add Alembic later; the models live in
`backend/app/models.py`.

## 6. Local development

### Backend
```bash
cd backend
python -m venv .venv
.venv\Scripts\activate           # Windows (PowerShell/CMD)
# source .venv/bin/activate      # macOS/Linux
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```
Open <http://localhost:8000/docs> for interactive API docs, and
<http://localhost:8000/api/health> to confirm DB + Gemini configuration.

### Frontend
```bash
cd frontend
npm install
npm run dev            # http://localhost:5173  (proxies /api to :8000)
```

### Seed demo data (no credentials needed)
```bash
cd backend
python seed.py         # creates 1 student, 10 answers, 3 submissions, full A1 result
```

## 7. How to import a spreadsheet

Use the **Import** page in the UI, or the API directly.

- **Student master data** (`kind = students`): columns like
  `student_email, mentor_email, university, project_url, project_name, track, deadline`.
- **Submissions** (`kind = submissions`): columns like
  `Timestamp, Email address, Q1 … Q10`. Empty question cells are allowed —
  students submit across multiple days.

Column detection is case/format flexible (`Q1`, `question 1`, `q_1` all work).
Imports are **idempotent**: re-uploading the same file creates no duplicate
students or submissions. Rows without a valid email are marked **unmatched** and
shown for review.

Sample files: `backend/sample_data/students.csv`, `backend/sample_data/submissions.csv`.

## 8. How GitHub project analysis works (Agent 1)

`POST /api/projects/{id}/analyze` fetches (via the GitHub REST API) the README,
manifests (`package.json`, `requirements.txt`, …), a bounded directory tree, and
the highest-signal source files — **ignoring** `node_modules`, `.git`, build
artifacts, binaries, and **`.env`/secret files**. It never clones, installs, or
executes code. Gemini condenses this into a structured profile stored in
`projects.project_context`. Results are cached by `analyzed_commit_sha`; an
unchanged repo is not re-analyzed. Missing information is marked `UNKNOWN`
rather than hallucinated.

## 9. How Gemini evaluation works (Agent 2)

For each answer, the evaluator sends the question, its exactly-3 rubric points,
the student's project context, and the transcript. It returns structured JSON:
score (0–5), per-rubric evidence, project-consistency status, missing points,
reasoning, review flags, and confidence. Scores are only awarded for what the
student actually said; project context is used to **verify** claims, not to fill
gaps. See [EVALUATION.md](EVALUATION.md).

## 10. How to run tests

```bash
cd backend
.venv\Scripts\activate
pytest
```
Tests run entirely on a throwaway SQLite database with a deterministic fake AI —
**no Neon or Gemini credentials required**. Coverage includes scoring/routing,
import idempotency, duplicate detection, multi-submission handling, question
mapping, mandatory-question logic, A1/A2 routing, incomplete assessments, Gemini
JSON parsing, evaluation caching/retry, and manual override.

## 11. How to run the frontend

See §6. `npm run build` produces a production bundle in `frontend/dist`.

## 12. How to run the backend

See §6. Production example:
```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 2
```

## 13. Deployment

- **Backend**: any host that runs Python (Render, Railway, Fly.io, a VM). Set the
  environment variables from §3. Point `DATABASE_URL` at Neon.
- **Frontend**: `npm run build` and serve `frontend/dist` as static files
  (Vercel, Netlify, Nginx). Set `VITE_API_TARGET` / a reverse proxy so `/api`
  reaches the backend.
- Restrict `CORS_ORIGINS` to your deployed frontend origin.

## 14. Troubleshooting

| Symptom | Fix |
|---------|-----|
| `/api/health` shows `database_connected: false` | Check `DATABASE_URL`; Neon requires `sslmode=require`. |
| `gemini_configured: false` | Set `GEMINI_API_KEY` in `.env`. |
| Evaluation returns 502 / answers show `ERROR` | Transient Gemini error — click **Re-evaluate** or run batch again; data is preserved. |
| Import says "Could not find an email column" | Ensure a header like `Email address` / `student_email` exists. |
| GitHub analysis `UNAVAILABLE` | Repo is private or URL invalid; set `GITHUB_TOKEN` or fix the URL. Evaluation still proceeds on available evidence. |

---

### Acceptance checklist (all implemented)

Import master data & submissions · idempotent re-import · multiple submissions
per student · project analysis + cached context · per-question AI scores with
rubric evidence, project consistency, missing points, reasoning, confidence ·
INCOMPLETE vs A1/A2 routing · mandatory-question enforcement · manual override
preserving AI score & history · re-run failed evaluations · batch evaluation with
bounded concurrency · CSV export · tests green.
