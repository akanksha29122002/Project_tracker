"""AGENT 1 — Project Context Agent.

Analyzes a student's OWN repository statically and produces a structured project
profile stored in Neon PostgreSQL. Caches by commit SHA so an unchanged repo is
never re-analyzed. If GitHub info is unavailable it marks fields UNKNOWN rather
than hallucinating.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from ..models import Project, ProjectAnalysisStatus
from .gemini_client import GeminiClient, GeminiError, get_gemini
from .github_client import GitHubClient, RepoUnavailable, parse_repo_url

logger = logging.getLogger("app.project_agent")

MAX_CONTEXT_CHARS = 45_000  # cap what we send to Gemini for cost control


PROFILE_KEYS = [
    "project_name", "problem_statement", "target_users", "main_features",
    "technology_stack", "architecture", "apis", "database_models",
    "authentication", "important_files", "project_structure",
    "technical_summary", "known_limitations",
]


def _unknown_profile(project_name: str | None, reason: str) -> dict:
    return {
        "project_name": project_name or "UNKNOWN",
        "problem_statement": "UNKNOWN",
        "target_users": "UNKNOWN",
        "main_features": [],
        "technology_stack": [],
        "architecture": {
            "frontend": "UNKNOWN", "backend": "UNKNOWN",
            "database": "UNKNOWN", "external_services": "UNKNOWN",
        },
        "apis": [],
        "database_models": [],
        "authentication": "UNKNOWN",
        "important_files": [],
        "project_structure": "UNKNOWN",
        "technical_summary": f"Project context unavailable: {reason}",
        "known_limitations": [],
        "repository_commit_sha": None,
        "availability": "UNAVAILABLE",
        "unavailable_reason": reason,
    }


def _build_bundle_digest(bundle: dict) -> str:
    """Compress the repo bundle into a bounded text digest for the LLM."""
    lines: list[str] = []
    lines.append(f"REPOSITORY: {bundle.get('full_name')}")
    if bundle.get("description"):
        lines.append(f"DESCRIPTION: {bundle['description']}")
    if bundle.get("primary_language"):
        lines.append(f"PRIMARY LANGUAGE: {bundle['primary_language']}")
    if bundle.get("topics"):
        lines.append(f"TOPICS: {', '.join(bundle['topics'])}")

    tree = bundle.get("tree") or []
    lines.append("\n=== DIRECTORY STRUCTURE (truncated) ===")
    lines.append("\n".join(tree[:200]))

    if bundle.get("readme"):
        lines.append("\n=== README ===")
        lines.append(bundle["readme"])

    lines.append("\n=== SELECTED SOURCE FILES ===")
    for f in bundle.get("files", []):
        lines.append(f"\n--- FILE: {f['path']} ---")
        lines.append(f["content"])

    digest = "\n".join(lines)
    return digest[:MAX_CONTEXT_CHARS]


PROFILE_PROMPT = """You are a senior software engineer analyzing a student's project repository to build a structured technical profile. This profile will later be used to verify a student's spoken explanation of their project.

Analyze ONLY the evidence provided below. DO NOT invent APIs, files, technologies, features, or architecture that are not supported by the evidence. If something cannot be determined from the evidence, use the string "UNKNOWN" (or an empty list) for that field. Never hallucinate.

Return ONLY a single JSON object with exactly these keys:
{{
  "project_name": string,
  "problem_statement": string,
  "target_users": string,
  "main_features": [string],
  "technology_stack": [string],
  "architecture": {{"frontend": string, "backend": string, "database": string, "external_services": string}},
  "apis": [string],
  "database_models": [string],
  "authentication": string,
  "important_files": [string],
  "project_structure": string,
  "technical_summary": string,
  "known_limitations": [string]
}}

