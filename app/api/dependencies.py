
from dataclasses import dataclass
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt.exceptions import InvalidTokenError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.user import User
from app.models.tenant import Tenant
from app.services.authorization import has_permission


bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthenticatedUser:
    user_id: UUID
    tenant_id: UUID


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(
        bearer_scheme
    ),
    db: AsyncSession = Depends(get_db),
) -> AuthenticatedUser:

    # 1. Check whether a Bearer token was provided.
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # 2. Verify JWT signature and claims.
    try:
        claims = decode_access_token(credentials.credentials)
    except InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # 3. Verify user and tenant are still active.
    query = (
        select(User.id, User.tenant_id)
        .join(Tenant, Tenant.id == User.tenant_id)
        .where(
            User.id == claims.sub,
            User.tenant_id == claims.tenant_id,
            User.is_active.is_(True),
            Tenant.is_active.is_(True),
        )
    )

    result = await db.execute(query)
    user = result.one_or_none()

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User or tenant is inactive or unavailable",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # 4. Return identity from the verified database record.
    return AuthenticatedUser(
        user_id=user.id,
        tenant_id=user.tenant_id,
    )


def require_permission(permission: str):

    async def permission_checker(
        current_user: AuthenticatedUser = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> AuthenticatedUser:

        allowed = await has_permission(
            db,
            tenant_id=current_user.tenant_id,
            user_id=current_user.user_id,
            permission=permission,
        )

        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions",
            )

        return current_user

    return permission_checker
