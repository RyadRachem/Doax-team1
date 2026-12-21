from fastapi import FastAPI

from app.api import hr, manager
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.database.connection import init_db
from app.manager.interview import AssistantLLM, GroqAssistantLLM, RequestAssistant
from app.memory.conversations import ConversationStore
from app.tools.backend_client import BackendClient, HttpBackendClient, MockBackendClient


def create_app(settings: Settings | None = None, llm: AssistantLLM | None = None,
               backend: BackendClient | None = None) -> FastAPI:
    """`llm` and `backend` can be replaced, which is how the tests run without a network."""
    settings = settings or get_settings()
    init_db(settings.sqlite_path)

    if backend is None:
        backend = (MockBackendClient(settings.sqlite_path) if settings.backend_mode == "mock"
                   else HttpBackendClient(settings.backend_base_url))

    app = FastAPI(title="Doxa agentic service", version="0.1.0")
    app.state.backend = backend
    app.state.assistant = RequestAssistant(
        store=ConversationStore(settings.sqlite_path), backend=backend, llm=llm or GroqAssistantLLM(),
        max_questions=settings.max_questions, default_language=settings.default_language)

    register_exception_handlers(app)
    app.include_router(manager.router)
    app.include_router(hr.router)

    @app.get("/health", tags=["Health"])
    def health():
        return {"status": "ok", "backend_mode": settings.backend_mode, "llm_provider": settings.llm_provider,
                "llm_model": settings.model_name, "llm_configured": bool(settings.api_key)}

    return app


app = create_app()
