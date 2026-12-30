from pydantic import BaseModel, Field
from typing import Optional

class ProjectCreate(BaseModel):
    name: str
    industry: str
    stream_id: int
    stream_name: str
    topic_name: str

class SyncRequest(BaseModel):
    start_date: Optional[str] = None
    end_date: Optional[str] = None

class AnalyzeRequest(BaseModel):
    limit: int = Field(default=100, ge=1, le=1000)

class ReviewAction(BaseModel):
    action: str
    note: Optional[str] = None
    edited_text: Optional[str] = None

class ChatRequest(BaseModel):
    question: str
