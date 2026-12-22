
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest
import pytest_asyncio
from app.models.outbox_event import OutboxEvent
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.main import app
from app.api.dependencies import get_db
from app.core.password import hash_password
from app.core.security import create_access_token
from app.models.tenant import Tenant
from app.models.user import User
from app.models.role import Role
from app.models.user_role import UserRole
from app.models.document import Document
from app.services import document_management
from app.storage.local_storage import LocalStorage


BASE_URL = "/api/v1/documents"


# ---------------------------------------------------------
# API CLIENT FIXTURE
# ---------------------------------------------------------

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


# ---------------------------------------------------------
# TEST DATA HELPERS
# ---------------------------------------------------------

async def create_admin(db_session, permissions=None, suffix=""):
    tenant = Tenant(
        name=f"Document Test Organization{suffix}",
        slug=f"document-test-organization{suffix}",
        is_active=True,
    )

    db_session.add(tenant)
    await db_session.flush()

    admin = User(
        tenant_id=tenant.id,
        email=f"document-admin{suffix}@example.com",
        full_name="Document Administrator",
        hashed_password=hash_password("AdminPassword@123"),
        is_active=True,
    )

    db_session.add(admin)
    await db_session.flush()

    if permissions is not None:
        role = Role(
            tenant_id=tenant.id,
            name=f"document-admin{suffix}",
            description="Document test administrator",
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

    return tenant, admin, token


async def create_test_documents(
    db_session,
    tenant,
    admin,
    count=3,
):
    now = datetime.now(timezone.utc)

    documents = []

    for i in range(count):
        document = Document(
            id=uuid4(),
            tenant_id=tenant.id,
            uploaded_by=admin.id,
            filename=f"report-{i}.pdf",
            storage_key=f"{tenant.id}/{uuid4().hex}.blob",
            storage_provider="local",
            content_type="application/pdf",
            file_size=100,
            checksum="a" * 64,
            status="uploaded",
            document_metadata={},
            created_at=now - timedelta(minutes=i),
            updated_at=now - timedelta(minutes=i),
        )

        db_session.add(document)
        documents.append(document)

    await db_session.commit()

    return documents


# ---------------------------------------------------------
# DOCUMENT UPLOAD API TESTS
# ---------------------------------------------------------

@pytest.mark.asyncio
async def test_upload_document_without_token(api_client):
    response = await api_client.post(
        BASE_URL,
        files={
            "file": (
                "report.pdf",
                b"test document",
                "application/pdf",
            )
        },
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_upload_document_without_permission(
    api_client,
    db_session,
):
    _, _, token = await create_admin(
        db_session,
        permissions=["documents:read"],
    )

    response = await api_client.post(
        BASE_URL,
        headers={"Authorization": f"Bearer {token}"},
        files={
            "file": (
                "report.pdf",
                b"test document",
                "application/pdf",
            )
        },
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_upload_document_success(
    api_client,
    db_session,
    tmp_path,
    monkeypatch,
):
    tenant, admin, token = await create_admin(
        db_session,
        permissions=["documents:write"],
    )

    monkeypatch.setattr(
        document_management,
        "LocalStorage",
        lambda: LocalStorage(str(tmp_path)),
    )

    content = b"%PDF-1.4 EnterpriseIQ test document"

    response = await api_client.post(
        BASE_URL,
        headers={"Authorization": f"Bearer {token}"},
        files={
            "file": (
                "report.pdf",
                content,
                "application/pdf",
            )
        },
    )

    assert response.status_code == 201

    data = response.json()

    assert data["filename"] == "report.pdf"
    assert data["content_type"] == "application/pdf"
    assert data["file_size"] == len(content)
    assert data["status"] == "uploaded"
    assert data["id"] is not None
    assert data["checksum"] is not None

    # Internal fields must not be exposed.
    assert "storage_key" not in data
    assert "tenant_id" not in data
    assert "uploaded_by" not in data

    # Confirm that the file was stored under this tenant.
    tenant_files = list(
        (tmp_path / str(tenant.id)).glob("*.blob")
    )

    assert len(tenant_files) == 1
    assert tenant_files[0].read_bytes() == content


@pytest.mark.asyncio
async def test_upload_document_unsupported_extension(
    api_client,
    db_session,
):
    _, _, token = await create_admin(
        db_session,
        permissions=["documents:write"],
    )

    response = await api_client.post(
        BASE_URL,
        headers={"Authorization": f"Bearer {token}"},
        files={
            "file": (
                "malware.exe",
                b"test content",
                "application/octet-stream",
            )
        },
    )

    assert response.status_code == 415


@pytest.mark.asyncio
async def test_upload_document_invalid_content_type(
    api_client,
    db_session,
):
    _, _, token = await create_admin(
        db_session,
        permissions=["documents:write"],
    )

    response = await api_client.post(
        BASE_URL,
        headers={"Authorization": f"Bearer {token}"},
        files={
            "file": (
                "report.pdf",
                b"test content",
                "text/plain",
            )
        },
    )

    assert response.status_code == 415


@pytest.mark.asyncio
async def test_upload_document_empty_file(
    api_client,
    db_session,
    tmp_path,
    monkeypatch,
):
    _, _, token = await create_admin(
        db_session,
        permissions=["documents:write"],
    )

    monkeypatch.setattr(
        document_management,
        "LocalStorage",
        lambda: LocalStorage(str(tmp_path)),
    )

    response = await api_client.post(
        BASE_URL,
        headers={"Authorization": f"Bearer {token}"},
        files={
            "file": (
                "empty.pdf",
                b"",
                "application/pdf",
            )
        },
    )

    assert response.status_code == 422

    remaining_files = list(tmp_path.rglob("*.blob"))
    assert remaining_files == []


@pytest.mark.asyncio
async def test_upload_document_exceeds_maximum_size(
    api_client,
    db_session,
    tmp_path,
    monkeypatch,
):
    _, _, token = await create_admin(
        db_session,
        permissions=["documents:write"],
    )

    monkeypatch.setattr(
        document_management,
        "LocalStorage",
        lambda: LocalStorage(str(tmp_path)),
    )

    content = b"A" * (10 * 1024 * 1024 + 1)

    response = await api_client.post(
        BASE_URL,
        headers={"Authorization": f"Bearer {token}"},
        files={
            "file": (
                "large.pdf",
                content,
                "application/pdf",
            )
        },
    )

    assert response.status_code == 413

    remaining_files = list(tmp_path.rglob("*.blob"))
    assert remaining_files == []


# ---------------------------------------------------------
# DOCUMENT LIST API TESTS
# ---------------------------------------------------------

@pytest.mark.asyncio
async def test_list_documents_without_token(api_client):
    response = await api_client.get(BASE_URL)

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_list_documents_without_permission(
    api_client,
    db_session,
):
    _, _, token = await create_admin(
        db_session,
        permissions=["documents:write"],
    )

    response = await api_client.get(
        BASE_URL,
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_list_documents_success_with_pagination(
    api_client,
    db_session,
):
    tenant, admin, token = await create_admin(
        db_session,
        permissions=["documents:read"],
    )

    await create_test_documents(
        db_session,
        tenant,
        admin,
        count=3,
    )

    headers = {"Authorization": f"Bearer {token}"}

    response = await api_client.get(
        BASE_URL,
        headers=headers,
        params={"skip": 0, "limit": 2},
    )

    assert response.status_code == 200

    data = response.json()

    assert len(data) == 2
    assert data[0]["filename"] == "report-0.pdf"
    assert data[1]["filename"] == "report-1.pdf"

    # Fetch the remaining document.
    response = await api_client.get(
        BASE_URL,
        headers=headers,
        params={"skip": 2, "limit": 2},
    )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["filename"] == "report-2.pdf"


# ---------------------------------------------------------
# SINGLE DOCUMENT RETRIEVAL API TESTS
# ---------------------------------------------------------

@pytest.mark.asyncio
async def test_get_document_success(
    api_client,
    db_session,
):
    tenant, admin, token = await create_admin(
        db_session,
        permissions=["documents:read"],
    )

    documents = await create_test_documents(
        db_session,
        tenant,
        admin,
        count=1,
    )

    response = await api_client.get(
        f"{BASE_URL}/{documents[0].id}",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["filename"] == "report-0.pdf"
    assert response.json()["id"] == str(documents[0].id)


@pytest.mark.asyncio
async def test_get_nonexistent_document(
    api_client,
    db_session,
):
    _, _, token = await create_admin(
        db_session,
        permissions=["documents:read"],
    )

    response = await api_client.get(
        f"{BASE_URL}/{uuid4()}",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_get_document_from_another_tenant(
    api_client,
    db_session,
):
    tenant_a, admin_a, _ = await create_admin(
        db_session,
        permissions=["documents:read"],
        suffix="-a",
    )

    _, _, token_b = await create_admin(
        db_session,
        permissions=["documents:read"],
        suffix="-b",
    )

    documents = await create_test_documents(
        db_session,
        tenant_a,
        admin_a,
        count=1,
    )

    response = await api_client.get(
        f"{BASE_URL}/{documents[0].id}",
        headers={"Authorization": f"Bearer {token_b}"},
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_get_document_without_permission(
    api_client,
    db_session,
):
    _, _, token = await create_admin(
        db_session,
        permissions=["documents:write"],
    )

    response = await api_client.get(
        f"{BASE_URL}/{uuid4()}",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403
@pytest.mark.asyncio
async def test_queue_failed_document_success(
    api_client,
    db_session,
):
    tenant, admin, token = await create_admin(
        db_session,
        permissions=["documents:write", "documents:read"],
        suffix="-failed-requeue",
    )

    documents = await create_test_documents(
        db_session,
        tenant,
        admin,
        count=1,
    )

    document = documents[0]
    document.status = "failed"
    await db_session.commit()

    response = await api_client.post(
        f"{BASE_URL}/{document.id}/queue",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 202

    response_data = response.json()

    assert response_data["document_id"] == str(document.id)
    assert response_data["status"] == "queued"

    await db_session.refresh(document)
    assert document.status == "queued"

    result = await db_session.execute(
        select(OutboxEvent).where(
            OutboxEvent.tenant_id == tenant.id,
            OutboxEvent.document_id == document.id,
        )
    )

    event = result.scalar_one()

    assert event.event_type == "document.process"
    assert event.status == "pending"