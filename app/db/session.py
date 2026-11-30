from sqlalchemy.ext.asyncio import(
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from app.core.config import settings

# postgressql asynchro engine

engine =  create_async_engine(
    settings.DATABASE_URL,
    echo =  settings.DEBUG,
    pool_pre_ping  = True,
)

# session factory 

AsyncSessionLocal = async_sessionmaker(
    bind =  engine,
    class_ = AsyncSession,
    expire_on_commit= False,
)

#  base class for database models 

class Base(DeclarativeBase):
    pass


# fastApi database dependancy 
async def get_db():
    async with AsyncSessionLocal() as session:
        yield session