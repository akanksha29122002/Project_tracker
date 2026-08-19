"""Question bank + rubric definitions as DATA (not hard-coded logic).

Adding another track/question bank means adding an entry here — the evaluation
engine and scoring logic read from this configuration and never hard-code
question text, rubric points, or mark values.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class RubricCriterion:
    key: str
    text: str


@dataclass(frozen=True)
class Question:
    number: int
    title: str
    prompt: str
    rubric: list[RubricCriterion]
    max_score: int = 5
    mandatory_min: int | None = None  # if set, this question must score >= this value


@dataclass(frozen=True)
class QuestionBank:
    track: str
    pass_threshold: int  # total-score threshold for A1
    questions: list[Question] = field(default_factory=list)

    @property
    def max_total(self) -> int:
        return sum(q.max_score for q in self.questions)

    @property
    def mandatory_questions(self) -> list[int]:
        return [q.number for q in self.questions if q.mandatory_min is not None]

    def get(self, number: int) -> Question | None:
        return next((q for q in self.questions if q.number == number), None)


def _c(key: str, text: str) -> RubricCriterion:
    return RubricCriterion(key=key, text=text)


TRACK_A = QuestionBank(
    track="Track A",
    pass_threshold=25,
    questions=[
        Question(
            number=1,
            title="Project Explanation",
            prompt=(
                "Explain, in simple terms, the problem this project solves, who it is "
                "built for, and the specific contribution made to it."
            ),
            rubric=[
                _c("problem", "States the problem/purpose clearly"),
                _c("audience", "Identifies who the project is for"),
                _c("contribution", "Names their own specific contribution"),
            ],
            mandatory_min=3,
        ),
        Question(
            number=2,
            title="Architecture",
            prompt=(
                "Describe the overall structure of the project — the main components "
                "(frontend, backend, database, etc.) and how they connect with one another."
            ),
            rubric=[
                _c("components", "Names main components/layers"),
                _c("connections", "Explains how they connect/communicate"),
                _c("terminology", "Uses correct and consistent terminology"),
            ],
            mandatory_min=3,
        ),
        Question(
            number=3,
            title="Implementation",
            prompt=(
                "Select one core feature of the project and explain how it technically "
                "works, including the API, database operation, or code logic involved."
            ),
            rubric=[
                _c("names_operation", "Names specific API/endpoint/database operation"),
                _c("explains_logic", "Explains basic logic/flow"),
                _c("locates_in_code", "Shows exactly where it exists in their codebase"),
            ],
        ),
        Question(
            number=4,
            title="Technology Decisions",
            prompt="Justify the choice of the main technologies or frameworks used in this project.",
            rubric=[
                _c("concrete_reason", "Gives concrete reason"),
                _c("reason_to_need", "Connects reason to project need"),
                _c("deliberate", "Shows choice was deliberate"),
            ],
            mandatory_min=3,
        ),
        Question(
            number=5,
            title="Trade-offs",
            prompt=(
                "Identify one alternative technology or approach that could have been used "
                "instead, and explain why it was not chosen."
            ),
            rubric=[
                _c("names_alternative", "Names real relevant alternative"),
                _c("trade_off", "Gives basic trade-off"),
                _c("actual_choice", "Shows an actual choice was considered"),
            ],
        ),
        Question(
            number=6,
            title="Project Ownership",
            prompt=(
                "State the specific part of the project that was personally built (if it was "
                "a team project), and identify exactly where it exists in the codebase."
            ),
            rubric=[
                _c("separates_ownership", "Separates own contribution from team"),
                _c("specific_location", "Points to specific files/modules/features"),
                _c("aligns_evidence", "Aligns with available project/resume evidence"),
            ],
        ),
        Question(
            number=7,
            title="Technical Fundamentals",
            prompt=(
                "Select one core technical concept used in the project — such as "
                "authentication, APIs, or databases — and explain what it is and why it is "
                "needed, in your own words."
            ),
            rubric=[
                _c("accurate_concept", "Explains concept accurately"),
                _c("connects_project", "Connects it to project"),
                _c("no_buzzwords", "Avoids unexplained buzzwords"),
            ],
            mandatory_min=3,
        ),
        Question(
            number=8,
            title="Scale / Failure",
            prompt=(
                "Identify one part of the project that might break or slow down if 1,000 "
                "users accessed it at the same time, and explain why."
            ),
            rubric=[
                _c("names_bottleneck", "Names plausible bottleneck/failure point"),
                _c("sensible_reason", "Gives sensible reason"),
                _c("load_awareness", "Shows awareness of real-world load"),
            ],
        ),
        Question(
            number=9,
            title="Resume Claims",
            prompt=(
                "Select one specific claim or number from the resume related to this "
                "project, and explain how it was arrived at."
            ),
            rubric=[
                _c("restates_claim", "Restates claim precisely"),
                _c("explains_basis", "Explains basis/method"),
                _c("defensible", "Explanation is defensible"),
            ],
            mandatory_min=3,
        ),
        Question(
            number=10,
            title="Communication",
            prompt=(
                "Summarize the project and the role played in it, as if explaining it to a "
                "non-technical interviewer."
            ),
            rubric=[
                _c("on_topic", "Stays on topic and reasonably concise"),
                _c("simple_language", "Uses simple language/minimal jargon"),
                _c("natural", "Sounds natural rather than memorized"),
            ],
        ),
    ],
)


# Scoring band descriptions (section 9 of the spec) shared by all banks.
SCORING_BANDS = {
    0: "No attempt or unrelated answer.",
    1: "Attempted but none of the 3 rubric points are clearly covered. Vague, off-target, or mostly incorrect.",
    2: "1 of 3 rubric points clearly covered.",
    3: "2 of 3 rubric points clearly covered OR all 3 touched superficially.",
    4: "All 3 points clearly covered with minor gaps.",
    5: "All 3 clearly covered with specific, concrete detail.",
}

BAND_LABELS = {
    0: "No Attempt",
    1: "Poor",
    2: "Weak",
    3: "Adequate",
    4: "Good",
    5: "Excellent",
}


_BANKS: dict[str, QuestionBank] = {
    "Track A": TRACK_A,
    # Default fallback so unknown/blank tracks still evaluate against Track A.
    "": TRACK_A,
}


def get_question_bank(track: str | None) -> QuestionBank:
    """Return the question bank for a track, defaulting to Track A."""
    if track and track in _BANKS:
        return _BANKS[track]
    return TRACK_A


def band_label(score: int | None) -> str:
    if score is None:
        return "Unscored"
    return BAND_LABELS.get(int(score), "Unknown")
