import pytest

from app.models.document import Document
from app.services.document_management import (
    claim_document_for_processing,
    InvalidDocumentStatusTransition,
    DocumentNotFoundError,
)
from app.services.document_management import (
    claim_document_for_processing,
    renew_document_processing_lease,
    reclaim_expired_document,
    release_document_for_retry,
    transition_document_status,
    InvalidDocumentStatusTransition,
    DocumentNotFoundError,
)
from tests.integration.test_document_processor import create_processor_document


@pytest.mark.asyncio
async def test_claim_document_success(db_session):
    tenant_id, document_id = await create_processor_document(
        db_session,
        "claim-success",
    )

    document = await claim_document_for_processing(
        db=db_session,
        tenant_id=tenant_id,
        document_id=document_id,
        worker_id="worker-01",
    )
    

    await db_session.commit()

    assert document.status == "processing"
    assert document.processing_worker_id == "worker-01"
    assert document.processing_started_at is not None


@pytest.mark.asyncio
async def test_second_worker_cannot_claim_same_document(db_session):
    tenant_id, document_id = await create_processor_document(
        db_session,
        "claim-concurrency",
    )

    await claim_document_for_processing(
        db=db_session,
        tenant_id=tenant_id,
        document_id=document_id,
        worker_id="worker-01",
    )

    await db_session.commit()

    with pytest.raises(InvalidDocumentStatusTransition):
        await claim_document_for_processing(
            db=db_session,
            tenant_id=tenant_id,
            document_id=document_id,
            worker_id="worker-02",
        )


@pytest.mark.asyncio
async def test_claim_missing_document(db_session):
    from uuid import uuid4

    tenant_id, _ = await create_processor_document(
        db_session,
        "claim-missing",
    )

    with pytest.raises(DocumentNotFoundError):
        await claim_document_for_processing(
            db=db_session,
            tenant_id=tenant_id,
            document_id=uuid4(),
            worker_id="worker-01",
        )
        
@pytest.mark.asyncio
async def test_lease_renewal_by_owner(db_session):
    tenant_id, document_id = await create_processor_document(
        db_session,
        "lease-renewal-success",
    )

    await claim_document_for_processing(
        db_session,
        tenant_id,
        document_id,
        "worker-01",
    )
    await db_session.commit()

    renewed = await renew_document_processing_lease(
        db_session,
        tenant_id,
        document_id,
        "worker-01",
    )

    await db_session.commit()

    assert renewed is True
@pytest.mark.asyncio
async def test_lease_cannot_be_renewed_by_another_worker(db_session):
    tenant_id, document_id = await create_processor_document(
        db_session,
        "lease-wrong-worker",
    )

    await claim_document_for_processing(
        db_session,
        tenant_id,
        document_id,
        "worker-01",
    )
    await db_session.commit()

    renewed = await renew_document_processing_lease(
        db_session,
        tenant_id,
        document_id,
        "worker-02",
    )

    assert renewed is False

@pytest.mark.asyncio
async def test_expired_lease_cannot_be_renewed(db_session):
    from sqlalchemy import update, func, text

    tenant_id, document_id = await create_processor_document(
        db_session,
        "lease-expired",
    )

    await claim_document_for_processing(
        db_session,
        tenant_id,
        document_id,
        "worker-01",
    )

    await db_session.execute(
        update(Document)
        .where(Document.id == document_id)
        .values(processing_heartbeat_at=(
        func.now() - text("INTERVAL '10 minutes'")
    )
)
        )
    
    await db_session.commit()

    renewed = await renew_document_processing_lease(
        db_session,
        tenant_id,
        document_id,
        "worker-01",
    )

    assert renewed is False
@pytest.mark.asyncio
async def test_reclaim_expired_document(db_session):
    from sqlalchemy import update, func, text

    tenant_id, document_id = await create_processor_document(
        db_session,
        "reclaim-expired",
    )

    claimed_document = await claim_document_for_processing(
        db_session, tenant_id, document_id, "worker-01"
    )
    original_started_at = claimed_document.processing_started_at

    await db_session.execute(
        update(Document)
        .where(Document.id == document_id)
        .values(
        processing_heartbeat_at=(
        func.now() - text("INTERVAL '10 minutes'")
    )
    )
    )
    await db_session.commit()

    document = await reclaim_expired_document(
        db_session, tenant_id, document_id, "worker-02"
    )
    await db_session.commit()

    assert document.status == "processing"
    assert document.processing_worker_id == "worker-02"
    assert document.processing_started_at is not None
    assert document.processing_heartbeat_at is not None
    assert document.processing_worker_id == "worker-02"
    assert document.status == "processing"
@pytest.mark.asyncio
async def test_cannot_reclaim_active_lease(db_session):
    tenant_id, document_id = await create_processor_document(
        db_session,
        "reclaim-active",
    )

    await claim_document_for_processing(
        db_session, tenant_id, document_id, "worker-01"
    )
    await db_session.commit()

    with pytest.raises(InvalidDocumentStatusTransition):
        await reclaim_expired_document(
            db_session, tenant_id, document_id, "worker-02"
        )
@pytest.mark.asyncio
async def test_cannot_reclaim_indexed_document(db_session):
    from app.services.document_management import transition_document_status

    tenant_id, document_id = await create_processor_document(
        db_session,
        "reclaim-indexed",
    )

    await claim_document_for_processing(
        db_session, tenant_id, document_id, "worker-01"
    )

    await transition_document_status(
        db_session,
        tenant_id,
        document_id,
        "processing",
        "indexed",
    )
    await db_session.commit()

    with pytest.raises(InvalidDocumentStatusTransition):
        await reclaim_expired_document(
            db_session, tenant_id, document_id, "worker-02"
        )

@pytest.mark.asyncio
async def test_release_document_for_retry_success(db_session):
    tenant_id, document_id = await create_processor_document(
        db_session,
        "retry-release-success",
    )

    await claim_document_for_processing(
        db_session,
        tenant_id,
        document_id,
        "worker-01",
    )
    await db_session.commit()

    document = await release_document_for_retry(
        db_session,
        tenant_id,
        document_id,
        "worker-01",
    )
    await db_session.commit()

    assert document.status == "queued"
    assert document.processing_worker_id is None
    assert document.processing_started_at is None
    assert document.processing_heartbeat_at is None


@pytest.mark.asyncio
async def test_release_document_for_retry_rejects_wrong_worker(db_session):
    tenant_id, document_id = await create_processor_document(
        db_session,
        "retry-release-wrong-worker",
    )

    await claim_document_for_processing(
        db_session,
        tenant_id,
        document_id,
        "worker-01",
    )
    await db_session.commit()

    with pytest.raises(InvalidDocumentStatusTransition):
        await release_document_for_retry(
            db_session,
            tenant_id,
            document_id,
            "worker-02",
        )


@pytest.mark.asyncio
async def test_release_document_for_retry_rejects_expired_lease(db_session):
    from sqlalchemy import update, func, text

    tenant_id, document_id = await create_processor_document(
        db_session,
        "retry-release-expired",
    )

    await claim_document_for_processing(
        db_session,
        tenant_id,
        document_id,
        "worker-01",
    )

    await db_session.execute(
        update(Document)
        .where(Document.id == document_id)
        .values(
            processing_heartbeat_at=(
                func.now() - text("INTERVAL '10 minutes'")
            )
        )
    )
    await db_session.commit()

    with pytest.raises(InvalidDocumentStatusTransition):
        await release_document_for_retry(
            db_session,
            tenant_id,
            document_id,
            "worker-01",
        )


