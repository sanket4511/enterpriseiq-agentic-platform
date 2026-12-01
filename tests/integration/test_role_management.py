
import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from app.models.tenant import Tenant
from app.models.user import User
from app.models.role import Role
from app.models.user_role import UserRole
from app.services.role_management import (
    create_role,
    list_roles,
    assign_role,
)


async def create_tenant(db_session, name, slug):
    tenant = Tenant(name=name, slug=slug, is_active=True)
    db_session.add(tenant)
    await db_session.flush()
    return tenant


async def create_actor(db_session, tenant, permissions):
    """Create a test actor with permissions provisioned directly."""

    actor = User(
        tenant_id=tenant.id,
        email=f"admin-{tenant.slug}@example.com",
        full_name="Test Administrator",
        is_active=True,
    )

    admin_role = Role(
        tenant_id=tenant.id,
        name="bootstrap-admin",
        permissions=permissions,
        is_active=True,
    )

    db_session.add_all([actor, admin_role])
    await db_session.flush()

    assignment = UserRole(
        tenant_id=tenant.id,
        user_id=actor.id,
        role_id=admin_role.id,
    )

    db_session.add(assignment)
    await db_session.flush()

    return actor


@pytest.mark.asyncio
async def test_create_role_success(db_session):
    tenant = await create_tenant(
        db_session, "Enterprise One", "enterprise-one"
    )

    actor = await create_actor(
        db_session, tenant, ["roles:create"]
    )

    role = await create_role(
        db_session,
        tenant_id=tenant.id,
        actor_user_id=actor.id,
        name="analyst",
        description="Business analyst",
        permissions=["documents:read", "reports:create"],
    )

    assert role.id is not None
    assert role.tenant_id == tenant.id
    assert role.name == "analyst"
    assert role.permissions == ["documents:read", "reports:create"]


@pytest.mark.asyncio
async def test_duplicate_role_name_rejected_within_tenant(db_session):
    tenant = await create_tenant(
        db_session, "Enterprise One", "enterprise-one"
    )

    actor = await create_actor(
        db_session, tenant, ["roles:create"]
    )

    await create_role(
        db_session,
        tenant_id=tenant.id,
        actor_user_id=actor.id,
        name="analyst",
        description=None,
        permissions=[],
    )

    with pytest.raises(ValueError, match="Role already exists"):
        await create_role(
            db_session,
            tenant_id=tenant.id,
            actor_user_id=actor.id,
            name="analyst",
            description=None,
            permissions=[],
        )


@pytest.mark.asyncio
async def test_same_role_name_allowed_in_different_tenants(db_session):
    tenant_one = await create_tenant(
        db_session, "Org One", "org-one"
    )
    tenant_two = await create_tenant(
        db_session, "Org Two", "org-two"
    )

    actor_one = await create_actor(
        db_session, tenant_one, ["roles:create"]
    )
    actor_two = await create_actor(
        db_session, tenant_two, ["roles:create"]
    )

    role_one = await create_role(
        db_session,
        tenant_id=tenant_one.id,
        actor_user_id=actor_one.id,
        name="analyst",
        description=None,
        permissions=[],
    )

    role_two = await create_role(
        db_session,
        tenant_id=tenant_two.id,
        actor_user_id=actor_two.id,
        name="analyst",
        description=None,
        permissions=[],
    )

    assert role_one.name == role_two.name
    assert role_one.tenant_id != role_two.tenant_id


@pytest.mark.asyncio
async def test_unknown_permission_rejected(db_session):
    tenant = await create_tenant(
        db_session, "Enterprise One", "enterprise-one"
    )

    actor = await create_actor(
        db_session, tenant, ["roles:create"]
    )

    with pytest.raises(ValueError, match="Unknown permission"):
        await create_role(
            db_session,
            tenant_id=tenant.id,
            actor_user_id=actor.id,
            name="analyst",
            description=None,
            permissions=["system:root"],
        )


@pytest.mark.asyncio
async def test_restricted_permission_requires_elevated_permission(db_session):
    tenant = await create_tenant(
        db_session, "Enterprise One", "enterprise-one"
    )

    actor = await create_actor(
        db_session, tenant, ["roles:create"]
    )

    with pytest.raises(PermissionError):
        await create_role(
            db_session,
            tenant_id=tenant.id,
            actor_user_id=actor.id,
            name="privileged",
            description=None,
            permissions=["users:create"],
        )


@pytest.mark.asyncio
async def test_elevated_actor_can_grant_restricted_permission(db_session):
    tenant = await create_tenant(
        db_session, "Enterprise One", "enterprise-one"
    )

    actor = await create_actor(
        db_session,
        tenant,
        ["roles:create", "roles:manage_permissions"],
    )

    role = await create_role(
        db_session,
        tenant_id=tenant.id,
        actor_user_id=actor.id,
        name="user-manager",
        description=None,
        permissions=["users:create"],
    )

    assert "users:create" in role.permissions


