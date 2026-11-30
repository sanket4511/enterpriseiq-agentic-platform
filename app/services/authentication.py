
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.password import verify_password
from app.core.security import create_access_token
from app.models.user import User
from app.models.tenant import Tenant


async def authenticate_user(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    email: str,
    password: str,
) -> str | None:
    """
    Authenticate a user within a specific tenant.

    Returns:
        JWT access token if authentication succeeds.
        None if credentials or account status are invalid.
    """

    query = (
        select(User)
        .join(Tenant, Tenant.id == User.tenant_id)
        .where(
            User.tenant_id == tenant_id,
            User.email == email,
            User.is_active.is_(True),
            Tenant.is_active.is_(True),
        )
    )

    result = await db.execute(query)
    user = result.scalar_one_or_none()

    if user is None or not user.hashed_password:
        return None

    if not verify_password(password, user.hashed_password):
        return None

    return create_access_token(
        user_id=user.id,
        tenant_id=user.tenant_id,
    )
