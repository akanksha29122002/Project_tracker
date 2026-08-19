"""Tests for evaluation JSON normalization + review-flag derivation."""
from __future__ import annotations

from app.question_bank import get_question_bank
from app.services.evaluation_agent import derive_answer_status, normalize_evaluation
from app.services.gemini_client import _extract_json

Q1 = get_question_bank("Track A").get(1)


def test_normalize_forces_three_rubric_entries():
    raw = {"score": 5, "rubric_results": [{"met": True}], "confidence": 0.9}
    out = normalize_evaluation(raw, Q1)
    assert len(out["rubric_results"]) == 3
    assert out["rubric_results"][0]["key"] == "problem"


def test_score_clamped_down_when_no_points_met():
    raw = {"score": 5, "rubric_results": [{"met": False}, {"met": False}, {"met": False}]}
    out = normalize_evaluation(raw, Q1)
    assert out["score"] == 1  # cannot be >1 with zero points met


def test_score_floor_when_all_points_met():
    raw = {"score": 1, "rubric_results": [{"met": True}, {"met": True}, {"met": True}]}
    out = normalize_evaluation(raw, Q1)
    assert out["score"] >= 3


def test_invalid_consistency_defaults_to_unverified():
    raw = {"score": 3, "project_consistency": {"status": "MAYBE"}}
    out = normalize_evaluation(raw, Q1)
    assert out["project_consistency"]["status"] == "UNVERIFIED"


def test_confidence_out_of_range_clamped():
    out = normalize_evaluation({"score": 3, "confidence": 5}, Q1)
    assert out["confidence"] == 1.0


def test_derive_status_needs_review_on_inconsistency():
    out = normalize_evaluation(
        {"score": 3, "project_consistency": {"status": "POTENTIAL_INCONSISTENCY"}}, Q1
    )
    assert derive_answer_status(out) == "NEEDS_REVIEW"


def test_derive_status_needs_review_on_low_confidence():
    out = normalize_evaluation({"score": 3, "confidence": 0.2}, Q1)
    assert derive_answer_status(out) == "NEEDS_REVIEW"


def test_derive_status_evaluated_on_clean_result():
    raw = {
        "score": 4,
        "rubric_results": [{"met": True}, {"met": True}, {"met": True}],
        "project_consistency": {"status": "CONSISTENT"},
        "confidence": 0.9,
    }
    out = normalize_evaluation(raw, Q1)
    assert derive_answer_status(out) == "EVALUATED"


def test_extract_json_handles_code_fences():
    text = 'Here is the result:\n```json\n{"score": 4}\n```\nDone.'
    assert _extract_json(text) == {"score": 4}


def test_extract_json_handles_bare_object():
    assert _extract_json('{"score": 2, "x": [1,2]}')["score"] == 2
