"""AGENT 2 — Assessment / Evaluation Agent.

Evaluates a single student's answer to a single question using THREE sources of
evidence: the student's transcript, the student's own project context, and the
question-specific rubric. Returns a structured, defensible result.

Key rules enforced here (spec sections 9, 11, 13, 14, 35, 36):
  * Each question is evaluated independently.
  * Score only what the student actually said; do not infer knowledge.
  * Use project context to VERIFY claims, not to award points the student never
    demonstrated.
  * Never accuse of cheating — unverifiable claims are flagged, not penalized.
  * If uncertain between two scores, choose the lower.
"""
from __future__ import annotations

import json
import logging

from ..question_bank import Question, band_label, get_question_bank
from .gemini_client import GeminiClient, GeminiError, get_gemini

logger = logging.getLogger("app.evaluation_agent")

CONSISTENCY_VALUES = {"CONSISTENT", "PARTIALLY_VERIFIED", "UNVERIFIED", "POTENTIAL_INCONSISTENCY"}

MAX_TRANSCRIPT_CHARS = 8_000
MAX_CONTEXT_CHARS = 12_000

_BARE_LINK_RE = re.compile(r"^https?://\S+$", re.IGNORECASE)


def _looks_like_bare_link(transcript: str) -> bool:
    """True if the "answer" is just a URL with no actual spoken content.

    Spreadsheets sometimes store a link to an unwatched/untranscribed video
    recording instead of the transcript text (e.g. a Google Drive share URL).
    The model cannot see what's in that recording, and empirically its
    willingness to admit that is inconsistent across questions — it correctly
    refuses for some and fabricates plausible-sounding "evidence" for others,
    which produces ungrounded scores. Catch this before calling the model at
    all rather than relying on it to police itself.
    """
    return bool(_BARE_LINK_RE.match((transcript or "").strip()))


def _unevaluable_result(reason: str) -> dict:
    """Normalized-shaped result for an answer that cannot be graded yet.

    ``score`` is None (not 0) so this question is excluded from scoring/routing
    exactly like a missing answer, per the "missing questions are never scored
    zero" rule, instead of producing a false low score.
    """
    return {
        "score": None,
        "band": None,
        "rubric_results": [],
        "evidence": {},
        "project_consistency": {"status": "UNVERIFIED", "details": reason},
        "missing_points": [],
        "reasoning": reason,
        "review_flags": [reason],
        "confidence": None,
    }


SYSTEM_RULES = """You are a rigorous, fair technical assessor evaluating a student's spoken answer (auto-transcribed) about THEIR OWN software project. You must produce a defensible, evidence-based score.

CRITICAL RULES:
1. Evaluate ONLY this one question against its exactly-3 rubric points. Judge each rubric point independently.
2. Score ONLY what the student actually said in the transcript. Do NOT infer technical knowledge they did not express. Do NOT award credit for information that appears only in the project context but was not demonstrated by the student.
3. Use the project context to VERIFY whether the student's technical claims are consistent with their actual project — not to fill gaps in their answer.
4. NEVER accuse the student of cheating. If a claim cannot be verified from the project evidence, mark it UNVERIFIED or POTENTIAL_INCONSISTENCY and add a review flag. Use neutral language like "could not be verified against available project evidence".
5. Do NOT penalize transcription artifacts (grammar, filler words, speech-to-text errors, missing punctuation) EXCEPT for the communication question where clarity is itself assessed.
6. Do NOT hallucinate APIs, files, technologies, or features. If project evidence is missing, say "Not verifiable from available project evidence."
7. If uncertain between two adjacent scores, choose the LOWER score.

SCORING BANDS (score is an integer 0-5):
0 = No attempt or unrelated answer.
1 = Attempted but none of the 3 rubric points clearly covered; vague/off-target/mostly incorrect.
2 = 1 of 3 rubric points clearly covered.
3 = 2 of 3 rubric points clearly covered, OR all 3 touched superficially.
4 = All 3 points clearly covered with minor gaps.
5 = All 3 clearly covered with specific, concrete detail.
The score MUST be consistent with how many rubric points you mark as met.

Return ONLY a single JSON object with this exact shape:
{
  "score": <int 0-5>,
  "rubric_results": [
    {"criterion": "<criterion text>", "met": <true|false>, "evidence": "<quote/paraphrase from transcript, or empty>"},
    {"criterion": "<criterion text>", "met": <true|false>, "evidence": "..."},
    {"criterion": "<criterion text>", "met": <true|false>, "evidence": "..."}
  ],
  "project_consistency": {"status": "<CONSISTENT|PARTIALLY_VERIFIED|UNVERIFIED|POTENTIAL_INCONSISTENCY>", "details": "<one sentence>"},
  "missing_points": ["<what was missing or could be stronger>"],
  "reasoning": "<2-4 sentences justifying the score against the rubric>",
  "review_flags": ["<optional neutral flags for the mentor; empty list if none>"],
  "confidence": <float 0.0-1.0>
}"""


