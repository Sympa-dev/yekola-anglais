from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.logging import request_id_var
from app.infrastructure.database.session import get_db
from app.modules.audit.schemas import AuditLogRead
from app.modules.audit.service import AuditService
from app.modules.identity.dependencies import require_permissions
from app.modules.identity.schemas import AuthenticatedUser
from app.shared.schemas.common import PaginatedResponse, PaginationMeta, ResponseMeta
from app.shared.utils.datetime_utils import utc_now

router = APIRouter(prefix="/audit-logs", tags=["Audit"])


@router.get("", response_model=PaginatedResponse[AuditLogRead])
def list_audit_logs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    action: str | None = Query(default=None),
    actor_id: UUID | None = Query(default=None),
    _: AuthenticatedUser = Depends(require_permissions("audit:read")),
    db: Session = Depends(get_db),
) -> PaginatedResponse[AuditLogRead]:
    items, total, total_pages = AuditService(db).list_logs(
        page=page,
        page_size=page_size,
        action=action,
        actor_id=str(actor_id) if actor_id else None,
    )
    return PaginatedResponse(
        items=[AuditLogRead.model_validate(item) for item in items],
        pagination=PaginationMeta(
            page=page,
            page_size=page_size,
            total=total,
            total_pages=total_pages,
        ),
        meta=ResponseMeta(request_id=request_id_var.get(), timestamp=utc_now()),
    )

