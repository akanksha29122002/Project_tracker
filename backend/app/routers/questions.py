"""Expose the question bank / rubric configuration to the frontend."""
from __future__ import annotations

from fastapi import APIRouter

from ..question_bank import SCORING_BANDS, get_question_bank

router = APIRouter(prefix="/api/questions", tags=["questions"])


@router.get("")
def get_questions(track: str = "Track A"):
    bank = get_question_bank(track)
    return {
        "track": bank.track,
        "pass_threshold": bank.pass_threshold,
        "max_total": bank.max_total,
        "mandatory_questions": bank.mandatory_questions,
        "scoring_bands": SCORING_BANDS,
        "questions": [
            {
                "number": q.number,
                "title": q.title,
                "prompt": q.prompt,
                "max_score": q.max_score,
                "mandatory": q.mandatory_min is not None,
                "mandatory_min": q.mandatory_min,
                "rubric": [{"key": c.key, "text": c.text} for c in q.rubric],
            }
            for q in bank.questions
        ],
    }
