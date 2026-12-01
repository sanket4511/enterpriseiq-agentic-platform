
from enum import StrEnum


class Permission(StrEnum):
    # Document permissions
    DOCUMENTS_READ = "documents:read"
    DOCUMENTS_WRITE = "documents:write"

    # User permissions
    USERS_CREATE = "users:create"
    USERS_READ = "users:read"
    USERS_UPDATE = "users:update"

    # Role permissions
    ROLES_CREATE = "roles:create"
    ROLES_READ = "roles:read"
    ROLES_ASSIGN = "roles:assign"
    ROLES_MANAGE_PERMISSIONS = "roles:manage_permissions"

    # Report permissions
    REPORTS_CREATE = "reports:create"
    REPORTS_READ = "reports:read"


ALL_PERMISSIONS = frozenset(
    permission.value for permission in Permission
)

RESTRICTED_PERMISSIONS = frozenset({
    Permission.ROLES_CREATE.value,
    Permission.ROLES_ASSIGN.value,
    Permission.ROLES_MANAGE_PERMISSIONS.value,
    Permission.USERS_CREATE.value,
    Permission.USERS_UPDATE.value,
})

DELEGATABLE_PERMISSIONS = (
    ALL_PERMISSIONS - RESTRICTED_PERMISSIONS
)
