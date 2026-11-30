
import pytest
import pytest_asyncio

from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.main import app
from app.api.dependencies import get_db
from app.core.password import hash_password
from app.models.tenant import Tenant
from app.models.user import User
from app.models.role import Role
from app.models.user_role import UserRole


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


async def create_test_user(
    db_session,
    *,
    user_active=True,
    tenant_active=True,
    permissions=None,
):
    tenant = Tenant(
        name="Enterprise Test",
        slug="enterprise-test",
        is_active=tenant_active,
    )

    db_session.add(tenant)
    await db_session.flush()

    user = User(
        tenant_id=tenant.id,
        email="admin@example.com",
        full_name="Admin User",
        hashed_password=hash_password("StrongPassword@123"),
        is_active=user_active,
    )

    db_session.add(user)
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
                user_id=user.id,
                role_id=role.id,
            )
        )

    await db_session.commit()

    return tenant, user


@pytest.mark.asyncio
async def test_login_success_and_access_protected_route(
    api_client,
    db_session,
):
    tenant, user = await create_test_user(
        db_session,
        permissions=["documents:read"],
    )

    response = await api_client.post(
        "/api/v1/auth/login",
        json={
            "tenant_id": str(tenant.id),
            "email": user.email,
            "password": "StrongPassword@123",
        },
    )

    assert response.status_code == 200

    token_data = response.json()

    assert token_data["access_token"]
    assert token_data["token_type"] == "bearer"

    # Use the login-generated JWT on the protected endpoint.
    protected_response = await api_client.get(
        "/api/v1/protected/documents",
        headers={
            "Authorization": f"Bearer {token_data['access_token']}"
        },
    )

    assert protected_response.status_code == 200
    assert protected_response.json()["status"] == "authorized"


@pytest.mark.asyncio
async def test_login_wrong_password(api_client, db_session):
    tenant, user = await create_test_user(db_session)

    response = await api_client.post(
        "/api/v1/auth/login",
        json={
            "tenant_id": str(tenant.id),
            "email": user.email,
            "password": "WrongPassword@123",
        },
    )

    assert response.status_code == 401
    assert response.json()["detail"] == (
        "Invalid email, password, or organization"
    )


@pytest.mark.asyncio
async def test_inactive_user_cannot_login(api_client, db_session):
    tenant, user = await create_test_user(
        db_session,
        user_active=False,
    )

    response = await api_client.post(
        "/api/v1/auth/login",
        json={
            "tenant_id": str(tenant.id),
            "email": user.email,
            "password": "StrongPassword@123",
        },
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_inactive_tenant_cannot_login(api_client, db_session):
    tenant, user = await create_test_user(
        db_session,
        tenant_active=False,
    )

    response = await api_client.post(
        "/api/v1/auth/login",
        json={
            "tenant_id": str(tenant.id),
            "email": user.email,
            "password": "StrongPassword@123",
        },
    )

    assert response.status_code == 401
