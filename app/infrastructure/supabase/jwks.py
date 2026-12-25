from functools import lru_cache

from jwt import PyJWKClient

from app.core.config import get_settings
from app.core.security import JWKSLookup, SupabaseJWTVerifier


class SupabaseJWKSClient(JWKSLookup):
    """Thin wrapper around PyJWKClient with built-in caching for Supabase JWKS."""

    def __init__(self, jwks_url: str, lifespan: int = 3600) -> None:
        self._jwks_url = jwks_url
        self._client = PyJWKClient(jwks_url, cache_keys=True, lifespan=lifespan)

    def get_signing_key(self, token: str) -> object:
        return self._client.get_signing_key_from_jwt(token)


@lru_cache
def get_jwt_verifier() -> SupabaseJWTVerifier:
    settings = get_settings()
    jwks_client: JWKSLookup | None = None
    if settings.effective_jwks_url:
        jwks_client = SupabaseJWKSClient(settings.effective_jwks_url)
    return SupabaseJWTVerifier(settings=settings, jwks_client=jwks_client)

