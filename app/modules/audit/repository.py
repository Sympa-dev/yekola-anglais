from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.audit.models import AuditLog


class AuditRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def create(self, entry: AuditLog) -> AuditLog:
        self._db.add(entry)
        self._db.flush()
        return entry

    def list_paginated(
        self,
        *,
        page: int = 1,
        page_size: int = 20,
        action: str | None = None,
        actor_id: str | None = None,
    ) -> tuple[list[AuditLog], int]:
        stmt = select(AuditLog)
        count_stmt = select(func.count(AuditLog.id))

        if action:
            stmt = stmt.where(AuditLog.action == action)
            count_stmt = count_stmt.where(AuditLog.action == action)
        if actor_id:
            stmt = stmt.where(AuditLog.actor_id == actor_id)
            count_stmt = count_stmt.where(AuditLog.actor_id == actor_id)

        total = int(self._db.scalar(count_stmt) or 0)
        offset = (page - 1) * page_size
        items = list(
            self._db.scalars(stmt.order_by(AuditLog.created_at.desc()).offset(offset).limit(page_size))
        )
        return items, total

