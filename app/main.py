from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.router import api_v1_router
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.infrastructure.cache.redis_client import check_redis_health
from app.infrastructure.database.session import check_database_health
from app.infrastructure.supabase.storage import check_supabase_storage_health
from app.shared.schemas.common import DependencyStatus, HealthResponse, ReadinessResponse


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)
    allow_all_origins = "*" in settings.CORS_ORIGINS

    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        debug=settings.APP_DEBUG,
        docs_url="/docs" if settings.APP_ENV != "production" else None,
        redoc_url="/redoc" if settings.APP_ENV != "production" else None,
        openapi_url="/openapi.json" if settings.APP_ENV != "production" else None,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"] if allow_all_origins else settings.CORS_ORIGINS,
        allow_credentials=not allow_all_origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID", "X-Correlation-ID", "X-Response-Time-Ms"],
    )
    app.add_middleware(RequestContextMiddleware)

    register_exception_handlers(app)

    @app.get("/health", response_model=HealthResponse, tags=["Observability"])
    def health() -> HealthResponse:
        return HealthResponse(
            status="ok",
            service=settings.APP_NAME,
            environment=settings.APP_ENV,
            version=settings.APP_VERSION,
        )

    @app.get("/ready", response_model=ReadinessResponse, tags=["Observability"])
    def readiness() -> JSONResponse:
        db_status = check_database_health(settings)
        redis_status = check_redis_health(settings)
        auth_status = DependencyStatus(
            configured=settings.is_supabase_auth_configured,
            status="ok" if settings.is_supabase_auth_configured else "not_configured",
            detail=(
                None
                if settings.is_supabase_auth_configured
                else "Set SUPABASE_URL / SUPABASE_JWT_JWKS_URL or SUPABASE_JWT_SECRET"
            ),
        )
        r2_status = DependencyStatus(
            configured=settings.is_r2_configured,
            status="ok" if settings.is_r2_configured else "not_configured",
            detail=None if settings.is_r2_configured else "Cloudflare R2 scheduled for Phase 2",
        )
        storage_status = check_supabase_storage_health(settings)

        dependencies = {
            "database": db_status,
            "supabase_auth": auth_status,
            "supabase_storage": storage_status,
            "redis": redis_status,
            "cloudflare_r2": r2_status,
        }

        if db_status.status == "ok" and auth_status.status == "ok":
            overall = "ready" if redis_status.status == "ok" else "degraded"
            http_code = status.HTTP_200_OK
        else:
            overall = "not_ready"
            http_code = status.HTTP_503_SERVICE_UNAVAILABLE

        payload = ReadinessResponse(
            status=overall,
            service=settings.APP_NAME,
            dependencies=dependencies,
        )
        return JSONResponse(status_code=http_code, content=payload.model_dump(mode="json"))

    app.include_router(api_v1_router, prefix=settings.API_V1_PREFIX)
    return app


app = create_app()

