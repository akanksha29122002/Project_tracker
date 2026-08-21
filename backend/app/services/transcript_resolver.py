"""Resolves a bare Google Drive share link into real transcript text.

Some cohorts submit answers as a Drive link (e.g. an auto-generated Meet
transcript, or a written defense document) rather than pasting the text
directly into the sheet. The evaluator can't grade an opaque URL, so this
module fetches the underlying file and extracts its text before the answer
ever reaches Gemini.
"""
from __future__ import annotations

import io
import re

import httpx

_BARE_LINK_RE = re.compile(r"^https?://\S+$", re.IGNORECASE)
_DRIVE_ID_RE = re.compile(r"(?:/file/d/|open\?id=|uc\?id=|[?&]id=)([a-zA-Z0-9_-]{10,})")

MAX_DOWNLOAD_BYTES = 15 * 1024 * 1024  # 15 MB safety cap
DEFAULT_TIMEOUT = 20.0


class TranscriptResolutionError(RuntimeError):
    """Raised when a Drive link cannot be resolved to usable transcript text."""


def is_bare_link(text: str) -> bool:
    """True if the whole (stripped) string is just a URL, no other content."""
    return bool(_BARE_LINK_RE.match((text or "").strip()))


def is_drive_link(text: str) -> bool:
    return is_bare_link(text) and "drive.google.com" in text.lower()


def _extract_drive_file_id(url: str) -> str | None:
    m = _DRIVE_ID_RE.search(url or "")
    return m.group(1) if m else None


def _extract_pdf_text(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    text = "\n".join((page.extract_text() or "") for page in reader.pages)
    text = text.strip()
    if not text:
        raise TranscriptResolutionError("PDF contained no extractable text.")
    return text


def resolve_drive_link(url: str, *, timeout: float = DEFAULT_TIMEOUT) -> str:
    """Download a public Google Drive file and return its text content.

    Currently supports PDF, which is what Meet transcripts and written
    defense documents both export as. Raises TranscriptResolutionError for
    anything else (private/missing file, unsupported format, oversized file).
    """
    file_id = _extract_drive_file_id(url)
    if not file_id:
        raise TranscriptResolutionError(f"Could not parse a Drive file id from: {url}")

    download_url = f"https://drive.google.com/uc?export=download&id={file_id}"
    try:
        resp = httpx.get(download_url, timeout=timeout, follow_redirects=True)
    except httpx.HTTPError as e:
        raise TranscriptResolutionError(f"Network error fetching Drive file: {e}") from e

    if resp.status_code != 200:
        raise TranscriptResolutionError(
            f"Drive file not accessible (HTTP {resp.status_code}); it may be private "
            "or the link may be wrong."
        )

    content = resp.content
    if len(content) > MAX_DOWNLOAD_BYTES:
        raise TranscriptResolutionError("Drive file too large to process.")

    content_type = resp.headers.get("content-type", "")
    if content[:5] == b"%PDF-" or "pdf" in content_type:
        return _extract_pdf_text(content)

    raise TranscriptResolutionError(
        f"Unsupported Drive file type for automatic transcription "
        f"(content-type={content_type or 'unknown'}). Only PDF is currently supported."
    )