Repository evidence:
---
{digest}
---
Respond with the JSON object only."""


class ProjectContextAgent:
    def __init__(self, gemini: GeminiClient | None = None):
        self._gemini = gemini or get_gemini()

    def needs_analysis(self, project: Project, latest_sha: str | None) -> bool:
        if project.analysis_status != ProjectAnalysisStatus.ANALYZED:
            return True
        if not project.analyzed_commit_sha:
            return True
        if latest_sha and latest_sha != project.analyzed_commit_sha:
            return True
        return False

    def analyze(self, project: Project, *, force: bool = False) -> Project:
        """Analyze the project's repository and populate the profile in-place.

        The caller owns the DB session/commit. This method only mutates the
        passed ``Project`` object.
        """
        parsed = parse_repo_url(project.repository_url)
        if not parsed:
            project.analysis_status = ProjectAnalysisStatus.UNAVAILABLE
            project.analysis_error = "No valid GitHub repository URL provided"
            project.project_context = _unknown_profile(project.name, "no repository URL")
            project.last_analyzed_at = datetime.now(timezone.utc)
            return project

        owner, repo = parsed
        try:
            with GitHubClient() as gh:
                bundle = gh.fetch_repo_bundle(owner, repo)
        except RepoUnavailable as e:
            project.analysis_status = ProjectAnalysisStatus.UNAVAILABLE
            project.analysis_error = str(e)
            project.project_context = _unknown_profile(project.name, str(e))
            project.last_analyzed_at = datetime.now(timezone.utc)
            return project
        except Exception as e:  # network/other
            logger.warning("Repo fetch failed for %s/%s: %s", owner, repo, type(e).__name__)
            project.analysis_status = ProjectAnalysisStatus.ERROR
            project.analysis_error = f"Repository could not be accessed: {type(e).__name__}"
            project.last_analyzed_at = datetime.now(timezone.utc)
            return project

        latest_sha = bundle.get("commit_sha")
        if not force and not self.needs_analysis(project, latest_sha):
            logger.info("Repo %s/%s unchanged (sha=%s); reusing cached context", owner, repo, latest_sha)
            return project

        project.readme_content = bundle.get("readme")

        digest = _build_bundle_digest(bundle)
        try:
            profile = self._gemini.generate_json(PROFILE_PROMPT.format(digest=digest))
        except GeminiError as e:
            # Fall back to a partial, evidence-only profile (no hallucination).
            profile = _unknown_profile(project.name, f"AI analysis unavailable: {e}")
            profile["technology_stack"] = _guess_stack_from_tree(bundle)
            project.analysis_status = ProjectAnalysisStatus.ANALYZED
            project.analysis_error = f"AI summary unavailable: {e}"
        else:
            profile = {k: profile.get(k, "UNKNOWN") for k in PROFILE_KEYS} | {
                k: v for k, v in profile.items() if k not in PROFILE_KEYS
            }
            profile["availability"] = "ANALYZED"
            project.analysis_status = ProjectAnalysisStatus.ANALYZED
            project.analysis_error = None

        profile["repository_commit_sha"] = latest_sha
        project.project_context = profile
        project.technology_stack = profile.get("technology_stack") or []
        project.architecture_summary = profile.get("technical_summary")
        project.analyzed_commit_sha = latest_sha
        project.last_analyzed_at = datetime.now(timezone.utc)
        if not project.name and profile.get("project_name") not in (None, "UNKNOWN"):
            project.name = profile["project_name"]
        return project


def _guess_stack_from_tree(bundle: dict) -> list[str]:
    """Cheap heuristic stack detection when the LLM is unavailable."""
    tree = [p.lower() for p in (bundle.get("tree") or [])]
    stack: set[str] = set()
    joined = "\n".join(tree)
    markers = {
        "package.json": "Node.js", "requirements.txt": "Python",
        "pyproject.toml": "Python", "pom.xml": "Java", "go.mod": "Go",
        "cargo.toml": "Rust", "next.config": "Next.js", "vite.config": "Vite",
        ".tsx": "React/TypeScript", "dockerfile": "Docker",
        "fastapi": "FastAPI", "django": "Django", "flask": "Flask",
    }
    for marker, tech in markers.items():
        if marker in joined:
            stack.add(tech)
    if bundle.get("primary_language"):
        stack.add(bundle["primary_language"])
    return sorted(stack)
