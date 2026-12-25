from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.core.logging import request_id_var
from app.infrastructure.database.session import get_db
from app.modules.identity.dependencies import require_permissions
from app.modules.identity.schemas import AuthenticatedUser
from app.modules.roles.permissions import PERM_ROLE_ASSIGN, PERM_ROLE_READ
from app.modules.roles.schemas import (
    AssignRoleRequest,
    PermissionRead,
    RoleRead,
    UserRoleAssignmentRead,
    UserRolesRead,
)
from app.modules.roles.service import RoleService
from app.modules.users.service import UserService
from app.shared.enums.identity import RoleCode
from app.shared.schemas.common import ApiResponse, ResponseMeta
from app.shared.utils.datetime_utils import utc_now

router = APIRouter(tags=["Roles & Permissions"])


@router.get("/roles", response_model=ApiResponse[list[RoleRead]])
def list_roles(
    _: AuthenticatedUser = Depends(require_permissions(PERM_ROLE_READ)),
    db: Session = Depends(get_db),
) -> ApiResponse[list[RoleRead]]:
    roles = RoleService(db).list_roles_with_permissions()
    return ApiResponse(
        data=[RoleRead(**r) for r in roles],
        meta=ResponseMeta(request_id=request_id_var.get(), timestamp=utc_now()),
    )


@router.get("/permissions", response_model=ApiResponse[list[PermissionRead]])
def list_permissions(
    _: AuthenticatedUser = Depends(require_permissions(PERM_ROLE_READ)),
    db: Session = Depends(get_db),
) -> ApiResponse[list[PermissionRead]]:
    permissions = RoleService(db).list_permissions()
    return ApiResponse(
        data=[PermissionRead.model_validate(p) for p in permissions],
        meta=ResponseMeta(request_id=request_id_var.get(), timestamp=utc_now()),
    )


@router.get("/users/{user_id}/roles", response_model=ApiResponse[UserRolesRead])
def get_user_roles(
    user_id: UUID,
    _: AuthenticatedUser = Depends(require_permissions(PERM_ROLE_READ)),
    db: Session = Depends(get_db),
) -> ApiResponse[UserRolesRead]:
    UserService(db).get_profile(user_id)
    roles, perms = RoleService(db).get_user_access(user_id)
    return ApiResponse(
        data=UserRolesRead(
            user_id=user_id,
            roles=sorted(roles),
            permissions=sorted(perms),
        ),
        meta=ResponseMeta(request_id=request_id_var.get(), timestamp=utc_now()),
    )


@router.post(
    "/users/{user_id}/roles",
    response_model=ApiResponse[UserRoleAssignmentRead],
    status_code=status.HTTP_201_CREATED,
)
def assign_user_role(
    user_id: UUID,
    payload: AssignRoleRequest,
    request: Request,
    actor: AuthenticatedUser = Depends(require_permissions(PERM_ROLE_ASSIGN)),
    db: Session = Depends(get_db),
) -> ApiResponse[UserRoleAssignmentRead]:
    UserService(db).get_profile(user_id)
    assignment = RoleService(db).assign_role(
        target_user_id=user_id,
        role_code=payload.role_code,
        actor_id=actor.user_id,
        actor_roles=set(actor.roles),
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("User-Agent"),
    )
    return ApiResponse(
        data=UserRoleAssignmentRead(
            user_id=assignment.user_id,
            role_code=payload.role_code.value,
            assigned_by=assignment.assigned_by,
            created_at=assignment.created_at,
        ),
        meta=ResponseMeta(request_id=request_id_var.get(), timestamp=utc_now()),
    )


@router.delete(
    "/users/{user_id}/roles/{role_code}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def revoke_user_role(
    user_id: UUID,
    role_code: RoleCode,
    request: Request,
    actor: AuthenticatedUser = Depends(require_permissions(PERM_ROLE_ASSIGN)),
    db: Session = Depends(get_db),
) -> None:
    UserService(db).get_profile(user_id)
    RoleService(db).revoke_role(
        target_user_id=user_id,
        role_code=role_code,
        actor_id=actor.user_id,
        actor_roles=set(actor.roles),
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("User-Agent"),
    )

