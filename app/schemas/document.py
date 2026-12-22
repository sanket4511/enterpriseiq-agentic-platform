from datetime import datetime
from  uuid import UUID

from pydantic import BaseModel,ConfigDict
class DocumentResponse(BaseModel):
    model_config =  ConfigDict(from_attributes=True)

    id:UUID
    filename :str
    content_type:str
    file_size:int
    checksum:str
    status:str
    created_at:datetime
    updated_at : datetime

class DocumentQueueResponse(BaseModel):
    document_id: UUID
    event_id: UUID
    status: str
    message: str
