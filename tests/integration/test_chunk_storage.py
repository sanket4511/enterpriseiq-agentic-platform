
from uuid import uuid4
import pytest
from sqlalchemy import select,func

from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.tenant import Tenant
from app.models.user import User
from app.services.chunk_storage import (
    ChunkStorageError,
    store_document_chunks,
)
from app.services.text_processing import TextChunk

@pytest.mark.asyncio
async def test_store_chunks_batch_is_atomic_on_database_error(db_session):
    tenant, document = await create_test_document(db_session)

    # Use a document ID that does not exist in the database.
    nonexistent_document_id = uuid4()

    chunks = [
        make_chunk(
            tenant.id,
            nonexistent_document_id,
            0,
            "First chunk",
        ),
        make_chunk(
            tenant.id,
            nonexistent_document_id,
            1,
            "Second chunk",
        ),
    ]

    # The composite foreign key should reject the batch.
    with pytest.raises(ChunkStorageError):
        await store_document_chunks(
            db=db_session,
            tenant_id=tenant.id,
            document_id=nonexistent_document_id,
            chunks=chunks,
        )

    # Confirm that no partial records were persisted.
    result = await db_session.execute(
        select(func.count())
        .select_from(DocumentChunk)
        .where(
            DocumentChunk.tenant_id == tenant.id,
            DocumentChunk.document_id == nonexistent_document_id,
        )
    )

    assert result.scalar_one() == 0
async def create_test_document(db_session, slug="chunk-test"):
    tenant = Tenant(
        name="Chunk Test Organization",
        slug=slug,
        is_active=True,
    )
    db_session.add(tenant)
    await db_session.flush()

    uploader = User(
        tenant_id=tenant.id,
        email=f"{slug}@example.com",
        full_name="Test Uploader",
        is_active=True,
    )
    db_session.add(uploader)
    await db_session.flush()

    document = Document(
        tenant_id=tenant.id,
        uploaded_by=uploader.id,
        filename="test-document.pdf",
        storage_key=f"{tenant.id}/test-document.blob",
        storage_provider="local",
        content_type="application/pdf",
        file_size=1024,
        checksum="a" * 64,
        status="uploaded",
    )
    db_session.add(document)
    await db_session.flush()

    return tenant, document


def make_chunk(tenant_id, document_id, index, content):
    return TextChunk(
        content=content,
        metadata={
            "tenant_id": str(tenant_id),
            "document_id": str(document_id),
            "chunk_index": index,
            "start_index": index * 100,
        },
    )


@pytest.mark.asyncio
async def test_store_document_chunks_success(db_session):
    tenant, document = await create_test_document(db_session)

    chunks = [
        make_chunk(tenant.id, document.id, 0, "First chunk"),
        make_chunk(tenant.id, document.id, 1, "Second chunk"),
        make_chunk(tenant.id, document.id, 2, "Third chunk"),
    ]

    stored = await store_document_chunks(
        db_session,
        tenant.id,
        document.id,
        chunks,
    )

    assert len(stored) == 3
    assert [item.chunk_index for item in stored] == [0, 1, 2]
    assert all(item.tenant_id == tenant.id for item in stored)
    assert all(item.document_id == document.id for item in stored)

    result = await db_session.execute(
        select(DocumentChunk).where(
            DocumentChunk.tenant_id == tenant.id,
            DocumentChunk.document_id == document.id,
        )
    )
    saved_chunks = result.scalars().all()

    assert len(saved_chunks) == 3


@pytest.mark.asyncio
async def test_store_chunks_rejects_tenant_mismatch(db_session):
    tenant, document = await create_test_document(db_session)

    foreign_tenant_id = uuid4()

    chunks = [
        make_chunk(
            foreign_tenant_id,
            document.id,
            0,
            "Foreign tenant chunk",
        )
    ]

    with pytest.raises(ValueError, match="tenant_id"):
        await store_document_chunks(
            db_session,
            tenant.id,
            document.id,
            chunks,
        )


@pytest.mark.asyncio
async def test_store_chunks_rejects_document_mismatch(db_session):
    tenant, document = await create_test_document(db_session)

    foreign_document_id = uuid4()

    chunks = [
        make_chunk(
            tenant.id,
            foreign_document_id,
            0,
            "Foreign document chunk",
        )
    ]

    with pytest.raises(ValueError, match="document_id"):
        await store_document_chunks(
            db_session,
            tenant.id,
            document.id,
            chunks,
        )


@pytest.mark.asyncio
async def test_store_chunks_rejects_duplicate_indexes(db_session):
    tenant, document = await create_test_document(db_session)

    chunks = [
        make_chunk(tenant.id, document.id, 0, "First chunk"),
        make_chunk(tenant.id, document.id, 0, "Duplicate chunk"),
    ]

    with pytest.raises(ValueError, match="Duplicate chunk_index"):
        await store_document_chunks(
            db_session,
            tenant.id,
            document.id,
            chunks,
        )


@pytest.mark.asyncio
async def test_store_chunks_rejects_cross_tenant_document(db_session):
    tenant_one, _ = await create_test_document(
        db_session,
        slug="chunk-tenant-one",
    )

    tenant_two, document_two = await create_test_document(
        db_session,
        slug="chunk-tenant-two",
    )

    # Metadata matches the supplied arguments, so service-level
    # validation passes. The composite database FK must reject it.
    chunks = [
        make_chunk(
            tenant_one.id,
            document_two.id,
            0,
            "Cross-tenant chunk",
        )
    ]

    with pytest.raises(ChunkStorageError):
        await store_document_chunks(
            db_session,
            tenant_one.id,
            document_two.id,
            chunks,
        )

    result = await db_session.execute(
        select(DocumentChunk).where(
            DocumentChunk.tenant_id == tenant_one.id,
        )
    )

    assert result.scalars().all() == []



@pytest.mark.asyncio
async def test_store_chunks_upsert_existing_and_insert_new(
    db_session,
):
    tenant, document = await create_test_document(db_session)

    # Insert an existing chunk at index 0.
    existing_chunk = DocumentChunk(
        tenant_id=tenant.id,
        document_id=document.id,
        chunk_index=0,
        content="Existing chunk",
        start_index=0,
        chunk_metadata={},
    )

    db_session.add(existing_chunk)
    await db_session.flush()

    original_id = existing_chunk.id

    # Index 1 is new; index 0 already exists.
    chunks = [
        make_chunk(tenant.id, document.id, 1, "New chunk"),
        make_chunk(
            tenant.id,
            document.id,
            0,
            "Updated existing chunk",
        ),
    ]

    stored_chunks = await store_document_chunks(
        db=db_session,
        tenant_id=tenant.id,
        document_id=document.id,
        chunks=chunks,
    )

    # Both chunks should be returned.
    assert len(stored_chunks) == 2

    # Verify database row count.
    count_query = await db_session.execute(
        select(func.count())
        .select_from(DocumentChunk)
        .where(
            DocumentChunk.tenant_id == tenant.id,
            DocumentChunk.document_id == document.id,
        )
    )

    assert count_query.scalar_one() == 2

    # Verify existing chunk was updated, not duplicated.
    query = await db_session.execute(
        select(DocumentChunk).where(
            DocumentChunk.document_id == document.id
        )
    )

    saved_chunks = {
        chunk.chunk_index: chunk
        for chunk in query.scalars().all()
    }

    assert saved_chunks[0].id == original_id
    assert saved_chunks[0].content == "Updated existing chunk"

    # Verify the new chunk was inserted.
    assert saved_chunks[1].content == "New chunk"
