
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.main import app
from app.api.dependencies import get_db
from app.core.security import create_access_token
from app.models.tenant import Tenant
from app.models.user import User
from app.models.role import Role
from app.models.user_role import UserRole


BASE_URL = "/api/v1/protected/documents"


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


async def create_user_and_token(
    db_session: AsyncSession,
    permissions: list[str] | None = None,
):
    tenant = Tenant(
        name="Test Organization",
        slug="test-organization",
    )

    db_session.add(tenant)
    await db_session.flush()

    user = User(
        tenant_id=tenant.id,
        email="test@example.com",
        full_name="Test User",
        is_active=True,
    )

    db_session.add(user)
    await db_session.flush()

    if permissions is not None:
        role = Role(
            tenant_id=tenant.id,
            name="Test Role",
            description="Role for API testing",
            permissions=permissions,
            is_active=True,
        )

        db_session.add(role)
        await db_session.flush()

        user_role = UserRole(
            tenant_id=tenant.id,
            user_id=user.id,
            role_id=role.id,
        )

        db_session.add(user_role)
        await db_session.flush()

    token = create_access_token(
        user_id=user.id,
        tenant_id=tenant.id,
    )

    return token


@pytest.mark.asyncio
async def test_protected_route_without_token(api_client):
    response = await api_client.get(BASE_URL)

    assert response.status_code == 401
    assert response.json()["detail"] == "Authentication required"


@pytest.mark.asyncio
async def test_protected_route_with_invalid_token(api_client):
    response = await api_client.get(
        BASE_URL,
        headers={"Authorization": "Bearer invalid.token.value"},
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_protected_route_without_permission(
    api_client,
    db_session,
):
    token = await create_user_and_token(
        db_session,
        permissions=["documents:write"],
    )

    response = await api_client.get(
        BASE_URL,
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "Insufficient permissions"


@pytest.mark.asyncio
async def test_protected_route_with_permission(
    api_client,
    db_session,
):
    token = await create_user_and_token(
        db_session,
        permissions=["documents:read"],
    )

    response = await api_client.get(
        BASE_URL,
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "authorized"