@pytest.mark.asyncio
async def test_list_roles_is_tenant_scoped(db_session):
    tenant_one = await create_tenant(
        db_session, "Org One", "org-one"
    )
    tenant_two = await create_tenant(
        db_session, "Org Two", "org-two"
    )

    actor = await create_actor(
        db_session, tenant_one, ["roles:read"]
    )

    role_one = Role(
        tenant_id=tenant_one.id,
        name="analyst",
        permissions=[],
    )
    role_two = Role(
        tenant_id=tenant_two.id,
        name="analyst",
        permissions=[],
    )

    db_session.add_all([role_one, role_two])
    await db_session.flush()

    roles = await list_roles(
        db_session,
        tenant_id=tenant_one.id,
        actor_user_id=actor.id,
    )

    assert len(roles) == 2  # Includes the bootstrap-admin role.
    assert all(role.tenant_id == tenant_one.id for role in roles)
    assert role_two.id not in [role.id for role in roles]


@pytest.mark.asyncio
async def test_assign_role_success(db_session):
    tenant = await create_tenant(
        db_session, "Enterprise One", "enterprise-one"
    )

    actor = await create_actor(
        db_session, tenant, ["roles:assign"]
    )

    user = User(
        tenant_id=tenant.id,
        email="analyst@example.com",
        full_name="Business Analyst",
        is_active=True,
    )
    role = Role(
        tenant_id=tenant.id,
        name="analyst",
        permissions=["documents:read"],
        is_active=True,
    )

    db_session.add_all([user, role])
    await db_session.flush()

    assignment = await assign_role(
        db_session,
        tenant_id=tenant.id,
        actor_user_id=actor.id,
        user_id=user.id,
        role_id=role.id,
    )

    assert assignment.tenant_id == tenant.id
    assert assignment.user_id == user.id
    assert assignment.role_id == role.id


@pytest.mark.asyncio
async def test_duplicate_assignment_rejected(db_session):
    tenant = await create_tenant(
        db_session, "Enterprise One", "enterprise-one"
    )

    actor = await create_actor(
        db_session, tenant, ["roles:assign"]
    )

    user = User(
        tenant_id=tenant.id,
        email="analyst@example.com",
        full_name="Business Analyst",
    )
    role = Role(
        tenant_id=tenant.id,
        name="analyst",
        permissions=[],
    )

    db_session.add_all([user, role])
    await db_session.flush()

    await assign_role(
        db_session,
        tenant_id=tenant.id,
        actor_user_id=actor.id,
        user_id=user.id,
        role_id=role.id,
    )

    with pytest.raises(ValueError, match="already assigned"):
        await assign_role(
            db_session,
            tenant_id=tenant.id,
            actor_user_id=actor.id,
            user_id=user.id,
            role_id=role.id,
        )


@pytest.mark.asyncio
async def test_cross_tenant_assignment_rejected(db_session):
    tenant_one = await create_tenant(
        db_session, "Org One", "org-one"
    )
    tenant_two = await create_tenant(
        db_session, "Org Two", "org-two"
    )

    actor = await create_actor(
        db_session, tenant_one, ["roles:assign"]
    )

    user = User(
        tenant_id=tenant_one.id,
        email="analyst@example.com",
        full_name="Business Analyst",
    )
    foreign_role = Role(
        tenant_id=tenant_two.id,
        name="analyst",
        permissions=[],
    )

    db_session.add_all([user, foreign_role])
    await db_session.flush()

    with pytest.raises(ValueError, match="not found"):
        await assign_role(
            db_session,
            tenant_id=tenant_one.id,
            actor_user_id=actor.id,
            user_id=user.id,
            role_id=foreign_role.id,
        )

@pytest.mark.asyncio
async def test_restricted_role_assignment_requires_elevated_permission(
    db_session,
):
    tenant = await create_tenant(
        db_session, "Enterprise One", "enterprise-one"
    )

    actor = await create_actor(
        db_session,
        tenant,
        ["roles:assign"],
    )

    user = User(
        tenant_id=tenant.id,
        email="manager@example.com",
        full_name="Manager",
        is_active=True,
    )

    privileged_role = Role(
        tenant_id=tenant.id,
        name="user-administrator",
        permissions=["users:create"],
        is_active=True,
    )

    db_session.add_all([user, privileged_role])
    await db_session.flush()

    with pytest.raises(PermissionError, match="Elevated permission"):
        await assign_role(
            db_session,
            tenant_id=tenant.id,
            actor_user_id=actor.id,
            user_id=user.id,
            role_id=privileged_role.id,
        )
