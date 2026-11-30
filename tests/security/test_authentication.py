
import pytest

from app.core.password import hash_password
from app.models.tenant import Tenant
from app.models.user import User
from app.services.authentication import authenticate_user


@pytest.mark.asyncio
async def test_authenticate_user_success(db_session):
    tenant = Tenant(
        name="Enterprise Test",
        slug="enterprise-test",
        is_active=True,
    )
    db_session.add(tenant)
    await db_session.flush()

    user = User(
        tenant_id=tenant.id,
        email="admin@example.com",
        full_name="Admin User",
        hashed_password=hash_password("StrongPassword@123"),
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()

    token = await authenticate_user(
        db_session,
        tenant_id=tenant.id,
        email="admin@example.com",
        password="StrongPassword@123",
    )

    assert token is not None
    assert isinstance(token, str)


@pytest.mark.asyncio
async def test_authenticate_user_wrong_password(db_session):
    tenant = Tenant(name="Test Org", slug="test-org")
    db_session.add(tenant)
    await db_session.flush()

    user = User(
        tenant_id=tenant.id,
        email="user@example.com",
        full_name="Test User",
        hashed_password=hash_password("CorrectPassword@123"),
    )
    db_session.add(user)
    await db_session.commit()

    token = await authenticate_user(
        db_session,
        tenant_id=tenant.id,
        email="user@example.com",
        password="WrongPassword@123",
    )

    assert token is None


@pytest.mark.asyncio
async def test_authenticate_user_unknown_email(db_session):
    tenant = Tenant(name="Test Org", slug="test-org")
    db_session.add(tenant)
    await db_session.commit()

    token = await authenticate_user(
        db_session,
        tenant_id=tenant.id,
        email="unknown@example.com",
        password="SomePassword@123",
    )

    assert token is None


@pytest.mark.asyncio
async def test_inactive_user_cannot_authenticate(db_session):
    tenant = Tenant(name="Test Org", slug="test-org")
    db_session.add(tenant)
    await db_session.flush()

    user = User(
        tenant_id=tenant.id,
        email="inactive@example.com",
        full_name="Inactive User",
        hashed_password=hash_password("StrongPassword@123"),
        is_active=False,
    )
    db_session.add(user)
    await db_session.commit()

    token = await authenticate_user(
        db_session,
        tenant_id=tenant.id,
        email="inactive@example.com",
        password="StrongPassword@123",
    )

    assert token is None


@pytest.mark.asyncio
async def test_inactive_tenant_cannot_authenticate(db_session):
    tenant = Tenant(
        name="Inactive Org",
        slug="inactive-org",
        is_active=False,
    )
    db_session.add(tenant)
    await db_session.flush()

    user = User(
        tenant_id=tenant.id,
        email="user@example.com",
        full_name="Test User",
        hashed_password=hash_password("StrongPassword@123"),
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()

    token = await authenticate_user(
        db_session,
        tenant_id=tenant.id,
        email="user@example.com",
        password="StrongPassword@123",
    )

    assert token is None


@pytest.mark.asyncio
async def test_user_without_password_hash_cannot_authenticate(db_session):
    tenant = Tenant(name="Test Org", slug="test-org")
    db_session.add(tenant)
    await db_session.flush()

    user = User(
        tenant_id=tenant.id,
        email="no-password@example.com",
        full_name="Passwordless User",
        hashed_password=None,
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()

    token = await authenticate_user(
        db_session,
        tenant_id=tenant.id,
        email="no-password@example.com",
        password="SomePassword@123",
    )

    assert token is None
