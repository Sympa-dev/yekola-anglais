from uuid import UUID

from sqlalchemy.orm import Session

from app.core.exceptions import ConflictException, ForbiddenException, NotFoundException
from app.modules.audit.service import AuditService
from app.modules.roles.models import Permission, Role, UserRole
from app.modules.roles.repository import RoleRepository
from app.shared.enums.identity import AuditAction, RoleCode


class RoleService:
    def __init__(self, db: Session) -> None:
        self._db = db
        self._repo = RoleRepository(db)
        self._audit = AuditService(db)

    def list_roles_with_permissions(self) -> list[dict]:
        roles = self._repo.list_roles()
        return [
            {
                "id": role.id,
                "code": role.code,
                "name": role.name,
                "description": role.description,
                "permissions": sorted(rp.permission.code for rp in role.role_permissions),
            }
            for role in roles
        ]

    def list_permissions(self) -> list[Permission]:
        return self._repo.list_permissions()

    def get_user_access(self, user_id: UUID) -> tuple[set[str], set[str]]:
        return self._repo.get_user_role_codes_and_permissions(user_id)

    def assign_role(
        self,
        *,
        target_user_id: UUID,
        role_code: RoleCode,
        actor_id: UUID,
        actor_roles: set[str],
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> UserRole:
        # Prevent privilege escalation: only SUPER_ADMIN can assign ADMIN or SUPER_ADMIN
        if role_code in {RoleCode.ADMIN, RoleCode.SUPER_ADMIN} and (
            RoleCode.SUPER_ADMIN not in actor_roles
        ):
            raise ForbiddenException(
                f"Only {RoleCode.SUPER_ADMIN} can assign the {role_code} role",
                code="PRIVILEGE_ESCALATION_DENIED",
            )

        role = self._repo.get_role_by_code(role_code.value)
        if role is None:
            raise NotFoundException(f"Role '{role_code.value}' not found", code="ROLE_NOT_FOUND")

        existing = self._repo.get_assignment(target_user_id, role.id)
        if existing is not None:
            raise ConflictException(
                f"User already has role '{role_code.value}'",
                code="ROLE_ALREADY_ASSIGNED",
            )

        assignment = self._repo.create_assignment(
            user_id=target_user_id,
            role_id=role.id,
            assigned_by=actor_id,
        )
        self._audit.record(
            action=AuditAction.USER_ROLE_ASSIGNED,
            actor_id=actor_id,
            target_type="user",
            target_id=str(target_user_id),
            ip_address=ip_address,
            user_agent=user_agent,
            metadata={"role_code": role_code.value},
        )
        self._db.commit()
        self._db.refresh(assignment)
        return assignment

    def revoke_role(
        self,
        *,
        target_user_id: UUID,
        role_code: RoleCode,
        actor_id: UUID,
        actor_roles: set[str],
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> None:
        if role_code in {RoleCode.ADMIN, RoleCode.SUPER_ADMIN} and (
            RoleCode.SUPER_ADMIN not in actor_roles
        ):
            raise ForbiddenException(
                f"Only {RoleCode.SUPER_ADMIN} can revoke the {role_code} role",
                code="PRIVILEGE_ESCALATION_DENIED",
            )

        role = self._repo.get_role_by_code(role_code.value)
        if role is None:
            raise NotFoundException(f"Role '{role_code.value}' not found", code="ROLE_NOT_FOUND")

        assignment = self._repo.get_assignment(target_user_id, role.id)
        if assignment is None:
            raise NotFoundException(
                f"User does not have role '{role_code.value}'",
                code="ROLE_ASSIGNMENT_NOT_FOUND",
            )

        self._repo.delete_assignment(assignment)
        self._audit.record(
            action=AuditAction.USER_ROLE_REVOKED,
            actor_id=actor_id,
            target_type="user",
            target_id=str(target_user_id),
            ip_address=ip_address,
            user_agent=user_agent,
            metadata={"role_code": role_code.value},
        )
        self._db.commit()

    def ensure_default_role(self, user_id: UUID, role_code: RoleCode = RoleCode.LEARNER) -> None:
        role: Role | None = self._repo.get_role_by_code(role_code.value)
        if role is None:
            return
        if self._repo.get_assignment(user_id, role.id) is None:
            self._repo.create_assignment(user_id=user_id, role_id=role.id, assigned_by=None)

