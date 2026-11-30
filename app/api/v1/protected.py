from fastapi import APIRouter,Depends
from app.api.dependencies import(
    AuthenticatedUser,
    require_permission,
)

router = APIRouter(
    prefix='/protected',
    tags = ["protected"],
)

@router.get("/documents")
async def read_documents(
    current_user:AuthenticatedUser = Depends(
        require_permission("documents:read")
    ),
):
    return {
        "status":"authorized",
        "message":"You can accesss Enterprise Documents ssss...."
    }