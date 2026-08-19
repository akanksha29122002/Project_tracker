"""Seed / demo data loader.

Creates a demo student with a project context and multiple submissions so the
full flow (import -> project context -> evaluation -> A1/A2 routing) can be
exercised without real credentials. Uses a deterministic offline "AI" so it runs
with no Gemini key.

Usage:
    python seed.py            # seed demo data into the configured DATABASE_URL
                              # (falls back to a local SQLite file if unset)
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select

from app.database import SessionLocal, init_db
from app.models import (
    Answer,
    AnswerStatus,
    AssessmentResult,
    AssessmentStatus,
    Project,
    ProjectAnalysisStatus,
    Student,
    Submission,
    SubmissionStatus,
)
from app.services.assessment import recompute_assessment_result
from app.services.evaluation_agent import EvaluationAgent, normalize_evaluation
from app.question_bank import get_question_bank

DEMO_EMAIL = "demo.student@example.edu"

DEMO_PROJECT_CONTEXT = {
    "project_name": "Healthazon",
    "problem_statement": "A platform that helps patients book appointments and order medicines online.",
    "target_users": "Patients and small pharmacies",
    "main_features": ["Appointment booking", "Medicine ordering", "Order tracking"],
    "technology_stack": ["React", "Node.js", "Express", "MongoDB", "JWT"],
    "architecture": {
        "frontend": "React SPA", "backend": "Node.js/Express REST API",
        "database": "MongoDB (Mongoose)", "external_services": "Razorpay payments",
    },
    "apis": ["POST /api/appointments", "GET /api/medicines", "POST /api/orders"],
    "database_models": ["User", "Appointment", "Medicine", "Order"],
    "authentication": "JWT-based authentication with bcrypt password hashing",
    "important_files": ["server/routes/appointments.js", "server/models/Order.js"],
    "project_structure": "client/ and server/ folders",
    "technical_summary": "MERN-stack healthcare app with JWT auth and payment integration.",
    "known_limitations": ["No caching layer", "Single MongoDB instance"],
    "repository_commit_sha": "demoSHA123",
    "availability": "ANALYZED",
}

DEMO_ANSWERS = {
    1: "Healthazon solves the problem of patients struggling to book appointments and order medicines. It is built for patients and small pharmacies. I personally built the appointment booking module.",
    2: "The project has a React frontend, a Node and Express backend, and a MongoDB database. The frontend calls REST APIs on the backend, and the backend uses Mongoose to talk to MongoDB.",
    3: "The appointment booking feature uses a POST /api/appointments endpoint. It validates the slot, then creates an Appointment document in MongoDB. The logic lives in server/routes/appointments.js.",
    4: "We used MongoDB because appointments and orders have flexible, document-like structures, and Mongoose gives us schema validation. React was chosen for the interactive dashboards.",
    5: "We considered using SQL with PostgreSQL instead of MongoDB, but our data was mostly nested documents, so a document database fit better and avoided complex joins.",
    6: "In this team project I personally built the appointment booking module, which is in server/routes/appointments.js and the related React components.",
    7: "Authentication is a core concept here. We use JWT, which is a signed token the server issues at login and the client sends on each request, so we do not store sessions on the server.",
    8: "If 1,000 users hit the medicine search at once, the single MongoDB instance and unindexed text search would slow down because every query scans many documents.",
    9: "My resume says the app handles 500 concurrent bookings. I arrived at that by load-testing the booking endpoint with k6 at 500 virtual users and measuring stable response times.",
    10: "Healthazon is an online healthcare app where patients book doctor appointments and order medicines. My role was building the appointment booking part and connecting it to the database.",
}


class _OfflineGemini:
    """Deterministic offline evaluator so seeding needs no API key."""

    available = True

    def generate_json(self, prompt: str) -> dict:
        import re
        qn = int(re.search(r"QUESTION (\d+):", prompt).group(1))
        # Give strong scores; Q-specific slight variation.
        met = 3 if qn not in (5, 8) else 2
        return {
            "score": 5 if met == 3 else 3,
            "rubric_results": [
                {"criterion": f"c{i}", "met": i < met, "evidence": "demo evidence"}
                for i in range(3)
            ],
            "project_consistency": {"status": "CONSISTENT", "details": "matches demo project"},
            "missing_points": [] if met == 3 else ["could add more detail"],
            "reasoning": "Demo reasoning based on rubric.",
            "review_flags": [],
            "confidence": 0.9,
        }


def seed() -> None:
    init_db()
    db = SessionLocal()
    try:
        existing = db.execute(select(Student).where(Student.email == DEMO_EMAIL)).scalar_one_or_none()
        if existing:
            print(f"Demo student already exists (id={existing.id}). Nothing to do.")
            return

        student = Student(
            email=DEMO_EMAIL, name="Demo Student", university="Demo University",
            mentor_email="mentor@example.com", track="Track A",
            deadline="11:59 pm, 21 Aug 26",
        )
        db.add(student)
        db.flush()

        project = Project(
            student_id=student.id, name="Healthazon",
            repository_url="https://github.com/example/healthazon",
            project_context=DEMO_PROJECT_CONTEXT,
            technology_stack=DEMO_PROJECT_CONTEXT["technology_stack"],
            architecture_summary=DEMO_PROJECT_CONTEXT["technical_summary"],
            analysis_status=ProjectAnalysisStatus.ANALYZED,
            analyzed_commit_sha="demoSHA123",
            last_analyzed_at=datetime.now(timezone.utc),
        )
        db.add(project)
        db.add(AssessmentResult(student_id=student.id, evaluation_status=AssessmentStatus.IMPORTED))
        db.flush()

        # Three submissions across days (Q1-3, Q4-6, Q7-10).
        groups = [[1, 2, 3], [4, 5, 6], [7, 8, 9, 10]]
        for gi, group in enumerate(groups, start=1):
            sub = Submission(
                student_id=student.id, source="seed",
                original_row_identifier=f"seed-day-{gi}",
                content_hash=f"seed-{student.id}-{gi}",
                submitted_at=f"Day {gi}", status=SubmissionStatus.IMPORTED,
            )
            db.add(sub)
            db.flush()
            for qn in group:
                db.add(Answer(
                    submission_id=sub.id, student_id=student.id, question_number=qn,
                    transcript=DEMO_ANSWERS[qn], is_latest=True,
                    evaluation_status=AnswerStatus.SUBMITTED,
                ))
        db.commit()

        # Evaluate all answers with the offline evaluator.
        agent = EvaluationAgent(gemini=_OfflineGemini())
        from app.services.assessment import evaluate_answer, latest_answers
        for ans in latest_answers(db, student.id):
            evaluate_answer(db, ans, agent=agent)
        result = recompute_assessment_result(db, student.id)

        print("Seeded demo student:")
        print(f"  id={student.id} email={student.email}")
        print(f"  questions_evaluated={result.questions_evaluated}/10")
        print(f"  total_score={result.total_score}/{result.max_score}")
        print(f"  final_track={result.final_track} status={result.evaluation_status}")
    finally:
        db.close()


if __name__ == "__main__":
    seed()
