from datetime import timedelta
from uuid import uuid4

from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient


def test_missing_token_returns_401(client: TestClient) -> None:
    response = client.get("/api/v1/auth/me")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "MISSING_TOKEN"


def test_valid_jwt_creates_profile_and_assigns_learner_role(
    client: TestClient,
    make_token,
) -> None:
    user_id = uuid4()
    token = make_token(user_id=user_id, email="learner1@yekola.test", session_id="sess-1")
    response = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["user_id"] == str(user_id)
    assert data["email"] == "learner1@yekola.test"
    assert data["roles"] == ["LEARNER"]
    assert data["email_verified"] is True
    assert data["session_id"] == "sess-1"


def test_expired_jwt_is_rejected(client: TestClient, make_token) -> None:
    token = make_token(expires_delta=timedelta(minutes=-5))
    response = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "TOKEN_EXPIRED"


def test_wrong_issuer_is_rejected(client: TestClient, make_token) -> None:
    token = make_token(issuer="https://evil.example.com/auth/v1")
    response = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_ISSUER"


def test_wrong_audience_is_rejected(client: TestClient, make_token) -> None:
    token = make_token(audience="other-app")
    response = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_AUDIENCE"


def test_wrong_signature_is_rejected(client: TestClient, make_token) -> None:
    attacker_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    token = make_token(signing_key=attacker_key)
    response = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_TOKEN"

