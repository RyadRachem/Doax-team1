from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from app.core.permissions import Role, UserContext, get_user_context, require_role
from app.manager.interview import RequestAssistant
from app.schemas.conversation import (
    AssistantTurn,
    ConversationOut,
    ConversationState,
    ConversationSummary,
    SendMessageIn,
    StartConversationIn,
    SubmitIn,
    SubmitOut,
)

router = APIRouter(prefix="/manager/request-assistant", tags=["Request assistant (manager)"])


def get_assistant(request: Request) -> RequestAssistant:
    return request.app.state.assistant


def manager_only(user: UserContext = Depends(get_user_context)) -> UserContext:
    require_role(user, Role.manager)
    return user


@router.post("/conversations", response_model=AssistantTurn)
def start_conversation(body: StartConversationIn, user: UserContext = Depends(manager_only),
                       assistant: RequestAssistant = Depends(get_assistant)):
    """Start a new request. With a first message, the assistant answers it directly."""
    return assistant.start(user, body.message)


@router.get("/conversations", response_model=list[ConversationSummary])
def list_conversations(include_archived: bool = False, user: UserContext = Depends(manager_only),
                       assistant: RequestAssistant = Depends(get_assistant)):
    return assistant.store.list_for_owner(user.user_id, include_archived)


@router.get("/conversations/{conversation_id}", response_model=ConversationOut)
def get_conversation(conversation_id: str, user: UserContext = Depends(manager_only),
                     assistant: RequestAssistant = Depends(get_assistant)):
    """Reopen a conversation: full history plus the current draft."""
    state = assistant.store.get(conversation_id, user.user_id)
    return ConversationOut(state=state, messages=assistant.store.messages(conversation_id))


@router.post("/conversations/{conversation_id}/messages", response_model=AssistantTurn)
def send_message(conversation_id: str, body: SendMessageIn, user: UserContext = Depends(manager_only),
                 assistant: RequestAssistant = Depends(get_assistant)):
    return assistant.handle_message(user, conversation_id, body.message)


@router.post("/conversations/{conversation_id}/submit", response_model=SubmitOut)
def submit(conversation_id: str, body: SubmitIn, user: UserContext = Depends(manager_only),
           assistant: RequestAssistant = Depends(get_assistant)):
    """Called by the 'Send to HR' button only. Sending twice returns the first result."""
    return assistant.submit(user, conversation_id, body.confirm, body.completions)


class ConversationPatch(BaseModel):
    title: str | None = None
    archived: bool | None = None


@router.patch("/conversations/{conversation_id}", response_model=ConversationState)
def update_conversation(conversation_id: str, body: ConversationPatch, user: UserContext = Depends(manager_only),
                        assistant: RequestAssistant = Depends(get_assistant)):
    """Rename or archive."""
    return assistant.update(user, conversation_id, body.title, body.archived)
