"""Pydantic request/response schemas for the REST API."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ------------------------------- Students --------------------------------- #
class ProjectOut(ORMModel):
    id: int
    name: str | None = None
    repository_url: str | None = None
    drive_url: str | None = None
    technology_stack: list[Any] | None = None
    architecture_summary: str | None = None
    analysis_status: str
    analysis_error: str | None = None
    analyzed_commit_sha: str | None = None
    last_analyzed_at: datetime | None = None
    project_context: dict[str, Any] | None = None


class AssessmentResultOut(ORMModel):
    total_score: int | None = None
    max_score: int = 50
    questions_evaluated: int = 0
    questions_submitted: int = 0
    mandatory_questions_passed: bool | None = None
    mandatory_pending: list[int] | None = None
    final_track: str | None = None
    evaluation_status: str
    per_question: dict[str, Any] | None = None
    updated_at: datetime | None = None


class StudentOut(ORMModel):
    id: int
    email: str
    name: str | None = None
    university: str | None = None
    mentor_email: str | None = None
    track: str | None = None
    deadline: str | None = None
    created_at: datetime | None = None


class StudentListItem(StudentOut):
    project_name: str | None = None
    repository_url: str | None = None
    questions_completed: int = 0
    total_questions: int = 10
    total_score: int | None = None
    max_score: int = 50
    final_track: str | None = None
    evaluation_status: str | None = None
    last_submission: str | None = None


class StudentDetail(StudentOut):
    project: ProjectOut | None = None
    result: AssessmentResultOut | None = None


class StudentCreate(BaseModel):
    email: EmailStr
    name: str | None = None
    university: str | None = None
    mentor_email: str | None = None
    track: str | None = "Track A"
    deadline: str | None = None
    project_name: str | None = None
    repository_url: str | None = None
    drive_url: str | None = None


# ------------------------------ Evaluations ------------------------------- #
class EvaluationOut(ORMModel):
    id: int
    question_number: int
    ai_score: int | None = None
    final_score: int | None = None
    band: str | None = None
    rubric_results: list[Any] | None = None
    evidence: dict[str, Any] | None = None
    missing_points: list[Any] | None = None
    reasoning: str | None = None
    project_consistency: dict[str, Any] | None = None
    review_flags: list[Any] | None = None
    confidence: float | None = None
    is_overridden: bool = False
    override_score: int | None = None
    override_reason: str | None = None
    override_by: str | None = None
    evaluator_version: str | None = None
    error: str | None = None
    evaluated_at: datetime | None = None


class AnswerOut(ORMModel):
    id: int
    question_number: int
    transcript: str
    evaluation_status: str
    is_latest: bool
    created_at: datetime | None = None


class QuestionAssessment(BaseModel):
    question_number: int
    title: str
    prompt: str
    mandatory: bool
    mandatory_min: int | None = None
    status: str  # NOT_SUBMITTED / SUBMITTED / EVALUATED / NEEDS_REVIEW / ERROR / EVALUATING
    answer: AnswerOut | None = None
    evaluation: EvaluationOut | None = None


class StudentAssessment(BaseModel):
    student: StudentOut
    project: ProjectOut | None = None
    result: AssessmentResultOut | None = None
    questions: list[QuestionAssessment]
    submissions: list["SubmissionOut"] = Field(default_factory=list)


class SubmissionOut(ORMModel):
    id: int
    source: str
    original_row_identifier: str | None = None
    submitted_at: str | None = None
    status: str
    created_at: datetime | None = None
    question_numbers: list[int] = Field(default_factory=list)


class OverrideRequest(BaseModel):
    score: int = Field(ge=0, le=5)
    reason: str = Field(min_length=1)
    overridden_by: str | None = None


class EvaluateRequest(BaseModel):
    force: bool = False


class BatchEvaluateRequest(BaseModel):
    student_id: int | None = None
    force: bool = False


class AnalyzeRequest(BaseModel):
    force: bool = False


# -------------------------------- Import ---------------------------------- #
class ImportSummary(BaseModel):
    batch_id: int | None = None
    kind: str
    summary: dict[str, Any]
    unmatched: list[dict[str, Any]] = Field(default_factory=list)
    column_map: dict[str, Any] = Field(default_factory=dict)
    duplicate_file: bool = False


class DashboardSummary(BaseModel):
    total_students: int
    completed: int
    incomplete: int
    a1: int
    a2: int
    needs_review: int
    pending_evaluations: int
    not_started: int


StudentAssessment.model_rebuild()
