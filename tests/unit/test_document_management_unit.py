
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.services import document_management
from app.services.document_management import (
    DocumentManagementError,
    upload_document,
)
from app.storage.local_storage import StoredFile


class FakeStorage:
    def __init__(self):
        self.deleted_keys = []
        self.stored_file = StoredFile(
            storage_key="tenant/document.blob",
            file_size=100,
            checksum="a" * 64,
        )

    async def save_stream(self, **kwargs):
        return self.stored_file

    async def delete(self, storage_key):
        self.deleted_keys.append(storage_key)


async def generate_chunks():
    yield b"EnterpriseIQ test document"


@pytest.mark.asyncio
async def test_upload_document_success(monkeypatch):
    fake_storage = FakeStorage()

    monkeypatch.setattr(
        document_management,
        "LocalStorage",
        lambda: fake_storage,
    )

    db = MagicMock()
    db.flush = AsyncMock()
    db.rollback = AsyncMock()

    tenant_id = uuid4()
    uploaded_by = uuid4()

    document = await upload_document(
        db=db,
        tenant_id=tenant_id,
        uploaded_by=uploaded_by,
        filename="report.pdf",
        content_type="application/pdf",
        chunks=generate_chunks(),
    )

    assert document.tenant_id == tenant_id
    assert document.uploaded_by == uploaded_by
    assert document.filename == "report.pdf"
    assert document.storage_key == "tenant/document.blob"
    assert document.status == "uploaded"

    db.add.assert_called_once_with(document)
    db.flush.assert_awaited_once()
    db.rollback.assert_not_awaited()
    assert fake_storage.deleted_keys == []


@pytest.mark.asyncio
async def test_database_failure_rolls_back_and_deletes_file(monkeypatch):
    fake_storage = FakeStorage()

    monkeypatch.setattr(
        document_management,
        "LocalStorage",
        lambda: fake_storage,
    )

    db = MagicMock()
    db.flush = AsyncMock(side_effect=Exception("Database failure"))
    db.rollback = AsyncMock()

    with pytest.raises(
        DocumentManagementError,
        match="Unable to save document metadata",
    ):
        await upload_document(
            db=db,
            tenant_id=uuid4(),
            uploaded_by=uuid4(),
            filename="report.pdf",
            content_type="application/pdf",
            chunks=generate_chunks(),
        )

    db.rollback.assert_awaited_once()
    assert fake_storage.deleted_keys == [
        fake_storage.stored_file.storage_key
    ]


@pytest.mark.asyncio
async def test_invalid_filename_rejected_before_storage(monkeypatch):
    def unexpected_storage():
        pytest.fail("Storage should not be initialized")

    monkeypatch.setattr(
        document_management,
        "LocalStorage",
        unexpected_storage,
    )

    db = MagicMock()

    with pytest.raises(ValueError, match="Filename cannot be empty"):
        await upload_document(
            db=db,
            tenant_id=uuid4(),
            uploaded_by=uuid4(),
            filename=" ",
            content_type="application/pdf",
            chunks=generate_chunks(),
        )
