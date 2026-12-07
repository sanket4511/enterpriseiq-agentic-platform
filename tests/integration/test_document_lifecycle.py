
import pytest

from app.models.document import Document
from app.models.tenant import Tenant
from app.models.user import User

from app.services.document_management import (
    transition_document_status,
    InvalidDocumentStatusTransition,
    DocumentNotFoundError,
)


async def create_lifecycle_document(db_session, slug):
    tenant = Tenant(
        name="Lifecycle Organization",
        slug=slug,
        is_active=True,
    )
    db_session.add(tenant)
    await db_session.flush()

    uploader = User(
        tenant_id=tenant.id,
        email=f"{slug}@example.com",
        full_name="Lifecycle Tester",
        is_active=True,
    )
    db_session.add(uploader)
    await db_session.flush()

    document = Document(
        tenant_id=tenant.id,
        uploaded_by=uploader.id,
        filename="lifecycle-test.pdf",
        storage_key=f"{tenant.id}/lifecycle-test.blob",
        storage_provider="local",
        content_type="application/pdf",
        file_size=1024,
        checksum="c" * 64,
        status="uploaded",
    )

    db_session.add(document)
    await db_session.flush()

    return tenant, document


@pytest.mark.asyncio
async def test_valid_document_lifecycle(db_session):
    tenant, document = await create_lifecycle_document(
        db_session,
        "lifecycle-valid",
    )

    transitions = [
        ("uploaded", "queued"),
        ("queued", "processing"),
        ("processing", "indexed"),
        ("indexed", "archived"),
    ]

    for expected, new in transitions:
        document = await transition_document_status(
            db_session,
            tenant.id,
            document.id,
            expected,
            new,
        )

        assert document.status == new

    await db_session.commit()


@pytest.mark.asyncio
async def test_failed_document_can_be_retried(db_session):
    tenant, document = await create_lifecycle_document(
        db_session,
        "lifecycle-retry",
    )

    await transition_document_status(
        db_session, tenant.id, document.id, "uploaded", "queued"
    )

    await transition_document_status(
        db_session, tenant.id, document.id, "queued", "processing"
    )

    await transition_document_status(
        db_session, tenant.id, document.id, "processing", "failed"
    )

    document = await transition_document_status(
        db_session, tenant.id, document.id, "failed", "queued"
    )

    assert document.status == "queued"


@pytest.mark.asyncio
async def test_invalid_document_transition_rejected(db_session):
    tenant, document = await create_lifecycle_document(
        db_session,
        "lifecycle-invalid",
    )

    with pytest.raises(InvalidDocumentStatusTransition):
        await transition_document_status(
            db_session,
            tenant.id,
            document.id,
            "uploaded",
            "indexed",
        )



@pytest.mark.asyncio
async def test_stale_document_status_rejected(db_session):
    tenant, document = await create_lifecycle_document(
        db_session,
        "lifecycle-stale",
    )

    # First transition succeeds.
    await transition_document_status(
        db_session,
        tenant.id,
        document.id,
        "uploaded",
        "queued",
    )

    # This transition is valid in the lifecycle definition,
    # but the expected current status is stale.
    with pytest.raises(
        InvalidDocumentStatusTransition,
        match="currently queued",
    ):
        await transition_document_status(
            db_session,
            tenant.id,
            document.id,
            "failed",
            "queued",
        )



@pytest.mark.asyncio
async def test_document_not_found(db_session):
    tenant, _ = await create_lifecycle_document(
        db_session,
        "lifecycle-not-found",
    )

    from uuid import uuid4

    with pytest.raises(DocumentNotFoundError):
        await transition_document_status(
            db_session,
            tenant.id,
            uuid4(),
            "uploaded",
            "queued",
        )


@pytest.mark.asyncio
async def test_cross_tenant_document_transition_rejected(db_session):
    tenant_one, _ = await create_lifecycle_document(
        db_session,
        "lifecycle-tenant-one",
    )

    tenant_two, document_two = await create_lifecycle_document(
        db_session,
        "lifecycle-tenant-two",
    )

    with pytest.raises(DocumentNotFoundError):
        await transition_document_status(
            db_session,
            tenant_one.id,
            document_two.id,
            "uploaded",
            "queued",
        )
