
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.password import hash_password
from app.models.tenant import Tenant
from app.models.user import User


async def create_user(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    email: str,
    full_name: str,
    password: str,
) -> User:
    """
    Create a user within an active tenant.

    Raises:
        ValueError: If the tenant is unavailable or email already exists.
    """

    # 1. Verify that the tenant exists and is active.
    tenant_query = select(Tenant.id).where(
        Tenant.id == tenant_id,
        Tenant.is_active.is_(True),
    )

    tenant_result = await db.execute(tenant_query)

    if tenant_result.scalar_one_or_none() is None:
        raise ValueError("Tenant is unavailable")

    # 2. Normalize email and check for duplicates within this tenant.
    normalized_email = email.strip().lower()

    existing_query = select(User.id).where(
        User.tenant_id == tenant_id,
        User.email == normalized_email,
    )

    existing_result = await db.execute(existing_query)

    if existing_result.scalar_one_or_none() is not None:
        raise ValueError("Email already registered in this tenant")

    # 3. Hash password and construct user.
    user = User(
        tenant_id=tenant_id,
        email=normalized_email,
        full_name=full_name.strip(),
        hashed_password=hash_password(password),
        is_active=True,
    )

    db.add(user)

    # 4. Flush to detect database constraint violations.
    # The caller is responsible for committing the transaction.
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise ValueError(
            "Unable to create user: duplicate or invalid data"
        ) from exc

    return user
