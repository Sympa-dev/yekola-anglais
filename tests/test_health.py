from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

PREVIEW_ORIGINS = [
    "https://ais-dev-trfyunfhbdstqujzaimczn-182264899080.europe-west2.run.app",
    "https://ais-pre-trfyunfhbdstqujzaimczn-182264899080.europe-west2.run.app",
]


def test_health_endpoint_returns_ok(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert "X-Request-ID" in response.headers
    assert "X-Correlation-ID" in response.headers
    assert "X-Response-Time-Ms" in response.headers


def test_ready_endpoint_reports_unconfigured_honestly(monkeypatch) -> None:
    from app.core import config as config_module

    config_module.get_settings.cache_clear()
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_JWT_JWKS_URL", raising=False)
    monkeypatch.delenv("SUPABASE_JWT_SECRET", raising=False)
    monkeypatch.delenv("SUPABASE_DB_URL", raising=False)
    monkeypatch.delenv("REDIS_URL", raising=False)

    # Clear cached settings and ignore local .env so create_app reflects empty env
    config_module.get_settings.cache_clear()
    monkeypatch.setattr(
        "app.main.get_settings",
        lambda: Settings(_env_file=None),
    )
    app = create_app()
    with TestClient(app) as unconfigured_client:
        response = unconfigured_client.get("/ready")

    assert response.status_code == 503
    data = response.json()
    assert data["status"] == "not_ready"
    assert data["dependencies"]["database"]["status"] == "not_configured"
    assert data["dependencies"]["supabase_auth"]["status"] == "not_configured"
    assert data["dependencies"]["redis"]["status"] == "not_configured"
    assert data["dependencies"]["cloudflare_r2"]["status"] == "not_configured"


def test_settings_parses_comma_separated_cors() -> None:
    origins = Settings.parse_cors_origins("https://a.example.com, https://b.example.com")
    assert origins == ["https://a.example.com", "https://b.example.com"]


def test_settings_parses_wildcard_cors() -> None:
    assert Settings.parse_cors_origins("*") == ["*"]


def test_default_cors_origins_include_exact_preview_urls() -> None:
    settings = Settings(_env_file=None)
    assert PREVIEW_ORIGINS[0] in settings.CORS_ORIGINS
    assert PREVIEW_ORIGINS[1] in settings.CORS_ORIGINS
    assert all(not origin.endswith("/") for origin in PREVIEW_ORIGINS)


def test_preview_origins_pass_preflight_and_unlisted_origin_is_rejected(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.main.get_settings",
        lambda: Settings(CORS_ORIGINS=PREVIEW_ORIGINS),
    )
    app = create_app()
    with TestClient(app) as cors_client:
        accepted = [
            cors_client.options(
                "/api/v1/auth/me",
                headers={
                    "Origin": origin,
                    "Access-Control-Request-Method": "GET",
                    "Access-Control-Request-Headers": "authorization",
                },
            )
            for origin in PREVIEW_ORIGINS
        ]
        rejected = cors_client.options(
            "/api/v1/auth/me",
            headers={
                "Origin": "https://unlisted-preview.example",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "authorization",
            },
        )

    for response, origin in zip(accepted, PREVIEW_ORIGINS, strict=True):
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == origin
    assert rejected.status_code == 400
    assert "access-control-allow-origin" not in rejected.headers


def test_wildcard_cors_preflight_allows_any_origin_without_credentials(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.main.get_settings",
        lambda: Settings(CORS_ORIGINS=["*"]),
    )
    app = create_app()
    with TestClient(app) as wildcard_client:
        response = wildcard_client.options(
            "/api/v1/auth/me",
            headers={
                "Origin": "https://preview.example",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "authorization",
            },
        )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "*"
    assert "access-control-allow-credentials" not in response.headers
    assert "authorization" in response.headers["access-control-allow-headers"].lower()

