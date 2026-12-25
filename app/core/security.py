from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

import jwt
from jwt import InvalidTokenError

from app.core.config import Settings
from app.core.exceptions import ServiceUnavailableException, UnauthorizedException


@dataclass(frozen=True)
class VerifiedTokenClaims:
    """Validated identity claims extracted strictly from a verified Supabase JWT."""

    user_id: UUID
    email: str | None
    email_verified: bool
    role: str | None
    session_id: str | None
    raw_claims: dict


class JWKSLookup(Protocol):
    """Protocol allowing clean dependency injection / mocking of JWKS key retrieval."""

    def get_signing_key(self, token: str) -> object: ...


class SupabaseJWTVerifier:
    """Verifies Supabase Auth JWT signature, expiration, issuer, and audience.

    Supports asymmetric JWKS (RS256/ES256) as recommended for Supabase Auth,
    and optional legacy HS256 shared secret when explicitly configured.
    """

    def __init__(self, settings: Settings, jwks_client: JWKSLookup | None = None) -> None:
        self._settings = settings
        self._jwks_client = jwks_client

    def verify(self, token: str) -> VerifiedTokenClaims:
        if not token or not token.strip():
            raise UnauthorizedException("Missing bearer token", code="MISSING_TOKEN")

        if not self._settings.is_supabase_auth_configured and self._jwks_client is None:
            raise ServiceUnavailableException(
                "Supabase Auth JWT verification is not configured. "
                "Set SUPABASE_URL / SUPABASE_JWT_JWKS_URL (or SUPABASE_JWT_SECRET).",
                code="AUTH_NOT_CONFIGURED",
            )

        try:
            header = jwt.get_unverified_header(token)
        except InvalidTokenError as exc:
            raise UnauthorizedException("Malformed JWT header", code="INVALID_TOKEN") from exc

        alg = header.get("alg")
        if alg not in {"RS256", "ES256", "HS256"}:
            raise UnauthorizedException(f"Unsupported JWT algorithm: {alg}", code="INVALID_TOKEN")

        issuer = self._settings.effective_jwt_issuer
        audience = self._settings.SUPABASE_JWT_AUDIENCE

        decode_options = {
            "verify_signature": True,
            "verify_exp": True,
            "verify_aud": bool(audience),
            "verify_iss": bool(issuer),
            "require": ["sub", "exp"],
        }

        try:
            if alg == "HS256":
                if not self._settings.SUPABASE_JWT_SECRET:
                    raise UnauthorizedException(
                        "HS256 token rejected: SUPABASE_JWT_SECRET is not configured",
                        code="INVALID_TOKEN",
                    )
                claims = jwt.decode(
                    token,
                    self._settings.SUPABASE_JWT_SECRET,
                    algorithms=["HS256"],
                    audience=audience if audience else None,
                    issuer=issuer if issuer else None,
                    leeway=self._settings.SUPABASE_JWT_LEEWAY_SECONDS,
                    options=decode_options,
                )
            else:
                if self._jwks_client is None:
                    raise ServiceUnavailableException(
                        "JWKS client is not initialized",
                        code="AUTH_NOT_CONFIGURED",
                    )
                signing_key = self._jwks_client.get_signing_key(token)
                key_value = getattr(signing_key, "key", signing_key)
                claims = jwt.decode(
                    token,
                    key_value,
                    algorithms=[alg],
                    audience=audience if audience else None,
                    issuer=issuer if issuer else None,
                    leeway=self._settings.SUPABASE_JWT_LEEWAY_SECONDS,
                    options=decode_options,
                )
        except jwt.ExpiredSignatureError as exc:
            raise UnauthorizedException("Token has expired", code="TOKEN_EXPIRED") from exc
        except jwt.InvalidAudienceError as exc:
            raise UnauthorizedException("Invalid token audience", code="INVALID_AUDIENCE") from exc
        except jwt.InvalidIssuerError as exc:
            raise UnauthorizedException("Invalid token issuer", code="INVALID_ISSUER") from exc
        except InvalidTokenError as exc:
            raise UnauthorizedException("Invalid authentication token", code="INVALID_TOKEN") from exc

        try:
            user_id = UUID(str(claims["sub"]))
        except (KeyError, ValueError) as exc:
            raise UnauthorizedException("Invalid token subject claim", code="INVALID_TOKEN") from exc

        email = claims.get("email")
        user_meta = claims.get("user_metadata") or {}
        email_verified = bool(
            claims.get("email_confirmed_at")
            or claims.get("email_verified")
            or user_meta.get("email_verified")
        )

        return VerifiedTokenClaims(
            user_id=user_id,
            email=email,
            email_verified=email_verified,
            role=claims.get("role"),
            session_id=claims.get("session_id"),
            raw_claims=claims,
        )

