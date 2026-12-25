from uuid import uuid4

from fastapi.testclient import TestClient

from app.shared.enums.identity import RoleCode


def test_admin_can_list_roles_and_assign_teacher_role(
    client: TestClient,
    make_token,
    seed_user_with_role,
) -> None:
    admin_id = uuid4()
    learner_id = uuid4()
    seed_user_with_role(admin_id, RoleCode.ADMIN)
    seed_user_with_role(learner_id, RoleCode.LEARNER)
    admin_headers = {"Authorization": f"Bearer {make_token(user_id=admin_id)}"}

    roles_res = client.get("/api/v1/roles", headers=admin_headers)
    assert roles_res.status_code == 200
    assert len(roles_res.json()["data"]) == 10

    assign_res = client.post(
        f"/api/v1/users/{learner_id}/roles",
        headers=admin_headers,
        json={"role_code": "TEACHER"},
    )
    assert assign_res.status_code == 201
    assert assign_res.json()["data"]["role_code"] == "TEACHER"

    # Duplicate assignment returns 409
    dup_res = client.post(
        f"/api/v1/users/{learner_id}/roles",
        headers=admin_headers,
        json={"role_code": "TEACHER"},
    )
    assert dup_res.status_code == 409

    # Verify multi-role
    user_roles = client.get(f"/api/v1/users/{learner_id}/roles", headers=admin_headers)
    assert user_roles.status_code == 200
    assert sorted(user_roles.json()["data"]["roles"]) == ["LEARNER", "TEACHER"]

    # Revoke
    revoke_res = client.delete(f"/api/v1/users/{learner_id}/roles/TEACHER", headers=admin_headers)
    assert revoke_res.status_code == 204


def test_admin_cannot_escalate_to_super_admin(
    client: TestClient,
    make_token,
    seed_user_with_role,
) -> None:
    admin_id = uuid4()
    learner_id = uuid4()
    seed_user_with_role(admin_id, RoleCode.ADMIN)
    seed_user_with_role(learner_id, RoleCode.LEARNER)
    admin_headers = {"Authorization": f"Bearer {make_token(user_id=admin_id)}"}

    res = client.post(
        f"/api/v1/users/{learner_id}/roles",
        headers=admin_headers,
        json={"role_code": "SUPER_ADMIN"},
    )
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "PRIVILEGE_ESCALATION_DENIED"


def test_super_admin_can_assign_admin_role(
    client: TestClient,
    make_token,
    seed_user_with_role,
) -> None:
    sa_id = uuid4()
    user_id = uuid4()
    seed_user_with_role(sa_id, RoleCode.SUPER_ADMIN)
    seed_user_with_role(user_id, RoleCode.LEARNER)
    sa_headers = {"Authorization": f"Bearer {make_token(user_id=sa_id)}"}

    res = client.post(
        f"/api/v1/users/{user_id}/roles",
        headers=sa_headers,
        json={"role_code": "ADMIN"},
    )
    assert res.status_code == 201


def test_learner_cannot_list_roles_or_audit_logs(client: TestClient, make_token) -> None:
    headers = {"Authorization": f"Bearer {make_token(user_id=uuid4())}"}
    assert client.get("/api/v1/roles", headers=headers).status_code == 403
    assert client.get("/api/v1/audit-logs", headers=headers).status_code == 403

