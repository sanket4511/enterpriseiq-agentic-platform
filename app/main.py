from app.core.config import settings
from fastapi import FastAPI
app =  FastAPI(
    title =  f"{settings.APP_NAME} API",
    description =  "Enterprise AI Research & Decision Intelligence Platform",
    version= settings.APP_VERSION,
    debug= settings.DEBUG,
)

@app.get("/api/v1/health",tags = ['Health'])
async def health_check():
    return{
        "status": "healthy",
        "application":settings.APP_NAME,
        "version": settings.APP_VERSION,
        "environment":settings.ENVIRONMENT,
    }