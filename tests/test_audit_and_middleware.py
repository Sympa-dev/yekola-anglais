from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.logging import redact_sensitive_data
from app.shared.enums.identity import RoleCode


def test_redact_sensitive_data_masks_secrets() -> None:
    raw = {
        "user": "alice",
        "password": "secret-password",
        "nested": {"access_token": "jwt-value", "ok": True},
        "items": [{"api_key": "sk-123"}],
    }
    redacted = redact_sensitive_data(raw)
    assert redacted["user"] == "alice"
    assert redacted["password"] == "[REDACTED]"
    assert redacted["nested"]["access_token"] == "[REDACTED]"
    assert redacted["nested"]["ok"] is True
    assert redacted["items"][0]["api_key"] == "[REDACTED]"


def test_audit_logs_recorded_and_visible_to_admin(
    client: TestClient,
    make_token,
    seed_user_with_role,
) -> None:
    admin_id = uuid4()
    learner_id = uuid4()
    seed_user_with_role(admin_id, RoleCode.ADMIN)
    admin_headers = {"Authorization": f"Bearer {make_token(user_id=admin_id)}"}
    learner_headers = {"Authorization": f"Bearer {make_token(user_id=learner_id)}"}

    # Triggers USER_PROFILE_CREATED and USER_LOGOUT audit events
    client.get("/api/v1/auth/me", headers=learner_headers)
    logout_res = client.post("/api/v1/auth/logout-event", headers=learner_headers)
    assert logout_res.status_code == 200
    assert logout_res.json()["data"]["recorded"] is True

    audit_res = client.get("/api/v1/audit-logs?page=1&page_size=20", headers=admin_headers)
    assert audit_res.status_code == 200
    actions = {entry["action"] for entry in audit_res.json()["items"]}
    assert "USER_PROFILE_CREATED" in actions
    assert "USER_LOGOUT" in actions

