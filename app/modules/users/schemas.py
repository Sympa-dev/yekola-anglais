from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.shared.enums.identity import AccountStatus


class ProfileRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str | None
    first_name: str | None
    last_name: str | None
    display_name: str | None
    phone: str | None
    country_code: str | None
    job_title: str | None
    organization_name: str | None
    bio: str | None
    avatar_file_id: UUID | None
    preferred_language: str
    notification_preferences: dict[str, Any]
    account_status: str
    email_verified: bool
    is_seller_verified: bool
    last_login_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ProfileUpdate(BaseModel):
    """Self-service profile update schema. Role/status fields are intentionally excluded."""

    first_name: str | None = Field(default=None, max_length=120)
    last_name: str | None = Field(default=None, max_length=120)
    display_name: str | None = Field(default=None, max_length=160)
    phone: str | None = Field(default=None, max_length=40)
    country_code: str | None = Field(default=None, min_length=2, max_length=2)
    job_title: str | None = Field(default=None, max_length=160)
    organization_name: str | None = Field(default=None, max_length=200)
    bio: str | None = Field(default=None, max_length=1000)
    preferred_language: str | None = Field(default=None, min_length=2, max_length=10)
    notification_preferences: dict[str, Any] | None = None


class ProfileAdminStatusUpdate(BaseModel):
    account_status: AccountStatus


class LoginHistoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    session_id: str | None
    ip_address: str | None
    user_agent: str | None
    auth_provider: str
    created_at: datetime

