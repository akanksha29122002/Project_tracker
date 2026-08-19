"""SQLAlchemy ORM models — the Neon PostgreSQL schema (source of truth).

JSON columns use the generic SQLAlchemy ``JSON`` type which maps to ``JSONB`` on
PostgreSQL and native JSON on SQLite (used in tests).
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


# --------------------------------------------------------------------------- #
# Enumerated string values (kept as plain strings for portability + easy config)
# --------------------------------------------------------------------------- #
class SubmissionStatus:
    IMPORTED = "IMPORTED"
    PROCESSED = "PROCESSED"


class AnswerStatus:
    NOT_SUBMITTED = "NOT_SUBMITTED"
    SUBMITTED = "SUBMITTED"
    EVALUATING = "EVALUATING"
    EVALUATED = "EVALUATED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    ERROR = "ERROR"


class AssessmentStatus:
    IMPORTED = "IMPORTED"
    PROJECT_ANALYZING = "PROJECT_ANALYZING"
    READY = "READY"
    EVALUATING = "EVALUATING"
    EVALUATED = "EVALUATED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    INCOMPLETE = "INCOMPLETE"
    ERROR = "ERROR"


class ProjectAnalysisStatus:
    NOT_ANALYZED = "NOT_ANALYZED"
    ANALYZING = "ANALYZING"
    ANALYZED = "ANALYZED"
    UNAVAILABLE = "UNAVAILABLE"
    ERROR = "ERROR"


# --------------------------------------------------------------------------- #
# Tables
# --------------------------------------------------------------------------- #
class Student(Base):
    __tablename__ = "students"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False, index=True)
    name: Mapped[str | None] = mapped_column(String(255))
    university: Mapped[str | None] = mapped_column(String(255))
    mentor_email: Mapped[str | None] = mapped_column(String(320), index=True)
    track: Mapped[str | None] = mapped_column(String(64), default="Track A")
    deadline: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)

    project: Mapped["Project | None"] = relationship(
        back_populates="student", uselist=False, cascade="all, delete-orphan"
    )
    submissions: Mapped[list["Submission"]] = relationship(
        back_populates="student", cascade="all, delete-orphan"
    )
    result: Mapped["AssessmentResult | None"] = relationship(
        back_populates="student", uselist=False, cascade="all, delete-orphan"
    )


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    student_id: Mapped[int] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), unique=True, nullable=False, index=True
    )
    name: Mapped[str | None] = mapped_column(String(255))
    repository_url: Mapped[str | None] = mapped_column(String(1024), index=True)
    drive_url: Mapped[str | None] = mapped_column(String(1024))
    project_context: Mapped[dict | None] = mapped_column(JSON)
    readme_content: Mapped[str | None] = mapped_column(Text)
    technology_stack: Mapped[list | None] = mapped_column(JSON)
    architecture_summary: Mapped[str | None] = mapped_column(Text)
    analyzed_commit_sha: Mapped[str | None] = mapped_column(String(64))
    analysis_status: Mapped[str] = mapped_column(String(32), default=ProjectAnalysisStatus.NOT_ANALYZED)
    analysis_error: Mapped[str | None] = mapped_column(Text)
    last_analyzed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)

    student: Mapped["Student"] = relationship(back_populates="project")


class Submission(Base):
    __tablename__ = "submissions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    student_id: Mapped[int] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source: Mapped[str] = mapped_column(String(64), default="spreadsheet")
    original_row_identifier: Mapped[str | None] = mapped_column(String(512))
    # Deterministic hash of (student, answers) used for idempotent import.
    content_hash: Mapped[str | None] = mapped_column(String(128), index=True)
    submitted_at: Mapped[str | None] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(32), default=SubmissionStatus.IMPORTED)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    student: Mapped["Student"] = relationship(back_populates="submissions")
    answers: Mapped[list["Answer"]] = relationship(
        back_populates="submission", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint("student_id", "content_hash", name="uq_submission_student_content"),
    )


class Answer(Base):
    __tablename__ = "answers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    submission_id: Mapped[int] = mapped_column(
        ForeignKey("submissions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id: Mapped[int] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question_number: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    transcript: Mapped[str] = mapped_column(Text, nullable=False)
    # transcript_hash lets us skip re-evaluating unchanged answers.
    transcript_hash: Mapped[str | None] = mapped_column(String(128))
    # Marks the latest valid answer for a (student, question) pair.
    is_latest: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    evaluation_status: Mapped[str] = mapped_column(String(32), default=AnswerStatus.SUBMITTED)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)

    submission: Mapped["Submission"] = relationship(back_populates="answers")
    evaluations: Mapped[list["Evaluation"]] = relationship(
        back_populates="answer", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_answers_student_question", "student_id", "question_number"),
    )


class Evaluation(Base):
    __tablename__ = "evaluations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    answer_id: Mapped[int] = mapped_column(
        ForeignKey("answers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id: Mapped[int] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question_number: Mapped[int] = mapped_column(Integer, nullable=False)

    ai_score: Mapped[int | None] = mapped_column(Integer)
    final_score: Mapped[int | None] = mapped_column(Integer)  # override-aware effective score
    band: Mapped[str | None] = mapped_column(String(32))
    rubric_results: Mapped[list | None] = mapped_column(JSON)
    evidence: Mapped[dict | None] = mapped_column(JSON)
    missing_points: Mapped[list | None] = mapped_column(JSON)
    reasoning: Mapped[str | None] = mapped_column(Text)
    project_consistency: Mapped[dict | None] = mapped_column(JSON)
    review_flags: Mapped[list | None] = mapped_column(JSON)
    confidence: Mapped[float | None] = mapped_column(Float)

    is_overridden: Mapped[bool] = mapped_column(Boolean, default=False)
    override_score: Mapped[int | None] = mapped_column(Integer)
    override_reason: Mapped[str | None] = mapped_column(Text)
    override_by: Mapped[str | None] = mapped_column(String(320))
    overridden_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    is_current: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    evaluator_version: Mapped[str | None] = mapped_column(String(32))
    error: Mapped[str | None] = mapped_column(Text)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    answer: Mapped["Answer"] = relationship(back_populates="evaluations")

    @property
    def effective_score(self) -> int | None:
        if self.is_overridden and self.override_score is not None:
            return self.override_score
        return self.ai_score


class AssessmentResult(Base):
    __tablename__ = "assessment_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    student_id: Mapped[int] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), unique=True, nullable=False, index=True
    )
    total_score: Mapped[int | None] = mapped_column(Integer)
    max_score: Mapped[int] = mapped_column(Integer, default=50)
    questions_evaluated: Mapped[int] = mapped_column(Integer, default=0)
    questions_submitted: Mapped[int] = mapped_column(Integer, default=0)
    mandatory_questions_passed: Mapped[bool | None] = mapped_column(Boolean)
    mandatory_pending: Mapped[list | None] = mapped_column(JSON)
    final_track: Mapped[str | None] = mapped_column(String(16))  # A1 / A2 / None
    evaluation_status: Mapped[str] = mapped_column(String(32), default=AssessmentStatus.IMPORTED)
    per_question: Mapped[dict | None] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)

    student: Mapped["Student"] = relationship(back_populates="result")


class ImportBatch(Base):
    """Audit record for each spreadsheet upload (for idempotency + review)."""

    __tablename__ = "import_batches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    filename: Mapped[str | None] = mapped_column(String(512))
    kind: Mapped[str] = mapped_column(String(32), default="submissions")  # submissions | students
    file_hash: Mapped[str | None] = mapped_column(String(128), index=True)
    summary: Mapped[dict | None] = mapped_column(JSON)
    unmatched: Mapped[list | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
