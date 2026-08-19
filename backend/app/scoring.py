"""Pure scoring / routing logic (no DB, fully unit-testable).

Implements section 10 & 37 of the spec:
  * total_score = sum of per-question effective scores
  * A1 if total >= threshold AND every mandatory question >= its minimum
  * A2 otherwise
  * INCOMPLETE until all questions have a valid evaluated answer
  * Missing questions are NEVER counted as zero for final routing.
"""
from __future__ import annotations

from dataclasses import dataclass

from .question_bank import QuestionBank, get_question_bank

# Assessment status values (mirror models.AssessmentStatus, kept here to keep
# this module dependency-free for pure unit tests).
INCOMPLETE = "INCOMPLETE"
EVALUATED = "EVALUATED"
NEEDS_REVIEW = "NEEDS_REVIEW"


@dataclass
class RoutingResult:
    total_score: int | None          # provisional sum of evaluated questions
    max_score: int
    questions_evaluated: int
    questions_submitted: int
    total_questions: int
    mandatory_pending: list[int]     # mandatory questions not yet evaluated
    mandatory_failed: list[int]      # mandatory questions evaluated but < minimum
    mandatory_questions_passed: bool | None
    final_track: str | None          # "A1" | "A2" | None (when incomplete)
    status: str                      # INCOMPLETE | EVALUATED | NEEDS_REVIEW
    is_complete: bool


def compute_routing(
    scores: dict[int, int | None],
    track: str | None = "Track A",
    bank: QuestionBank | None = None,
    needs_review_questions: set[int] | None = None,
) -> RoutingResult:
    """Compute routing from a map of {question_number: effective_score_or_None}.

    ``scores`` should contain every question the student has an evaluated answer
    for. Questions with no valid evaluated answer must be absent or map to None.
    """
    bank = bank or get_question_bank(track)
    needs_review_questions = needs_review_questions or set()

    all_numbers = [q.number for q in bank.questions]
    evaluated = {n: s for n, s in scores.items() if s is not None and n in all_numbers}

    provisional_total = sum(evaluated.values()) if evaluated else 0
    questions_evaluated = len(evaluated)
    total_questions = len(all_numbers)

    mandatory_pending: list[int] = []
    mandatory_failed: list[int] = []
    for q in bank.questions:
        if q.mandatory_min is None:
            continue
        if q.number not in evaluated:
            mandatory_pending.append(q.number)
        elif evaluated[q.number] < q.mandatory_min:
            mandatory_failed.append(q.number)

    is_complete = questions_evaluated == total_questions

    if not is_complete:
        # Never assign final A1/A2 until all questions are evaluated.
        return RoutingResult(
            total_score=provisional_total,
            max_score=bank.max_total,
            questions_evaluated=questions_evaluated,
            questions_submitted=questions_evaluated,
            total_questions=total_questions,
            mandatory_pending=mandatory_pending,
            mandatory_failed=mandatory_failed,
            mandatory_questions_passed=None,
            final_track=None,
            status=INCOMPLETE,
            is_complete=False,
        )

    mandatory_passed = len(mandatory_failed) == 0
    meets_threshold = provisional_total >= bank.pass_threshold
    final_track = "A1" if (meets_threshold and mandatory_passed) else "A2"

    status = NEEDS_REVIEW if (needs_review_questions & set(all_numbers)) else EVALUATED

    return RoutingResult(
        total_score=provisional_total,
        max_score=bank.max_total,
        questions_evaluated=questions_evaluated,
        questions_submitted=questions_evaluated,
        total_questions=total_questions,
        mandatory_pending=[],
        mandatory_failed=mandatory_failed,
        mandatory_questions_passed=mandatory_passed,
        final_track=final_track,
        status=status,
        is_complete=True,
    )
