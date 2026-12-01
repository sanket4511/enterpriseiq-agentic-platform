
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


BASE_URL = "/api/v1/roles"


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


async def create_admin(db_session, permissions=None):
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
            name="admin",
            description="Test administrator",
            permissions=permissions,
            is_active=True,
        )

        db_session.add(role)
        await db_session.flush()

        assignment = UserRole(
            tenant_id=tenant.id,
            user_id=admin.id,
            role_id=role.id,
        )

        db_session.add(assignment)

    await db_session.commit()

    token = create_access_token(
        user_id=admin.id,
        tenant_id=tenant.id,
    )

    return tenant, token


@pytest.mark.asyncio
async def test_create_role_without_token(api_client):
    response = await api_client.post(
        BASE_URL,
        json={
            "name": "analyst",
            "description": "Business analyst",
            "permissions": ["documents:read"],
        },
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_create_role_without_permission(
    api_client,
    db_session,
):
    _, token = await create_admin(
        db_session,
        permissions=["documents:read"],
    )

    response = await api_client.post(
        BASE_URL,
        headers={"Authorization": f"Bearer {token}"},
        json={
            "name": "analyst",
            "description": "Business analyst",
            "permissions": ["documents:read"],
        },
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_create_role_success(
    api_client,
    db_session,
):
    tenant, token = await create_admin(
        db_session,
        permissions=["roles:create"],
    )

    response = await api_client.post(
        BASE_URL,
        headers={"Authorization": f"Bearer {token}"},
        json={
            "name": "Analyst",
            "description": "Business analyst",
            "permissions": [
                "documents:read",
                "reports:create",
            ],
        },
    )

    assert response.status_code == 201

    data = response.json()

    assert data["name"] == "analyst"
    assert data["tenant_id"] == str(tenant.id)
    assert data["description"] == "Business analyst"
    assert data["permissions"] == [
        "documents:read",
        "reports:create",
    ]


@pytest.mark.asyncio
async def test_duplicate_role_returns_409(
    api_client,
    db_session,
):
    _, token = await create_admin(
        db_session,
        permissions=["roles:create"],
    )

    headers = {"Authorization": f"Bearer {token}"}

    payload = {
        "name": "analyst",
        "description": "Business analyst",
        "permissions": ["documents:read"],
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
async def test_restricted_permission_grant_returns_403(
    api_client,
    db_session,
):
    _, token = await create_admin(
        db_session,
        permissions=["roles:create"],
    )

    response = await api_client.post(
        BASE_URL,
        headers={"Authorization": f"Bearer {token}"},
        json={
            "name": "user-manager",
            "description": "User manager",
            "permissions": ["users:create"],
        },
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_list_roles_without_permission(
    api_client,
    db_session,
):
    _, token = await create_admin(
        db_session,
        permissions=["documents:read"],
    )

    response = await api_client.get(
        BASE_URL,
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_list_roles_success(
    api_client,
    db_session,
):
    tenant, token = await create_admin(
        db_session,
        permissions=["roles:read"],
    )

    another_tenant = Tenant(
        name="Another Organization",
        slug="another-organization",
        is_active=True,
    )

    db_session.add(another_tenant)
    await db_session.flush()

    foreign_role = Role(
        tenant_id=another_tenant.id,
        name="foreign-analyst",
        permissions=["documents:read"],
        is_active=True,
    )

    db_session.add(foreign_role)
    await db_session.commit()

    response = await api_client.get(
        BASE_URL,
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200

    data = response.json()

    assert len(data) == 1
    assert all(
        role["tenant_id"] == str(tenant.id)
        for role in data
    )
    assert foreign_role.name not in [
        role["name"] for role in data
    ]


@pytest.mark.asyncio
async def test_assign_role_without_permission(
    api_client,
    db_session,
):
    tenant, token = await create_admin(
        db_session,
        permissions=["documents:read"],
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
    await db_session.commit()

    response = await api_client.post(
        f"/api/v1/users/{user.id}/roles/{role.id}",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_assign_role_success(
    api_client,
    db_session,
):
    tenant, token = await create_admin(
        db_session,
        permissions=["roles:assign"],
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
    await db_session.commit()

    response = await api_client.post(
        f"/api/v1/users/{user.id}/roles/{role.id}",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 201

    data = response.json()

    assert data["tenant_id"] == str(tenant.id)
    assert data["user_id"] == str(user.id)
    assert data["role_id"] == str(role.id)


@pytest.mark.asyncio
async def test_duplicate_role_assignment_returns_409(
    api_client,
    db_session,
):
    tenant, token = await create_admin(
        db_session,
        permissions=["roles:assign"],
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
    await db_session.commit()

    headers = {"Authorization": f"Bearer {token}"}

    url = f"/api/v1/users/{user.id}/roles/{role.id}"

    first_response = await api_client.post(
        url,
        headers=headers,
    )

    second_response = await api_client.post(
        url,
        headers=headers,
    )

    assert first_response.status_code == 201
    assert second_response.status_code == 409
