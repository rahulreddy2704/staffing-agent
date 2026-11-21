import logging

import redis
from fastapi import APIRouter, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app import __version__
from app import models as _models  # noqa: F401  (register every table before the first query)
from app.ai.audit import AiScopeMiddleware
from app.core import log_redaction
from app.core.config import get_settings
from app.core.csrf import OriginCheckMiddleware
from app.core.db import get_engine
from app.core.errors import DomainError
from app.core.limits import ApiRateLimitMiddleware, BodySizeLimitMiddleware
from app.core.monitoring import init_monitoring
from app.events.router import router as activities_router
from app.modules.analytics.router import router as analytics_router
from app.modules.ats.router import router as ats_router
from app.modules.auth.router import router as auth_router
from app.modules.bench.router import router as bench_router
from app.modules.billing.router import router as billing_router
from app.modules.branding.router import MAX_LOGO_REQUEST_BYTES
from app.modules.branding.router import router as branding_router
from app.modules.candidates import router as candidates
from app.modules.clients.router import router as clients_router
from app.modules.confirmations.router import router as confirmations_router
from app.modules.extension.router import router as extension_router
from app.modules.hotlists.router import router as hotlists_router
from app.modules.jobs import router as jobs
from app.modules.mailboxes.router import router as mailboxes_router
from app.modules.matching.router import router as matching_router
from app.modules.nudges.router import router as nudges_router
from app.modules.onboarding.router import router as onboarding_router
from app.modules.outreach.router import router as outreach_router
from app.modules.preparation.router import router as preparation_router
from app.modules.prescreen.router import router as prescreen_router
from app.modules.reactivation.router import router as reactivation_router
from app.modules.requirements.router import router as requirements_router
from app.modules.retention.router import router as retention_router
from app.modules.scheduling.router import router as scheduling_router
from app.modules.sources.router import router as sources_router
from app.modules.submissions.router import router as submissions_router
from app.modules.submittals.router import router as submittals_router
from app.modules.vendor_contacts.router import router as vendor_contacts_router
from app.modules.vendors.router import router as vendors_router

API_PREFIX = "/api/v1"
logger = logging.getLogger(__name__)

health_router = APIRouter(tags=["health"])


def _database() -> str:
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return "ok"
    except SQLAlchemyError:
        logger.exception("health check: database unavailable")
        return "unavailable"


def _redis() -> str:
    client = redis.Redis.from_url(
        get_settings().redis_url, socket_connect_timeout=2, socket_timeout=2
    )
    try:
        client.ping()
        return "ok"
    except redis.RedisError:
        logger.exception("readiness check: redis unavailable")
        return "unavailable"
    finally:
        client.close()


@health_router.get("/health")
def health() -> JSONResponse:
    database = _database()
    healthy = database == "ok"
    return JSONResponse(
        {"status": "ok" if healthy else "degraded", "database": database, "version": __version__},
        status_code=200 if healthy else 503,
    )


@health_router.get("/health/ready")
def ready() -> JSONResponse:
    """Ready for traffic: the database and Redis (the task queue) both answer."""
    checks = {"database": _database(), "redis": _redis()}
    healthy = set(checks.values()) == {"ok"}
    return JSONResponse(
        {"status": "ok" if healthy else "degraded", **checks, "version": __version__},
        status_code=200 if healthy else 503,
    )


async def _domain_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, DomainError)
    headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None
    return JSONResponse({"detail": exc.message}, status_code=exc.status_code, headers=headers)


def create_app() -> FastAPI:
    settings = get_settings()
    init_monitoring(settings)
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # The database role is checked on every new connection (app/core/db.py).
    public_docs = settings.environment != "production"
    app = FastAPI(
        title="StaffPilot API",
        version=__version__,
        docs_url="/api/docs" if public_docs else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if public_docs else None,
    )
    # The web app calls the API through its own origin (Next.js rewrites), so CORS only
    # matters for direct browser clients listed in CORS_ORIGINS.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )
    app.add_middleware(OriginCheckMiddleware)
    app.add_middleware(ApiRateLimitMiddleware)
    app.add_middleware(AiScopeMiddleware)
    # Uploads get room; every other body is small JSON.
    app.add_middleware(
        BodySizeLimitMiddleware,
        routes=[
            (f"{API_PREFIX}/candidate-imports/resumes", candidates.MAX_RESUME_REQUEST_BYTES),
            (f"{API_PREFIX}/candidate-imports/csv", candidates.MAX_CSV_REQUEST_BYTES),
            (f"{API_PREFIX}/candidates/[^/]+/resumes", candidates.MAX_SINGLE_RESUME_REQUEST_BYTES),
            (f"{API_PREFIX}/agency/branding/logo", MAX_LOGO_REQUEST_BYTES),
            (f"{API_PREFIX}/inbound/email/[^/]+", jobs.MAX_INBOUND_REQUEST_BYTES),
        ],
    )
    app.add_exception_handler(DomainError, _domain_error)
    routers = (
        health_router,
        auth_router,
        activities_router,
        candidates.router,
        clients_router,
        jobs.router,
        matching_router,
        outreach_router,
        prescreen_router,
        reactivation_router,
        scheduling_router,
        bench_router,
        sources_router,
        requirements_router,
        vendors_router,
        hotlists_router,
        preparation_router,
        submissions_router,
        submittals_router,
        vendor_contacts_router,
        confirmations_router,
        analytics_router,
        mailboxes_router,
        extension_router,
        nudges_router,
        retention_router,
        billing_router,
        branding_router,
        onboarding_router,
        ats_router,
    )
    for router in routers:
        app.include_router(router, prefix=API_PREFIX)
    return app


log_redaction.install()
app = create_app()
