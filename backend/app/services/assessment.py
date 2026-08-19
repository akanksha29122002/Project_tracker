"""Orchestration layer: persist evaluations and recompute assessment results.

Bridges the pure agents/scoring logic with the database. Owns transactions for
single-answer evaluation, batch evaluation (bounded concurrency), and routing
recomputation.
"""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import SessionLocal
from ..models import (
    Answer,
    AnswerStatus,
    AssessmentResult,
    AssessmentStatus,
    Evaluation,
    Student,
)
from ..scoring import compute_routing
from .evaluation_agent import EvaluationAgent, derive_answer_status
from .gemini_client import GeminiError

logger = logging.getLogger("app.assessment")


def _now():
    return datetime.now(timezone.utc)


def latest_answers(db: Session, student_id: int) -> list[Answer]:
    return list(
        db.execute(
            select(Answer)
            .where(Answer.student_id == student_id, Answer.is_latest.is_(True))
            .order_by(Answer.question_number)
        ).scalars()
    )


def current_evaluation(db: Session, answer_id: int) -> Evaluation | None:
    return db.execute(
        select(Evaluation)
        .where(Evaluation.answer_id == answer_id, Evaluation.is_current.is_(True))
    ).scalar_one_or_none()


def evaluate_answer(
    db: Session,
    answer: Answer,
    *,
    agent: EvaluationAgent | None = None,
    force: bool = False,
) -> Evaluation:
    """Evaluate a single answer, persist the Evaluation, update statuses.

    Skips re-evaluation when a current, same-version evaluation already exists
    for the same transcript (unless ``force``). Commits within this call.
    """
    agent = agent or EvaluationAgent()
    student = db.get(Student, answer.student_id)
    track = student.track if student else "Track A"
    project_context = None
    if student and student.project:
        project_context = student.project.project_context

    existing = current_evaluation(db, answer.id)
    if (
        not force
        and existing is not None
        and existing.error is None
        and existing.evaluator_version == settings.evaluator_version
    ):
        return existing

    answer.evaluation_status = AnswerStatus.EVALUATING
    db.commit()

    try:
        normalized = agent.evaluate(
            question_number=answer.question_number,
            transcript=answer.transcript,
            project_context=project_context,
            track=track,
        )
    except GeminiError as e:
        answer.evaluation_status = AnswerStatus.ERROR
        # Record the failure as a (non-current) evaluation row for auditing.
        ev = Evaluation(
            answer_id=answer.id,
            student_id=answer.student_id,
            question_number=answer.question_number,
            evaluator_version=settings.evaluator_version,
            is_current=False,
            error=str(e),
        )
        db.add(ev)
        db.commit()
        logger.warning("Evaluation failed for answer %s: %s", answer.id, e)
        raise

    # Demote prior current evaluations, preserving history.
    for prior in db.execute(
        select(Evaluation).where(
            Evaluation.answer_id == answer.id, Evaluation.is_current.is_(True)
        )
    ).scalars():
        prior.is_current = False

    ev = Evaluation(
        answer_id=answer.id,
        student_id=answer.student_id,
        question_number=answer.question_number,
        ai_score=normalized["score"],
        final_score=normalized["score"],
        band=normalized["band"],
        rubric_results=normalized["rubric_results"],
        evidence=normalized["evidence"],
        missing_points=normalized["missing_points"],
        reasoning=normalized["reasoning"],
        project_consistency=normalized["project_consistency"],
        review_flags=normalized["review_flags"],
        confidence=normalized["confidence"],
        evaluator_version=settings.evaluator_version,
        is_current=True,
        evaluated_at=_now(),
    )
    db.add(ev)
    answer.evaluation_status = derive_answer_status(normalized)
    db.commit()

    recompute_assessment_result(db, answer.student_id)
    return ev


