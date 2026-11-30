from uuid import UUID 
from pydantic import BaseModel,EmailStr, Field,ConfigDict

class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    full_name: str = Field(min_length=2, max_length=150)
    password: str = Field(min_length=12, max_length=128)

class UserResponse(BaseModel):
    model_config =ConfigDict(from_attributes=True)

    id : UUID
    tenant_id : UUID
    email : EmailStr
    full_name:str
    is_active : bool