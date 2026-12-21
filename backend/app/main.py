import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.core.config import get_settings
from app.core.handlers import install_handlers
from app.dependencies.db import DbSession
from app.middleware.body_limit import BodyLimitMiddleware
from app.middleware.errors import CatchAllErrorMiddleware
from app.middleware.logging import AccessLogMiddleware
from app.middleware.rate_limit import RateLimitMiddleware
from app.middleware.request_id import RequestIdMiddleware
from app.middleware.security_headers import SecurityHeadersMiddleware
from app.modules.gestion_assesseurs.router import router as assessor_router
from app.modules.gestion_auth.router import protected_router as auth_protected
from app.modules.gestion_auth.router import public_router as auth_public
from app.modules.gestion_candidatures.internal_router import router as internal_router
from app.modules.gestion_candidatures.router import public_router as applications_public
from app.modules.gestion_candidatures.router import router as applications_router
from app.modules.gestion_decision.agent_router import router as agent_router
from app.modules.gestion_decision.router import router as decision_router
from app.modules.gestion_evaluateur_interne.proposals_router import router as evaluator_router
from app.modules.gestion_evaluateur_interne.reminders_router import router as reminders_router
from app.modules.gestion_evaluateur_interne.router import public_router as evaluation_public
from app.modules.gestion_evaluateur_interne.router import router as evaluation_router
from app.modules.gestion_manager.router import router as requests_router
from app.modules.gestion_notifications.router import router as notifications_router
from app.modules.gestion_recruteur.router import router as recruiter_router
from app.modules.gestion_rh.assignments_router import router as assignments_router
from app.modules.gestion_rh.review_router import router as review_router
from app.modules.gestion_rh.router import router as users_router
from app.modules.gestion_rh.supervision_router import router as supervision_router

TAGS = [
    {"name": "gestion_auth", "description": "Login, tokens, password"},
    {"name": "gestion_manager", "description": "Manager: requests, grid, opinions"},
    {"name": "gestion_recruteur", "description": "Recruiter: posting, strategy, applications"},
    {"name": "gestion_rh", "description": "HR: users, assignments, audit"},
    {
        "name": "gestion_evaluateur_interne",
        "description": "Internal evaluator: interviews (stage 7)",
    },
    {
        "name": "gestion_decision",
        "description": "Stages 8-9: evaluations, comparison, synthesis, final decision, closing",
    },
    {"name": "gestion_assesseurs", "description": "Assessor: my interviews, evaluations"},
    {"name": "internal", "description": "Service-to-service (X-API-Key): CV import"},
    {"name": "notifications", "description": "In-app notifications of the current user"},
    {"name": "system", "description": "Health"},
]


def build_middleware() -> list[Middleware]:
    """Outermost first.

    The catch-all sits inside CORS and security headers (not before trusted hosts as the first draft
    listed it): the 500 it produces must still carry CORS and security headers, and a middleware
    outside them would bypass both. See docs/decisions.md.
    """
    s = get_settings()
    return [
        Middleware(RequestIdMiddleware),
        Middleware(AccessLogMiddleware),
        Middleware(TrustedHostMiddleware, allowed_hosts=s.allowed_hosts_list),
        Middleware(
            CORSMiddleware,
            allow_origins=s.cors_origins_list,
            allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
            allow_headers=[
                "Authorization",
                "Content-Type",
                "X-Request-ID",
                "X-API-Key",
                "X-AI-Assisted",
                "Idempotency-Key",
            ],
            expose_headers=["X-Request-ID"],
        ),
        Middleware(SecurityHeadersMiddleware, hsts=s.app_env == "prod"),
        Middleware(CatchAllErrorMiddleware),
        Middleware(
            BodyLimitMiddleware,
            default=s.max_body_bytes,
            upload=s.max_upload_bytes,
            internal=s.max_import_bytes,
        ),
        Middleware(RateLimitMiddleware),
    ]


def create_app() -> FastAPI:
    s = get_settings()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    app = FastAPI(
        title="Doxa recruitment API",
        version="0.1.0",
        openapi_tags=TAGS,
        docs_url="/docs" if s.docs_enabled else None,
        redoc_url=None,
        openapi_url="/openapi.json" if s.docs_enabled else None,
        middleware=build_middleware(),
    )
    install_handlers(app)

    @app.get("/health", tags=["system"])
    def health(db: DbSession):
        db.execute(text("SELECT 1"))
        return {"status": "ok"}

    app.include_router(auth_public)
    app.include_router(auth_protected)
    app.include_router(users_router)
    app.include_router(requests_router)
    app.include_router(review_router)
    app.include_router(assignments_router)
    app.include_router(recruiter_router)
    app.include_router(evaluation_router)
    app.include_router(evaluation_public)
    app.include_router(evaluator_router)
    app.include_router(assessor_router)
    app.include_router(applications_router)
    app.include_router(applications_public)
    app.include_router(internal_router)
    app.include_router(decision_router)
    app.include_router(agent_router)
    app.include_router(reminders_router)
    app.include_router(notifications_router)
    app.include_router(supervision_router)
    return app


app = create_app()
