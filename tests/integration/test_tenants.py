
from sqlalchemy import select

from app.models.tenant import Tenant


async def test_create_tenant(db_session):
    # Arrange: create a tenant
    tenant = Tenant(
        name="Acme Corporation",
        slug="acme-corp",
    )

    # Act: save tenant to PostgreSQL
    db_session.add(tenant)
    await db_session.commit()
    await db_session.refresh(tenant)

    # Assert: verify tenant was created
    assert tenant.id is not None
    assert tenant.name == "Acme Corporation"
    assert tenant.slug == "acme-corp"

    # Verify data can be retrieved from the database
    result = await db_session.execute(
        select(Tenant).where(Tenant.slug == "acme-corp")
    )

    saved_tenant = result.scalar_one()

    assert saved_tenant.id == tenant.id
    assert saved_tenant.name == "Acme Corporation"
