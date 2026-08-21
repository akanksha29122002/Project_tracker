"""Spreadsheet importer (Google Sheets export -> Neon PostgreSQL).

Google Sheets is an INPUT SOURCE ONLY. This module parses CSV/XLSX uploads,
detects columns flexibly, validates rows, matches students by email, and imports
question transcripts idempotently. Re-uploading the same file never creates
duplicate students/submissions, and previous submissions are preserved.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    Answer,
    AnswerStatus,
    AssessmentResult,
    AssessmentStatus,
    Project,
    Student,
    Submission,
    SubmissionStatus,
)
from ..question_bank import TRACK_A
from .transcript_resolver import TranscriptResolutionError, is_drive_link, resolve_drive_link

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
QUESTION_HEADER_RE = re.compile(r"^q(?:uestion)?[\s_\-]*0*(\d{1,2})$")
SUBMISSIONS_SHEET_RE = re.compile(r"submission", re.IGNORECASE)


def _normalize_prompt_text(s: str) -> str:
    s = (s or "").strip()
    s = re.sub(r"[‒-―−]", "-", s)  # en/em dash variants -> hyphen
    s = re.sub(r"\s+", " ", s)
    return s.lower()


# Google Forms exports the full question text as the column header rather than
# "Q1"/"Q2". Map that verbatim prompt text back to its question number so those
# sheets are recognized without requiring the form to be rebuilt.
PROMPT_TO_QUESTION_NUMBER: dict[str, int] = {
    _normalize_prompt_text(q.prompt): q.number for q in TRACK_A.questions
}


# --------------------------------------------------------------------------- #
# Parsing
# --------------------------------------------------------------------------- #
def _normalize_header(h: str) -> str:
    return re.sub(r"[\s_\-]+", "", (h or "").strip().lower())


def parse_spreadsheet(data: bytes, filename: str) -> list[dict]:
    """Parse CSV/XLSX bytes into a list of {header: value} row dicts."""
    name = (filename or "").lower()
    if name.endswith((".xlsx", ".xlsm", ".xls")):
        return _parse_xlsx(data)
    return _parse_csv(data)


def _parse_csv(data: bytes) -> list[dict]:
    text = data.decode("utf-8-sig", errors="replace")
    reader = csv.reader(io.StringIO(text))
    rows = list(reader)
    if not rows:
        return []
    headers = [h.strip() for h in rows[0]]
    out = []
    for r in rows[1:]:
        if not any((c or "").strip() for c in r):
            continue
        out.append({headers[i]: (r[i] if i < len(r) else "") for i in range(len(headers))})
    return out


def _parse_xlsx(data: bytes) -> list[dict]:
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    ws = wb.active
    # wb.active reflects whichever tab was last open when the file was saved,
    # which is unreliable for multi-sheet workbooks (e.g. Google Sheets exports
    # with a "Student Submissions" tab plus per-student/cohort tabs). Prefer a
    # sheet whose name looks like the submissions sheet when one exists.
    for name in wb.sheetnames:
        if SUBMISSIONS_SHEET_RE.search(name):
            ws = wb[name]
            break
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return []
    headers = [str(h).strip() if h is not None else f"col{i}" for i, h in enumerate(rows[0])]
    out = []
    for r in rows[1:]:
        if not any(c is not None and str(c).strip() for c in r):
            continue
        out.append({headers[i]: ("" if r[i] is None else str(r[i])) for i in range(len(headers))})
    return out


# --------------------------------------------------------------------------- #
# Column detection
# --------------------------------------------------------------------------- #
EMAIL_ALIASES = {"emailaddress", "email", "studentemail", "emailid", "mail"}
MENTOR_ALIASES = {"mentoremail", "mentor", "mentoremailaddress"}
TIMESTAMP_ALIASES = {"timestamp", "submittedat", "submissiontime", "date", "time"}
UNIVERSITY_ALIASES = {"university", "college", "institution"}
PROJECTURL_ALIASES = {"projecturl", "repository", "repositoryurl", "githuburl", "repo", "github"}
PROJECTNAME_ALIASES = {"projectname", "project", "projecttitle"}
TRACK_ALIASES = {"track"}
DEADLINE_ALIASES = {"deadline", "duedate"}
DRIVE_ALIASES = {"driveurl", "drive", "googledrive", "documentation", "docurl"}
NAME_ALIASES = {"name", "studentname", "fullname"}


@dataclass
class ColumnMap:
    email: str | None = None
    mentor: str | None = None
    timestamp: str | None = None
    university: str | None = None
    project_url: str | None = None
    project_name: str | None = None
    track: str | None = None
    deadline: str | None = None
    drive_url: str | None = None
    name: str | None = None
    questions: dict[int, str] = field(default_factory=dict)  # q_number -> header

    def as_dict(self) -> dict:
        return {
            "email": self.email, "mentor": self.mentor, "timestamp": self.timestamp,
            "university": self.university, "project_url": self.project_url,
            "project_name": self.project_name, "track": self.track,
            "deadline": self.deadline, "drive_url": self.drive_url, "name": self.name,
            "questions": {str(k): v for k, v in sorted(self.questions.items())},
        }


def detect_columns(headers: list[str], overrides: dict | None = None) -> ColumnMap:
    """Detect the meaning of each column from its header (case/format flexible)."""
    cmap = ColumnMap()
    norm_to_orig = {}
    for h in headers:
        norm_to_orig.setdefault(_normalize_header(h), h)

    def pick(aliases: set[str]) -> str | None:
        for norm, orig in norm_to_orig.items():
            if norm in aliases:
                return orig
        return None

    cmap.email = pick(EMAIL_ALIASES)
    cmap.mentor = pick(MENTOR_ALIASES)
    cmap.timestamp = pick(TIMESTAMP_ALIASES)
    cmap.university = pick(UNIVERSITY_ALIASES)
    cmap.project_url = pick(PROJECTURL_ALIASES)
    cmap.project_name = pick(PROJECTNAME_ALIASES)
    cmap.track = pick(TRACK_ALIASES)
    cmap.deadline = pick(DEADLINE_ALIASES)
    cmap.drive_url = pick(DRIVE_ALIASES)
    cmap.name = pick(NAME_ALIASES)

    for h in headers:
        m = QUESTION_HEADER_RE.match(_normalize_header(h))
        if m:
            qn = int(m.group(1))
            if 1 <= qn <= 50:
                cmap.questions[qn] = h

    # Fallback for Google Forms-style exports, where the header is the full
    # question text rather than "Q1"/"Q2" (see PROMPT_TO_QUESTION_NUMBER).
    for h in headers:
        qn = PROMPT_TO_QUESTION_NUMBER.get(_normalize_prompt_text(h))
        if qn is not None and qn not in cmap.questions:
            cmap.questions[qn] = h

    # Apply explicit overrides (from the import-review UI) last.
    if overrides:
        for field_name in ("email", "mentor", "timestamp", "university", "project_url",
                           "project_name", "track", "deadline", "drive_url", "name"):
            if overrides.get(field_name):
                setattr(cmap, field_name, overrides[field_name])
        if overrides.get("questions"):
            for k, v in overrides["questions"].items():
                cmap.questions[int(k)] = v

    return cmap


# --------------------------------------------------------------------------- #
# Hashing helpers (idempotency)
# --------------------------------------------------------------------------- #
def file_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _text_hash(text: str) -> str:
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()


def _submission_content_hash(email: str, answers: dict[int, str], timestamp: str | None) -> str:
    parts = [email.strip().lower(), (timestamp or "").strip()]
    for qn in sorted(answers):
        parts.append(f"{qn}:{answers[qn].strip()}")
    return hashlib.sha256("||".join(parts).encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- #
# Results
# --------------------------------------------------------------------------- #
@dataclass
class ImportResult:
    students_detected: int = 0
    new_students: int = 0
    existing_students: int = 0
    new_submissions: int = 0
    duplicate_rows: int = 0
    unmatched_records: int = 0
    answers_imported: int = 0
    rows_total: int = 0
    unmatched: list[dict] = field(default_factory=list)
    column_map: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def summary(self) -> dict:
        return {
            "students_detected": self.students_detected,
            "new_students": self.new_students,
            "existing_students": self.existing_students,
            "new_submissions": self.new_submissions,
            "duplicate_rows": self.duplicate_rows,
            "unmatched_records": self.unmatched_records,
            "answers_imported": self.answers_imported,
            "rows_total": self.rows_total,
            "warnings": self.warnings,
        }


# --------------------------------------------------------------------------- #
# Student master import
# --------------------------------------------------------------------------- #
def _get_or_create_student(db: Session, email: str) -> tuple[Student, bool]:
    email = email.strip().lower()
    student = db.execute(select(Student).where(Student.email == email)).scalar_one_or_none()
    if student:
        return student, False
    student = Student(email=email, track="Track A")
    db.add(student)
    db.flush()
    return student, True


def _ensure_project(db: Session, student: Student) -> Project:
    if student.project:
        return student.project
    project = Project(student_id=student.id)
    db.add(project)
    db.flush()
    student.project = project
    return project


def _ensure_result(db: Session, student: Student) -> AssessmentResult:
    if student.result:
        return student.result
    result = AssessmentResult(student_id=student.id, evaluation_status=AssessmentStatus.IMPORTED)
    db.add(result)
    db.flush()
    student.result = result
    return result


def import_students(db: Session, rows: list[dict], cmap: ColumnMap) -> ImportResult:
    """Import/update the student master list. Matches & upserts by email."""
    res = ImportResult(rows_total=len(rows))
    seen_emails: set[str] = set()

    for idx, row in enumerate(rows):
        email = (row.get(cmap.email, "") if cmap.email else "").strip().lower()
        if not email or not EMAIL_RE.match(email):
            res.unmatched_records += 1
            res.unmatched.append({"row": idx + 2, "reason": "missing/invalid email", "data": row})
            continue

        student, created = _get_or_create_student(db, email)
        seen_emails.add(email)
        if created:
            res.new_students += 1
        else:
            res.existing_students += 1

        # Update master fields when provided (do not blank existing values).
        def val(col: str | None) -> str | None:
            return (row.get(col, "").strip() or None) if col else None

        student.name = val(cmap.name) or student.name
        student.university = val(cmap.university) or student.university
        student.mentor_email = (val(cmap.mentor) or student.mentor_email)
        student.track = val(cmap.track) or student.track or "Track A"
        student.deadline = val(cmap.deadline) or student.deadline

        project = _ensure_project(db, student)
        pname = val(cmap.project_name)
        purl = val(cmap.project_url)
        durl = val(cmap.drive_url)
        if pname:
            project.name = pname
        if purl:
            project.repository_url = purl
        if durl:
            project.drive_url = durl

        _ensure_result(db, student)

    res.students_detected = len(seen_emails)
    res.column_map = cmap.as_dict()
    db.flush()
    return res


# --------------------------------------------------------------------------- #
# Submission import
# --------------------------------------------------------------------------- #
def import_submissions(
    db: Session,
    rows: list[dict],
    cmap: ColumnMap,
    *,
    create_missing_students: bool = True,
    source: str = "spreadsheet",
) -> ImportResult:
    """Import question transcripts as submissions/answers. Idempotent."""
    res = ImportResult(rows_total=len(rows))
    if not cmap.questions:
        res.warnings.append("No question columns (Q1..Q10) detected in the spreadsheet.")

    seen_emails: set[str] = set()

    for idx, row in enumerate(rows):
        email = (row.get(cmap.email, "") if cmap.email else "").strip().lower()
        if not email or not EMAIL_RE.match(email):
            res.unmatched_records += 1
            res.unmatched.append({"row": idx + 2, "reason": "missing/invalid email", "data": row})
            continue

        # Collect non-empty answers only (empty cells are valid — students submit
        # over multiple days).
        answers: dict[int, str] = {}
        for qn, header in cmap.questions.items():
            text = (row.get(header, "") or "").strip()
            if not text:
                continue
            if is_drive_link(text):
                try:
                    text = resolve_drive_link(text)
                except TranscriptResolutionError as e:
                    res.warnings.append(
                        f"Row {idx + 2} Q{qn}: could not resolve transcript link ({e})"
                    )
            answers[qn] = text

        if not answers:
            res.unmatched_records += 1
            res.unmatched.append({"row": idx + 2, "reason": "no answers in row", "data": {"email": email}})
            continue

        student = db.execute(select(Student).where(Student.email == email)).scalar_one_or_none()
        if student is None:
            if not create_missing_students:
                res.unmatched_records += 1
                res.unmatched.append({"row": idx + 2, "reason": "unknown student email", "data": {"email": email}})
                continue
            student, _ = _get_or_create_student(db, email)
            res.new_students += 1
            # Populate master fields if present on the submission row.
            if cmap.university:
                student.university = row.get(cmap.university, "").strip() or student.university
            if cmap.mentor:
                student.mentor_email = row.get(cmap.mentor, "").strip() or student.mentor_email
            _ensure_project(db, student)
            _ensure_result(db, student)
        else:
            _ensure_project(db, student)
            _ensure_result(db, student)

        if email not in seen_emails:
            seen_emails.add(email)

        timestamp = (row.get(cmap.timestamp, "").strip() if cmap.timestamp else None) or None
        content_hash = _submission_content_hash(email, answers, timestamp)

        # Idempotency: same student + same content => duplicate, skip.
        existing = db.execute(
            select(Submission).where(
                Submission.student_id == student.id,
                Submission.content_hash == content_hash,
            )
        ).scalar_one_or_none()
        if existing is not None:
            res.duplicate_rows += 1
            continue

        submission = Submission(
            student_id=student.id,
            source=source,
            original_row_identifier=f"row {idx + 2}",
            content_hash=content_hash,
            submitted_at=timestamp,
            status=SubmissionStatus.IMPORTED,
        )
        db.add(submission)
        db.flush()

        for qn in sorted(answers):
            text = answers[qn]
            # Demote any previous latest answer for this (student, question).
            prev_latest = db.execute(
                select(Answer).where(
                    Answer.student_id == student.id,
                    Answer.question_number == qn,
                    Answer.is_latest.is_(True),
                )
            ).scalars().all()
            for a in prev_latest:
                a.is_latest = False

            answer = Answer(
                submission_id=submission.id,
                student_id=student.id,
                question_number=qn,
                transcript=text,
                transcript_hash=_text_hash(text),
                is_latest=True,
                evaluation_status=AnswerStatus.SUBMITTED,
            )
            db.add(answer)
            res.answers_imported += 1

        res.new_submissions += 1

    res.students_detected = len(seen_emails)
    res.existing_students = len(seen_emails) - res.new_students
    res.column_map = cmap.as_dict()
    db.flush()
    return res
