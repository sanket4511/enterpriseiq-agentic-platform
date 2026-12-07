
import re
from dataclasses import dataclass
from uuid import UUID

from langchain_text_splitters import RecursiveCharacterTextSplitter


@dataclass(frozen=True)
class TextChunk:
    content: str
    metadata: dict


def clean_text(text: str) -> str:
    """
    Normalize extracted document text while preserving paragraphs
    and row boundaries.
    """
    if not isinstance(text, str):
        raise TypeError("Input text must be a string")

    # Normalize line endings.
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    # Remove null characters.
    text = text.replace("\x00", "")

    # Normalize horizontal whitespace without removing line breaks.
    text = re.sub(r"[ \t]+", " ", text)

    # Remove whitespace around line breaks.
    text = re.sub(r" *\n *", "\n", text)

    # Limit excessive blank lines.
    text = re.sub(r"\n{3,}", "\n\n", text)

    return text.strip()


def chunk_text(
    text: str,
    document_id: UUID,
    tenant_id: UUID,
    chunk_size: int = 1000,
    chunk_overlap: int = 200,
) -> list[TextChunk]:
    """
    Split cleaned text into overlapping chunks with tenant-scoped
    document metadata.
    """
    if not text or not text.strip():
        raise ValueError("Cannot chunk empty text")

    if chunk_size <= 0:
        raise ValueError("chunk_size must be greater than zero")

    if chunk_overlap < 0:
        raise ValueError("chunk_overlap cannot be negative")

    if chunk_overlap >= chunk_size:
        raise ValueError(
            "chunk_overlap must be smaller than chunk_size"
        )

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        length_function=len,
        separators=["\n\n", "\n", " ", ""],
        add_start_index=True,
    )

    split_documents = splitter.create_documents([text])

    chunks = []

    for index, document in enumerate(split_documents):
        chunks.append(
            TextChunk(
                content=document.page_content,
                metadata={
                    "document_id": str(document_id),
                    "tenant_id": str(tenant_id),
                    "chunk_index": index,
                    "start_index": document.metadata["start_index"],
                },
            )
        )

    return chunks
