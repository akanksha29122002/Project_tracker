"""Submission listing endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Submission
from ..schemas import SubmissionOut

router = APIRouter(prefix="/api/submissions", tags=["submissions"])


@router.get("", response_model=list[SubmissionOut])
def list_submissions(
    db: Session = Depends(get_db),
    student_id: int | None = Query(None),
    limit: int = Query(200, le=1000),
):
    stmt = select(Submission).order_by(Submission.created_at.desc()).limit(limit)
    if student_id is not None:
        stmt = select(Submission).where(Submission.student_id == student_id).order_by(
            Submission.created_at.desc()
        ).limit(limit)
    subs = db.execute(stmt).scalars().all()
    out = []
    for sub in subs:
        so = SubmissionOut.model_validate(sub)
        so.question_numbers = sorted({a.question_number for a in sub.answers})
        out.append(so)
    return out
