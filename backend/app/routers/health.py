"""Health & configuration status endpoints."""
from __future__ import annotations

from fastapi import APIRouter

from ..config import settings
from ..database import engine

router = APIRouter(tags=["health"])


@router.get("/api/health")
def health() -> dict:
    db_ok = False
    db_error = None
    try:
        with engine.connect() as conn:
            conn.exec_driver_sql("SELECT 1")
            db_ok = True
    except Exception as e:  # do not leak connection string
        db_error = type(e).__name__

    return {
        "status": "ok",
        "version": "1.0.0",
        "database_configured": settings.has_database,
        "database_connected": db_ok,
        "database_error": db_error,
        "gemini_configured": settings.has_gemini,
        "gemini_model": settings.gemini_model,
        "evaluator_version": settings.evaluator_version,
        "max_concurrent_evaluations": settings.max_concurrent_evaluations,
    }
