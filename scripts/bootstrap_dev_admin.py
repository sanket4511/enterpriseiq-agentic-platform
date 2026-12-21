import asyncio
from getpass import getpass

from sqlalchemy import select

from app.db.session import AsyncSessionLocal
from app.core.password import hash_password
from app.core.permissions import ALL_PERMISSIONS
from app.models.tenant import Tenant
from app.models.user import User
from app.models.role import Role
from app.models.user_role import UserRole


async def main():
    tenant_id = input("Enter development tenant UUID: ").strip()
    email = input("Enter administrator email: ").strip().lower()
    full_name = input("Enter administrator name: ").strip()
    password = getpass("Enter password (minimum 12 characters): ")

    if len(password) < 12:
        raise ValueError("Password must contain at least 12 characters")

    confirm_password = getpass("Confirm password: ")

    if password != confirm_password:
        raise ValueError("Passwords do not match")

    async with AsyncSessionLocal() as db:
        async with db.begin():
            tenant = await db.scalar(
                select(Tenant).where(
                    Tenant.id == tenant_id,
                    Tenant.is_active.is_(True),
                )
            )

            if tenant is None:
                raise ValueError("Active development tenant not found")

            existing_user = await db.scalar(
                select(User).where(
                    User.tenant_id == tenant.id,
                    User.email == email,
                )
            )

            if existing_user is not None:
                raise ValueError("User already exists in this tenant")

            user = User(
                tenant_id=tenant.id,
                email=email,
                full_name=full_name,
                hashed_password=hash_password(password),
                is_active=True,
            )

            db.add(user)
            await db.flush()

            role = await db.scalar(
                select(Role).where(
                    Role.tenant_id == tenant.id,
                    Role.name == "development_admin",
                )
            )

            if role is None:
                role = Role(
                    tenant_id=tenant.id,
                    name="development_admin",
                    description="Initial development administrator",
                    permissions=sorted(ALL_PERMISSIONS),
                    is_active=True,
                )
                db.add(role)
                await db.flush()

            assignment = UserRole(
                tenant_id=tenant.id,
                user_id=user.id,
                role_id=role.id,
            )

            db.add(assignment)
            await db.flush()

            print("\nDevelopment administrator created successfully.")
            print("Tenant:", tenant.name)
            print("User ID:", user.id)
            print("Email:", user.email)
            print("Role:", role.name)
            print("Permissions:", len(role.permissions))


if __name__ == "__main__":
    asyncio.run(main())