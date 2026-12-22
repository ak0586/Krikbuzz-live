import uuid

from pydantic import BaseModel, Field, field_validator


class ChatPostRequest(BaseModel):
    text: str = Field(min_length=1, max_length=300)

    @field_validator("text")
    @classmethod
    def strip_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Message cannot be empty")
        return cleaned


class ChatMessageOut(BaseModel):
    type: str = "chat"
    id: uuid.UUID
    matchId: str
    userId: uuid.UUID
    name: str
    text: str
    ts: str


class ChatListResponse(BaseModel):
    messages: list[ChatMessageOut]
