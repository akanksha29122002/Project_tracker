"""Thin wrapper around the Gemini API with retry/backoff and JSON parsing.

Never logs the API key. Degrades gracefully: if no key is configured the
``available`` flag is False and callers raise a clean, user-facing error rather
than crashing.
"""
from __future__ import annotations

import json
import logging
import re

from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from ..config import settings

logger = logging.getLogger("app.gemini")


class GeminiError(RuntimeError):
    """Raised for non-transient Gemini failures (bad request, no key, etc.)."""


class GeminiTransientError(RuntimeError):
    """Raised for transient failures worth retrying (rate limit, 5xx, timeout)."""


_TRANSIENT_MARKERS = ("429", "500", "502", "503", "504", "deadline", "timeout", "unavailable")


def _classify(exc: Exception) -> Exception:
    msg = str(exc).lower()
    if any(m in msg for m in _TRANSIENT_MARKERS):
        return GeminiTransientError(str(exc))
    return GeminiError(str(exc))


def _extract_json(text: str) -> dict:
    """Extract the first JSON object from a model response (handles ```json fences)."""
    if not text:
        raise GeminiError("Empty response from model")
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    candidate = fenced.group(1) if fenced else None
    if candidate is None:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            candidate = text[start : end + 1]
    if candidate is None:
        raise GeminiError("No JSON object found in model response")
    try:
        return json.loads(candidate)
    except json.JSONDecodeError as e:
        raise GeminiError(f"Model returned invalid JSON: {e}") from e


class GeminiClient:
    def __init__(self, api_key: str | None = None, model: str | None = None):
        self._api_key = api_key if api_key is not None else settings.gemini_api_key
        self._model_name = model or settings.gemini_model
        self._model = None
        if self._api_key:
            try:
                import google.generativeai as genai

                genai.configure(api_key=self._api_key)
                self._model = genai.GenerativeModel(self._model_name)
            except Exception as e:  # pragma: no cover - import/config guard
                logger.warning("Gemini init failed: %s", type(e).__name__)
                self._model = None

    @property
    def available(self) -> bool:
        return self._model is not None

    @retry(
        retry=retry_if_exception_type(GeminiTransientError),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        stop=stop_after_attempt(4),
        reraise=True,
    )
    def _generate(self, prompt: str, *, json_mode: bool) -> str:
        try:
            kwargs = {}
            if json_mode:
                kwargs["generation_config"] = {"response_mime_type": "application/json"}
            resp = self._model.generate_content(prompt, **kwargs)
            return resp.text or ""
        except Exception as e:
            raise _classify(e) from e

    def generate_json(self, prompt: str) -> dict:
        """Generate content and parse a JSON object out of it."""
        if not self.available:
            raise GeminiError(
                "Gemini is not configured. Set GEMINI_API_KEY in the environment."
            )
        raw = self._generate(prompt, json_mode=True)
        return _extract_json(raw)

    def generate_text(self, prompt: str) -> str:
        if not self.available:
            raise GeminiError(
                "Gemini is not configured. Set GEMINI_API_KEY in the environment."
            )
        return self._generate(prompt, json_mode=False)


# Module-level default client (created lazily on first use).
_default_client: GeminiClient | None = None


def get_gemini() -> GeminiClient:
    global _default_client
    if _default_client is None:
        _default_client = GeminiClient()
    return _default_client
