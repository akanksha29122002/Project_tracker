"""Scoring / routing tests — covers the 5 canonical cases from the spec."""
from __future__ import annotations

from app.scoring import compute_routing


def _full(scores: dict[int, int]) -> dict[int, int]:
    base = {i: 3 for i in range(1, 11)}
    base.update(scores)
    return base


def test_case1_score30_all_mandatory_pass_is_a1():
    # Total 30, every mandatory >= 3 -> A1
    scores = _full({1: 3, 2: 3, 4: 3, 7: 3, 9: 3})
    r = compute_routing(scores)
    assert r.is_complete
    assert r.total_score == 30
    assert r.final_track == "A1"
    assert r.mandatory_questions_passed is True


def test_case2_score30_but_q7_below_min_is_a2():
    scores = _full({7: 2})  # total 29, mandatory Q7 fails
    r = compute_routing(scores)
    assert r.is_complete
    assert 7 in r.mandatory_failed
    assert r.final_track == "A2"


def test_case3_score24_all_mandatory_pass_is_a2():
    # Build a completed set summing to 24 with mandatory all >=3.
    scores = {1: 3, 2: 3, 3: 1, 4: 3, 5: 1, 6: 1, 7: 3, 8: 1, 9: 3, 10: 5}
    assert sum(scores.values()) == 24
    r = compute_routing(scores)
    assert r.is_complete
    assert r.mandatory_questions_passed is True
    assert r.final_track == "A2"  # below 25 threshold


def test_case4_only_7_questions_is_incomplete():
    scores = {i: 4 for i in range(1, 8)}  # 7 of 10
    r = compute_routing(scores)
    assert not r.is_complete
    assert r.final_track is None
    assert r.status == "INCOMPLETE"
    assert r.questions_evaluated == 7


def test_threshold_exactly_25_is_a1():
    scores = {1: 3, 2: 3, 3: 1, 4: 3, 5: 1, 6: 1, 7: 3, 8: 2, 9: 3, 10: 5}
    assert sum(scores.values()) == 25
    r = compute_routing(scores)
    assert r.final_track == "A1"


def test_missing_questions_not_counted_as_zero():
    # Provisional total should only sum evaluated questions.
    r = compute_routing({1: 5, 2: 5})
    assert r.total_score == 10
    assert not r.is_complete


def test_mandatory_pending_listed_when_incomplete():
    r = compute_routing({1: 5, 3: 4})
    assert set(r.mandatory_pending) == {2, 4, 7, 9}


def test_needs_review_status_when_flagged_and_complete():
    scores = _full({})
    r = compute_routing(scores, needs_review_questions={3})
    assert r.is_complete
    assert r.status == "NEEDS_REVIEW"
