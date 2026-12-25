from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.modules.roles.models import Permission, Role, RolePermission, UserRole


class RoleRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def list_roles(self) -> list[Role]:
        stmt = (
            select(Role)
            .options(selectinload(Role.role_permissions).selectinload(RolePermission.permission))
            .order_by(Role.code.asc())
        )
        return list(self._db.scalars(stmt))

    def list_permissions(self) -> list[Permission]:
        return list(self._db.scalars(select(Permission).order_by(Permission.code.asc())))

    def get_role_by_code(self, code: str) -> Role | None:
        return self._db.scalar(select(Role).where(Role.code == code))

    def get_permission_by_code(self, code: str) -> Permission | None:
        return self._db.scalar(select(Permission).where(Permission.code == code))

    def get_user_role_codes_and_permissions(self, user_id: UUID) -> tuple[set[str], set[str]]:
        stmt = (
            select(Role)
            .join(UserRole, UserRole.role_id == Role.id)
            .where(UserRole.user_id == user_id)
            .options(selectinload(Role.role_permissions).selectinload(RolePermission.permission))
        )
        roles = list(self._db.scalars(stmt))
        role_codes = {r.code for r in roles}
        perm_codes = {
            rp.permission.code
            for r in roles
            for rp in r.role_permissions
            if rp.permission is not None
        }
        return role_codes, perm_codes

    def get_assignment(self, user_id: UUID, role_id: UUID) -> UserRole | None:
        return self._db.scalar(
            select(UserRole).where(UserRole.user_id == user_id, UserRole.role_id == role_id)
        )

    def create_assignment(
        self,
        user_id: UUID,
        role_id: UUID,
        assigned_by: UUID | None = None,
    ) -> UserRole:
        assignment = UserRole(user_id=user_id, role_id=role_id, assigned_by=assigned_by)
        self._db.add(assignment)
        self._db.flush()
        return assignment

    def delete_assignment(self, assignment: UserRole) -> None:
        self._db.delete(assignment)
        self._db.flush()

