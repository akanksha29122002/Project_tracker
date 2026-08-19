"""FastAPI application entry point.

Wires routers, CORS, global error handling (no stack traces leaked to clients),
and startup DB initialization.
"""
from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .config import settings
from .database import init_db
from .routers import (
    dashboard,
    evaluations,
    health,
    imports,
    projects,
    questions,
    students,
    submissions,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("app")

app = FastAPI(
    title="Student Video Assessment Tracker",
    description="AI-powered student video assessment & project evaluation tracker.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_origin_regex=settings.cors_origin_regex or None,
    allow_credentials=False,  # no cookies; token/regex origins are allowed freely
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(students.router)
app.include_router(submissions.router)
app.include_router(imports.router)
app.include_router(projects.router)
app.include_router(evaluations.router)
app.include_router(dashboard.router)
app.include_router(questions.router)


@app.on_event("startup")
def _startup() -> None:
    if settings.has_database:
        try:
            init_db()
            logger.info("Database initialized.")
        except Exception as e:  # never crash boot; surface via /api/health
            logger.error("Database initialization failed: %s", type(e).__name__)
    else:
        logger.warning("DATABASE_URL is not set. Configure .env before importing data.")
    logger.info("Gemini configured: %s", settings.has_gemini)


@app.exception_handler(RequestValidationError)
async def _validation_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(status_code=422, content={"detail": "Invalid request data.", "errors": exc.errors()})


@app.exception_handler(Exception)
async def _unhandled_handler(request: Request, exc: Exception):
    # Log full detail server-side; return a friendly message to the client.
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "An unexpected server error occurred."})


@app.get("/")
def root() -> dict:
    return {"service": "student-assessment-tracker", "docs": "/docs", "health": "/api/health"}