def recompute_assessment_result(db: Session, student_id: int) -> AssessmentResult:
    """Recompute routing/status for a student from their current evaluations."""
    student = db.get(Student, student_id)
    result = student.result if student else None
    if result is None:
        result = AssessmentResult(student_id=student_id)
        db.add(result)
        db.flush()

    answers = latest_answers(db, student_id)
    scores: dict[int, int | None] = {}
    per_question: dict[str, dict] = {}
    needs_review: set[int] = set()
    any_error = False

    for ans in answers:
        ev = current_evaluation(db, ans.id)
        entry: dict = {
            "question_number": ans.question_number,
            "answer_status": ans.evaluation_status,
            "has_answer": True,
        }
        if ev is not None and ev.effective_score is not None:
            scores[ans.question_number] = ev.effective_score
            entry.update({
                "score": ev.effective_score,
                "ai_score": ev.ai_score,
                "band": ev.band,
                "is_overridden": ev.is_overridden,
                "consistency": (ev.project_consistency or {}).get("status"),
            })
        if ans.evaluation_status == AnswerStatus.NEEDS_REVIEW:
            needs_review.add(ans.question_number)
        if ans.evaluation_status == AnswerStatus.ERROR:
            any_error = True
        per_question[str(ans.question_number)] = entry

    routing = compute_routing(
        scores, track=(student.track if student else "Track A"),
        needs_review_questions=needs_review,
    )

    result.total_score = routing.total_score
    result.max_score = routing.max_score
    result.questions_evaluated = routing.questions_evaluated
    result.questions_submitted = len(answers)
    result.mandatory_questions_passed = routing.mandatory_questions_passed
    result.mandatory_pending = routing.mandatory_pending
    result.final_track = routing.final_track
    result.per_question = per_question

    if any_error:
        result.evaluation_status = AssessmentStatus.ERROR
    elif not routing.is_complete:
        result.evaluation_status = AssessmentStatus.INCOMPLETE
    elif needs_review:
        result.evaluation_status = AssessmentStatus.NEEDS_REVIEW
    else:
        result.evaluation_status = AssessmentStatus.EVALUATED

    result.updated_at = _now()
    db.commit()
    return result


def pending_answers(db: Session, student_id: int | None = None) -> list[Answer]:
    """Answers that are latest and not yet successfully evaluated."""
    stmt = select(Answer).where(
        Answer.is_latest.is_(True),
        Answer.evaluation_status.in_([
            AnswerStatus.SUBMITTED, AnswerStatus.ERROR, AnswerStatus.EVALUATING,
        ]),
    )
    if student_id is not None:
        stmt = stmt.where(Answer.student_id == student_id)
    return list(db.execute(stmt.order_by(Answer.student_id, Answer.question_number)).scalars())


def batch_evaluate(
    db: Session,
    *,
    student_id: int | None = None,
    force: bool = False,
) -> dict:
    """Evaluate all pending answers with bounded concurrency.

    Each worker uses its own DB session (SQLAlchemy sessions are not thread
    safe). Returns a summary of successes/failures.
    """
    answer_ids = [a.id for a in pending_answers(db, student_id)]
    if force and student_id is not None:
        answer_ids = [a.id for a in latest_answers(db, student_id)]

    max_workers = max(1, int(settings.max_concurrent_evaluations))
    agent = EvaluationAgent()
    succeeded, failed = 0, 0
    errors: list[dict] = []

    def _worker(aid: int) -> tuple[bool, str | None]:
        session = SessionLocal()
        try:
            ans = session.get(Answer, aid)
            if ans is None:
                return False, "answer not found"
            evaluate_answer(session, ans, agent=agent, force=force)
            return True, None
        except GeminiError as e:
            return False, str(e)
        except Exception as e:  # pragma: no cover - defensive
            logger.exception("Unexpected batch eval error for answer %s", aid)
            return False, f"{type(e).__name__}: {e}"
        finally:
            session.close()

    if not answer_ids:
        return {"total": 0, "succeeded": 0, "failed": 0, "errors": []}

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        for aid, (ok, err) in zip(answer_ids, pool.map(_worker, answer_ids)):
            if ok:
                succeeded += 1
            else:
                failed += 1
                errors.append({"answer_id": aid, "error": err})

    # Recompute affected students (dedup) on the caller's session.
    affected = {a.student_id for a in db.execute(
        select(Answer).where(Answer.id.in_(answer_ids))
    ).scalars()}
    for sid in affected:
        recompute_assessment_result(db, sid)

    return {"total": len(answer_ids), "succeeded": succeeded, "failed": failed, "errors": errors}
