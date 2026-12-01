
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import AuthenticatedUser, require_permission
from app.db.session import get_db
from app.schemas.role import (
    RoleCreate,
    RoleResponse,
    RoleAssignmentResponse,
)
from app.services.role_management import (
    create_role,
    list_roles,
    assign_role,
)


router = APIRouter(tags=["Roles"])

@router.post(
    "/roles",
    response_model=RoleResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_role_endpoint(
    role_data: RoleCreate,
    current_user: AuthenticatedUser = Depends(
        require_permission("roles:create")
    ),
    db: AsyncSession = Depends(get_db),
):
    try:
        role = await create_role(
            db,
            tenant_id=current_user.tenant_id,
            actor_user_id=current_user.user_id,
            name=role_data.name,
            description=role_data.description,
            permissions=role_data.permissions,
        )

        await db.commit()
        await db.refresh(role)

        return role

    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc

    except ValueError as exc:
        message = str(exc)

        if "already exists" in message:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=message,
            ) from exc

        if "unavailable" in message:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=message,
            ) from exc

        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=message,
        ) from exc


@router.get(
    "/roles",
    response_model=list[RoleResponse],
)
async def get_roles_endpoint(
    current_user: AuthenticatedUser = Depends(
        require_permission("roles:read")
    ),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await list_roles(
            db,
            tenant_id=current_user.tenant_id,
            actor_user_id=current_user.user_id,
        )

    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc


@router.post(
    "/users/{user_id}/roles/{role_id}",
    response_model=RoleAssignmentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def assign_role_endpoint(
    user_id: UUID,
    role_id: UUID,
    current_user: AuthenticatedUser = Depends(
        require_permission("roles:assign")
    ),
    db: AsyncSession = Depends(get_db),
):
    try:
        assignment = await assign_role(
            db,
            tenant_id=current_user.tenant_id,
            actor_user_id=current_user.user_id,
            user_id=user_id,
            role_id=role_id,
        )

        await db.commit()
        await db.refresh(assignment)

        return assignment

    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc

    except ValueError as exc:
        message = str(exc)

        if "already assigned" in message:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=message,
            ) from exc

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=message,
        ) from exc
