from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.users.models import LoginHistory, Profile


class ProfileRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def get_by_id(self, user_id: UUID) -> Profile | None:
        return self._db.get(Profile, user_id)

    def create(self, profile: Profile) -> Profile:
        self._db.add(profile)
        self._db.flush()
        return profile

    def save(self, profile: Profile) -> Profile:
        self._db.add(profile)
        self._db.flush()
        return profile


class LoginHistoryRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def create(self, entry: LoginHistory) -> LoginHistory:
        self._db.add(entry)
        self._db.flush()
        return entry

    def exists_for_session(self, user_id: UUID, session_id: str) -> bool:
        stmt = select(func.count(LoginHistory.id)).where(
            LoginHistory.user_id == user_id,
            LoginHistory.session_id == session_id,
        )
        return int(self._db.scalar(stmt) or 0) > 0

    def list_by_user(self, user_id: UUID, *, limit: int = 20) -> list[LoginHistory]:
        stmt = (
            select(LoginHistory)
            .where(LoginHistory.user_id == user_id)
            .order_by(LoginHistory.created_at.desc())
            .limit(limit)
        )
        return list(self._db.scalars(stmt))

