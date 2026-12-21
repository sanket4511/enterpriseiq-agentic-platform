import asyncio
from sqlalchemy import select

from app.db.session import AsyncSessionLocal
from app.models.tenant import Tenant


async def main():
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(Tenant).where(Tenant.slug == "enterpriseiq-dev")
        )
        tenant = result.scalar_one_or_none()

        if tenant is None:
            tenant = Tenant(
                name="EnterpriseIQ Development",
                slug="enterpriseiq-dev",
                is_active=True,
            )
            db.add(tenant)
            await db.commit()
            await db.refresh(tenant)

        print("Development tenant ready")
        print("Tenant ID:", tenant.id)


if __name__ == "__main__":
    asyncio.run(main())