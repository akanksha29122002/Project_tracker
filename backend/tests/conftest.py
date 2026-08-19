"""Pytest fixtures. Runs the whole stack on a throwaway SQLite file so no Neon /
Gemini credentials are required. AI calls are replaced by a deterministic fake.
"""
from __future__ import annotations

import os
import tempfile

# Point the app at an isolated SQLite DB BEFORE importing any app module.
_TMP_DB = os.path.join(tempfile.gettempdir(), "assessment_test.db")
if os.path.exists(_TMP_DB):
    try:
        os.remove(_TMP_DB)
    except OSError:
        pass
os.environ["DATABASE_URL"] = f"sqlite+pysqlite:///{_TMP_DB}"
os.environ["GEMINI_API_KEY"] = ""  # force "not configured" unless a fake is injected
os.environ["EVALUATOR_VERSION"] = "test-v1"

import pytest  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

import app.database as database  # noqa: E402
from app.database import Base  # noqa: E402


@pytest.fixture()
def db():
    """Fresh schema per test on the shared SQLite file."""
    Base.metadata.drop_all(bind=database.engine)
    Base.metadata.create_all(bind=database.engine)
    session = database.SessionLocal()
    try:
        yield session
    finally:
        session.close()


class FakeGemini:
    """Deterministic stand-in for GeminiClient used in evaluation tests.

    ``score_plan`` maps question_number -> number of rubric points to mark met.
    """

    def __init__(self, score_plan: dict[int, int] | None = None, consistency: str = "CONSISTENT"):
        self.score_plan = score_plan or {}
        self.consistency = consistency
        self.available = True

    def generate_json(self, prompt: str) -> dict:
        # Infer question number from the prompt header.
        import re
        m = re.search(r"QUESTION (\d+):", prompt)
        qn = int(m.group(1)) if m else 1
        met = self.score_plan.get(qn, 3)
        rubric = []
        for i in range(3):
            is_met = i < met
            rubric.append({
                "criterion": f"criterion {i + 1}",
                "met": is_met,
                "evidence": "student said something relevant" if is_met else "",
            })
        return {
            "score": met + (1 if met == 3 else 0),  # 3 met -> 4 unless clamped
            "rubric_results": rubric,
            "project_consistency": {"status": self.consistency, "details": "checked"},
            "missing_points": [] if met == 3 else ["needs more detail"],
            "reasoning": "based on rubric",
            "review_flags": [] if self.consistency == "CONSISTENT" else ["verify claim"],
            "confidence": 0.9,
        }


@pytest.fixture()
def fake_agent():
    from app.services.evaluation_agent import EvaluationAgent

    def _make(score_plan=None, consistency="CONSISTENT"):
        return EvaluationAgent(gemini=FakeGemini(score_plan, consistency))

    return _make
