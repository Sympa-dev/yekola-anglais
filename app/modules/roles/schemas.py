from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.shared.enums.identity import RoleCode


class PermissionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    description: str | None


class RoleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    name: str
    description: str | None
    permissions: list[str] = []


class AssignRoleRequest(BaseModel):
    role_code: RoleCode


class UserRoleAssignmentRead(BaseModel):
    user_id: UUID
    role_code: str
    assigned_by: UUID | None
    created_at: datetime


class UserRolesRead(BaseModel):
    user_id: UUID
    roles: list[str]
    permissions: list[str]

