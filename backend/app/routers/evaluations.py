"""Evaluation endpoints (Agent 2): evaluate, batch, override."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Answer, Evaluation
from ..schemas import (
    BatchEvaluateRequest,
    EvaluateRequest,
    EvaluationOut,
    OverrideRequest,
)
from ..services.assessment import (
    batch_evaluate,
    current_evaluation,
    evaluate_answer,
    recompute_assessment_result,
)
from ..services.gemini_client import GeminiError

router = APIRouter(prefix="/api", tags=["evaluations"])


@router.post("/answers/{answer_id}/evaluate", response_model=EvaluationOut)
def evaluate_single(answer_id: int, payload: EvaluateRequest | None = None, db: Session = Depends(get_db)):
    answer = db.get(Answer, answer_id)
    if answer is None:
        raise HTTPException(404, "Answer not found.")
    force = bool(payload.force) if payload else False
    try:
        ev = evaluate_answer(db, answer, force=force)
    except GeminiError as e:
        raise HTTPException(502, f"Gemini evaluation failed. Retry available. ({e})") from e
    return EvaluationOut.model_validate(ev)


@router.post("/evaluations/batch")
def evaluate_batch(payload: BatchEvaluateRequest | None = None, db: Session = Depends(get_db)):
    payload = payload or BatchEvaluateRequest()
    result = batch_evaluate(db, student_id=payload.student_id, force=payload.force)
    return result


@router.patch("/evaluations/{evaluation_id}/override", response_model=EvaluationOut)
def override_evaluation(evaluation_id: int, payload: OverrideRequest, db: Session = Depends(get_db)):
    ev = db.get(Evaluation, evaluation_id)
    if ev is None:
        raise HTTPException(404, "Evaluation not found.")
    if ev.error is not None:
        raise HTTPException(400, "Cannot override a failed evaluation. Re-run it first.")

    # Preserve AI score & history; only set override fields.
    ev.is_overridden = True
    ev.override_score = payload.score
    ev.override_reason = payload.reason
    ev.override_by = payload.overridden_by
    ev.overridden_at = datetime.now(timezone.utc)
    ev.final_score = payload.score
    db.commit()

    recompute_assessment_result(db, ev.student_id)
    db.refresh(ev)
    return EvaluationOut.model_validate(ev)


@router.get("/answers/{answer_id}/evaluations", response_model=list[EvaluationOut])
def list_answer_evaluations(answer_id: int, db: Session = Depends(get_db)):
    from sqlalchemy import select
    evs = db.execute(
        select(Evaluation).where(Evaluation.answer_id == answer_id)
        .order_by(Evaluation.evaluated_at.desc())
    ).scalars().all()
    return [EvaluationOut.model_validate(e) for e in evs]
