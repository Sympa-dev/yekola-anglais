from uuid import UUID

from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundException
from app.modules.audit.service import AuditService
from app.modules.users.models import LoginHistory, Profile
from app.modules.users.repository import LoginHistoryRepository, ProfileRepository
from app.modules.users.schemas import ProfileUpdate
from app.shared.enums.identity import AccountStatus, AuditAction


class UserService:
    def __init__(self, db: Session) -> None:
        self._db = db
        self._profiles = ProfileRepository(db)
        self._history = LoginHistoryRepository(db)
        self._audit = AuditService(db)

    def get_profile(self, user_id: UUID) -> Profile:
        profile = self._profiles.get_by_id(user_id)
        if profile is None:
            raise NotFoundException("User profile not found", code="PROFILE_NOT_FOUND")
        return profile

    def update_own_profile(
        self,
        *,
        user_id: UUID,
        payload: ProfileUpdate,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> Profile:
        profile = self.get_profile(user_id)
        updates = payload.model_dump(exclude_unset=True)
        if "country_code" in updates and updates["country_code"] is not None:
            updates["country_code"] = updates["country_code"].upper()

        for field, value in updates.items():
            setattr(profile, field, value)

        self._profiles.save(profile)
        self._audit.record(
            action=AuditAction.USER_PROFILE_UPDATED,
            actor_id=user_id,
            target_type="profile",
            target_id=str(user_id),
            ip_address=ip_address,
            user_agent=user_agent,
            metadata={"updated_fields": sorted(updates.keys())},
        )
        self._db.commit()
        self._db.refresh(profile)
        return profile

    def update_account_status(
        self,
        *,
        target_user_id: UUID,
        new_status: AccountStatus,
        actor_id: UUID,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> Profile:
        profile = self.get_profile(target_user_id)
        old_status = profile.account_status
        profile.account_status = new_status.value
        self._profiles.save(profile)
        self._audit.record(
            action=AuditAction.ADMIN_USER_STATUS_CHANGED,
            actor_id=actor_id,
            target_type="profile",
            target_id=str(target_user_id),
            ip_address=ip_address,
            user_agent=user_agent,
            metadata={"old_status": old_status, "new_status": new_status.value},
        )
        self._db.commit()
        self._db.refresh(profile)
        return profile

    def list_login_history(self, user_id: UUID, limit: int = 20) -> list[LoginHistory]:
        return self._history.list_by_user(user_id, limit=limit)

