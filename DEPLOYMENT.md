# Deployment

Backend → **Render** (Python web service). Frontend → **Vercel** (static Vite build).
Neon PostgreSQL is already hosted. Secrets are entered in each platform's
dashboard and are never committed.

```
Vercel (frontend, static)  --HTTPS-->  Render (FastAPI backend)  -->  Neon Postgres / Gemini
   VITE_API_BASE_URL                    DATABASE_URL, GEMINI_API_KEY
```

## 1. Backend on Render (via Blueprint)

1. Push this repo to GitHub (see below).
2. Render dashboard → **New +** → **Blueprint** → select the repo. Render reads
   `render.yaml` and creates the `project-tracker-api` web service.
3. When prompted, paste the two secret env vars:
   - `DATABASE_URL` — your Neon connection string
   - `GEMINI_API_KEY` — your Gemini key
   (`GEMINI_MODEL`, `EVALUATOR_VERSION`, `MAX_CONCURRENT_EVALUATIONS` are preset.)
4. Deploy. Health check: `https://<service>.onrender.com/api/health` → `status: ok`.
   Tables are auto-created on first boot.

> Free tier note: the service sleeps when idle and cold-starts on the next
> request (a few seconds). Fine for a class of ~22 students.

## 2. Frontend on Vercel

1. Vercel dashboard → **Add New** → **Project** → import the repo.
2. Set **Root Directory** to `frontend`. Framework preset auto-detects **Vite**
   (build `npm run build`, output `dist`; also pinned in `frontend/vercel.json`).
3. Add an environment variable:
   - `VITE_API_BASE_URL` = `https://<your-render-service>.onrender.com`
4. Deploy. The app is served at `https://<project>.vercel.app`.

CORS: the backend already allows any `*.vercel.app` origin (via
`CORS_ORIGIN_REGEX`), so preview and production URLs work without changes. For a
custom domain, add it to `CORS_ORIGINS` on Render.

## 3. Local development (unchanged)

Backend: `cd backend && uvicorn app.main:app --port 8000`
Frontend: `cd frontend && npm run dev` (proxies `/api` to `:8000`).
Leave `VITE_API_BASE_URL` empty locally.

## Environment variables summary

| Where | Variable | Value |
|-------|----------|-------|
| Render | `DATABASE_URL` | Neon connection string |
| Render | `GEMINI_API_KEY` | Gemini key |
| Render | `GEMINI_MODEL` | `gemini-2.5-flash` (preset) |
| Vercel | `VITE_API_BASE_URL` | `https://<render-service>.onrender.com` |

## CI note
`autoDeploy: true` (Render) and Vercel's Git integration mean every push to the
default branch redeploys both services automatically.
