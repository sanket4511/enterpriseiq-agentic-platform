
from datetime import datetime, timezone
import asyncio 
from sqlalchemy.ext.asyncio import async_sessionmaker
import pytest
from sqlalchemy import select, func

from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.tenant import Tenant
from app.models.user import User

from app.services.document_management import (
    InvalidDocumentStatusTransition,
    DocumentNotFoundError,
)
from app.services.document_processor import (
    DocumentProcessingError,
    process_document,
)


async def create_processor_document(
    db_session,
    slug,
    status="queued",
):
    tenant = Tenant(
        name="Processor Test Organization",
        slug=slug,
        is_active=True,
    )
    db_session.add(tenant)
    await db_session.flush()

    uploader = User(
        tenant_id=tenant.id,
        email=f"{slug}@example.com",
        full_name="Processor Test User",
        is_active=True,
    )
    db_session.add(uploader)
    await db_session.flush()

    document = Document(
        tenant_id=tenant.id,
        uploaded_by=uploader.id,
        filename="processor-test.txt",
        storage_key=f"{tenant.id}/processor-test.blob",
        storage_provider="local",
        content_type="text/plain",
        file_size=1024,
        checksum="d" * 64,
        status=status,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )

    db_session.add(document)
    await db_session.flush()

    return tenant.id, document.id


@pytest.mark.asyncio
async def test_process_document_success(db_session, tmp_path, monkeypatch):
    tenant_id, document_id = await create_processor_document(
        db_session,
        "processor-success",
    )

    file_path = tmp_path / "processor-test.txt"
    file_path.write_text(
        (
            "EnterpriseIQ is an enterprise AI research platform. "
            "It extracts documents, creates chunks, and stores "
            "information for retrieval augmented generation."
        ),
        encoding="utf-8",
    )

    from app.services import document_processor

    monkeypatch.setattr(
        document_processor.LocalStorage,
        "resolve_path",
        lambda self, storage_key: file_path,
    )

    result = await process_document(
        db=db_session,
        tenant_id=tenant_id,
        document_id=document_id,
    )

    assert result.document_id == document_id
    assert result.tenant_id == tenant_id
    assert result.total_characters > 0
    assert result.total_chunks > 0
    assert len(result.stored_chunk_ids) == result.total_chunks

    document_query = await db_session.execute(
        select(Document).where(Document.id == document_id)
    )
    document = document_query.scalar_one()

    assert document.status == "indexed"

    chunk_query = await db_session.execute(
        select(func.count())
        .select_from(DocumentChunk)
        .where(
            DocumentChunk.tenant_id == tenant_id,
            DocumentChunk.document_id == document_id,
        )
    )

    assert chunk_query.scalar_one() == result.total_chunks


@pytest.mark.asyncio
async def test_processor_rejects_uploaded_document(db_session):
    tenant_id, document_id = await create_processor_document(
        db_session,
        "processor-uploaded",
        status="uploaded",
    )

    with pytest.raises(InvalidDocumentStatusTransition):
        await process_document(
            db=db_session,
            tenant_id=tenant_id,
            document_id=document_id,
        )


@pytest.mark.asyncio
async def test_processor_rejects_missing_document(db_session):
    from uuid import uuid4

    tenant = Tenant(
        name="Missing Document Organization",
        slug="processor-missing",
        is_active=True,
    )
    db_session.add(tenant)
    await db_session.flush()

    tenant_id = tenant.id

    with pytest.raises(DocumentNotFoundError):
        await process_document(
            db=db_session,
            tenant_id=tenant_id,
            document_id=uuid4(),
        )


@pytest.mark.asyncio
async def test_processor_rejects_cross_tenant_document(db_session):
    tenant_one_id, _ = await create_processor_document(
        db_session,
        "processor-tenant-one",
    )

    tenant_two_id, document_two_id = await create_processor_document(
        db_session,
        "processor-tenant-two",
    )

    with pytest.raises(DocumentNotFoundError):
        await process_document(
            db=db_session,
            tenant_id=tenant_one_id,
            document_id=document_two_id,
        )


@pytest.mark.asyncio
async def test_missing_file_marks_document_failed(
    db_session,
    monkeypatch,
):
    tenant_id, document_id = await create_processor_document(
        db_session,
        "processor-missing-file",
    )

    from app.services import document_processor

    missing_path = document_processor.LocalStorage().storage_dir / "missing.blob"

    monkeypatch.setattr(
        document_processor.LocalStorage,
        "resolve_path",
        lambda self, storage_key: missing_path,
    )

    with pytest.raises(DocumentProcessingError):
        await process_document(
            db=db_session,
            tenant_id=tenant_id,
            document_id=document_id,
        )

    query = await db_session.execute(
        select(Document).where(Document.id == document_id)
    )

    document = query.scalar_one()

    assert document.status == "failed"


@pytest.mark.asyncio
async def test_unsupported_storage_provider_marks_document_failed(
    db_session,
):
    tenant_id, document_id = await create_processor_document(
        db_session,
        "processor-unsupported-storage",
    )

    query = await db_session.execute(
        select(Document).where(Document.id == document_id)
    )
    document = query.scalar_one()
    document.storage_provider = "unsupported"
    await db_session.commit()

    with pytest.raises(DocumentProcessingError):
        await process_document(
            db=db_session,
            tenant_id=tenant_id,
            document_id=document_id,
        )

    query = await db_session.execute(
        select(Document).where(Document.id == document_id)
    )

    document = query.scalar_one()

    assert document.status == "failed"

@pytest.mark.asyncio
async def test_only_one_worker_can_claim_document(
    db_engine,
    tmp_path,
    monkeypatch,
):
    from app.services import document_processor

    session_factory = async_sessionmaker(
        bind=db_engine,
        expire_on_commit=False,
    )

    # Create a queued document.
    async with session_factory() as setup_session:
        tenant_id, document_id = await create_processor_document(
            setup_session,
            "processor-concurrency",
        )
        await setup_session.commit()

    file_path = tmp_path / "concurrent.txt"
    file_path.write_text(
        "EnterpriseIQ concurrency testing document.",
        encoding="utf-8",
    )

    first_worker_started = asyncio.Event()
    release_first_worker = asyncio.Event()

    original_ingestion = (
        document_processor.ingest_and_store_document
    )

    async def delayed_ingestion(**kwargs):
        first_worker_started.set()
        await asyncio.wait_for(
            release_first_worker.wait(),
            timeout=10,
        )
        return await original_ingestion(**kwargs)

    monkeypatch.setattr(
        document_processor,
        "ingest_and_store_document",
        delayed_ingestion,
    )

    monkeypatch.setattr(
        document_processor.LocalStorage,
        "resolve_path",
        lambda self, storage_key: file_path,
    )

    async def run_first_worker():
        async with session_factory() as session:
            return await process_document(
                db=session,
                tenant_id=tenant_id,
                document_id=document_id,
            )

    async def run_second_worker():
        async with session_factory() as session:
            return await process_document(
                db=session,
                tenant_id=tenant_id,
                document_id=document_id,
            )

    first_task = asyncio.create_task(run_first_worker())

    try:
        await asyncio.wait_for(
            first_worker_started.wait(),
            timeout=5,
        )

        with pytest.raises(InvalidDocumentStatusTransition):
            await run_second_worker()

    finally:
        release_first_worker.set()

    result = await first_task

    assert result.document_id == document_id

    async with session_factory() as session:
        query = await session.execute(
            select(Document).where(Document.id == document_id)
        )
        document = query.scalar_one()

        assert document.status == "indexed"
