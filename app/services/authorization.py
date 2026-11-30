
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.tenant import Tenant
from app.models.user import User
from app.models.role import Role
from app.models.user_role import UserRole


async def has_permission(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    user_id: UUID,
    permission: str,
) -> bool:
    """
    Check whether an active user has a specific permission
    within the specified tenant.
    """

    # 1. Verify user belongs to the tenant
    #    and both user and tenant are active.

    user_query = (
        select(User.id)
        .join(Tenant, Tenant.id == User.tenant_id)
        .where(
            User.id == user_id,
            User.tenant_id == tenant_id,
            User.is_active.is_(True),
            Tenant.is_active.is_(True),
        )
    )

    user_result = await db.execute(user_query)

    if user_result.scalar_one_or_none() is None:
        return False

    # 2. Retrieve permissions from active assigned roles.

    permission_query = (
        select(Role.permissions)
        .join(
            UserRole,
            (UserRole.role_id == Role.id)
            & (UserRole.tenant_id == Role.tenant_id),
        )
        .where(
            UserRole.tenant_id == tenant_id,
            UserRole.user_id == user_id,
            Role.is_active.is_(True),
        )
    )

    result = await db.execute(permission_query)

    # 3. Check whether any assigned role grants permission.

    assigned_permissions = result.scalars().all()

    return any(
        permission in role_permissions
        for role_permissions in assigned_permissions
    )
