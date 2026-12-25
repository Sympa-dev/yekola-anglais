from datetime import UTC, datetime
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.audit.models import AuditLog
from app.modules.certifications.models import Certificate
from app.shared.enums.identity import RoleCode


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_practice_question_answers_are_hidden_until_submission(
    client: TestClient,
    make_token,
    seed_user_with_role,
) -> None:
    admin_id = uuid4()
    learner_id = uuid4()
    seed_user_with_role(admin_id, RoleCode.ADMIN)
    seed_user_with_role(learner_id, RoleCode.LEARNER)
    admin_headers = _headers(make_token(user_id=admin_id))
    learner_headers = _headers(make_token(user_id=learner_id))

    create = client.post(
        "/api/v1/practice/admin/questions",
        headers=admin_headers,
        json={
            "level": "A2",
            "category": "Grammar",
            "skill": "articles",
            "prompt": "Choose the correct article.",
            "options": ["a", "an", "the"],
            "correctIndex": 1,
            "explanation": "Use an before a vowel sound.",
            "status": "published",
        },
    )
    assert create.status_code == 201
    question_id = create.json()["id"]
    public = client.get("/api/v1/practice/questions?level=A2")
    assert public.status_code == 200
    assert len(public.json()) == 1
    assert "correctIndex" not in public.json()[0]
    assert "explanation" not in public.json()[0]

    attempt = client.post(
        "/api/v1/practice/attempts",
        headers=learner_headers,
        json={"answers": {question_id: 1}},
    )
    assert attempt.status_code == 201
    assert attempt.json()["percentage"] == 100
    assert attempt.json()["results"][0]["correctIndex"] == 1
    assert attempt.json()["results"][0]["explanation"] == "Use an before a vowel sound."


def test_certification_issue_verify_revoke_restore_and_audit(
    client: TestClient,
    make_token,
    seed_user_with_role,
    test_db_session: Session,
) -> None:
    admin_id = uuid4()
    learner_id = uuid4()
    seed_user_with_role(admin_id, RoleCode.ADMIN)
    seed_user_with_role(learner_id, RoleCode.LEARNER)
    admin_headers = _headers(make_token(user_id=admin_id))
    learner_headers = _headers(make_token(user_id=learner_id))

    program = client.post(
        "/api/v1/certifications/admin/programs",
        headers=admin_headers,
        json={
            "slug": f"a2-english-{uuid4().hex[:8]}",
            "title": "A2 English",
            "level": "A2",
            "passingScorePct": 50,
            "attemptLimit": 2,
            "status": "draft",
        },
    )
    assert program.status_code == 201
    program_id = program.json()["id"]

    questions = client.put(
        f"/api/v1/certifications/admin/programs/{program_id}/questions",
        headers=admin_headers,
        json=[
            {
                "prompt": "Choose the correct form.",
                "options": ["went", "goed"],
                "correctIndex": 0,
                "explanation": "Went is the irregular past form.",
                "skill": "grammar",
            },
            {
                "prompt": "Select the plural.",
                "options": ["child", "children"],
                "correctIndex": 1,
                "skill": "vocabulary",
            },
        ],
    )
    assert questions.status_code == 200
    question_ids = [item["id"] for item in questions.json()]

    published = client.patch(
        f"/api/v1/certifications/admin/programs/{program_id}/status",
        headers=admin_headers,
        json={"status": "published"},
    )
    assert published.status_code == 200
    public_exam = client.get(f"/api/v1/certifications/{program_id}")
    assert public_exam.status_code == 200
    assert "correctIndex" not in public_exam.json()["questions"][0]
    assert "explanation" not in public_exam.json()["questions"][0]

    attempt = client.post(
        f"/api/v1/certifications/{program_id}/attempts",
        headers=learner_headers,
        json={"answers": {question_ids[0]: 0}},
    )
    assert attempt.status_code == 201
    attempt_body = attempt.json()
    assert attempt_body["passed"] is True
    assert attempt_body["percentage"] == 50
    assert attempt_body["certificateNumber"].startswith(f"YKA-{datetime.now(UTC).year}-")

    verification_url = f"/api/v1/certifications/verify/{attempt_body['certificateNumber']}"
    verified = client.get(verification_url)
    assert verified.status_code == 200
    assert verified.json()["status"] == "valid"
    assert "recipientEmail" not in verified.json()
    assert "email" not in verified.json()

    certificate = test_db_session.scalar(
        select(Certificate).where(
            Certificate.certificate_number == attempt_body["certificateNumber"]
        )
    )
    assert certificate is not None
    revoke = client.patch(
        f"/api/v1/certifications/admin/certificates/{certificate.id}/status?revoked=true",
        headers=admin_headers,
    )
    assert revoke.status_code == 200
    assert client.get(verification_url).json()["status"] == "revoked"

    restore = client.patch(
        f"/api/v1/certifications/admin/certificates/{certificate.id}/status?revoked=false",
        headers=admin_headers,
    )
    assert restore.status_code == 200
    assert client.get(verification_url).json()["status"] == "valid"

    actions = set(test_db_session.scalars(select(AuditLog.action)).all())
    assert "certificate.revoke" in actions
    assert "certificate.restore" in actions
    assert "certification.program_status_change" in actions


def test_certificate_verification_returns_not_found_without_pii(client: TestClient) -> None:
    response = client.get("/api/v1/certifications/verify/YKA-2099-999999")
    assert response.status_code == 200
    assert response.json() == {"status": "not_found"}
