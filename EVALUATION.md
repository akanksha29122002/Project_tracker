# Evaluation Model

## Inputs (always all four)
Every evaluation combines:

1. **Student transcript** — what the student actually said.
2. **Student project context** — Agent 1's structured profile of *their* repo.
3. **The question** — one of the 10 Track-A questions.
4. **The question-specific rubric** — exactly 3 criteria.

The evaluator is **project-specific**: Q3 ("a core feature") means payment
processing for one student and AI interview generation for another, because the
project context is part of the prompt.

## Output (structured JSON, stored in `evaluations`)
```json
{
  "score": 0-5,
  "band": "Good",
  "rubric_results": [{"criterion","key","met","evidence"}, ... x3],
  "project_consistency": {"status": "...", "details": "..."},
  "missing_points": ["..."],
  "reasoning": "...",
  "review_flags": ["..."],
  "confidence": 0.0-1.0
}
```

`project_consistency.status` ∈ `CONSISTENT | PARTIALLY_VERIFIED | UNVERIFIED |
POTENTIAL_INCONSISTENCY`.

## Scoring bands (0–5)
| Score | Meaning |
|-------|---------|
| 0 | No attempt / unrelated |
| 1 | Attempted, none of the 3 rubric points clearly covered |
| 2 | 1 of 3 points clearly covered |
| 3 | 2 of 3 clearly covered, OR all 3 touched superficially |
| 4 | All 3 covered with minor gaps |
| 5 | All 3 covered with specific, concrete detail |

**Tie-break rule:** if uncertain between two adjacent scores, pick the **lower**.
`normalize_evaluation()` enforces score/rubric consistency as a guardrail
(e.g. 0 points met cannot yield a score above 1).

## Core rules the prompt + code enforce
- **Score only what was said.** Project context is used to *verify* claims, never
  to award points the student did not demonstrate.
- **No hallucination.** If the repo shows no evidence, the model must say
  "Not verifiable from available project evidence" rather than invent APIs/files.
- **No cheating accusations.** A claim that can't be verified (e.g. "I used Redis"
  with no Redis in the repo) becomes `POTENTIAL_INCONSISTENCY`/`UNVERIFIED` plus a
  neutral review flag — not a penalty.
- **Ignore transcription artifacts** (grammar, fillers, STT errors) except for
  Q10, where communication clarity is itself assessed.
- **Independent per-question evaluation.** Each answer is scored on its own; there
  is no single overall impression distributed across questions.

## Distinguishing said vs. contained vs. consistent
| Transcript | Project | Result |
|-----------|---------|--------|
| "I used JWT" | JWT present | CONSISTENT |
| "I used Redis caching" | no Redis evidence | UNVERIFIED + review flag |
| "I built the entire backend" | backend files exist | ownership still depends on what was explained (not auto-proven) |

## Routing (see `scoring.py`)
- `total_score = Σ effective per-question scores` (override-aware).
- **A1** iff `total ≥ 25` **and** every mandatory question (**Q1, Q2, Q4, Q7, Q9**)
  scores `≥ 3`. Otherwise **A2**.
- Until **all 10** questions have a valid evaluated answer, the result is
  **INCOMPLETE** and no final track is assigned. Missing questions are **never**
  counted as zero for routing.
- The detail view shows questions answered, questions pending, provisional score,
  and which mandatory questions are still pending.

## When a human is pulled in (`NEEDS_REVIEW`)
Potential inconsistency, low confidence (`< 0.5`), any AI review flag, unmatched
import rows, unreachable repositories, or evaluation errors.

## Manual override
`PATCH /api/evaluations/{id}/override` sets `override_score`, `override_reason`,
`override_by`, and updates `final_score`. The AI score (`ai_score`) and the
original evaluation are preserved for audit. The `AssessmentResult` is recomputed
using the effective (override-aware) score.

## Cost / caching
- Agent 1 summarizes the repo once per commit SHA; Agent 2 receives only compact
  context, never raw repositories.
- Evaluations are cached per transcript + `evaluator_version`; bump
  `EVALUATOR_VERSION` to force a fleet-wide re-evaluation after prompt/model
  upgrades.
