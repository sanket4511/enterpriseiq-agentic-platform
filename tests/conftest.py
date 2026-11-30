
import pytest_asyncio

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.engine import make_url

from app.core.config import settings
from app.db.session import Base
import app.models


@pytest_asyncio.fixture
async def db_engine():
    """Create an isolated database engine for each test."""

    database_url = settings.TEST_DATABASE_URL

    if not database_url:
        raise RuntimeError("TEST_DATABASE_URL is not configured")

    # Safety check: never allow tests to use the development database.
    database_name = make_url(database_url).database

    if database_name != "enterpriseiq_test":
        raise RuntimeError(
            f"Unsafe test database: {database_name}"
        )

    engine = create_async_engine(
        database_url,
        echo=False,
        pool_pre_ping=True,
    )

    try:
        # Reset the isolated test schema.
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.drop_all)
            await connection.run_sync(Base.metadata.create_all)

        yield engine

    finally:
        # Clean up test tables and close connections.
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.drop_all)

        await engine.dispose()


@pytest_asyncio.fixture
async def db_session(db_engine):
    """Provide an asynchronous SQLAlchemy session."""

    session_factory = async_sessionmaker(
        bind=db_engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )

    async with session_factory() as session:
        yield session
