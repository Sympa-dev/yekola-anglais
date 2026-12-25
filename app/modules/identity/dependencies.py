from collections.abc import Callable

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.exceptions import ForbiddenException, UnauthorizedException
from app.core.permissions import has_all_permissions, has_any_role
from app.core.security import SupabaseJWTVerifier
from app.infrastructure.database.session import get_db
from app.infrastructure.supabase.jwks import get_jwt_verifier
from app.modules.identity.schemas import AuthenticatedUser
from app.modules.identity.service import IdentityService
from app.shared.enums.identity import AccountStatus, RoleCode

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    verifier: SupabaseJWTVerifier = Depends(get_jwt_verifier),
    db: Session = Depends(get_db),
) -> AuthenticatedUser:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedException("Missing or invalid Authorization header", code="MISSING_TOKEN")

    claims = verifier.verify(credentials.credentials)

    ip_address = request.client.host if request.client else None
    user_agent = request.headers.get("User-Agent")

    identity_service = IdentityService(db)
    profile, roles, permissions = identity_service.sync_authenticated_user(
        claims=claims,
        ip_address=ip_address,
        user_agent=user_agent,
    )

    if profile.account_status in {AccountStatus.SUSPENDED.value, AccountStatus.DEACTIVATED.value}:
        raise ForbiddenException(
            f"Account is {profile.account_status.lower()}",
            code="ACCOUNT_DISABLED",
        )

    return AuthenticatedUser(
        user_id=profile.id,
        email=profile.email,
        email_verified=profile.email_verified,
        account_status=profile.account_status,
        roles=frozenset(roles),
        permissions=frozenset(permissions),
        session_id=claims.session_id,
    )


def require_roles(*allowed_roles: RoleCode | str) -> Callable[[AuthenticatedUser], AuthenticatedUser]:
    allowed = {str(r) for r in allowed_roles}

    def dependency(current_user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
        if not has_any_role(set(current_user.roles), allowed):
            raise ForbiddenException(
                "You do not have the required role for this action",
                code="ROLE_REQUIRED",
            )
        return current_user

    return dependency


def require_permissions(*required_permissions: str) -> Callable[[AuthenticatedUser], AuthenticatedUser]:
    required = set(required_permissions)

    def dependency(current_user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
        if not has_all_permissions(set(current_user.permissions), required):
            raise ForbiddenException(
                "You do not have the required permissions for this action",
                code="PERMISSION_REQUIRED",
            )
        return current_user

    return dependency

