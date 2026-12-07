from contextlib import asynccontextmanager
from sqlalchemy import text
from app.core.config import settings
from fastapi import FastAPI
from app.db.session import engine
from app.db.redis import redis_client
from app.api.v1.protected import router as protected_router
from app.api.v1.auth import router as auth_router
from app.api.v1.users import router as users_router
from app.api.v1.roles import router as roles_router
from app.api.v1.documents import router as documents_router
@asynccontextmanager
async def lifespan(app:FastAPI):
    # start
    async with engine.connect() as connection:
        await connection.execute(text("SELECT 1"))
    await redis_client.ping()

    print("postgress connection ho gaya ")
    print("redis connect ho gaya ")
    yield

    # shutdownn
    await redis_client.aclose()
    await engine.dispose()

    print("Database connection band kar diya")
app =  FastAPI(
    title =  f"{settings.APP_NAME} API",
    description =  "Enterprise AI Research & Decision Intelligence Platform",
    version= settings.APP_VERSION,
    debug= settings.DEBUG,
    lifespan=lifespan,
)
app.include_router(
    auth_router,
    prefix="/api/v1",
)

app.include_router(
    protected_router,
    prefix="/api/v1",
)

app.include_router(
    users_router,
    prefix="/api/v1",
)
app.include_router(
    roles_router,
    prefix="/api/v1",
)
app.include_router(
    documents_router,
    prefix="/api/v1",
)
@app.get("/api/v1/health",tags = ['Health'])
async def health_check():
    return{
        "status": "healthy",
        "application":settings.APP_NAME,
        "version": settings.APP_VERSION,
        "environment":settings.ENVIRONMENT,
    }