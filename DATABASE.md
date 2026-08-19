# Database (Neon PostgreSQL)

Neon PostgreSQL is the **source of truth**. Structured AI output is stored in
JSONB columns. Models are defined in `backend/app/models.py`; tables are created
on startup via `Base.metadata.create_all`.

The generic SQLAlchemy `JSON` type maps to **JSONB on PostgreSQL** and to native
JSON on SQLite (used by the test suite), so the same models run in both.

## Tables

### students
Primary identity is **email** (unique). Never identified by project name.

| column | type | notes |
|--------|------|-------|
| id | int PK | |
| email | varchar unique **(indexed)** | primary key of identity |
| name, university, mentor_email *(indexed)*, track, deadline | varchar | |
| created_at, updated_at | timestamptz | |

### projects  (1–1 with student)
| column | type | notes |
|--------|------|-------|
| id | int PK | |
| student_id | FK→students **(unique, indexed)** | |
| name, repository_url *(indexed)*, drive_url | varchar | |
| project_context | JSONB | Agent 1 structured profile |
| readme_content | text | |
| technology_stack | JSONB | |
| architecture_summary | text | |
| analyzed_commit_sha | varchar | cache key |
| analysis_status, analysis_error | varchar/text | |
| last_analyzed_at | timestamptz | |

### submissions
A student may have many submissions (multi-day). History is preserved.

| column | type | notes |
|--------|------|-------|
| id | int PK | |
| student_id | FK→students **(indexed)** | |
| source, original_row_identifier, submitted_at | varchar | |
| content_hash | varchar **(indexed)** | idempotency key |
| status | varchar | |
| **unique(student_id, content_hash)** | | prevents duplicate imports |

### answers
| column | type | notes |
|--------|------|-------|
| id | int PK | |
| submission_id | FK→submissions **(indexed)** | |
| student_id | FK→students **(indexed)** | |
| question_number | int **(indexed)** | |
| transcript | text | |
| transcript_hash | varchar | re-eval cache |
| is_latest | bool **(indexed)** | latest valid answer per (student, question) |
| evaluation_status | varchar | NOT_SUBMITTED/SUBMITTED/EVALUATING/EVALUATED/NEEDS_REVIEW/ERROR |
| index(student_id, question_number) | | |

### evaluations
Preserves history: prior evaluations are kept (`is_current = false`). Overrides
never delete the AI score.

| column | type | notes |
|--------|------|-------|
| id | int PK | |
| answer_id | FK→answers **(indexed)** | |
| student_id | FK→students **(indexed)** | |
| question_number | int | |
| ai_score, final_score | int | `final_score` is override-aware |
| band | varchar | |
| rubric_results, evidence, missing_points, project_consistency, review_flags | JSONB | |
| reasoning | text | |
| confidence | float | |
| is_overridden, override_score, override_reason, override_by, overridden_at | | audit trail |
| is_current *(indexed)*, evaluator_version, error, evaluated_at | | |

### assessment_results  (1–1 with student)
| column | type | notes |
|--------|------|-------|
| id | int PK | |
| student_id | FK→students **(unique, indexed)** | |
| total_score, max_score, questions_evaluated, questions_submitted | int | |
| mandatory_questions_passed | bool | |
| mandatory_pending | JSONB | |
| final_track | varchar | A1 / A2 / null |
| evaluation_status | varchar | IMPORTED/…/INCOMPLETE/EVALUATED/NEEDS_REVIEW/ERROR |
| per_question | JSONB | per-question snapshot for the dashboard |

### import_batches
Audit of each upload (`file_hash` indexed) — powers duplicate-file detection and
the import review screen.

## Indexes (summary)
`students.email`, `students.mentor_email`, `submissions.student_id`,
`submissions.content_hash`, `answers.submission_id`, `answers.question_number`,
`answers.student_id`, `answers.is_latest`, composite `(student_id, question_number)`,
`evaluations.answer_id`, `evaluations.is_current`, `projects.repository_url`,
`import_batches.file_hash`.

## Foreign keys / cascade
All child tables reference their parent with `ON DELETE CASCADE`, so removing a
student cleanly removes their project, submissions, answers, evaluations, and
result.
