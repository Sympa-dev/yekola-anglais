from enum import StrEnum


class RoleCode(StrEnum):
    """Canonical platform roles for Ye Kola-Anglais."""

    VISITOR = "VISITOR"
    LEARNER = "LEARNER"
    TEACHER = "TEACHER"
    AUTHOR = "AUTHOR"
    PUBLISHER = "PUBLISHER"
    SELLER = "SELLER"
    INSTITUTION = "INSTITUTION"
    MODERATOR = "MODERATOR"
    ADMIN = "ADMIN"
    SUPER_ADMIN = "SUPER_ADMIN"


class AccountStatus(StrEnum):
    """Lifecycle status of an application user account."""

    ACTIVE = "ACTIVE"
    PENDING_VERIFICATION = "PENDING_VERIFICATION"
    SUSPENDED = "SUSPENDED"
    DEACTIVATED = "DEACTIVATED"


class AuditAction(StrEnum):
    """Standard audit event actions recorded in audit_logs."""

    USER_PROFILE_CREATED = "USER_PROFILE_CREATED"
    USER_PROFILE_UPDATED = "USER_PROFILE_UPDATED"
    USER_ROLE_ASSIGNED = "USER_ROLE_ASSIGNED"
    USER_ROLE_REVOKED = "USER_ROLE_REVOKED"
    USER_LOGOUT = "USER_LOGOUT"
    AUTH_FAILED = "AUTH_FAILED"
    ADMIN_USER_STATUS_CHANGED = "ADMIN_USER_STATUS_CHANGED"

