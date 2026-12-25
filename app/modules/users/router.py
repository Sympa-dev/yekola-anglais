from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.logging import request_id_var
from app.infrastructure.database.session import get_db
from app.modules.identity.dependencies import get_current_user, require_permissions
from app.modules.identity.schemas import AuthenticatedUser
from app.modules.users.permissions import (
    PERM_PROFILE_READ_ANY,
    PERM_PROFILE_UPDATE_ANY,
)
from app.modules.users.schemas import (
    LoginHistoryRead,
    ProfileAdminStatusUpdate,
    ProfileRead,
    ProfileUpdate,
)
from app.modules.users.service import UserService
from app.shared.schemas.common import ApiResponse, ResponseMeta
from app.shared.utils.datetime_utils import utc_now

router = APIRouter(prefix="/users", tags=["Users"])


@router.get("/me", response_model=ApiResponse[ProfileRead])
def get_own_profile(
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApiResponse[ProfileRead]:
    profile = UserService(db).get_profile(current_user.user_id)
    return ApiResponse(
        data=ProfileRead.model_validate(profile),
        meta=ResponseMeta(request_id=request_id_var.get(), timestamp=utc_now()),
    )


@router.patch("/me", response_model=ApiResponse[ProfileRead])
def update_own_profile(
    payload: ProfileUpdate,
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApiResponse[ProfileRead]:
    profile = UserService(db).update_own_profile(
        user_id=current_user.user_id,
        payload=payload,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("User-Agent"),
    )
    return ApiResponse(
        data=ProfileRead.model_validate(profile),
        meta=ResponseMeta(request_id=request_id_var.get(), timestamp=utc_now()),
    )


@router.get("/me/login-history", response_model=ApiResponse[list[LoginHistoryRead]])
def get_own_login_history(
    limit: int = Query(default=20, ge=1, le=100),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApiResponse[list[LoginHistoryRead]]:
    entries = UserService(db).list_login_history(current_user.user_id, limit=limit)
    return ApiResponse(
        data=[LoginHistoryRead.model_validate(e) for e in entries],
        meta=ResponseMeta(request_id=request_id_var.get(), timestamp=utc_now()),
    )


@router.get("/{user_id}", response_model=ApiResponse[ProfileRead])
def get_user_profile_by_id(
    user_id: UUID,
    _: AuthenticatedUser = Depends(require_permissions(PERM_PROFILE_READ_ANY)),
    db: Session = Depends(get_db),
) -> ApiResponse[ProfileRead]:
    profile = UserService(db).get_profile(user_id)
    return ApiResponse(
        data=ProfileRead.model_validate(profile),
        meta=ResponseMeta(request_id=request_id_var.get(), timestamp=utc_now()),
    )


@router.patch("/{user_id}/status", response_model=ApiResponse[ProfileRead])
def update_user_account_status(
    user_id: UUID,
    payload: ProfileAdminStatusUpdate,
    request: Request,
    actor: AuthenticatedUser = Depends(require_permissions(PERM_PROFILE_UPDATE_ANY)),
    db: Session = Depends(get_db),
) -> ApiResponse[ProfileRead]:
    profile = UserService(db).update_account_status(
        target_user_id=user_id,
        new_status=payload.account_status,
        actor_id=actor.user_id,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("User-Agent"),
    )
    return ApiResponse(
        data=ProfileRead.model_validate(profile),
        meta=ResponseMeta(request_id=request_id_var.get(), timestamp=utc_now()),
    )

