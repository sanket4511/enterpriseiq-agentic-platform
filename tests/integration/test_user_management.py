
from uuid import uuid4

import pytest

from app.core.password import verify_password
from app.models.tenant import Tenant
from app.services.user_management import create_user


@pytest.mark.asyncio
async def test_create_user_success(db_session):
    tenant = Tenant(
        name="Enterprise One",
        slug="enterprise-one",
        is_active=True,
    )
    db_session.add(tenant)
    await db_session.flush()

    user = await create_user(
        db_session,
        tenant_id=tenant.id,
        email="admin@example.com",
        full_name="Admin User",
        password="StrongPassword@123",
    )

    assert user.id is not None
    assert user.tenant_id == tenant.id
    assert user.email == "admin@example.com"
    assert user.full_name == "Admin User"
    assert user.is_active is True


@pytest.mark.asyncio
async def test_user_password_is_hashed(db_session):
    tenant = Tenant(name="Test Org", slug="test-org")
    db_session.add(tenant)
    await db_session.flush()

    password = "StrongPassword@123"

    user = await create_user(
        db_session,
        tenant_id=tenant.id,
        email="user@example.com",
        full_name="Test User",
        password=password,
    )

    assert user.hashed_password != password
    assert verify_password(password, user.hashed_password)


@pytest.mark.asyncio
async def test_duplicate_email_rejected_within_tenant(db_session):
    tenant = Tenant(name="Test Org", slug="test-org")
    db_session.add(tenant)
    await db_session.flush()

    await create_user(
        db_session,
        tenant_id=tenant.id,
        email="user@example.com",
        full_name="First User",
        password="StrongPassword@123",
    )

    with pytest.raises(ValueError, match="Email already registered"):
        await create_user(
            db_session,
            tenant_id=tenant.id,
            email="user@example.com",
            full_name="Second User",
            password="AnotherPassword@123",
        )


@pytest.mark.asyncio
async def test_same_email_allowed_in_different_tenants(db_session):
    tenant_one = Tenant(name="Org One", slug="org-one")
    tenant_two = Tenant(name="Org Two", slug="org-two")

    db_session.add_all([tenant_one, tenant_two])
    await db_session.flush()

    user_one = await create_user(
        db_session,
        tenant_id=tenant_one.id,
        email="shared@example.com",
        full_name="User One",
        password="StrongPassword@123",
    )

    user_two = await create_user(
        db_session,
        tenant_id=tenant_two.id,
        email="shared@example.com",
        full_name="User Two",
        password="StrongPassword@123",
    )

    assert user_one.email == user_two.email
    assert user_one.tenant_id != user_two.tenant_id


@pytest.mark.asyncio
async def test_inactive_tenant_cannot_create_user(db_session):
    tenant = Tenant(
        name="Inactive Org",
        slug="inactive-org",
        is_active=False,
    )
    db_session.add(tenant)
    await db_session.flush()

    with pytest.raises(ValueError, match="Tenant is unavailable"):
        await create_user(
            db_session,
            tenant_id=tenant.id,
            email="user@example.com",
            full_name="Test User",
            password="StrongPassword@123",
        )


@pytest.mark.asyncio
async def test_nonexistent_tenant_cannot_create_user(db_session):
    with pytest.raises(ValueError, match="Tenant is unavailable"):
        await create_user(
            db_session,
            tenant_id=uuid4(),
            email="user@example.com",
            full_name="Test User",
            password="StrongPassword@123",
        )