def _build_prompt(question: Question, transcript: str, project_context: dict | None) -> str:
    rubric_lines = "\n".join(
        f"  {i + 1}. {c.text}" for i, c in enumerate(question.rubric)
    )
    ctx = project_context or {}
    ctx_text = json.dumps(ctx, indent=2, default=str)[:MAX_CONTEXT_CHARS] if ctx else "No project context available (mark claims UNVERIFIED where they cannot be checked)."
    transcript = (transcript or "").strip()[:MAX_TRANSCRIPT_CHARS] or "(empty answer)"

    return f"""{SYSTEM_RULES}

=== QUESTION {question.number}: {question.title} ===
{question.prompt}

=== THE 3 RUBRIC POINTS (evaluate each independently) ===
{rubric_lines}

=== STUDENT'S PROJECT CONTEXT (for verification only) ===
{ctx_text}

=== STUDENT TRANSCRIPT (what they actually said) ===
{transcript}

Now evaluate and return the JSON object only."""


def _clamp_int(v, lo: int, hi: int, default: int) -> int:
    try:
        iv = int(round(float(v)))
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, iv))


def normalize_evaluation(raw: dict, question: Question) -> dict:
    """Validate & normalize a raw model result into our canonical structure.

    Pure function (no network) — unit-tested directly. Enforces score/rubric
    consistency and fills defaults so downstream storage is always well-formed.
    """
    raw = raw or {}

    # Rubric results: force exactly len(question.rubric) entries.
    rubric_in = raw.get("rubric_results") or []
    rubric_results = []
    for i, crit in enumerate(question.rubric):
        item = rubric_in[i] if i < len(rubric_in) and isinstance(rubric_in[i], dict) else {}
        rubric_results.append({
            "criterion": item.get("criterion") or crit.text,
            "key": crit.key,
            "met": bool(item.get("met", False)),
            "evidence": (item.get("evidence") or "").strip(),
        })

    met_count = sum(1 for r in rubric_results if r["met"])

    score = _clamp_int(raw.get("score"), 0, question.max_score, default=met_count)

    # Guardrail: keep score broadly consistent with rubric points met, honoring
    # the "prefer the lower score when uncertain" rule.
    if met_count == 0 and score > 1:
        score = 1
    elif met_count == 3 and score < 3:
        score = 3
    elif met_count == 1 and score > 3:
        score = 2
    elif met_count == 2 and score > 4:
        score = 3

    consistency = raw.get("project_consistency") or {}
    status = str(consistency.get("status", "UNVERIFIED")).upper()
    if status not in CONSISTENCY_VALUES:
        status = "UNVERIFIED"

    missing = raw.get("missing_points") or []
    if isinstance(missing, str):
        missing = [missing]

    flags = raw.get("review_flags") or []
    if isinstance(flags, str):
        flags = [flags]

    confidence = raw.get("confidence")
    try:
        confidence = max(0.0, min(1.0, float(confidence)))
    except (TypeError, ValueError):
        confidence = None

    return {
        "score": score,
        "band": band_label(score),
        "rubric_results": rubric_results,
        "evidence": {r["key"]: r["evidence"] for r in rubric_results},
        "project_consistency": {
            "status": status,
            "details": str(consistency.get("details", "")).strip(),
        },
        "missing_points": [str(m) for m in missing if str(m).strip()],
        "reasoning": str(raw.get("reasoning", "")).strip(),
        "review_flags": [str(f) for f in flags if str(f).strip()],
        "confidence": confidence,
    }


def derive_answer_status(normalized: dict, *, low_confidence: float = 0.5) -> str:
    """Decide whether an evaluated answer needs human review."""
    from ..models import AnswerStatus

    consistency = normalized["project_consistency"]["status"]
    conf = normalized.get("confidence")
    if consistency == "POTENTIAL_INCONSISTENCY":
        return AnswerStatus.NEEDS_REVIEW
    if normalized.get("review_flags"):
        return AnswerStatus.NEEDS_REVIEW
    if conf is not None and conf < low_confidence:
        return AnswerStatus.NEEDS_REVIEW
    return AnswerStatus.EVALUATED


class EvaluationAgent:
    def __init__(self, gemini: GeminiClient | None = None):
        self._gemini = gemini or get_gemini()

    def evaluate(
        self,
        *,
        question_number: int,
        transcript: str,
        project_context: dict | None,
        track: str | None = "Track A",
    ) -> dict:
        """Evaluate one answer. Returns a normalized evaluation dict.

        Raises GeminiError on non-transient AI failure so the caller can mark the
        answer status ERROR and offer retry.
        """
        bank = get_question_bank(track)
        question = bank.get(question_number)
        if question is None:
            raise GeminiError(f"Unknown question number {question_number} for track {track}")

        if _looks_like_bare_link(transcript):
            return _unevaluable_result(
                "Answer is a bare link (e.g. to an unwatched video recording), not "
                "transcript text. Transcribe the recording to text before AI evaluation "
                "is possible."
            )

        prompt = _build_prompt(question, transcript, project_context)
        raw = self._gemini.generate_json(prompt)
        return normalize_evaluation(raw, question)
