"""Project analysis endpoints (Agent 1)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Project, ProjectAnalysisStatus
from ..schemas import AnalyzeRequest, ProjectOut
from ..services.project_agent import ProjectContextAgent

router = APIRouter(prefix="/api/projects", tags=["projects"])


@router.post("/{project_id}/analyze", response_model=ProjectOut)
def analyze_project(project_id: int, payload: AnalyzeRequest | None = None, db: Session = Depends(get_db)):
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, "Project not found.")
    if not project.repository_url:
        raise HTTPException(400, "This project has no repository URL to analyze.")

    force = bool(payload.force) if payload else False
    project.analysis_status = ProjectAnalysisStatus.ANALYZING
    db.commit()

    agent = ProjectContextAgent()
    try:
        agent.analyze(project, force=force)
    except Exception as e:
        project.analysis_status = ProjectAnalysisStatus.ERROR
        project.analysis_error = f"Analysis failed: {type(e).__name__}"
        db.commit()
        raise HTTPException(502, "Project analysis failed. Please retry.") from e

    db.commit()
    db.refresh(project)
    return ProjectOut.model_validate(project)
