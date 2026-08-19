# Architecture

## Overview

A three-tier application. The browser talks **only** to the backend; the backend
owns all access to Neon PostgreSQL, Google Gemini, and GitHub.

```
Frontend (React/TS)  →  Backend API (FastAPI)  →  Services  →  DB / Gemini / GitHub
```

This satisfies the security requirement that the frontend never touches Gemini or
the database directly, and secrets stay server-side.

## Backend layout

```
backend/app/
  main.py            FastAPI app, CORS, global error handling, startup init_db
  config.py          env-driven settings (never logs secrets)
  database.py        SQLAlchemy engine/session; generic JSON works on PG + SQLite
  models.py          ORM schema (source of truth) — see DATABASE.md
  schemas.py         Pydantic request/response models
  question_bank.py   DATA-DRIVEN questions + rubric (add a track = add data)
  scoring.py         PURE routing logic (A1/A2/INCOMPLETE), fully unit-tested
  routers/
    health, students, submissions, imports, projects, evaluations,
    dashboard, questions
  services/
    importer.py          spreadsheet parse + flexible column map + idempotent import
    github_client.py     safe static repo fetch (no clone/execute; skips secrets)
    project_agent.py     AGENT 1: repo bundle -> structured profile, SHA-cached
    gemini_client.py     Gemini wrapper: retry/backoff, JSON extraction, degrade-safe
    evaluation_agent.py  AGENT 2: per-question evaluation + normalization
    assessment.py        orchestration: persist evaluations, recompute routing, batch
```

### Why this shape

- **Modular, not micro-service.** The two agents are classes/services inside one
  backend. They can be extracted to separate processes later without changing the
  data model or API contract.
- **Pure core, impure edges.** `scoring.py` and `evaluation_agent.normalize_*` are
  pure functions — they carry the correctness-critical logic and are tested
  without a database or network.
- **Data-driven questions.** Adding Track B / a new rubric means adding a
  `QuestionBank` entry in `question_bank.py`; the evaluation engine and scoring
  read from it and hard-code nothing.

## Request flows

### Import → Evaluate → Route
1. `POST /api/import/submissions` — parse file, detect columns, match students by
   email, create submissions + answers idempotently (content-hash dedupe),
   preserve history, mark the latest answer per (student, question).
2. `POST /api/projects/{id}/analyze` — Agent 1 builds/reuses the project profile.
3. `POST /api/answers/{id}/evaluate` or `POST /api/evaluations/batch` — Agent 2
   scores answers (bounded concurrency, retry/backoff), persists an `Evaluation`,
   updates answer status, and recomputes the `AssessmentResult`.
4. `GET /api/students/{id}/assessment` — the mentor detail view.

### Concurrency & resilience
- Batch evaluation uses a `ThreadPoolExecutor` capped by
  `MAX_CONCURRENT_EVALUATIONS`; each worker gets its own DB session.
- Gemini calls retry transient errors (429/5xx/timeout) with exponential backoff.
- A failed evaluation sets the answer to `ERROR` and stores the error on a
  non-current `Evaluation` row — the submission is never lost and can be retried.

## Caching / cost control
- **Project context** is cached by `analyzed_commit_sha`; an unchanged repo is not
  re-analyzed.
- **Evaluations** are cached per answer transcript + `evaluator_version`. Re-eval
  only happens on force, transcript change, or version bump.
- Agent 1 summarizes the repo before sending it to Gemini; Agent 2 receives only
  the compact project context, not raw repositories.

## Human-in-the-loop
Cases surfaced for review (answer status `NEEDS_REVIEW`, result
`NEEDS_REVIEW`): potential project inconsistency, low confidence, AI review
flags, unmatched imports, unreachable repositories, evaluation errors. Mentors can
override any score with a mandatory reason; the AI score and history are retained.
