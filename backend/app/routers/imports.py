"""Import endpoints: preview + commit for student master and submissions."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..models import ImportBatch
from ..schemas import ImportSummary
from ..services import importer

router = APIRouter(prefix="/api/import", tags=["import"])

ALLOWED_EXT = (".csv", ".xlsx", ".xlsm", ".xls")


async def _read_upload(file: UploadFile) -> bytes:
    name = (file.filename or "").lower()
    if not name.endswith(ALLOWED_EXT):
        raise HTTPException(400, "Unsupported file type. Upload a CSV or XLSX file.")
    data = await file.read()
    if not data:
        raise HTTPException(400, "The uploaded file is empty.")
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"File exceeds the {settings.max_upload_mb} MB limit.")
    return data


@router.post("/preview", response_model=ImportSummary)
async def preview_import(
    file: UploadFile = File(...),
    kind: str = Form("submissions"),
    db: Session = Depends(get_db),
):
    """Parse & validate a spreadsheet without writing anything (dry run)."""
    data = await _read_upload(file)
    try:
        rows = importer.parse_spreadsheet(data, file.filename or "")
    except Exception as e:
        raise HTTPException(400, f"Could not parse spreadsheet: {type(e).__name__}")
    if not rows:
        raise HTTPException(400, "No data rows found in the spreadsheet.")

    headers = list(rows[0].keys())
    cmap = importer.detect_columns(headers)
    fhash = importer.file_hash(data)
    dup = db.execute(
        select(ImportBatch).where(ImportBatch.file_hash == fhash, ImportBatch.kind == kind)
    ).scalar_one_or_none()

    preview_rows = rows[:10]
    return ImportSummary(
        batch_id=None,
        kind=kind,
        summary={
            "rows_total": len(rows),
            "headers": headers,
            "preview": preview_rows,
            "detected_question_columns": sorted(cmap.questions.keys()),
            "email_column": cmap.email,
        },
        unmatched=[],
        column_map=cmap.as_dict(),
        duplicate_file=dup is not None,
    )


@router.post("/submissions", response_model=ImportSummary)
async def import_submissions(
    file: UploadFile = File(...),
    create_missing_students: bool = Form(True),
    db: Session = Depends(get_db),
):
    data = await _read_upload(file)
    rows = importer.parse_spreadsheet(data, file.filename or "")
    if not rows:
        raise HTTPException(400, "No data rows found in the spreadsheet.")

    headers = list(rows[0].keys())
    cmap = importer.detect_columns(headers)
    if not cmap.email:
        raise HTTPException(400, "Could not find an email column in the spreadsheet.")

    result = importer.import_submissions(
        db, rows, cmap, create_missing_students=create_missing_students
    )
    batch = ImportBatch(
        filename=file.filename, kind="submissions", file_hash=importer.file_hash(data),
        summary=result.summary(), unmatched=result.unmatched,
    )
    db.add(batch)
    db.commit()
    db.refresh(batch)

    # Recompute assessment status for all touched students.
    from ..services.assessment import recompute_assessment_result
    from ..models import Student
    for s in db.execute(select(Student)).scalars():
        recompute_assessment_result(db, s.id)

    return ImportSummary(
        batch_id=batch.id, kind="submissions", summary=result.summary(),
        unmatched=result.unmatched, column_map=result.column_map,
    )


@router.post("/students", response_model=ImportSummary)
async def import_students(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    data = await _read_upload(file)
    rows = importer.parse_spreadsheet(data, file.filename or "")
    if not rows:
        raise HTTPException(400, "No data rows found in the spreadsheet.")

    headers = list(rows[0].keys())
    cmap = importer.detect_columns(headers)
    if not cmap.email:
        raise HTTPException(400, "Could not find an email column in the spreadsheet.")

    result = importer.import_students(db, rows, cmap)
    batch = ImportBatch(
        filename=file.filename, kind="students", file_hash=importer.file_hash(data),
        summary=result.summary(), unmatched=result.unmatched,
    )
    db.add(batch)
    db.commit()
    db.refresh(batch)
    return ImportSummary(
        batch_id=batch.id, kind="students", summary=result.summary(),
        unmatched=result.unmatched, column_map=result.column_map,
    )


@router.post("/auto", response_model=ImportSummary)
async def import_auto(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """One-button upload: auto-detect the sheet type and import it.

    If the sheet has question columns (Q1..Q10) it is treated as a submissions
    sheet; otherwise it is treated as student master data. Import is idempotent.
    """
    data = await _read_upload(file)
    rows = importer.parse_spreadsheet(data, file.filename or "")
    if not rows:
        raise HTTPException(400, "No data rows found in the spreadsheet.")

    headers = list(rows[0].keys())
    cmap = importer.detect_columns(headers)
    if not cmap.email:
        raise HTTPException(
            400,
            "Could not find an email column. Make sure the sheet has a header like "
            "'Email address' or 'student_email'.",
        )

    kind = "submissions" if cmap.questions else "students"
    if kind == "submissions":
        result = importer.import_submissions(db, rows, cmap, create_missing_students=True)
    else:
        result = importer.import_students(db, rows, cmap)

    batch = ImportBatch(
        filename=file.filename, kind=kind, file_hash=importer.file_hash(data),
        summary=result.summary(), unmatched=result.unmatched,
    )
    db.add(batch)
    db.commit()
    db.refresh(batch)

    # Refresh routing/status for everyone after a submissions import.
    if kind == "submissions":
        from ..models import Student
        from ..services.assessment import recompute_assessment_result
        for s in db.execute(select(Student)).scalars():
            recompute_assessment_result(db, s.id)

    return ImportSummary(
        batch_id=batch.id, kind=kind, summary=result.summary(),
        unmatched=result.unmatched, column_map=result.column_map,
    )
