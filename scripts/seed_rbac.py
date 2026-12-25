"""Idempotent seed script for Ye Kola-Anglais Phase 1 roles & permissions.

Usage:
    python -m scripts.seed_rbac
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.permissions import DEFAULT_ROLE_PERMISSIONS, PERMISSION_CATALOG
from app.infrastructure.database.session import get_session_factory
from app.modules.roles.models import Permission, Role, RolePermission
from app.shared.enums.identity import RoleCode

ROLE_METADATA: dict[RoleCode, tuple[str, str]] = {
    RoleCode.VISITOR: ("Visitor", "Utilisateur non authentifié ou consultation publique"),
    RoleCode.LEARNER: ("Learner", "Apprenant Ye Kola-Anglais"),
    RoleCode.TEACHER: ("Teacher", "Enseignant et créateur de formations"),
    RoleCode.AUTHOR: ("Author", "Auteur de ressources pédagogiques"),
    RoleCode.PUBLISHER: ("Publisher", "Éditeur partenaire"),
    RoleCode.SELLER: ("Seller", "Vendeur sur la marketplace"),
    RoleCode.INSTITUTION: ("Institution", "Responsable d'organisation ou établissement"),
    RoleCode.MODERATOR: ("Moderator", "Modérateur de contenus et avis"),
    RoleCode.ADMIN: ("Administrator", "Administrateur opérationnel de la plateforme"),
    RoleCode.SUPER_ADMIN: ("Super Administrator", "Super-administrateur plateforme"),
}


def seed_rbac(db: Session) -> None:
    # 1. Seed permissions
    perm_map: dict[str, Permission] = {}
    for code, description in PERMISSION_CATALOG.items():
        perm = db.scalar(select(Permission).where(Permission.code == code))
        if perm is None:
            perm = Permission(code=code, description=description)
            db.add(perm)
            db.flush()
        perm_map[code] = perm

    # 2. Seed roles
    role_map: dict[RoleCode, Role] = {}
    for role_code, (name, description) in ROLE_METADATA.items():
        role = db.scalar(select(Role).where(Role.code == role_code.value))
        if role is None:
            role = Role(code=role_code.value, name=name, description=description)
            db.add(role)
            db.flush()
        role_map[role_code] = role

    # 3. Link default permissions to roles idempotently
    for role_code, perm_codes in DEFAULT_ROLE_PERMISSIONS.items():
        role = role_map[role_code]
        for perm_code in perm_codes:
            perm = perm_map[perm_code]
            existing = db.scalar(
                select(RolePermission).where(
                    RolePermission.role_id == role.id,
                    RolePermission.permission_id == perm.id,
                )
            )
            if existing is None:
                db.add(RolePermission(role_id=role.id, permission_id=perm.id))

    db.commit()


if __name__ == "__main__":
    session_factory = get_session_factory()
    with session_factory() as session:
        seed_rbac(session)
    print("RBAC roles and permissions seeded successfully.")

