from contextlib import asynccontextmanager
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path
from app.actions.stage7 import ZONE

from fastapi import FastAPI

from app.actions.registry import build_actions
from app.agents.kit_agent import KitAgent
from app.api import assistant, cv_search, hr, manager, orchestration, public_candidate
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.llm import get_agent_model
from app.core.permissions import get_user_context
from app.audit import Audit, install_runs
from app.guardrails import RateLimit, install_errors
from app.database.connection import init_db
from app.manager.interview import AssistantLLM, GroqAssistantLLM, RequestAssistant
from app.memory.conversations import ConversationStore
from app.orchestration.agentic_shortlist import OrchestratedShortlistScheduling
from app.orchestration.engine import Engine, RunStore
from app.orchestration.kit_store import KitStore
from app.orchestration.kits import KitWriter
from app.orchestration.shortlist import ShortlistScheduling
from app.roles.backend import RoleBackend
from app.runtime.action_service import ActionService
from app.runtime.agent import ChatAgent
from app.runtime.pending import PendingActionStore
from app.tools.backend_client import BackendClient, HttpBackendClient, MockBackendClient
from app.tools.rag_client import MockRagClient, RagClient, open_hybrid_rag


def create_app(settings: Settings | None = None, llm: AssistantLLM | None = None,
               backend: BackendClient | None = None, chat_model_factory=None,
               kit_writer_factory: Callable[[], KitWriter] | None = None,
               today: Callable[[], date] = lambda: datetime.now(ZONE).date(), rag: RagClient | None = None,
               auth_backend: RoleBackend | None = None, encoder_factory: Callable | None = None) -> FastAPI:
    """`llm`, `chat_model_factory`, `kit_writer_factory`, `backend`, `rag` and `today` can be replaced: that is how
    tests run without a network and on fixed dates."""
    settings = settings or get_settings()
    init_db(settings.sqlite_path)

    if backend is None:
        backend = (MockBackendClient(settings.sqlite_path) if settings.backend_mode == "mock"
                   else HttpBackendClient(settings.backend_base_url))
    model_factory = chat_model_factory or get_agent_model  # tool calling

    # Hybrid RAG holds open stores: close them when the app stops. FastAPI 0.168 has no
    # add_event_handler any more, so this goes through the lifespan.
    opened = None
    if rag is None and settings.rag_mode == "hybrid":
        rag = opened = open_hybrid_rag(settings.rag_chroma_path, settings.rag_index_path)
    cv_index = None

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        try:
            yield
        finally:
            if opened is not None:
                opened.close()
            if cv_index is not None:
                cv_index.close()

    app = FastAPI(title="Doxa agentic service", version="0.4.0", lifespan=lifespan)
    conversations = ConversationStore(settings.sqlite_path)
    app.state.backend = backend
    app.state.auth_backend = auth_backend or RoleBackend(base_url=settings.backend_base_url)
    app.state.assistant = RequestAssistant(
        store=conversations, backend=backend,
        # Same native model as the chat agent: the gateway model (get_chat_model) replaces the system prompt with
        # the stored "request_clarifier" template, so extraction came back empty and questions as raw JSON.
        llm=llm or GroqAssistantLLM(model_factory=model_factory),
        max_questions=settings.max_questions, default_language=settings.default_language)

    # Orchestration: a team of agents, with the code planner as fallback (or alone if ORCHESTRATOR_MODE=code).
    rag = rag or MockRagClient()
    kits = kit_writer_factory or (lambda: KitAgent(model_factory, rag))
    app.state.kit_store = KitStore(settings.sqlite_path)
    workflows = {ShortlistScheduling.name: ShortlistScheduling(kits, app.state.kit_store)}
    if settings.orchestrator_mode == "agents":
        workflows[OrchestratedShortlistScheduling.name] = OrchestratedShortlistScheduling(
            model_factory, kits, app.state.kit_store)
    app.state.engine = Engine(RunStore(settings.sqlite_path), backend, workflows, today=today)
    app.state.actions = ActionService(PendingActionStore(settings.sqlite_path), backend,
                                      build_actions(app.state.engine, today))
    app.state.agent = ChatAgent(conversations, app.state.actions, backend, model_factory=model_factory, today=today,
                                kit_store=app.state.kit_store)

    register_exception_handlers(app)
    install_errors(app)
    app.state.audit = Audit(settings.sqlite_path)
    app.state.actions.audit = app.state.audit
    app.state.limiter = RateLimit()
    install_runs(app, app.state.audit, get_user_context)
    app.include_router(manager.router)
    app.include_router(hr.router)
    app.include_router(assistant.router)
    app.include_router(orchestration.router)
    app.include_router(public_candidate.router)

    # Recruiter CV evidence search: Fadoua's guarded API under /evidence (/evidence/agent/evidence,
    # /evidence/agent/tools/{request_id}) and the live indexing of the authorized CVs under /cv-search.
    app.include_router(cv_search.router)
    app.state.cv_index = None
    if settings.cv_search_root:
        from app.rag.embeddings import Encoder
        from app.rag.guarded import create_app as evidence_app
        from app.rag.live_index import LiveCvIndex
        cv_index = LiveCvIndex(Path(settings.cv_search_root), (encoder_factory or Encoder)(), app.state.auth_backend)
        app.state.cv_index = cv_index
        app.mount("/evidence", evidence_app(app.state.auth_backend, store=cv_index.store, encoder=cv_index.encoder,
                                            path=cv_index.path, audit_path=cv_index.root / "evidence_audit.sqlite3"))

    @app.get("/health", tags=["Health"])
    def health():
        return {"status": "ok", "backend_mode": settings.backend_mode, "orchestrator_mode": settings.orchestrator_mode,
                "rag_mode": settings.rag_mode, "cv_search_enabled": app.state.cv_index is not None,
                "llm_provider": settings.llm_provider,
                "llm_model": settings.model_name, "llm_configured": bool(settings.api_key)}

    return app


app = create_app()
