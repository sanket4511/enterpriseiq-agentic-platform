
import pytest
import pytest_asyncio

from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.main import app
from app.api.dependencies import get_db
from app.core.password import hash_password
from app.core.security import create_access_token
from app.models.tenant import Tenant
from app.models.user import User
from app.models.role import Role
from app.models.user_role import UserRole


BASE_URL = "/api/v1/users"


@pytest_asyncio.fixture
async def api_client(db_session: AsyncSession):
    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db

    transport = ASGITransport(app=app)

    try:
        async with AsyncClient(
            transport=transport,
            base_url="http://test",
        ) as client:
            yield client
    finally:
        app.dependency_overrides.pop(get_db, None)


async def create_admin(
    db_session,
    permissions=None,
):
    tenant = Tenant(
        name="Enterprise Test",
        slug="enterprise-test",
        is_active=True,
    )
    db_session.add(tenant)
    await db_session.flush()

    admin = User(
        tenant_id=tenant.id,
        email="admin@example.com",
        full_name="Tenant Admin",
        hashed_password=hash_password("AdminPassword@123"),
        is_active=True,
    )
    db_session.add(admin)
    await db_session.flush()

    if permissions is not None:
        role = Role(
            tenant_id=tenant.id,
            name="Admin",
            description="Test administrator",
            permissions=permissions,
            is_active=True,
        )
        db_session.add(role)
        await db_session.flush()

        db_session.add(
            UserRole(
                tenant_id=tenant.id,
                user_id=admin.id,
                role_id=role.id,
            )
        )

    await db_session.commit()

    token = create_access_token(
        user_id=admin.id,
        tenant_id=tenant.id,
    )

    return tenant, token


@pytest.mark.asyncio
async def test_create_user_without_token(api_client):
    response = await api_client.post(
        BASE_URL,
        json={
            "email": "new@example.com",
            "full_name": "New User",
            "password": "StrongPassword@123",
        },
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_create_user_without_permission(
    api_client,
    db_session,
):
    tenant, token = await create_admin(
        db_session,
        permissions=["documents:read"],
    )

    response = await api_client.post(
        BASE_URL,
        headers={"Authorization": f"Bearer {token}"},
        json={
            "email": "new@example.com",
            "full_name": "New User",
            "password": "StrongPassword@123",
        },
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_create_user_success(
    api_client,
    db_session,
):
    tenant, token = await create_admin(
        db_session,
        permissions=["users:create"],
    )

    response = await api_client.post(
        BASE_URL,
        headers={"Authorization": f"Bearer {token}"},
        json={
            "email": "new@example.com",
            "full_name": "New User",
            "password": "StrongPassword@123",
        },
    )

    assert response.status_code == 201

    data = response.json()

    assert data["email"] == "new@example.com"
    assert data["tenant_id"] == str(tenant.id)
    assert data["is_active"] is True
    assert "hashed_password" not in data
    assert "password" not in data


@pytest.mark.asyncio
async def test_duplicate_user_returns_409(
    api_client,
    db_session,
):
    _, token = await create_admin(
        db_session,
        permissions=["users:create"],
    )

    headers = {"Authorization": f"Bearer {token}"}

    payload = {
        "email": "duplicate@example.com",
        "full_name": "Duplicate User",
        "password": "StrongPassword@123",
    }

    first_response = await api_client.post(
        BASE_URL,
        headers=headers,
        json=payload,
    )

    second_response = await api_client.post(
        BASE_URL,
        headers=headers,
        json=payload,
    )

    assert first_response.status_code == 201
    assert second_response.status_code == 409


@pytest.mark.asyncio
async def test_client_cannot_choose_another_tenant(
    api_client,
    db_session,
):
    tenant_one, token = await create_admin(
        db_session,
        permissions=["users:create"],
    )

    tenant_two = Tenant(
        name="Another Organization",
        slug="another-organization",
        is_active=True,
    )
    db_session.add(tenant_two)
    await db_session.commit()

    response = await api_client.post(
        BASE_URL,
        headers={"Authorization": f"Bearer {token}"},
        json={
            "tenant_id": str(tenant_two.id),
            "email": "new@example.com",
            "full_name": "New User",
            "password": "StrongPassword@123",
        },
    )

    assert response.status_code == 422
