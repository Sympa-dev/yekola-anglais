from collections.abc import Generator
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.core.exceptions import ServiceUnavailableException
from app.shared.schemas.common import DependencyStatus


def create_db_engine(settings: Settings) -> Engine:
    url = settings.effective_db_url
    if not url:
        raise ServiceUnavailableException(
            "Database is not configured. Set SUPABASE_DB_URL in your environment.",
            code="DATABASE_NOT_CONFIGURED",
        )
    engine_kwargs: dict = {
        "echo": settings.DB_ECHO,
        "pool_pre_ping": True,
    }
    if url.startswith("sqlite"):
        engine_kwargs["connect_args"] = {"check_same_thread": False}
    else:
        engine_kwargs["pool_size"] = settings.DB_POOL_SIZE
        engine_kwargs["max_overflow"] = settings.DB_MAX_OVERFLOW
    return create_engine(url, **engine_kwargs)


@lru_cache
def get_engine() -> Engine:
    return create_db_engine(get_settings())


def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLAlchemy Session."""
    factory = get_session_factory()
    session = factory()
    try:
        yield session
    finally:
        session.close()


def check_database_health(settings: Settings) -> DependencyStatus:
    if not settings.effective_db_url:
        return DependencyStatus(
            configured=False,
            status="not_configured",
            detail="SUPABASE_DB_URL is not set",
        )
    try:
        engine = get_engine()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return DependencyStatus(configured=True, status="ok")
    except Exception as exc:
        return DependencyStatus(
            configured=True,
            status="unavailable",
            detail=f"Database connection failed: {type(exc).__name__}",
        )

