import json

from fastapi import APIRouter, Depends, Request
from app.runtime.tracing import trace_request
from app.guardrails import Blocked
from fastapi.responses import StreamingResponse

from app.core.permissions import UserContext, get_user_context, require_role
from app.memory.conversations import KIND_ASSISTANT
from app.runtime.action_service import ActionService
from app.runtime.agent import CHAT_ROLES, ChatAgent
from app.schemas.actions import ActionOutcome
from app.schemas.chat import ChatConversationOut, ChatIn, ChatTurn, StartChatIn
from app.schemas.conversation import ConversationSummary

router = APIRouter(tags=["Assistant (recruiter, internal evaluator, assessor)"])


def get_agent(request: Request) -> ChatAgent:
    return request.app.state.agent


def get_actions(request: Request) -> ActionService:
    return request.app.state.actions


def chat_user(user: UserContext = Depends(get_user_context)) -> UserContext:
    require_role(user, *CHAT_ROLES)
    return user


@router.post("/assistant/conversations", response_model=ChatTurn, dependencies=[Depends(trace_request)])
def start(body: StartChatIn, user: UserContext = Depends(chat_user), agent: ChatAgent = Depends(get_agent)):
    return agent.start(user, body.message)


@router.get("/assistant/conversations", response_model=list[ConversationSummary])
def list_conversations(include_archived: bool = False, user: UserContext = Depends(chat_user),
                       agent: ChatAgent = Depends(get_agent)):
    return agent.conversations.list_for_owner(user.user_id, include_archived, kind=KIND_ASSISTANT)


@router.get("/assistant/conversations/{conversation_id}", response_model=ChatConversationOut)
def get_conversation(conversation_id: str, user: UserContext = Depends(chat_user),
                     agent: ChatAgent = Depends(get_agent)):
    """Reopen a conversation, with the proposals still waiting for a click."""
    return agent.get(user, conversation_id)


@router.post("/assistant/conversations/{conversation_id}/messages", response_model=ChatTurn, dependencies=[Depends(trace_request)])
def send(conversation_id: str, body: ChatIn, user: UserContext = Depends(chat_user),
         agent: ChatAgent = Depends(get_agent)):
    return agent.handle(user, conversation_id, body.message)


def _sse_line(event: str, data: dict) -> str:
    payload = {"event_schema_version": "1.0", **data}
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


@router.post("/assistant/conversations/{conversation_id}/messages/stream", dependencies=[Depends(trace_request)])
def send_stream(conversation_id: str, body: ChatIn, user: UserContext = Depends(chat_user),
                agent: ChatAgent = Depends(get_agent)):
    def generate():
        yield _sse_line("status", {"stage": "processing", "conversation_id": conversation_id})
        try:
            turn = agent.handle(user, conversation_id, body.message)
        except Blocked as exc:
            yield _sse_line("error", {"error":exc.code})
            return
        for card in turn.cards:
            yield _sse_line("card", {"card": card.model_dump(mode="json")})
        yield _sse_line("done", {"turn": turn.model_dump(mode="json")})

    return StreamingResponse(generate(), media_type="text/event-stream")


# ---- the card buttons: the ONLY way an action is executed ----

@router.post("/actions/{action_id}/confirm", response_model=ActionOutcome, tags=["Actions (card buttons)"])
def confirm(action_id: str, user: UserContext = Depends(get_user_context),
            actions: ActionService = Depends(get_actions), agent: ChatAgent = Depends(get_agent)):
    outcome = actions.confirm(user, action_id)
    action = actions.store.get(action_id, user.user_id)
    if agent.conversations.exists(action.conversation_id):  # orchestrator runs have no chat conversation
        agent.conversations.add_message(action.conversation_id, "assistant", outcome.message)
    return outcome


@router.post("/actions/{action_id}/cancel", response_model=ActionOutcome, tags=["Actions (card buttons)"])
def cancel(action_id: str, user: UserContext = Depends(get_user_context),
           actions: ActionService = Depends(get_actions)):
    return actions.cancel(user, action_id)
