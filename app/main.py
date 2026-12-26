import logging
import time

from fastapi import Depends, FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy import inspect, text

from app.api.admin_api import router as admin_router, sync_router
from app.api.analytics_api import router as analytics_router
from app.api.auth_api import router as auth_router
from app.api.dashboard_api import router as dashboard_router
from app.api.job_api import router as job_router
from app.api.job_application_api import router as job_application_router
from app.api.learning_api import router as learning_router
from app.api.organization_api import invitation_router as organization_invitation_router, platform_router as organization_platform_router, router as organization_router
from app.api.employer_job_api import router as employer_job_router
from app.api.employer_job_submission_api import router as employer_job_submission_router
from app.api.employer_recruitment_api import router as employer_recruitment_router
from app.api.career_gps_api import public_router as career_gps_public_router, router as career_gps_router
from app.api.company_intelligence_api import company_target_router, public_router as companies_router, router as company_intelligence_router, startup_router
from app.api.resume_api import router as resume_router
from app.api.user_api import router as user_router

from app.api.roadmap_api import router as roadmap_router
from app.api.target_api import router as target_router
from app.api.mock_interview_api import assessment_router, router as mock_interview_router
from app.api.content_api import router as content_router
from app.api.coding_practice_api import router as coding_practice_router
from app.api.credential_api import admin_router as credential_admin_router, router as credential_router
from app.api.subscription_api import router as subscription_router
from app.api.notification_api import router as notification_router
from app.api.privacy_api import router as privacy_router
from app.api.reconciliation_api import router as reconciliation_router
from app.api.catalog_api import router as catalog_router

from app.core.config import settings
from app.core.logging_security import configure_sensitive_logging_filters
from app.core.operational_monitoring import emit_operational_event
from app.core.security import get_current_user, require_roles
from app.models.user import Role
from app.db.database import readiness_engine
from app.db.migrations.runner import MIGRATIONS

logger = logging.getLogger(__name__)

logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
configure_sensitive_logging_filters()


app = FastAPI(
    title="Smart Job Skill Gap Analyzer API",
    version="1.0.0",
)


READINESS_STATEMENT_TIMEOUT_MS = 3000


def readiness_snapshot(database_engine=None) -> dict[str, str | bool]:
    """Return a sanitized readiness result without exposing database details."""
    if database_engine is None:
        database_engine = readiness_engine
    try:
        with database_engine.connect() as connection:
            # Keep the timeout local to this short probe.  It prevents a
            # blocked catalog/query lock from holding a request worker while
            # leaving normal application transactions unchanged.
            with connection.begin():
                connection.execute(
                    text(
                        "SET LOCAL statement_timeout = "
                        f"'{READINESS_STATEMENT_TIMEOUT_MS}ms'"
                    )
                )
                connection.execute(
                    text(
                        "SET LOCAL lock_timeout = "
                        f"'{READINESS_STATEMENT_TIMEOUT_MS}ms'"
                    )
                )
                if "schema_migrations" not in inspect(connection).get_table_names():
                    return {"ready": False, "database": False, "migrations": False}
                connection.execute(text("SELECT 1"))
                versions = tuple(
                    connection.execute(
                        text("SELECT version FROM schema_migrations ORDER BY version")
                    ).scalars()
                )
                expected = tuple(migration.VERSION for migration in MIGRATIONS)
                if versions != expected:
                    return {"ready": False, "database": True, "migrations": False}
    except Exception:
        return {"ready": False, "database": False, "migrations": False}
    return {"ready": True, "database": True, "migrations": True}

# ======================================================
# Protected Routes
# ======================================================

protected = [Depends(require_roles(Role.USER))]

app.include_router(
    resume_router,
    dependencies=protected,
)

app.include_router(
    roadmap_router,
    dependencies=protected,
)
app.include_router(
    target_router,
    dependencies=protected,
)
app.include_router(
    career_gps_router,
    dependencies=protected,
)

app.include_router(
    job_router,
    dependencies=[Depends(get_current_user)],
)

app.include_router(
    job_application_router,
    dependencies=[Depends(get_current_user)],
)
app.include_router(company_intelligence_router, dependencies=[Depends(get_current_user)])
app.include_router(companies_router, dependencies=[Depends(get_current_user)])
app.include_router(startup_router, dependencies=[Depends(get_current_user)])
app.include_router(company_target_router, dependencies=[Depends(get_current_user)])

