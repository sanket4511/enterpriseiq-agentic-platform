
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import (
    AuthenticatedUser,
    require_permission,
)
from app.db.session import get_db
from app.schemas.user import UserCreate, UserResponse
from app.services.user_management import create_user


router = APIRouter(prefix="/users", tags=["Users"])


@router.post(
    "",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_user_endpoint(
    user_data: UserCreate,
    current_user: AuthenticatedUser = Depends(
        require_permission("users:create")
    ),
    db: AsyncSession = Depends(get_db),
):
    try:
        user = await create_user(
            db,
            tenant_id=current_user.tenant_id,
            email=str(user_data.email),
            full_name=user_data.full_name,
            password=user_data.password,
        )

        await db.commit()
        await db.refresh(user)

        return user

    except ValueError as exc:
        if "Email already registered" in str(exc):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Email already registered in this organization",
            ) from exc

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization is unavailable",
        ) from exc
