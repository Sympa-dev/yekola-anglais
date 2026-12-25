from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.logging import request_id_var
from app.infrastructure.database.session import get_db
from app.modules.identity.dependencies import get_current_user
from app.modules.identity.schemas import (
    AuthenticatedUser,
    LogoutEventResponse,
    RegistrationCompletionRequest,
    SessionInfoResponse,
)
from app.modules.identity.service import IdentityService
from app.modules.users.schemas import ProfileRead, ProfileUpdate
from app.modules.users.service import UserService
from app.shared.schemas.common import ApiResponse, ResponseMeta
from app.shared.utils.datetime_utils import utc_now

router = APIRouter(prefix="/auth", tags=["Auth & Identity"])


@router.post("/complete-registration", response_model=ApiResponse[ProfileRead])
def complete_registration(
    payload: RegistrationCompletionRequest,
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApiResponse[ProfileRead]:
    """Complete the application profile after signup through the Supabase client."""
    profile_update = ProfileUpdate.model_validate(payload.model_dump(exclude_unset=True))
    profile = UserService(db).update_own_profile(
        user_id=current_user.user_id,
        payload=profile_update,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("User-Agent"),
    )
    return ApiResponse(
        data=ProfileRead.model_validate(profile),
        meta=ResponseMeta(request_id=request_id_var.get(), timestamp=utc_now()),
    )


@router.get("/me", response_model=ApiResponse[SessionInfoResponse])
def get_me(
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApiResponse[SessionInfoResponse]:
    profile = UserService(db).get_profile(current_user.user_id)
    return ApiResponse(
        data=SessionInfoResponse(
            user_id=current_user.user_id,
            email=current_user.email,
            email_verified=current_user.email_verified,
            account_status=current_user.account_status,
            roles=sorted(current_user.roles),
            permissions=sorted(current_user.permissions),
            session_id=current_user.session_id,
            last_login_at=profile.last_login_at,
        ),
        meta=ResponseMeta(request_id=request_id_var.get(), timestamp=utc_now()),
    )


@router.get("/session", response_model=ApiResponse[SessionInfoResponse])
def get_session_info(
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApiResponse[SessionInfoResponse]:
    return get_me(current_user=current_user, db=db)


@router.post("/logout-event", response_model=ApiResponse[LogoutEventResponse])
def record_logout_event(
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApiResponse[LogoutEventResponse]:
    """Records a logout audit event after Supabase Auth signOut on the client."""
    IdentityService(db).record_logout_event(
        user_id=current_user.user_id,
        session_id=current_user.session_id,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("User-Agent"),
    )
    return ApiResponse(
        data=LogoutEventResponse(
            recorded=True,
            message="Logout event recorded. Complete token revocation via Supabase Auth.",
        ),
        meta=ResponseMeta(request_id=request_id_var.get(), timestamp=utc_now()),
    )

