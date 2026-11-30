
from uuid import uuid4

from app.models.tenant import Tenant
from app.models.user import User
from app.models.role import Role
from app.models.user_role import UserRole

from app.services.authorization import has_permission


async def create_user_with_role(
    db_session,
    *,
    permissions=None,
    user_active=True,
    tenant_active=True,
):
    """Create a tenant, user, role and role assignment."""

    tenant = Tenant(
        name="Acme Corporation",
        slug=f"acme-{uuid4().hex[:8]}",
        is_active=tenant_active,
    )

    db_session.add(tenant)
    await db_session.flush()

    user = User(
        tenant_id=tenant.id,
        email=f"user-{uuid4().hex[:8]}@acme.com",
        full_name="Test User",
        is_active=user_active,
    )

    role = Role(
        tenant_id=tenant.id,
        name="analyst",
        permissions=permissions or [],
    )

    db_session.add_all([user, role])
    await db_session.flush()

    assignment = UserRole(
        tenant_id=tenant.id,
        user_id=user.id,
        role_id=role.id,
    )

    db_session.add(assignment)
    await db_session.flush()

    return tenant, user


async def test_permission_granted(db_session):
    tenant, user = await create_user_with_role(
        db_session,
        permissions=["documents:read", "reports:create"],
    )

    result = await has_permission(
        db_session,
        tenant_id=tenant.id,
        user_id=user.id,
        permission="documents:read",
    )

    assert result is True


async def test_permission_denied(db_session):
    tenant, user = await create_user_with_role(
        db_session,
        permissions=["documents:read"],
    )

    result = await has_permission(
        db_session,
        tenant_id=tenant.id,
        user_id=user.id,
        permission="users:manage",
    )

    assert result is False


async def test_inactive_user_denied(db_session):
    tenant, user = await create_user_with_role(
        db_session,
        permissions=["documents:read"],
        user_active=False,
    )

    result = await has_permission(
        db_session,
        tenant_id=tenant.id,
        user_id=user.id,
        permission="documents:read",
    )

    assert result is False


async def test_wrong_tenant_denied(db_session):
    tenant, user = await create_user_with_role(
        db_session,
        permissions=["documents:read"],
    )

    wrong_tenant_id = uuid4()

    result = await has_permission(
        db_session,
        tenant_id=wrong_tenant_id,
        user_id=user.id,
        permission="documents:read",
    )

    assert result is False


async def test_inactive_tenant_denied(db_session):
    tenant, user = await create_user_with_role(
        db_session,
        permissions=["documents:read"],
        tenant_active=False,
    )

    result = await has_permission(
        db_session,
        tenant_id=tenant.id,
        user_id=user.id,
        permission="documents:read",
    )

    assert result is False