app.include_router(
    dashboard_router,
    dependencies=protected,
)

app.include_router(
    analytics_router,
    dependencies=protected,
)

app.include_router(
    learning_router,
    dependencies=protected,
)
app.include_router(mock_interview_router, dependencies=protected)
app.include_router(assessment_router, dependencies=protected)
app.include_router(content_router)
app.include_router(coding_practice_router)
app.include_router(credential_router)
app.include_router(credential_admin_router)
app.include_router(subscription_router)
app.include_router(notification_router)
app.include_router(privacy_router)
app.include_router(reconciliation_router)
app.include_router(catalog_router)

app.include_router(admin_router)
app.include_router(sync_router)
app.include_router(organization_router)
app.include_router(employer_job_router)
app.include_router(employer_job_submission_router)
app.include_router(employer_recruitment_router)
app.include_router(organization_invitation_router)
app.include_router(organization_platform_router)

# ======================================================
# Public Routes
# ======================================================


@app.get("/ready")
def readiness():
    started = time.monotonic()
    snapshot = readiness_snapshot()
    emit_operational_event(
        logger,
        "readiness_probe",
        level=logging.INFO if snapshot["ready"] else logging.WARNING,
        ready=snapshot["ready"],
        database=snapshot["database"],
        migrations=snapshot["migrations"],
        elapsed_ms=int((time.monotonic() - started) * 1000),
    )
    if not snapshot["ready"]:
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready"},
            headers={"Cache-Control": "no-store", "Pragma": "no-cache"},
        )
    return JSONResponse(
        status_code=200,
        content={"status": "ready"},
        headers={"Cache-Control": "no-store", "Pragma": "no-cache"},
    )

app.include_router(auth_router)
app.include_router(user_router)
app.include_router(career_gps_public_router)


@app.exception_handler(RequestValidationError)
async def redacted_sensitive_validation_handler(
    request: Request,
    exc: RequestValidationError,
):
    if not request.url.path.startswith(
        (
            "/auth/",
            "/organizations",
            "/job-submissions",
            "/organization-invitations/",
            "/platform/organizations",
        )
    ):
        return await request_validation_exception_handler(request, exc)
    errors = []
    for error in exc.errors():
        sanitized = dict(error)
        sanitized.pop("input", None)
        sanitized.pop("ctx", None)
        errors.append(sanitized)
    return JSONResponse(status_code=422, content={"detail": errors})


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)

    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers["Permissions-Policy"] = (
        "camera=(), microphone=(), geolocation=()"
    )
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    response.headers["Cross-Origin-Resource-Policy"] = "same-site"

    if request.url.path.startswith(
        (
            "/career-gps/readiness-card",
            "/job-submissions",
            "/organizations",
            "/subscriptions",
            "/webhooks/payment",
            "/notifications",
            "/health",
            "/ready",
        )
    ):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"

    if settings.ENVIRONMENT.lower() == "production":
        response.headers["Strict-Transport-Security"] = (
            "max-age=31536000; includeSubDomains"
        )
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self'; "
            "img-src 'self' data:; "
            "connect-src 'self'; "
            "font-src 'self'; "
            "frame-ancestors 'none'; "
            "base-uri 'self'; "
            "form-action 'self';"
        )

    return response


@app.exception_handler(SQLAlchemyError)
async def database_exception_handler(
    _: Request,
    exc: SQLAlchemyError,
):
    logger.exception(
        "Unhandled database error",
        exc_info=exc,
    )

    return JSONResponse(
        status_code=500,
        content={
            "detail": "A database error occurred"
        },
    )


@app.exception_handler(Exception)
async def unexpected_exception_handler(
    _: Request,
    exc: Exception,
):
    logger.exception(
        "Unhandled application error",
        exc_info=exc,
    )

    return JSONResponse(
        status_code=500,
        content={
            "detail": "An unexpected server error occurred"
        },
    )


app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip()
        for origin in settings.CORS_ORIGINS.split(",")
    ],
    allow_credentials=True,
    allow_methods=[
        "GET",
        "POST",
        "PUT",
        "PATCH",
        "DELETE",
        "OPTIONS",
    ],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "X-CSRF-Token",
    ],
)


@app.get("/")
def root():
    return {
        "message": "Smart Job Skill Gap Analyzer API",
        "version": "1.0.0",
    }


@app.get("/health", tags=["System"])
def health():
    return {"status": "ok"}
