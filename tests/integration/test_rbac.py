import pytest
from sqlalchemy import select,insert
from sqlalchemy.exc import IntegrityError
from app.models.tenant import Tenant
from app.models.user import User
from app.models.role import Role
from app.models.user_role import UserRole


async def test_assign_role_to_user(db_session):

    # 1. Create tenant
    tenant = Tenant(
        name="Acme Corporation",
        slug="acme-corp",
    )

    db_session.add(tenant)
    await db_session.flush()

    # 2. Create user
    user = User(
        tenant_id=tenant.id,
        email="analyst@acme.com",
        full_name="John Analyst",
    )

    db_session.add(user)

    # 3. Create role
    role = Role(
        tenant_id=tenant.id,
        name="analyst",
        description="Can analyze business data",
        permissions=[
            "documents:read",
            "reports:create",
        ],
    )

    db_session.add(role)
    await db_session.flush()

    # 4. Assign role to user
    assignment = UserRole(
        tenant_id=tenant.id,
        user_id=user.id,
        role_id=role.id,
    )

    db_session.add(assignment)
    await db_session.commit()

    # 5. Verify role assignment
    result = await db_session.execute(
        select(UserRole).where(
            UserRole.tenant_id == tenant.id,
            UserRole.user_id == user.id,
            UserRole.role_id == role.id,
        )
    )

    saved_assignment = result.scalar_one()

    assert saved_assignment.user_id == user.id
    assert saved_assignment.role_id == role.id
    assert saved_assignment.tenant_id == tenant.id

async def test_prevent_cross_tenant_role_assignment(db_session):

    # 1. Create two separate tenants
    tenant_a = Tenant(
        name="Acme Corporation",
        slug="acme-corp",
    )

    tenant_b = Tenant(
        name="Globex Corporation",
        slug="globex-corp",
    )

    db_session.add_all([tenant_a, tenant_b])
    await db_session.flush()

    # 2. Create a user belonging to Tenant A
    user_a = User(
        tenant_id=tenant_a.id,
        email="user@acme.com",
        full_name="Acme User",
    )

    # 3. Create a role belonging to Tenant B
    role_b = Role(
        tenant_id=tenant_b.id,
        name="analyst",
        permissions=["reports:create"],
    )

    db_session.add_all([user_a, role_b])
    await db_session.flush()

    # 4. Attempt cross-tenant role assignment
    invalid_assignment = UserRole(
        tenant_id=tenant_a.id,
        user_id=user_a.id,
        role_id=role_b.id,
    )

    db_session.add(invalid_assignment)

    # 5. PostgreSQL must reject the assignment
    with pytest.raises(IntegrityError):
        await db_session.flush()

    # 6. Roll back the failed transaction
    await db_session.rollback()

async def test_prevent_duplicate_role_assignment(db_session):

    # 1. Create tenant
    tenant = Tenant(
        name="Acme Corporation",
        slug="acme-corp",
    )

    db_session.add(tenant)
    await db_session.flush()

    # 2. Create user
    user = User(
        tenant_id=tenant.id,
        email="analyst@acme.com",
        full_name="John Analyst",
    )

    # 3. Create role
    role = Role(
        tenant_id=tenant.id,
        name="analyst",
        permissions=["reports:create"],
    )

    db_session.add_all([user, role])
    await db_session.flush()

    # 4. Assign role for the first time
    assignment = UserRole(
        tenant_id=tenant.id,
        user_id=user.id,
        role_id=role.id,
    )

    db_session.add(assignment)
    await db_session.flush()

        # 5. Attempt duplicate assignment directly through SQL
    with pytest.raises(IntegrityError):
        await db_session.execute(
            insert(UserRole).values(
                tenant_id=tenant.id,
                user_id=user.id,
                role_id=role.id,
            )
        )

    # 6. Roll back failed transaction
    await db_session.rollback()
