from functools import lru_cache

import httpx

from app.core.config import Settings, get_settings
from app.core.exceptions import ServiceUnavailableException
from app.shared.schemas.common import DependencyStatus


class SupabaseStorageClient:
    """Server-side client for Supabase Storage REST API (PDF uploads & signed URLs)."""

    def __init__(self, settings: Settings, timeout: float = 30.0) -> None:
        self._settings = settings
        self._base_url = (
            f"{settings.SUPABASE_URL.rstrip('/')}/storage/v1" if settings.SUPABASE_URL else ""
        )
        self._service_key = settings.SUPABASE_SERVICE_ROLE_KEY or ""
        self._bucket = settings.SUPABASE_STORAGE_BUCKET
        self._timeout = timeout

    def _ensure_configured(self) -> None:
        if not self._settings.is_supabase_storage_configured:
            raise ServiceUnavailableException(
                "Supabase Storage is not configured. "
                "Set SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, and SUPABASE_STORAGE_BUCKET.",
                code="STORAGE_NOT_CONFIGURED",
            )

    def _headers(self, content_type: str | None = None) -> dict[str, str]:
        headers = {
            "apikey": self._service_key,
            "Authorization": f"Bearer {self._service_key}",
        }
        if content_type:
            headers["Content-Type"] = content_type
        return headers

    def list_buckets(self) -> list[dict]:
        self._ensure_configured()
        response = httpx.get(
            f"{self._base_url}/bucket",
            headers=self._headers(),
            timeout=self._timeout,
        )
        response.raise_for_status()
        return response.json()

    def ensure_bucket(
        self,
        bucket: str | None = None,
        *,
        public: bool = False,
        file_size_limit: int = 20 * 1024 * 1024,
        allowed_mime_types: list[str] | None = None,
    ) -> dict:
        self._ensure_configured()
        target = bucket or self._bucket
        existing = {b.get("name") for b in self.list_buckets()}
        if target in existing:
            return {"name": target, "created": False}

        payload: dict = {
            "id": target,
            "name": target,
            "public": public,
            "file_size_limit": file_size_limit,
            "allowed_mime_types": allowed_mime_types or ["application/pdf"],
        }
        response = httpx.post(
            f"{self._base_url}/bucket",
            headers=self._headers("application/json"),
            json=payload,
            timeout=self._timeout,
        )
        response.raise_for_status()
        return {"name": target, "created": True, **response.json()}

    def upload_pdf(
        self,
        object_path: str,
        content: bytes,
        *,
        bucket: str | None = None,
        upsert: bool = False,
    ) -> dict:
        self._ensure_configured()
        target = bucket or self._bucket
        clean_path = object_path.lstrip("/")
        headers = self._headers("application/pdf")
        if upsert:
            headers["x-upsert"] = "true"
        response = httpx.post(
            f"{self._base_url}/object/{target}/{clean_path}",
            headers=headers,
            content=content,
            timeout=self._timeout,
        )
        response.raise_for_status()
        return response.json()

    def download_pdf(self, object_path: str, *, bucket: str | None = None) -> bytes:
        self._ensure_configured()
        target = bucket or self._bucket
        clean_path = object_path.lstrip("/")
        response = httpx.get(
            f"{self._base_url}/object/{target}/{clean_path}",
            headers=self._headers(),
            timeout=self._timeout,
        )
        response.raise_for_status()
        return response.content

    def create_signed_url(
        self,
        object_path: str,
        *,
        expires_in: int = 3600,
        bucket: str | None = None,
    ) -> str:
        self._ensure_configured()
        target = bucket or self._bucket
        clean_path = object_path.lstrip("/")
        response = httpx.post(
            f"{self._base_url}/object/sign/{target}/{clean_path}",
            headers=self._headers("application/json"),
            json={"expiresIn": expires_in},
            timeout=self._timeout,
        )
        response.raise_for_status()
        signed_path = response.json()["signedURL"]
        return f"{self._base_url}{signed_path}"

    def delete_object(self, object_path: str, *, bucket: str | None = None) -> dict:
        self._ensure_configured()
        target = bucket or self._bucket
        clean_path = object_path.lstrip("/")
        response = httpx.delete(
            f"{self._base_url}/object/{target}/{clean_path}",
            headers=self._headers(),
            timeout=self._timeout,
        )
        response.raise_for_status()
        return response.json()


@lru_cache
def get_storage_client() -> SupabaseStorageClient:
    return SupabaseStorageClient(get_settings())


def check_supabase_storage_health(settings: Settings) -> DependencyStatus:
    if not settings.is_supabase_storage_configured:
        return DependencyStatus(
            configured=False,
            status="not_configured",
            detail="Set SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, and SUPABASE_STORAGE_BUCKET",
        )
    try:
        client = SupabaseStorageClient(settings, timeout=5.0)
        client.list_buckets()
        return DependencyStatus(configured=True, status="ok")
    except Exception as exc:
        return DependencyStatus(
            configured=True,
            status="unavailable",
            detail=f"Supabase Storage check failed: {type(exc).__name__}",
        )

