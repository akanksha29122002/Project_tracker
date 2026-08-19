"""Safe, static GitHub repository fetcher for the Project Context Agent.

Only reads metadata and source text via the GitHub REST API. It NEVER clones,
installs, or executes repository code, and never forwards .env / secret files
to downstream consumers.
"""
from __future__ import annotations

import base64
import logging
import re

import httpx

from ..config import settings

logger = logging.getLogger("app.github")

GITHUB_API = "https://api.github.com"

# Directories/files to ignore entirely when walking the tree.
IGNORE_DIR_PARTS = {
    "node_modules", ".git", "dist", "build", "coverage", ".next", ".venv",
    "venv", "__pycache__", ".idea", ".vscode", "vendor", "target", ".cache",
    "out", "bin", "obj", ".pytest_cache",
}
# Files that must never be sent downstream (secrets / binaries).
SENSITIVE_NAMES = {".env", ".env.local", ".env.production", "secrets.json", "id_rsa"}
BINARY_EXTS = {
    ".png", ".jpg", ".jpeg", ".gif", ".ico", ".pdf", ".zip", ".gz", ".tar",
    ".mp4", ".mp3", ".woff", ".woff2", ".ttf", ".eot", ".lock", ".map",
    ".pyc", ".class", ".jar", ".exe", ".dll", ".so", ".bin", ".webp", ".svg",
}
# High-signal files worth reading in full (bounded).
MANIFEST_NAMES = {
    "package.json", "requirements.txt", "pyproject.toml", "pom.xml",
    "build.gradle", "go.mod", "cargo.toml", "composer.json", "gemfile",
    "dockerfile", "docker-compose.yml", "docker-compose.yaml", "pipfile",
}
INTERESTING_KEYWORDS = (
    "route", "router", "api", "controller", "model", "schema", "auth",
    "app", "main", "server", "index", "service", "handler", "endpoint",
    "db", "database", "config", "settings",
)

MAX_FILES = 25
MAX_FILE_BYTES = 20_000


class RepoUnavailable(Exception):
    """Raised when a repository cannot be accessed (404 / private / bad URL)."""


def parse_repo_url(url: str | None) -> tuple[str, str] | None:
    """Extract (owner, repo) from a variety of GitHub URL forms."""
    if not url:
        return None
    url = url.strip()
    m = re.search(r"github\.com[/:]([^/\s]+)/([^/\s#?]+)", url)
    if not m:
        return None
    owner, repo = m.group(1), m.group(2)
    repo = re.sub(r"\.git$", "", repo)
    return owner, repo


def _headers() -> dict:
    h = {"Accept": "application/vnd.github+json", "User-Agent": "project-tracker"}
    if settings.github_token.strip():
        h["Authorization"] = f"Bearer {settings.github_token.strip()}"
    return h


def _is_ignored_path(path: str) -> bool:
    parts = path.split("/")
    if any(p in IGNORE_DIR_PARTS for p in parts):
        return True
    name = parts[-1].lower()
    if name in SENSITIVE_NAMES:
        return True
    if any(name.endswith(ext) for ext in BINARY_EXTS):
        return True
    return False


def _file_priority(path: str) -> int:
    name = path.split("/")[-1].lower()
    if name in MANIFEST_NAMES:
        return 100
    depth = path.count("/")
    score = 50 - depth * 5  # shallower files are usually more important
    if any(k in name for k in INTERESTING_KEYWORDS):
        score += 20
    if name.endswith((".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".java", ".rb")):
        score += 5
    return score


class GitHubClient:
    def __init__(self, timeout: float = 20.0):
        self._client = httpx.Client(timeout=timeout, headers=_headers())

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "GitHubClient":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _get(self, path: str, **params):
        resp = self._client.get(f"{GITHUB_API}{path}", params=params or None)
        if resp.status_code == 404:
            raise RepoUnavailable("Repository not found or is private")
        if resp.status_code == 403 and "rate limit" in resp.text.lower():
            raise RepoUnavailable("GitHub rate limit exceeded; set GITHUB_TOKEN to raise it")
        resp.raise_for_status()
        return resp.json()

    def fetch_repo_bundle(self, owner: str, repo: str) -> dict:
        """Fetch a bounded, static snapshot of the repository for analysis."""
        meta = self._get(f"/repos/{owner}/{repo}")
        default_branch = meta.get("default_branch", "main")

        # Latest commit SHA on the default branch (used for caching).
        commit_sha = None
        try:
            commits = self._get(f"/repos/{owner}/{repo}/commits", sha=default_branch, per_page=1)
            if commits:
                commit_sha = commits[0].get("sha")
        except Exception:  # pragma: no cover
            commit_sha = meta.get("pushed_at")

        readme = self._fetch_readme(owner, repo)
        tree = self._fetch_tree(owner, repo, default_branch)
        files = self._fetch_selected_files(owner, repo, tree)

        return {
            "owner": owner,
            "repo": repo,
            "full_name": meta.get("full_name"),
            "description": meta.get("description"),
            "default_branch": default_branch,
            "commit_sha": commit_sha,
            "primary_language": meta.get("language"),
            "topics": meta.get("topics", []),
            "readme": readme,
            "tree": tree,
            "files": files,
        }

    def _fetch_readme(self, owner: str, repo: str) -> str | None:
        try:
            data = self._get(f"/repos/{owner}/{repo}/readme")
            content = data.get("content", "")
            if data.get("encoding") == "base64":
                return base64.b64decode(content).decode("utf-8", "replace")[:MAX_FILE_BYTES]
            return content[:MAX_FILE_BYTES]
        except Exception:
            return None

    def _fetch_tree(self, owner: str, repo: str, branch: str) -> list[str]:
        try:
            data = self._get(f"/repos/{owner}/{repo}/git/trees/{branch}", recursive=1)
        except Exception:
            return []
        paths = []
        for node in data.get("tree", []):
            if node.get("type") != "blob":
                continue
            path = node.get("path", "")
            if _is_ignored_path(path):
                continue
            paths.append(path)
        return paths

    def _fetch_selected_files(self, owner: str, repo: str, tree: list[str]) -> list[dict]:
        ranked = sorted(tree, key=_file_priority, reverse=True)[:MAX_FILES]
        out: list[dict] = []
        for path in ranked:
            try:
                data = self._get(f"/repos/{owner}/{repo}/contents/{path}")
            except Exception:
                continue
            if isinstance(data, list):  # directory, skip
                continue
            if data.get("encoding") != "base64":
                continue
            try:
                text = base64.b64decode(data.get("content", "")).decode("utf-8", "replace")
            except Exception:
                continue
            out.append({"path": path, "content": text[:MAX_FILE_BYTES]})
        return out
