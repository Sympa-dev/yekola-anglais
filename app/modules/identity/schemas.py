from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


@dataclass(frozen=True)
class AuthenticatedUser:
    """Trusted user context resolved strictly from verified Supabase JWT + DB RBAC."""

    user_id: UUID
    email: str | None
    email_verified: bool
    account_status: str
    roles: frozenset[str]
    permissions: frozenset[str]
    session_id: str | None


class SessionInfoResponse(BaseModel):
    user_id: UUID
    email: str | None
    email_verified: bool
    account_status: str
    roles: list[str]
    permissions: list[str]
    session_id: str | None
    last_login_at: datetime | None


class LogoutEventResponse(BaseModel):
    recorded: bool
    message: str

