
from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import AuthenticatedUser, require_permission
from app.db.session import get_db
from app.schemas.document import DocumentResponse
from app.services.document_management import (
    get_document,
    list_documents,
    DocumentManagementError,
    upload_document,
)
from app.storage.local_storage import (
    FileTooLargeError,
    LocalStorage,
)
from uuid import UUID
from app.schemas.document import (
    DocumentResponse,
    DocumentQueueResponse,
)

from app.services.outbox_service import queue_document_for_processing

from app.services.document_management import (
    get_document,
    list_documents,
    DocumentManagementError,
    DocumentNotFoundError,
    InvalidDocumentStatusTransition,
    upload_document,
)
router = APIRouter(prefix="/documents", tags=["Documents"])


ALLOWED_FILE_TYPES = {
    ".pdf": {"application/pdf"},
    ".txt": {"text/plain"},
    ".docx": {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    },
    ".csv": {"text/csv", "application/csv", "application/vnd.ms-excel"},
}


@router.post(
    "",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document_endpoint(
    file: UploadFile = File(...),
    current_user: AuthenticatedUser = Depends(
        require_permission("documents:write")
    ),
    db: AsyncSession = Depends(get_db),
):
    # 1. Validate and normalize the original filename.
    filename = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1].strip()

    if not filename:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Filename is required",
        )

    if len(filename) > 255:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Filename cannot exceed 255 characters",
        )

    # 2. Validate extension and declared content type.
    extension = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    allowed_types = ALLOWED_FILE_TYPES.get(extension)

    if allowed_types is None:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Unsupported file extension",
        )

    content_type = file.content_type or ""

    if content_type not in allowed_types:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="File extension and content type do not match",
        )

    # 3. Stream the uploaded file in 64 KB chunks.
    async def file_chunks():
        while True:
            chunk = await file.read(64 * 1024)

            if not chunk:
                break

            yield chunk

    # 4. Save file and database metadata.
    try:
        document = await upload_document(
            db=db,
            tenant_id=current_user.tenant_id,
            uploaded_by=current_user.user_id,
            filename=filename,
            content_type=content_type,
            chunks=file_chunks(),
        )

    except FileTooLargeError as exc:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="File exceeds the maximum allowed size of 10 MB",
        ) from exc

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    except DocumentManagementError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to persist document metadata",
        ) from exc

    # 5. Commit the database transaction.
    try:
        await db.commit()

    except Exception as exc:
        await db.rollback()

        # Remove physical file if database commit fails.
        try:
            await LocalStorage().delete(document.storage_key)
        except Exception as cleanup_error:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Upload failed and file cleanup requires attention",
            ) from cleanup_error

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to complete document upload",
        ) from exc

    await db.refresh(document)

    return document
@router.post(
    "/{document_id}/queue",
    response_model=DocumentQueueResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def queue_document_endpoint(
    document_id: UUID,
    current_user: AuthenticatedUser = Depends(
        require_permission("documents:write")
    ),
    db: AsyncSession = Depends(get_db),
):
    
    document = await get_document(
        db=db,
        tenant_id=current_user.tenant_id,
        document_id=document_id,
    )

    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found",
        )

    try:
        event = await queue_document_for_processing(
            db=db,
            tenant_id=current_user.tenant_id,
            document_id=document_id,
            expected_status=document.status,
        )

        await db.commit()

    except DocumentNotFoundError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found",
        ) from exc

    except InvalidDocumentStatusTransition as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    except Exception as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to queue document for processing",
        ) from exc

    return DocumentQueueResponse(
        document_id=document_id,
        event_id=event.id,
        status="queued",
        message="Document queued for processing",
    )

@router.get("", response_model=list[DocumentResponse])
async def get_documents(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    current_user: AuthenticatedUser = Depends(
        require_permission("documents:read")
    ),
    db: AsyncSession = Depends(get_db),
):
    documents = await list_documents(
        db,
        tenant_id=current_user.tenant_id,
        skip=skip,
        limit=limit,
    )

    return documents
@router.get("/{document_id}", response_model=DocumentResponse)
async def get_document_by_id(
    document_id: UUID,
    current_user: AuthenticatedUser = Depends(
        require_permission("documents:read")
    ),
    db: AsyncSession = Depends(get_db),
):
    document = await get_document(
        db,
        tenant_id=current_user.tenant_id,
        document_id=document_id,
    )

    if document is None:
        raise HTTPException(
            status_code=404,
            detail="Document not found",
        )

    return document
