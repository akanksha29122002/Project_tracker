"""End-to-end assessment flow: import -> evaluate -> route -> override."""
from __future__ import annotations

from sqlalchemy import select

from app.models import Answer, AnswerStatus, AssessmentStatus, Evaluation, Student
from app.services import importer
from app.services.assessment import (
    evaluate_answer,
    latest_answers,
    recompute_assessment_result,
)


def _seed_full_submission(db, email="s@u.edu"):
    headers = ["Email address"] + [f"Q{i}" for i in range(1, 11)]
    row = [email] + [f"This is my detailed answer to question {i}." for i in range(1, 11)]
    data = ("\n".join([",".join(headers), ",".join(f'"{c}"' for c in row)])).encode()
    parsed = importer.parse_spreadsheet(data, "f.csv")
    cmap = importer.detect_columns(list(parsed[0].keys()))
    importer.import_submissions(db, parsed, cmap)
    db.commit()
    return db.execute(select(Student).where(Student.email == email)).scalar_one()


def test_full_evaluation_produces_a1(db, fake_agent):
    student = _seed_full_submission(db)
    agent = fake_agent(score_plan={i: 3 for i in range(1, 11)})  # 3 met -> score 4 each
    for ans in latest_answers(db, student.id):
        evaluate_answer(db, ans, agent=agent)

    result = recompute_assessment_result(db, student.id)
    assert result.questions_evaluated == 10
    assert result.total_score == 40
    assert result.final_track == "A1"
    assert result.evaluation_status == AssessmentStatus.EVALUATED


def test_mandatory_failure_routes_a2(db, fake_agent):
    student = _seed_full_submission(db)
    # Q7 gets only 1 rubric point met -> low score, fails mandatory min.
    plan = {i: 3 for i in range(1, 11)}
    plan[7] = 0
    agent = fake_agent(score_plan=plan)
    for ans in latest_answers(db, student.id):
        evaluate_answer(db, ans, agent=agent)
    result = recompute_assessment_result(db, student.id)
    assert result.final_track == "A2"
    assert result.mandatory_questions_passed is False


def test_incomplete_when_not_all_answered(db, fake_agent):
    # Only submit 4 questions.
    headers = ["Email address", "Q1", "Q2", "Q4", "Q7"]
    row = ["p@u.edu", "a1", "a2", "a4", "a7"]
    data = ("\n".join([",".join(headers), ",".join(f'"{c}"' for c in row)])).encode()
    parsed = importer.parse_spreadsheet(data, "f.csv")
    cmap = importer.detect_columns(list(parsed[0].keys()))
    importer.import_submissions(db, parsed, cmap)
    db.commit()
    student = db.execute(select(Student).where(Student.email == "p@u.edu")).scalar_one()
    agent = fake_agent(score_plan={i: 3 for i in range(1, 11)})
    for ans in latest_answers(db, student.id):
        evaluate_answer(db, ans, agent=agent)
    result = recompute_assessment_result(db, student.id)
    assert result.evaluation_status == AssessmentStatus.INCOMPLETE
    assert result.final_track is None
    assert result.questions_evaluated == 4


def test_override_preserves_ai_score_and_updates_total(db, fake_agent):
    student = _seed_full_submission(db)
    agent = fake_agent(score_plan={i: 3 for i in range(1, 11)})
    for ans in latest_answers(db, student.id):
        evaluate_answer(db, ans, agent=agent)

    # Override Q3 from 4 to 5.
    q3 = db.execute(
        select(Answer).where(Answer.student_id == student.id, Answer.question_number == 3)
    ).scalar_one()
    ev = db.execute(
        select(Evaluation).where(Evaluation.answer_id == q3.id, Evaluation.is_current.is_(True))
    ).scalar_one()
    original_ai = ev.ai_score
    ev.is_overridden = True
    ev.override_score = 5
    ev.override_reason = "Explained verbally; repo evidence incomplete."
    ev.final_score = 5
    db.commit()
    result = recompute_assessment_result(db, student.id)

    assert ev.ai_score == original_ai  # AI score preserved
    assert ev.effective_score == 5
    assert result.total_score == 40 - original_ai + 5


def test_needs_review_flag_sets_status(db, fake_agent):
    student = _seed_full_submission(db)
    agent = fake_agent(score_plan={i: 3 for i in range(1, 11)}, consistency="POTENTIAL_INCONSISTENCY")
    for ans in latest_answers(db, student.id):
        evaluate_answer(db, ans, agent=agent)
    result = recompute_assessment_result(db, student.id)
    assert result.evaluation_status == AssessmentStatus.NEEDS_REVIEW


def test_reevaluation_skipped_when_cached(db, fake_agent):
    student = _seed_full_submission(db)
    agent = fake_agent(score_plan={i: 3 for i in range(1, 11)})
    ans = latest_answers(db, student.id)[0]
    ev1 = evaluate_answer(db, ans, agent=agent)
    ev2 = evaluate_answer(db, ans, agent=agent)  # cached, same version
    assert ev1.id == ev2.id
    # Force re-eval creates a new current evaluation.
    ev3 = evaluate_answer(db, ans, agent=agent, force=True)
    assert ev3.id != ev1.id
    assert ans.evaluation_status in (AnswerStatus.EVALUATED, AnswerStatus.NEEDS_REVIEW)
