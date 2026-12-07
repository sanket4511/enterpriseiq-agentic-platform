
import hashlib
import uuid

import pytest

from app.storage.local_storage import (
    FileTooLargeError,
    LocalStorage,
)


async def generate_chunks(data: bytes):
    """Simulate an asynchronous file upload."""
    yield data[:5]
    yield data[5:]


@pytest.mark.asyncio
async def test_save_file_and_calculate_checksum(tmp_path):
    storage = LocalStorage(str(tmp_path))
    tenant_id = uuid.uuid4()
    content = b"EnterpriseIQ document storage test"

    result = await storage.save_stream(
        tenant_id=tenant_id,
        chunks=generate_chunks(content),
    )

    file_path = tmp_path / result.storage_key

    assert file_path.exists()
    assert file_path.read_bytes() == content
    assert result.file_size == len(content)
    assert result.checksum == hashlib.sha256(content).hexdigest()
    assert result.storage_key.startswith(str(tenant_id))


@pytest.mark.asyncio
async def test_reject_file_exceeding_maximum_size(tmp_path):
    storage = LocalStorage(str(tmp_path))
    tenant_id = uuid.uuid4()

    content = b"A" * 100

    with pytest.raises(FileTooLargeError):
        await storage.save_stream(
            tenant_id=tenant_id,
            chunks=generate_chunks(content),
            max_size=50,
        )

    remaining_files = list(tmp_path.rglob("*.blob"))

    assert remaining_files == []


@pytest.mark.asyncio
async def test_reject_empty_file(tmp_path):
    storage = LocalStorage(str(tmp_path))
    tenant_id = uuid.uuid4()

    with pytest.raises(ValueError, match="Empty files"):
        await storage.save_stream(
            tenant_id=tenant_id,
            chunks=generate_chunks(b""),
        )

    remaining_files = list(tmp_path.rglob("*.blob"))

    assert remaining_files == []


@pytest.mark.asyncio
async def test_delete_stored_file(tmp_path):
    storage = LocalStorage(str(tmp_path))
    tenant_id = uuid.uuid4()
    content = b"Document to delete"

    result = await storage.save_stream(
        tenant_id=tenant_id,
        chunks=generate_chunks(content),
    )

    file_path = tmp_path / result.storage_key

    assert file_path.exists()

    await storage.delete(result.storage_key)

    assert not file_path.exists()


@pytest.mark.asyncio
async def test_reject_path_traversal(tmp_path):
    storage = LocalStorage(str(tmp_path))

    with pytest.raises(ValueError, match="Invalid storage key"):
        await storage.delete("../outside.txt")
