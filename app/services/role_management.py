
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import (
    ALL_PERMISSIONS,
    RESTRICTED_PERMISSIONS,
    Permission,
)
from app.models.role import Role
from app.models.tenant import Tenant
from app.models.user import User
from app.models.user_role import UserRole
from app.services.authorization import has_permission


async def create_role(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    actor_user_id: UUID,
    name: str,
    description: str | None,
    permissions: list[str],
) -> Role:

    # 1. Validate tenant
    tenant = await db.scalar(
        select(Tenant).where(
            Tenant.id == tenant_id,
            Tenant.is_active.is_(True),
        )
    )

    if tenant is None:
        raise ValueError("Tenant is unavailable")

    # 2. Verify actor permission
    allowed = await has_permission(
        db,
        tenant_id=tenant_id,
        user_id=actor_user_id,
        permission=Permission.ROLES_CREATE.value,
    )

    if not allowed:
        raise PermissionError("Missing roles:create permission")

    # 3. Validate requested permissions
    requested_permissions = set(permissions)

    unknown_permissions = requested_permissions - ALL_PERMISSIONS

    if unknown_permissions:
        raise ValueError(
            f"Unknown permission: {sorted(unknown_permissions)}"
        )

    restricted_requested = (
        requested_permissions & RESTRICTED_PERMISSIONS
    )

    # 4. Require elevated authorization for restricted permissions
    if restricted_requested:
        elevated = await has_permission(
            db,
            tenant_id=tenant_id,
            user_id=actor_user_id,
            permission=Permission.ROLES_MANAGE_PERMISSIONS.value,
        )

        if not elevated:
            raise PermissionError(
                "Elevated permission required to grant restricted permissions"
            )

    # 5. Check duplicate role name
    normalized_name = name.strip().lower()

    existing_role = await db.scalar(
        select(Role).where(
            Role.tenant_id == tenant_id,
            Role.name == normalized_name,
        )
    )

    if existing_role is not None:
        raise ValueError("Role already exists")

    # 6. Create role
    role = Role(
        tenant_id=tenant_id,
        name=normalized_name,
        description=description,
        permissions=sorted(requested_permissions),
        is_active=True,
    )

    # 7. Insert using a SAVEPOINT
    try:
        async with db.begin_nested():
            db.add(role)
            await db.flush()

    except IntegrityError as exc:
        raise ValueError("Role already exists") from exc

    return role


async def list_roles(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    actor_user_id: UUID,
) -> list[Role]:

    # 1. Verify authorization
    allowed = await has_permission(
        db,
        tenant_id=tenant_id,
        user_id=actor_user_id,
        permission=Permission.ROLES_READ.value,
    )

    if not allowed:
        raise PermissionError("Missing roles:read permission")

    # 2. Fetch only the current tenant's roles
    result = await db.execute(
        select(Role)
        .where(Role.tenant_id == tenant_id)
        .order_by(Role.name)
    )

    return list(result.scalars().all())


async def assign_role(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    actor_user_id: UUID,
    user_id: UUID,
    role_id: UUID,
) -> UserRole:

    # 1. Verify authorization
    allowed = await has_permission(
        db,
        tenant_id=tenant_id,
        user_id=actor_user_id,
        permission=Permission.ROLES_ASSIGN.value,
    )

    if not allowed:
        raise PermissionError("Missing roles:assign permission")

    # 2. Verify target user belongs to tenant
    user = await db.scalar(
        select(User).where(
            User.id == user_id,
            User.tenant_id == tenant_id,
            User.is_active.is_(True),
        )
    )

    if user is None:
        raise ValueError("User not found")

    # 3. Verify role belongs to tenant
    role = await db.scalar(
        select(Role).where(
            Role.id == role_id,
            Role.tenant_id == tenant_id,
            Role.is_active.is_(True),
        )
    )

    if role is None:
        raise ValueError("Role not found")

    # 4. Require elevated authorization for privileged roles
    role_permissions = set(role.permissions or [])

    restricted_permissions = (
        role_permissions & RESTRICTED_PERMISSIONS
    )

    if restricted_permissions:
        elevated = await has_permission(
            db,
            tenant_id=tenant_id,
            user_id=actor_user_id,
            permission=Permission.ROLES_MANAGE_PERMISSIONS.value,
        )

        if not elevated:
            raise PermissionError(
                "Elevated permission required to assign privileged roles"
            )

    # 5. Prevent duplicate assignment
    existing = await db.scalar(
        select(UserRole).where(
            UserRole.tenant_id == tenant_id,
            UserRole.user_id == user_id,
            UserRole.role_id == role_id,
        )
    )

    if existing is not None:
        raise ValueError("Role already assigned to user")

    # 6. Create assignment
    assignment = UserRole(
        tenant_id=tenant_id,
        user_id=user_id,
        role_id=role_id,
    )

    # 7. Insert using a SAVEPOINT
    try:
        async with db.begin_nested():
            db.add(assignment)
            await db.flush()

    except IntegrityError as exc:
        raise ValueError(
            "Role already assigned to user"
        ) from exc

    return assignment
