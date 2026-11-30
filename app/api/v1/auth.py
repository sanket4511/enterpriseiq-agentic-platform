from fastapi import APIRouter,Depends,HTTPException,status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.schemas.auth import LoginRequest,TokenResponse
from app.services.authentication import authenticate_user

router =  APIRouter(prefix="/auth",tags=['Authentication'])

@router.post(
    "/login",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,

)
async def login(
    login_data:LoginRequest,
    db: AsyncSession = Depends(get_db),

):
    access_token =  await authenticate_user(
        db,
        tenant_id=login_data.tenant_id,
        email=str(login_data.email),
        password=login_data.password,
    )
    if access_token is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email, password, or organization",
            headers={"WWW-authenticate":"Bearer"}
        )
    return TokenResponse(access_token=access_token)