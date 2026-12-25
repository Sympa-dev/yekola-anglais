import math
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.logging import redact_sensitive_data, request_id_var
from app.modules.audit.models import AuditLog
from app.modules.audit.repository import AuditRepository


class AuditService:
    def __init__(self, db: Session) -> None:
        self._db = db
        self._repo = AuditRepository(db)

    def record(
        self,
        *,
        action: str,
        actor_id: UUID | None = None,
        target_type: str | None = None,
        target_id: str | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
        metadata: dict[str, Any] | None = None,
        commit: bool = False,
    ) -> AuditLog:
        entry = AuditLog(
            actor_id=actor_id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            ip_address=ip_address,
            user_agent=user_agent[:512] if user_agent else None,
            request_id=request_id_var.get(),
            metadata_json=redact_sensitive_data(metadata or {}),
        )
        created = self._repo.create(entry)
        if commit:
            self._db.commit()
            self._db.refresh(created)
        return created

    def list_logs(
        self,
        *,
        page: int = 1,
        page_size: int = 20,
        action: str | None = None,
        actor_id: str | None = None,
    ) -> tuple[list[AuditLog], int, int]:
        items, total = self._repo.list_paginated(
            page=page,
            page_size=page_size,
            action=action,
            actor_id=actor_id,
        )
        total_pages = math.ceil(total / page_size) if total > 0 else 0
        return items, total, total_pages

