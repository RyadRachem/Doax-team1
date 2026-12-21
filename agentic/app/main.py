from fastapi import FastAPI

from app.actions.registry import ACTIONS
from app.api import assistant, hr, manager
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.llm import get_chat_model
from app.database.connection import init_db
from app.manager.interview import AssistantLLM, GroqAssistantLLM, RequestAssistant
from app.memory.conversations import ConversationStore
from app.runtime.action_service import ActionService
from app.runtime.agent import ChatAgent
from app.runtime.pending import PendingActionStore
from app.tools.backend_client import BackendClient, HttpBackendClient, MockBackendClient


def create_app(settings: Settings | None = None, llm: AssistantLLM | None = None,
               backend: BackendClient | None = None, chat_model_factory=None) -> FastAPI:
    """`llm`, `chat_model_factory` and `backend` can be replaced: that is how tests run without a network."""
    settings = settings or get_settings()
    init_db(settings.sqlite_path)

    if backend is None:
        backend = (MockBackendClient(settings.sqlite_path) if settings.backend_mode == "mock"
                   else HttpBackendClient(settings.backend_base_url))

    app = FastAPI(title="Doxa agentic service", version="0.2.0")
    conversations = ConversationStore(settings.sqlite_path)
    app.state.backend = backend
    app.state.assistant = RequestAssistant(
        store=conversations, backend=backend, llm=llm or GroqAssistantLLM(),
        max_questions=settings.max_questions, default_language=settings.default_language)
    app.state.actions = ActionService(PendingActionStore(settings.sqlite_path), backend, ACTIONS)
    app.state.agent = ChatAgent(conversations, app.state.actions, backend,
                                model_factory=chat_model_factory or get_chat_model)

    register_exception_handlers(app)
    app.include_router(manager.router)
    app.include_router(hr.router)
    app.include_router(assistant.router)

    @app.get("/health", tags=["Health"])
    def health():
        return {"status": "ok", "backend_mode": settings.backend_mode, "llm_provider": settings.llm_provider,
                "llm_model": settings.model_name, "llm_configured": bool(settings.api_key)}

    return app


app = create_app()
