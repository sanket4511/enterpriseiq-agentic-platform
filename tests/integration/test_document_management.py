
from datetime import datetime, timedelta, timezone

import pytest

from app.models.document import Document
from app.models.tenant import Tenant
from app.models.user import User
from app.services.document_management import (
    get_document,
    list_documents,
)


async def create_tenant(db_session, name, slug):
    tenant = Tenant(
        name=name,
        slug=slug,
        is_active=True,
    )
    db_session.add(tenant)
    await db_session.flush()
    return tenant


async def create_uploader(db_session, tenant, email):
    user = User(
        tenant_id=tenant.id,
        email=email,
        full_name="Test Uploader",
        is_active=True,
    )
    db_session.add(user)
    await db_session.flush()
    return user


async def create_document(
    db_session,
    tenant,
    uploader,
    filename,
    created_at=None,
):
    document = Document(
        tenant_id=tenant.id,
        uploaded_by=uploader.id,
        filename=filename,
        storage_key=f"{tenant.id}/{filename}.blob",
        storage_provider="local",
        content_type="application/pdf",
        file_size=1024,
        checksum="a" * 64,
        status="uploaded",
        created_at=created_at or datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    db_session.add(document)
    await db_session.flush()
    return document


@pytest.mark.asyncio
async def test_list_documents_is_tenant_scoped(db_session):
    tenant_one = await create_tenant(
        db_session, "Organization One", "document-org-one"
    )
    tenant_two = await create_tenant(
        db_session, "Organization Two", "document-org-two"
    )

    uploader_one = await create_uploader(
        db_session, tenant_one, "uploader1@example.com"
    )
    uploader_two = await create_uploader(
        db_session, tenant_two, "uploader2@example.com"
    )

    document_one = await create_document(
        db_session, tenant_one, uploader_one, "report-one.pdf"
    )
    document_two = await create_document(
        db_session, tenant_two, uploader_two, "report-two.pdf"
    )

    documents = await list_documents(
        db_session,
        tenant_id=tenant_one.id,
    )

    assert len(documents) == 1
    assert documents[0].id == document_one.id
    assert all(doc.tenant_id == tenant_one.id for doc in documents)
    assert document_two.id not in [doc.id for doc in documents]


@pytest.mark.asyncio
async def test_get_document_success(db_session):
    tenant = await create_tenant(
        db_session, "Organization One", "document-get-org"
    )
    uploader = await create_uploader(
        db_session, tenant, "document-get@example.com"
    )

    document = await create_document(
        db_session, tenant, uploader, "annual-report.pdf"
    )

    result = await get_document(
        db_session,
        tenant_id=tenant.id,
        document_id=document.id,
    )

    assert result is not None
    assert result.id == document.id
    assert result.filename == "annual-report.pdf"
    assert result.tenant_id == tenant.id


@pytest.mark.asyncio
async def test_get_document_prevents_cross_tenant_access(db_session):
    tenant_one = await create_tenant(
        db_session, "Organization One", "document-access-one"
    )
    tenant_two = await create_tenant(
        db_session, "Organization Two", "document-access-two"
    )

    uploader_two = await create_uploader(
        db_session, tenant_two, "foreign-uploader@example.com"
    )

    foreign_document = await create_document(
        db_session,
        tenant_two,
        uploader_two,
        "confidential.pdf",
    )

    result = await get_document(
        db_session,
        tenant_id=tenant_one.id,
        document_id=foreign_document.id,
    )

    assert result is None


@pytest.mark.asyncio
async def test_list_documents_pagination(db_session):
    tenant = await create_tenant(
        db_session, "Pagination Organization", "document-pagination"
    )
    uploader = await create_uploader(
        db_session, tenant, "pagination@example.com"
    )

    now = datetime.now(timezone.utc)

    first = await create_document(
        db_session,
        tenant,
        uploader,
        "first.pdf",
        now - timedelta(minutes=2),
    )
    second = await create_document(
        db_session,
        tenant,
        uploader,
        "second.pdf",
        now - timedelta(minutes=1),
    )
    third = await create_document(
        db_session,
        tenant,
        uploader,
        "third.pdf",
        now,
    )

    page_one = await list_documents(
        db_session,
        tenant_id=tenant.id,
        skip=0,
        limit=2,
    )

    page_two = await list_documents(
        db_session,
        tenant_id=tenant.id,
        skip=2,
        limit=2,
    )

    assert [doc.id for doc in page_one] == [
        third.id,
        second.id,
    ]
    assert [doc.id for doc in page_two] == [first.id]


@pytest.mark.asyncio
async def test_list_documents_rejects_negative_skip(db_session):
    with pytest.raises(ValueError, match="skip cannot be negative"):
        await list_documents(
            db_session,
            tenant_id=__import__("uuid").uuid4(),
            skip=-1,
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("limit", [0, -1, 101])
async def test_list_documents_rejects_invalid_limit(db_session, limit):
    with pytest.raises(
        ValueError,
        match="limit must be between 1 and 100",
    ):
        await list_documents(
            db_session,
            tenant_id=__import__("uuid").uuid4(),
            limit=limit,
        )
