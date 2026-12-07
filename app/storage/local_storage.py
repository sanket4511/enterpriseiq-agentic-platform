
import hashlib
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import AsyncIterable

import aiofiles

from app.core.config import settings


CHUNK_SIZE = 64 * 1024  # 64 KB


class FileTooLargeError(Exception):
    """Raised when an uploaded file exceeds the configured limit."""


@dataclass(frozen=True)
class StoredFile:
    storage_key: str
    file_size: int
    checksum: str


class LocalStorage:
    def __init__(self, storage_dir: str | None = None):
        self.storage_dir = Path(
            storage_dir or settings.DOCUMENT_STORAGE_DIR
        ).resolve()

    async def save_stream(
        self,
        tenant_id: uuid.UUID,
        chunks: AsyncIterable[bytes],
        max_size: int | None = None,
    ) -> StoredFile:
        """
        Save an asynchronous stream to tenant-specific local storage.

        Returns the storage key, file size and SHA-256 checksum.
        """

        max_size = (
            settings.MAX_DOCUMENT_SIZE_BYTES
            if max_size is None
            else max_size
        )

        # Never use a client-provided filename as a filesystem path.
        tenant_directory = self.storage_dir / str(tenant_id)
        tenant_directory.mkdir(parents=True, exist_ok=True)

        generated_filename = f"{uuid.uuid4().hex}.blob"
        file_path = tenant_directory / generated_filename

        # Relative storage key, portable to cloud storage later.
        storage_key = f"{tenant_id}/{generated_filename}"

        file_size = 0
        checksum = hashlib.sha256()

        try:
            async with aiofiles.open(file_path, "wb") as output:
                async for chunk in chunks:
                    if not chunk:
                        continue

                    file_size += len(chunk)

                    if file_size > max_size:
                        raise FileTooLargeError(
                            f"File exceeds maximum size of {max_size} bytes"
                        )

                    checksum.update(chunk)
                    await output.write(chunk)

            if file_size == 0:
                raise ValueError("Empty files are not allowed")

            return StoredFile(
                storage_key=storage_key,
                file_size=file_size,
                checksum=checksum.hexdigest(),
            )

        except BaseException:
            # Remove incomplete files, including on cancellation.
            if file_path.exists():
                file_path.unlink()
            raise

    def resolve_path(self, storage_key: str) -> Path:
        """
        Safely resolve a storage key to its physical file path.
        Prevents path traversal outside the storage directory.
        """

        relative_path = Path(storage_key)

        if relative_path.is_absolute() or ".." in relative_path.parts:
            raise ValueError("Invalid storage key")

        file_path = (self.storage_dir / relative_path).resolve()

        if not file_path.is_relative_to(self.storage_dir):
            raise ValueError("Invalid storage key")

        return file_path

    async def delete(self, storage_key: str) -> None:
        """Delete a stored file without allowing path traversal."""

        file_path = self.resolve_path(storage_key)

        if file_path.exists() and file_path.is_file():
            file_path.unlink()


local_storage = LocalStorage()
