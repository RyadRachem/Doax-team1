from pydantic import BaseModel, Field

from app.schemas.actions import Card
from app.schemas.conversation import Message


class ChatIn(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)


class StartChatIn(BaseModel):
    message: str | None = Field(None, max_length=4000)


class Step(BaseModel):
    """One line of the step trace shown in the chat ("what I did")."""

    tool: str
    status: str
    summary: str


class ChatTurn(BaseModel):
    conversation_id: str
    assistant_message: str
    cards: list[Card] = Field(default_factory=list)
    steps: list[Step] = Field(default_factory=list)
    stopped_reason: str | None = Field(None, description="Set when a limit stopped the agent early")


class ChatConversationOut(BaseModel):
    conversation_id: str
    title: str
    messages: list[Message]
    open_cards: list[Card] = Field(default_factory=list, description="Proposals still waiting for a click")
