"""Importer tests: column detection, idempotency, duplicates, multi-submission."""
from __future__ import annotations

from sqlalchemy import select

from app.models import Answer, Student, Submission
from app.services import importer


def _csv_bytes(headers, rows):
    lines = [",".join(headers)]
    for r in rows:
        lines.append(",".join(f'"{c}"' for c in r))
    return ("\n".join(lines)).encode("utf-8")


def _rows_from(headers, rows):
    data = _csv_bytes(headers, rows)
    parsed = importer.parse_spreadsheet(data, "f.csv")
    cmap = importer.detect_columns(list(parsed[0].keys()))
    return parsed, cmap


def test_column_detection_flexible_headers():
    parsed, cmap = _rows_from(
        ["Timestamp", "Email Address", "Q1", "Q2", "Question 3", "q_4"],
        [["t", "a@b.com", "x", "y", "z", "w"]],
    )
    assert cmap.email == "Email Address"
    assert set(cmap.questions.keys()) == {1, 2, 3, 4}


def test_import_creates_students_and_answers(db):
    parsed, cmap = _rows_from(
        ["Email address", "Q1", "Q2", "Q3"],
        [["stu@uni.edu", "answer one", "answer two", "answer three"]],
    )
    res = importer.import_submissions(db, parsed, cmap)
    db.commit()
    assert res.new_students == 1
    assert res.new_submissions == 1
    assert res.answers_imported == 3
    assert db.execute(select(Student)).scalars().all()


def test_idempotent_same_file_twice(db):
    parsed, cmap = _rows_from(
        ["Email address", "Q1", "Q2"],
        [["stu@uni.edu", "aaa", "bbb"]],
    )
    importer.import_submissions(db, parsed, cmap)
    db.commit()
    res2 = importer.import_submissions(db, parsed, cmap)
    db.commit()
    assert res2.new_submissions == 0
    assert res2.duplicate_rows == 1
    assert db.execute(select(Submission)).scalars().all().__len__() == 1
    assert len(db.execute(select(Answer)).scalars().all()) == 2


def test_multiple_submissions_preserved_and_latest_tracked(db):
    # Day 1: Q1-Q3
    p1, c1 = _rows_from(["Email address", "Q1", "Q2", "Q3"],
                        [["s@u.edu", "a1", "a2", "a3"]])
    importer.import_submissions(db, p1, c1)
    db.commit()
    # Day 2: Q4-Q5
    p2, c2 = _rows_from(["Email address", "Q4", "Q5"],
                        [["s@u.edu", "a4", "a5"]])
    importer.import_submissions(db, p2, c2)
    db.commit()

    subs = db.execute(select(Submission)).scalars().all()
    assert len(subs) == 2
    answers = db.execute(select(Answer)).scalars().all()
    assert len(answers) == 5
    assert {a.question_number for a in answers} == {1, 2, 3, 4, 5}


def test_resubmission_demotes_previous_latest(db):
    p1, c1 = _rows_from(["Email address", "Q1"], [["s@u.edu", "first version"]])
    importer.import_submissions(db, p1, c1)
    db.commit()
    p2, c2 = _rows_from(["Email address", "Q1"], [["s@u.edu", "second better version"]])
    importer.import_submissions(db, p2, c2)
    db.commit()

    q1_answers = db.execute(
        select(Answer).where(Answer.question_number == 1)
    ).scalars().all()
    assert len(q1_answers) == 2
    latest = [a for a in q1_answers if a.is_latest]
    assert len(latest) == 1
    assert latest[0].transcript == "second better version"


def test_empty_cells_are_valid(db):
    parsed, cmap = _rows_from(
        ["Email address", "Q1", "Q2", "Q3"],
        [["s@u.edu", "only q1", "", ""]],
    )
    res = importer.import_submissions(db, parsed, cmap)
    db.commit()
    assert res.answers_imported == 1


def test_unmatched_row_without_email(db):
    parsed, cmap = _rows_from(
        ["Email address", "Q1"],
        [["not-an-email", "text"], ["", "text2"]],
    )
    res = importer.import_submissions(db, parsed, cmap)
    db.commit()
    assert res.unmatched_records == 2
    assert res.new_submissions == 0


def test_student_master_import(db):
    parsed, cmap = _rows_from(
        ["student_email", "mentor_email", "university", "project_url", "project_name", "track"],
        [["k@kalvium.community", "m@kalvium.com", "Chitkara University",
          "https://github.com/o/healthazon", "Healthazon", "Track A"]],
    )
    res = importer.import_students(db, parsed, cmap)
    db.commit()
    assert res.new_students == 1
    s = db.execute(select(Student).where(Student.email == "k@kalvium.community")).scalar_one()
    assert s.university == "Chitkara University"
    assert s.project.repository_url.endswith("healthazon")
