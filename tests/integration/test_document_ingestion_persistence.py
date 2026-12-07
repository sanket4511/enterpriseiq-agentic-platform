
from datetime import datetime, timezone

import pytest
from sqlalchemy import select, func

from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.tenant import Tenant
from app.models.user import User
from app.services.document_ingestion import ingest_and_store_document


async def create_document_for_ingestion(db_session, slug):
    tenant = Tenant(
        name="Ingestion Test Organization",
        slug=slug,
        is_active=True,
    )
    db_session.add(tenant)
    await db_session.flush()

    uploader = User(
        tenant_id=tenant.id,
        email=f"{slug}@example.com",
        full_name="Ingestion Test User",
        is_active=True,
    )
    db_session.add(uploader)
    await db_session.flush()

    document = Document(
        tenant_id=tenant.id,
        uploaded_by=uploader.id,
        filename="ingestion-test.txt",
        storage_key=f"{tenant.id}/ingestion-test.blob",
        storage_provider="local",
        content_type="text/plain",
        file_size=1024,
        checksum="b" * 64,
        status="uploaded",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    db_session.add(document)
    await db_session.flush()

    return tenant, document


@pytest.mark.asyncio
async def test_ingest_and_store_document_success(db_session, tmp_path):
    tenant, document = await create_document_for_ingestion(
        db_session,
        "ingestion-success",
    )

    file_path = tmp_path / "sample.txt"

    file_path.write_text(
        (
            "Enterprise AI platform processes business documents. "
            "Document ingestion extracts text, cleans content, "
            "creates overlapping chunks, and stores them in PostgreSQL. "
            "These chunks will later support semantic search and RAG."
        ),
        encoding="utf-8",
    )

    result = await ingest_and_store_document(
        db=db_session,
        file_path=file_path,
        document_id=document.id,
        tenant_id=tenant.id,
        chunk_size=50,
        chunk_overlap=10,
    )

    assert result.document_id == document.id
    assert result.tenant_id == tenant.id
    assert result.total_characters > 0
    assert result.total_chunks > 1
    assert len(result.stored_chunk_ids) == result.total_chunks

    await db_session.commit()

    query = await db_session.execute(
        select(DocumentChunk)
        .where(
            DocumentChunk.tenant_id == tenant.id,
            DocumentChunk.document_id == document.id,
        )
        .order_by(DocumentChunk.chunk_index)
    )

    saved_chunks = query.scalars().all()

    assert len(saved_chunks) == result.total_chunks

    assert [
        chunk.chunk_index for chunk in saved_chunks
    ] == list(range(result.total_chunks))

    assert all(chunk.content.strip() for chunk in saved_chunks)



@pytest.mark.asyncio
async def test_ingestion_chunks_are_rolled_back(db_session, tmp_path):
    tenant, document = await create_document_for_ingestion(
        db_session,
        "ingestion-rollback",
    )

    # Preserve identifiers before commit/rollback.
    tenant_id = tenant.id
    document_id = document.id

    await db_session.commit()

    file_path = tmp_path / "rollback.txt"

    file_path.write_text(
        (
            "This document tests database transaction rollback. "
            "Its chunks should not remain in PostgreSQL after "
            "the outer transaction is rolled back."
        ),
        encoding="utf-8",
    )

    result = await ingest_and_store_document(
        db=db_session,
        file_path=file_path,
        document_id=document_id,
        tenant_id=tenant_id,
        chunk_size=40,
        chunk_overlap=10,
    )

    assert result.total_chunks > 0

    # Roll back the chunk insertion.
    await db_session.rollback()

    # Query using preserved UUIDs, not expired ORM attributes.
    count_query = await db_session.execute(
        select(func.count())
        .select_from(DocumentChunk)
        .where(
            DocumentChunk.tenant_id == tenant_id,
            DocumentChunk.document_id == document_id,
        )
    )

    assert count_query.scalar_one() == 0
