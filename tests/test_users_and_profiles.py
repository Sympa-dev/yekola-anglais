from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.audit.models import AuditLog
from app.modules.roles.models import Role, UserRole
from app.modules.users.models import Profile
from app.shared.enums.identity import AccountStatus, RoleCode


def test_user_can_read_and_update_own_profile(client: TestClient, make_token) -> None:
    user_id = uuid4()
    token = make_token(user_id=user_id, email="alice@yekola.test", session_id="sess-alice")
    headers = {"Authorization": f"Bearer {token}"}

    # Initial JIT profile fetch
    get_res = client.get("/api/v1/users/me", headers=headers)
    assert get_res.status_code == 200
    assert get_res.json()["data"]["preferred_language"] == "fr"

    # Update profile (also verifies country_code normalization)
    patch_res = client.patch(
        "/api/v1/users/me",
        headers=headers,
        json={
            "first_name": "Alice",
            "last_name": "Kabila",
            "country_code": "cd",
            "preferred_language": "en",
        },
    )
    assert patch_res.status_code == 200
    updated = patch_res.json()["data"]
    assert updated["first_name"] == "Alice"
    assert updated["country_code"] == "CD"
    assert updated["preferred_language"] == "en"

    # Login history recorded exactly once per session_id
    history_res = client.get("/api/v1/users/me/login-history", headers=headers)
    assert history_res.status_code == 200
    assert len(history_res.json()["data"]) == 1


def test_complete_registration_creates_learner_profile_and_is_repeatable(
    client: TestClient,
    make_token,
    test_db_session: Session,
) -> None:
    user_id = uuid4()
    token = make_token(
        user_id=user_id,
        email="new-user@yekola.test",
        email_verified=False,
    )
    headers = {"Authorization": f"Bearer {token}"}
    payload = {
        "firstName": "  Amina ",
        "lastName": " Kabila ",
        "displayName": "Amina K.",
        "phone": "+243 000 000 000",
        "countryCode": "cd",
        "jobTitle": "Student",
        "organizationName": "YeKola",
        "bio": "Learning English",
        "preferredLanguage": "FR",
        "notificationPreferences": {"email_enabled": True, "marketing_enabled": False},
    }

    response = client.post("/api/v1/auth/complete-registration", headers=headers, json=payload)
    assert response.status_code == 200
    profile_data = response.json()["data"]
    assert profile_data["id"] == str(user_id)
    assert profile_data["email"] == "new-user@yekola.test"
    assert profile_data["email_verified"] is False
    assert profile_data["first_name"] == "Amina"
    assert profile_data["last_name"] == "Kabila"
    assert profile_data["country_code"] == "CD"
    assert profile_data["preferred_language"] == "fr"
    assert profile_data["notification_preferences"] == {
        "email_enabled": True,
        "marketing_enabled": False,
    }

    profile = test_db_session.get(Profile, user_id)
    assert profile is not None
    role_codes = set(
        test_db_session.scalars(
            select(Role.code)
            .join(UserRole, UserRole.role_id == Role.id)
            .where(UserRole.user_id == user_id)
        ).all()
    )
    assert role_codes == {RoleCode.LEARNER.value}
    assert test_db_session.scalar(
        select(AuditLog.id).where(
            AuditLog.actor_id == user_id,
            AuditLog.action == "USER_PROFILE_UPDATED",
        )
    ) is not None

    repeated = client.post("/api/v1/auth/complete-registration", headers=headers, json=payload)
    assert repeated.status_code == 200
    assert repeated.json()["data"]["id"] == str(user_id)


def test_complete_registration_requires_auth_and_rejects_privileged_fields(
    client: TestClient,
    make_token,
) -> None:
    path = "/api/v1/auth/complete-registration"
    assert client.post(path, json={"firstName": "Amina", "lastName": "Kabila"}).status_code == 401

    headers = {"Authorization": f"Bearer {make_token(user_id=uuid4())}"}
    missing_name = client.post(path, headers=headers, json={"firstName": "Amina"})
    assert missing_name.status_code == 422

    privilege_escalation = client.post(
        path,
        headers=headers,
        json={
            "firstName": "Amina",
            "lastName": "Kabila",
            "email": "forged@yekola.test",
            "role": "ADMIN",
            "accountStatus": "ACTIVE",
            "password": "never-accept-this",
        },
    )
    assert privilege_escalation.status_code == 422


def test_learner_cannot_read_other_users_profile(client: TestClient, make_token) -> None:
    alice_id = uuid4()
    bob_id = uuid4()
    alice_headers = {"Authorization": f"Bearer {make_token(user_id=alice_id)}"}
    bob_headers = {"Authorization": f"Bearer {make_token(user_id=bob_id)}"}

    assert client.get("/api/v1/users/me", headers=alice_headers).status_code == 200
    assert client.get(f"/api/v1/users/{alice_id}", headers=bob_headers).status_code == 403


def test_suspended_user_cannot_access_protected_routes(
    client: TestClient,
    make_token,
    seed_user_with_role,
) -> None:
    admin_id = uuid4()
    learner_id = uuid4()
    seed_user_with_role(admin_id, RoleCode.ADMIN)
    seed_user_with_role(learner_id, RoleCode.LEARNER)

    admin_headers = {"Authorization": f"Bearer {make_token(user_id=admin_id)}"}
    learner_headers = {"Authorization": f"Bearer {make_token(user_id=learner_id)}"}

    res = client.patch(
        f"/api/v1/users/{learner_id}/status",
        headers=admin_headers,
        json={"account_status": AccountStatus.SUSPENDED.value},
    )
    assert res.status_code == 200
    assert res.json()["data"]["account_status"] == "SUSPENDED"

    blocked = client.get("/api/v1/users/me", headers=learner_headers)
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "ACCOUNT_DISABLED"

