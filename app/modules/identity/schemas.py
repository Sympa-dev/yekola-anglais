from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic.alias_generators import to_camel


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


class RegistrationCompletionRequest(BaseModel):
    """Initial profile fields submitted after the client creates a Supabase Auth account."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
    )

    first_name: str = Field(min_length=1, max_length=120)
    last_name: str = Field(min_length=1, max_length=120)
    display_name: str | None = Field(default=None, max_length=160)
    phone: str | None = Field(default=None, max_length=40)
    country_code: str | None = Field(default=None, min_length=2, max_length=2)
    job_title: str | None = Field(default=None, max_length=160)
    organization_name: str | None = Field(default=None, max_length=200)
    bio: str | None = Field(default=None, max_length=1000)
    preferred_language: str = Field(default="fr", min_length=2, max_length=10)
    notification_preferences: dict[str, Any] = Field(default_factory=dict)

    @field_validator("first_name", "last_name", mode="before")
    @classmethod
    def trim_required_names(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator(
        "display_name", "phone", "job_title", "organization_name", "bio", mode="before"
    )
    @classmethod
    def trim_optional_strings(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("country_code", mode="before")
    @classmethod
    def normalize_country_code(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value

    @field_validator("preferred_language", mode="before")
    @classmethod
    def normalize_preferred_language(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) else value