@pytest.mark.asyncio
async def test_restricted_role_assignment_requires_elevated_permission(
    db_session,
):
    tenant = await create_tenant(
        db_session, "Enterprise One", "enterprise-one"
    )

    actor = await create_actor(
        db_session,
        tenant,
        ["roles:assign"],
    )

    user = User(
        tenant_id=tenant.id,
        email="manager@example.com",
        full_name="Manager",
        is_active=True,
    )

    privileged_role = Role(
        tenant_id=tenant.id,
        name="user-administrator",
        permissions=["users:create"],
        is_active=True,
    )

    db_session.add_all([user, privileged_role])
    await db_session.flush()

    with pytest.raises(PermissionError, match="Elevated permission"):
        await assign_role(
            db_session,
            tenant_id=tenant.id,
            actor_user_id=actor.id,
            user_id=user.id,
            role_id=privileged_role.id,
        )

@pytest.mark.asyncio
async def test_restricted_role_assignment_allowed_with_elevated_permission(
    db_session,
):
    tenant = await create_tenant(
        db_session, "Enterprise One", "enterprise-one"
    )

    actor = await create_actor(
        db_session,
        tenant,
        [
            "roles:assign",
            "roles:manage_permissions",
        ],
    )

    user = User(
        tenant_id=tenant.id,
        email="manager@example.com",
        full_name="Manager",
        is_active=True,
    )

    privileged_role = Role(
        tenant_id=tenant.id,
        name="user-administrator",
        permissions=["users:create"],
        is_active=True,
    )

    db_session.add_all([user, privileged_role])
    await db_session.flush()

    assignment = await assign_role(
        db_session,
        tenant_id=tenant.id,
        actor_user_id=actor.id,
        user_id=user.id,
        role_id=privileged_role.id,
    )

    assert assignment.user_id == user.id
    assert assignment.role_id == privileged_role.id

@pytest.mark.asyncio
async def test_failed_role_creation_preserves_outer_transaction(
    db_session, monkeypatch
):
    tenant = await create_tenant(
        db_session, "Enterprise One", "enterprise-one"
    )

    actor = await create_actor(
        db_session, tenant, ["roles:create"]
    )

    # Create unrelated work in the outer transaction.
    unrelated_user = User(
        tenant_id=tenant.id,
        email="unrelated@example.com",
        full_name="Unrelated User",
        is_active=True,
    )

    db_session.add(unrelated_user)
    await db_session.flush()

    # Simulate a database integrity error during role insertion.
    original_flush = db_session.flush

    async def failing_flush(*args, **kwargs):
        raise IntegrityError(
            "INSERT INTO roles",
            {},
            RuntimeError("Simulated integrity violation"),
        )

    monkeypatch.setattr(db_session, "flush", failing_flush)

    with pytest.raises(ValueError, match="Role already exists"):
        await create_role(
            db_session,
            tenant_id=tenant.id,
            actor_user_id=actor.id,
            name="analyst",
            description=None,
            permissions=[],
        )

    # Restore the original flush method.
    monkeypatch.setattr(db_session, "flush", original_flush)

    # The outer transaction must still be active.
    assert db_session.in_transaction()

    # Commit the unrelated work.
    await db_session.commit()

    persisted_user = await db_session.scalar(
        select(User).where(User.id == unrelated_user.id)
    )

    assert persisted_user is not None

@pytest.mark.asyncio
async def test_failed_role_assignment_preserves_outer_transaction(
    db_session, monkeypatch
):
    tenant = await create_tenant(
        db_session, "Enterprise One", "enterprise-one"
    )

    actor = await create_actor(
        db_session, tenant, ["roles:assign"]
    )

    target_user = User(
        tenant_id=tenant.id,
        email="target@example.com",
        full_name="Target User",
        is_active=True,
    )

    role = Role(
        tenant_id=tenant.id,
        name="analyst",
        permissions=["documents:read"],
        is_active=True,
    )

    unrelated_user = User(
        tenant_id=tenant.id,
        email="unrelated@example.com",
        full_name="Unrelated User",
        is_active=True,
    )

    db_session.add_all([target_user, role, unrelated_user])
    await db_session.flush()

    # Simulate a database integrity error during assignment.
    original_flush = db_session.flush

    async def failing_flush(*args, **kwargs):
        raise IntegrityError(
            "INSERT INTO user_roles",
            {},
            RuntimeError("Simulated integrity violation"),
        )

    monkeypatch.setattr(db_session, "flush", failing_flush)

    with pytest.raises(
        ValueError, match="Role already assigned to user"
    ):
        await assign_role(
            db_session,
            tenant_id=tenant.id,
            actor_user_id=actor.id,
            user_id=target_user.id,
            role_id=role.id,
        )

    # Restore the original flush method.
    monkeypatch.setattr(db_session, "flush", original_flush)

    # The outer transaction must still be active.
    assert db_session.in_transaction()

    await db_session.commit()

    persisted_user = await db_session.scalar(
        select(User).where(User.id == unrelated_user.id)
    )

    assert persisted_user is not None
