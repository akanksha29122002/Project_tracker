"""Student endpoints: list, detail, create, project, assessment."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import (
    Answer,
    AnswerStatus,
    AssessmentResult,
    AssessmentStatus,
    Project,
    Student,
    Submission,
)
from ..question_bank import get_question_bank
from ..schemas import (
    AnswerOut,
    EvaluationOut,
    ProjectOut,
    QuestionAssessment,
    StudentAssessment,
    StudentCreate,
    StudentDetail,
    StudentListItem,
    SubmissionOut,
)
from ..services.assessment import current_evaluation, latest_answers

router = APIRouter(prefix="/api/students", tags=["students"])


@router.get("", response_model=list[StudentListItem])
def list_students(
    db: Session = Depends(get_db),
    search: str | None = Query(None, description="Match name/email/project"),
    university: str | None = None,
    mentor_email: str | None = None,
    track: str | None = None,
    status: str | None = None,
    final_track: str | None = None,
    needs_review: bool | None = None,
):
    stmt = select(Student)
    students = list(db.execute(stmt.order_by(Student.name, Student.email)).scalars())
    items: list[StudentListItem] = []
    for s in students:
        result = s.result
        project = s.project
        completed = db.execute(
            select(Answer).where(
                Answer.student_id == s.id,
                Answer.is_latest.is_(True),
                Answer.evaluation_status == AnswerStatus.EVALUATED,
            )
        ).scalars().all()
        latest_sub = db.execute(
            select(Submission).where(Submission.student_id == s.id)
            .order_by(Submission.created_at.desc())
        ).scalars().first()

        item = StudentListItem(
            id=s.id, email=s.email, name=s.name, university=s.university,
            mentor_email=s.mentor_email, track=s.track, deadline=s.deadline,
            created_at=s.created_at,
            project_name=project.name if project else None,
            repository_url=project.repository_url if project else None,
            questions_completed=len(completed),
            total_questions=len(get_question_bank(s.track).questions),
            total_score=result.total_score if result else None,
            max_score=result.max_score if result else 50,
            final_track=result.final_track if result else None,
            evaluation_status=result.evaluation_status if result else AssessmentStatus.IMPORTED,
            last_submission=latest_sub.submitted_at if latest_sub else None,
        )
        items.append(item)

    # In-memory filtering (dataset is small; keeps query layer simple).
    def keep(it: StudentListItem) -> bool:
        if university and (it.university or "").lower() != university.lower():
            return False
        if mentor_email and (it.mentor_email or "").lower() != mentor_email.lower():
            return False
        if track and (it.track or "").lower() != track.lower():
            return False
        if status and (it.evaluation_status or "") != status:
            return False
        if final_track and (it.final_track or "") != final_track:
            return False
        if needs_review and it.evaluation_status != AssessmentStatus.NEEDS_REVIEW:
            return False
        if search:
            q = search.lower()
            hay = " ".join(filter(None, [it.name, it.email, it.project_name])).lower()
            if q not in hay:
                return False
        return True

    return [it for it in items if keep(it)]


@router.post("", response_model=StudentDetail, status_code=201)
def create_student(payload: StudentCreate, db: Session = Depends(get_db)):
    email = payload.email.lower()
    existing = db.execute(select(Student).where(Student.email == email)).scalar_one_or_none()
    if existing:
        raise HTTPException(409, "A student with this email already exists.")
    student = Student(
        email=email, name=payload.name, university=payload.university,
        mentor_email=payload.mentor_email, track=payload.track or "Track A",
        deadline=payload.deadline,
    )
    db.add(student)
    db.flush()
    project = Project(
        student_id=student.id, name=payload.project_name,
        repository_url=payload.repository_url, drive_url=payload.drive_url,
    )
    db.add(project)
    db.add(AssessmentResult(student_id=student.id, evaluation_status=AssessmentStatus.IMPORTED))
    db.commit()
    db.refresh(student)
    return _student_detail(student)


def _get_student(db: Session, student_id: int) -> Student:
    student = db.get(Student, student_id)
    if student is None:
        raise HTTPException(404, "Student not found.")
    return student


def _student_detail(student: Student) -> StudentDetail:
    return StudentDetail(
        id=student.id, email=student.email, name=student.name,
        university=student.university, mentor_email=student.mentor_email,
        track=student.track, deadline=student.deadline, created_at=student.created_at,
        project=ProjectOut.model_validate(student.project) if student.project else None,
        result=student.result and _result_out(student.result),
    )


def _result_out(result: AssessmentResult):
    from ..schemas import AssessmentResultOut
    return AssessmentResultOut.model_validate(result)


@router.get("/{student_id}", response_model=StudentDetail)
def get_student(student_id: int, db: Session = Depends(get_db)):
    return _student_detail(_get_student(db, student_id))


@router.get("/{student_id}/project", response_model=ProjectOut)
def get_student_project(student_id: int, db: Session = Depends(get_db)):
    student = _get_student(db, student_id)
    if not student.project:
        raise HTTPException(404, "No project on record for this student.")
    return ProjectOut.model_validate(student.project)


@router.get("/{student_id}/assessment", response_model=StudentAssessment)
def get_student_assessment(student_id: int, db: Session = Depends(get_db)):
    student = _get_student(db, student_id)
    bank = get_question_bank(student.track)
    answers = {a.question_number: a for a in latest_answers(db, student_id)}

    questions: list[QuestionAssessment] = []
    for q in bank.questions:
        ans = answers.get(q.number)
        ev = current_evaluation(db, ans.id) if ans else None
        status = ans.evaluation_status if ans else AnswerStatus.NOT_SUBMITTED
        questions.append(QuestionAssessment(
            question_number=q.number, title=q.title, prompt=q.prompt,
            mandatory=q.mandatory_min is not None, mandatory_min=q.mandatory_min,
            status=status,
            answer=AnswerOut.model_validate(ans) if ans else None,
            evaluation=EvaluationOut.model_validate(ev) if ev else None,
        ))

    subs = db.execute(
        select(Submission).where(Submission.student_id == student_id)
        .order_by(Submission.created_at.desc())
    ).scalars().all()
    submissions = []
    for sub in subs:
        qnums = sorted({a.question_number for a in sub.answers})
        so = SubmissionOut.model_validate(sub)
        so.question_numbers = qnums
        submissions.append(so)

    return StudentAssessment(
        student=StudentDetail.model_validate(student),
        project=ProjectOut.model_validate(student.project) if student.project else None,
        result=_result_out(student.result) if student.result else None,
        questions=questions,
        submissions=submissions,
    )
