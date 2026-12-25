from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings
from app.core.security import SupabaseJWTVerifier
from app.infrastructure.database.base import Base
from app.infrastructure.database.session import get_db
from app.infrastructure.supabase.jwks import get_jwt_verifier
from app.main import create_app
from app.modules.roles.models import Role, UserRole
from app.modules.users.models import Profile
from app.shared.enums.identity import RoleCode
from scripts.seed_rbac import seed_rbac

TEST_SUPABASE_URL = "https://test-project.supabase.co"
TEST_ISSUER = f"{TEST_SUPABASE_URL}/auth/v1"
TEST_AUDIENCE = "authenticated"


class StaticKeyJWKS:
    """In-memory JWKS lookup backed by an ephemeral RSA keypair for real RS256 tests."""

    def __init__(self, public_key: object) -> None:
        self._public_key = public_key

    def get_signing_key(self, token: str) -> object:
        return self._public_key


@pytest.fixture(scope="session")
def rsa_keypair() -> tuple[rsa.RSAPrivateKey, rsa.RSAPublicKey]:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return private_key, private_key.public_key()


@pytest.fixture()
def make_token(rsa_keypair: tuple[rsa.RSAPrivateKey, rsa.RSAPublicKey]):
    private_key, _ = rsa_keypair

    def _make(
        *,
        user_id: UUID | None = None,
        email: str | None = None,
        session_id: str | None = None,
        issuer: str = TEST_ISSUER,
        audience: str = TEST_AUDIENCE,
        expires_delta: timedelta = timedelta(hours=1),
        email_verified: bool = True,
        signing_key: object | None = None,
        extra_claims: dict | None = None,
    ) -> str:
        uid = user_id or uuid4()
        now = datetime.now(UTC)
        payload = {
            "sub": str(uid),
            "email": email or f"{uid}@yekola.test",
            "aud": audience,
            "iss": issuer,
            "iat": int(now.timestamp()),
            "exp": int((now + expires_delta).timestamp()),
            "role": "authenticated",
            "session_id": session_id or f"sess-{uuid4()}",
            "email_confirmed_at": now.isoformat() if email_verified else None,
            "app_metadata": {"provider": "email"},
            "user_metadata": {"full_name": "Test User"},
        }
        if extra_claims:
            payload.update(extra_claims)
        return jwt.encode(payload, signing_key or private_key, algorithm="RS256")

    return _make


@pytest.fixture()
def test_db_session() -> Generator[Session, None, None]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    session = TestingSession()
    seed_rbac(session)
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture()
def client(
    test_db_session: Session,
    rsa_keypair: tuple[rsa.RSAPrivateKey, rsa.RSAPublicKey],
) -> Generator[TestClient, None, None]:
    _, public_key = rsa_keypair
    test_settings = Settings(
        APP_ENV="test",
        SUPABASE_URL=TEST_SUPABASE_URL,
        SUPABASE_JWT_AUDIENCE=TEST_AUDIENCE,
        SUPABASE_DB_URL="sqlite://",
    )
    verifier = SupabaseJWTVerifier(settings=test_settings, jwks_client=StaticKeyJWKS(public_key))
    app = create_app()

    def override_get_db() -> Generator[Session, None, None]:
        yield test_db_session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_jwt_verifier] = lambda: verifier

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def seed_user_with_role(test_db_session: Session):
    def _seed(user_id: UUID, role_code: RoleCode, email: str | None = None) -> Profile:
        profile = test_db_session.get(Profile, user_id)
        if profile is None:
            profile = Profile(
                id=user_id,
                email=email or f"{user_id}@yekola.test",
                display_name=f"{role_code.value} User",
                email_verified=True,
            )
            test_db_session.add(profile)
            test_db_session.flush()
        role = test_db_session.scalar(select(Role).where(Role.code == role_code.value))
        assert role is not None
        existing = test_db_session.scalar(
            select(UserRole).where(UserRole.user_id == user_id, UserRole.role_id == role.id)
        )
        if existing is None:
            test_db_session.add(UserRole(user_id=user_id, role_id=role.id))
        test_db_session.commit()
        return profile

    return _seed

