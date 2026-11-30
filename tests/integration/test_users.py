
from sqlalchemy import select

from app.models.tenant import Tenant
from app.models.user import User


async def test_create_user_for_tenant(db_session):

    # Arrange: create a tenant
    tenant = Tenant(
        name="Acme Corporation",
        slug="acme-corp",
    )

    db_session.add(tenant)
    await db_session.flush()

    # Act: create a user belonging to that tenant
    user = User(
        tenant_id=tenant.id,
        email="analyst@acme.com",
        full_name="John Analyst",
        hashed_password=None,
    )

    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)

    # Assert: verify user details
    assert user.id is not None
    assert user.tenant_id == tenant.id
    assert user.email == "analyst@acme.com"

    # Verify user can be retrieved
    result = await db_session.execute(
        select(User).where(
            User.tenant_id == tenant.id,
            User.email == "analyst@acme.com",
        )
    )

    saved_user = result.scalar_one()

    assert saved_user.full_name == "John Analyst"
    assert saved_user.tenant_id == tenant.id
