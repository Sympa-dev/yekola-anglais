from sqlalchemy.orm import Session

from app.core.security import VerifiedTokenClaims
from app.modules.audit.service import AuditService
from app.modules.roles.service import RoleService
from app.modules.users.models import LoginHistory, Profile
from app.modules.users.repository import LoginHistoryRepository, ProfileRepository
from app.shared.enums.identity import AuditAction, RoleCode
from app.shared.utils.datetime_utils import utc_now


class IdentityService:
    """Synchronizes verified Supabase Auth identities into application profiles."""

    def __init__(self, db: Session) -> None:
        self._db = db
        self._profiles = ProfileRepository(db)
        self._history = LoginHistoryRepository(db)
        self._roles = RoleService(db)
        self._audit = AuditService(db)

    def sync_authenticated_user(
        self,
        *,
        claims: VerifiedTokenClaims,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> tuple[Profile, set[str], set[str]]:
        profile = self._profiles.get_by_id(claims.user_id)
        now = utc_now()
        dirty = False

        if profile is None:
            user_meta = claims.raw_claims.get("user_metadata") or {}
            profile = Profile(
                id=claims.user_id,
                email=claims.email,
                first_name=user_meta.get("first_name"),
                last_name=user_meta.get("last_name"),
                display_name=user_meta.get("full_name") or user_meta.get("display_name"),
                email_verified=claims.email_verified,
                last_login_at=now,
            )
            self._profiles.create(profile)
            self._roles.ensure_default_role(claims.user_id, RoleCode.LEARNER)
            self._audit.record(
                action=AuditAction.USER_PROFILE_CREATED,
                actor_id=claims.user_id,
                target_type="profile",
                target_id=str(claims.user_id),
                ip_address=ip_address,
                user_agent=user_agent,
                metadata={"source": "supabase_jwt_jit_sync"},
            )
            dirty = True
        else:
            if claims.email and profile.email != claims.email:
                profile.email = claims.email
                dirty = True
            if claims.email_verified and not profile.email_verified:
                profile.email_verified = True
                dirty = True

        # Record login history once per Supabase session_id
        if claims.session_id and not self._history.exists_for_session(
            claims.user_id, claims.session_id
        ):
            self._history.create(
                LoginHistory(
                    user_id=claims.user_id,
                    session_id=claims.session_id,
                    ip_address=ip_address,
                    user_agent=user_agent[:512] if user_agent else None,
                    auth_provider=str(
                        (claims.raw_claims.get("app_metadata") or {}).get("provider", "supabase")
                    ),
                )
            )
            profile.last_login_at = now
            dirty = True

        if dirty:
            self._db.commit()
            self._db.refresh(profile)

        roles, permissions = self._roles.get_user_access(claims.user_id)
        return profile, roles, permissions

    def record_logout_event(
        self,
        *,
        user_id,
        session_id: str | None,
        ip_address: str | None,
        user_agent: str | None,
    ) -> None:
        self._audit.record(
            action=AuditAction.USER_LOGOUT,
            actor_id=user_id,
            target_type="session",
            target_id=session_id,
            ip_address=ip_address,
            user_agent=user_agent,
            commit=True,
        )

