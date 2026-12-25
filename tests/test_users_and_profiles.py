from uuid import uuid4

from fastapi.testclient import TestClient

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

