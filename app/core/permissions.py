from app.shared.enums.identity import RoleCode

# Canonical permission catalog for Phase 1 (extensible per domain in Phases 2-10)
PERMISSION_CATALOG: dict[str, str] = {
    "profile:read_self": "Lire son propre profil",
    "profile:update_self": "Modifier son propre profil",
    "profile:read_any": "Consulter le profil de n'importe quel utilisateur",
    "profile:update_any": "Modifier le profil ou statut d'un utilisateur",
    "role:read": "Lister les rôles et permissions",
    "role:assign": "Attribuer ou révoquer des rôles utilisateur",
    "audit:read": "Consulter le journal d'audit",
    "course:create": "Créer une formation (Phase 3)",
    "course:manage_own": "Gérer ses propres formations (Phase 3)",
    "library:access": "Accéder au catalogue de la bibliothèque (Phase 4)",
    "seller:manage_store": "Gérer sa boutique vendeur (Phase 5)",
    "product:moderate": "Modérer les produits et contenus (Phase 5/10)",
    "institution:manage_own": "Gérer son institution et ses membres (Phase 9)",
    "admin:access": "Accéder à l'espace d'administration (Phase 10)",
    "super_admin:manage": "Gérer la configuration critique plateforme",
}

DEFAULT_ROLE_PERMISSIONS: dict[RoleCode, set[str]] = {
    RoleCode.VISITOR: set(),
    RoleCode.LEARNER: {
        "profile:read_self",
        "profile:update_self",
        "library:access",
    },
    RoleCode.TEACHER: {
        "profile:read_self",
        "profile:update_self",
        "library:access",
        "course:create",
        "course:manage_own",
    },
    RoleCode.AUTHOR: {
        "profile:read_self",
        "profile:update_self",
        "library:access",
        "seller:manage_store",
    },
    RoleCode.PUBLISHER: {
        "profile:read_self",
        "profile:update_self",
        "library:access",
        "seller:manage_store",
    },
    RoleCode.SELLER: {
        "profile:read_self",
        "profile:update_self",
        "library:access",
        "seller:manage_store",
    },
    RoleCode.INSTITUTION: {
        "profile:read_self",
        "profile:update_self",
        "library:access",
        "institution:manage_own",
    },
    RoleCode.MODERATOR: {
        "profile:read_self",
        "profile:update_self",
        "profile:read_any",
        "product:moderate",
        "role:read",
    },
    RoleCode.ADMIN: {
        "profile:read_self",
        "profile:update_self",
        "profile:read_any",
        "profile:update_any",
        "role:read",
        "role:assign",
        "audit:read",
        "product:moderate",
        "admin:access",
    },
    RoleCode.SUPER_ADMIN: set(PERMISSION_CATALOG.keys()),
}


def has_any_role(user_roles: set[str], required_roles: set[RoleCode | str]) -> bool:
    required = {str(r) for r in required_roles}
    return bool(user_roles & required)


def has_all_permissions(user_permissions: set[str], required_permissions: set[str]) -> bool:
    return required_permissions.issubset(user_permissions)

