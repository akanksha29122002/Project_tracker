"""Dashboard summary + CSV export."""
from __future__ import annotations

import csv
import io

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import (
    Answer,
    AnswerStatus,
    AssessmentStatus,
    Student,
)
from ..question_bank import get_question_bank
from ..schemas import DashboardSummary
from ..services.assessment import current_evaluation, latest_answers

router = APIRouter(prefix="/api", tags=["dashboard"])


@router.get("/dashboard/summary", response_model=DashboardSummary)
def dashboard_summary(db: Session = Depends(get_db)):
    students = list(db.execute(select(Student)).scalars())
    total = len(students)
    completed = incomplete = a1 = a2 = needs_review = not_started = 0

    for s in students:
        r = s.result
        status = r.evaluation_status if r else AssessmentStatus.IMPORTED
        if status in (AssessmentStatus.EVALUATED, AssessmentStatus.NEEDS_REVIEW) and r and r.final_track:
            completed += 1
            if r.final_track == "A1":
                a1 += 1
            elif r.final_track == "A2":
                a2 += 1
        elif status == AssessmentStatus.INCOMPLETE:
            incomplete += 1
        if status == AssessmentStatus.NEEDS_REVIEW:
            needs_review += 1
        if r is None or (r.questions_submitted or 0) == 0:
            not_started += 1

    pending = db.execute(
        select(Answer).where(
            Answer.is_latest.is_(True),
            Answer.evaluation_status.in_([AnswerStatus.SUBMITTED, AnswerStatus.ERROR]),
        )
    ).scalars().all()

    return DashboardSummary(
        total_students=total, completed=completed, incomplete=incomplete,
        a1=a1, a2=a2, needs_review=needs_review,
        pending_evaluations=len(pending), not_started=not_started,
    )


@router.get("/export/results.csv")
def export_results(db: Session = Depends(get_db)):
    students = list(db.execute(select(Student).order_by(Student.name)).scalars())
    buf = io.StringIO()
    writer = csv.writer(buf)
    header = ["Student", "Email", "University", "Mentor", "Project",
              *[f"Q{i}" for i in range(1, 11)],
              "Total", "Max", "Mandatory Status", "Track", "Evaluation Status"]
    writer.writerow(header)

    for s in students:
        bank = get_question_bank(s.track)
        answers = {a.question_number: a for a in latest_answers(db, s.id)}
        qscores = []
        for q in bank.questions:
            ans = answers.get(q.number)
            ev = current_evaluation(db, ans.id) if ans else None
            qscores.append(str(ev.effective_score) if ev and ev.effective_score is not None else "")
        r = s.result
        mandatory = "PASS" if (r and r.mandatory_questions_passed) else (
            "FAIL" if (r and r.mandatory_questions_passed is False) else "PENDING")
        writer.writerow([
            s.name or "", s.email, s.university or "", s.mentor_email or "",
            (s.project.name if s.project else "") or "",
            *qscores,
            (r.total_score if r and r.total_score is not None else ""),
            (r.max_score if r else 50),
            mandatory,
            (r.final_track if r and r.final_track else ""),
            (r.evaluation_status if r else AssessmentStatus.IMPORTED),
        ])

    buf.seek(0)
    return StreamingResponse(
        iter(["﻿" + buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=assessment_results.csv"},
    )


def _clean(text: str | None, limit: int = 2000) -> str:
    """Flatten newlines so the value stays inside one spreadsheet cell."""
    if not text:
        return ""
    return " ".join(str(text).split())[:limit]


@router.get("/export/detailed.csv")
def export_detailed(db: Session = Depends(get_db)):
    """Full review sheet: one row per (student, question) with scores + evidence.

    This is the sheet a mentor exports after reviewing submissions — it carries
    every score plus the rubric evidence, project consistency, missing points,
    reasoning, override info, and the transcript.
    """
    students = list(db.execute(select(Student).order_by(Student.name)).scalars())
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "Student", "Email", "University", "Mentor", "Track", "Project", "Repository",
        "Overall Status", "Overall Total", "Overall Max", "Final Track",
        "Question", "Title", "Mandatory", "Mandatory Min", "Answer Status",
        "AI Score", "Final Score", "Band", "Rubric Met", "Rubric Detail",
        "Project Consistency", "Consistency Details", "Missing Points",
        "Review Flags", "Overridden", "Override Reason", "Overridden By",
        "Confidence", "AI Reasoning", "Transcript",
    ])

    for s in students:
        bank = get_question_bank(s.track)
        r = s.result
        answers = {a.question_number: a for a in latest_answers(db, s.id)}
        project = s.project
        for q in bank.questions:
            ans = answers.get(q.number)
            ev = current_evaluation(db, ans.id) if ans else None
            rubric = (ev.rubric_results or []) if ev else []
            met = sum(1 for x in rubric if x.get("met"))
            rubric_detail = " | ".join(
                f"{'✓' if x.get('met') else '✗'} {x.get('criterion', '')}" for x in rubric
            )
            consistency = (ev.project_consistency or {}) if ev else {}
            writer.writerow([
                s.name or "", s.email, s.university or "", s.mentor_email or "",
                s.track or "", (project.name if project else "") or "",
                (project.repository_url if project else "") or "",
                (r.evaluation_status if r else ""),
                (r.total_score if r and r.total_score is not None else ""),
                (r.max_score if r else 50),
                (r.final_track if r and r.final_track else ""),
                f"Q{q.number}", q.title,
                "Yes" if q.mandatory_min is not None else "No",
                (q.mandatory_min if q.mandatory_min is not None else ""),
                (ans.evaluation_status if ans else "NOT_SUBMITTED"),
                (ev.ai_score if ev and ev.ai_score is not None else ""),
                (ev.effective_score if ev and ev.effective_score is not None else ""),
                (ev.band if ev else ""),
                (f"{met}/{len(q.rubric)}" if ev else ""),
                _clean(rubric_detail),
                consistency.get("status", ""),
                _clean(consistency.get("details", "")),
                _clean(" | ".join(ev.missing_points or []) if ev else ""),
                _clean(" | ".join(ev.review_flags or []) if ev else ""),
                ("Yes" if ev and ev.is_overridden else "No"),
                _clean(ev.override_reason if ev else ""),
                (ev.override_by if ev and ev.override_by else ""),
                (round(ev.confidence, 2) if ev and ev.confidence is not None else ""),
                _clean(ev.reasoning if ev else ""),
                _clean(ans.transcript if ans else "", limit=4000),
            ])

    buf.seek(0)
    return StreamingResponse(
        iter(["﻿" + buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=assessment_detailed.csv"},
    )
