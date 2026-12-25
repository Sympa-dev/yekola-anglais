from collections.abc import Callable
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

import app.modules.academy.router as academy_router
import app.modules.academy.service as academy_service
from app.core.config import Settings
from app.infrastructure.supabase.storage import get_storage_client
from app.modules.academy.models import Course, PdfImportJob
from app.modules.academy.service import AcademyService
from app.modules.users.models import Profile
from app.shared.enums.identity import RoleCode
from app.shared.utils.datetime_utils import utc_now


class FakePdfStorage:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.deleted: list[str] = []

    def upload_pdf(self, object_path: str, content: bytes, *, upsert: bool = False) -> dict:
        if object_path in self.objects and not upsert:
            raise AssertionError("unexpected duplicate object path")
        self.objects[object_path] = content
        return {"Key": object_path}

    def download_pdf(self, object_path: str) -> bytes:
        return self.objects[object_path]

    def delete_object(self, object_path: str) -> dict:
        self.deleted.append(object_path)
        self.objects.pop(object_path, None)
        return {"Key": object_path}


def _parsed_pdf(file_name: str, target_level: str, auto_structure: bool) -> dict:
    modules = [
        {
            "title": "Part one",
            "lessons": [
                {
                    "title": "Lesson one",
                    "type": "reading",
                    "durationMinutes": 15,
                    "sections": [],
                    "keyTakeaways": [],
                    "quizQuestions": [],
                }
            ],
        }
    ] if auto_structure else []
    return {
        "fileName": file_name,
        "totalPages": 1,
        "suggestedTitle": "Imported PDF Course",
        "objectives": [],
        "modules": modules,
    }


def _create_queued_job(
    db: Session,
    storage: FakePdfStorage,
    *,
    actor_id: UUID,
    auto_structure: bool = True,
) -> PdfImportJob:
    return AcademyService(db).create_pdf_import_job(
        file_name="source.pdf",
        pdf_bytes=b"%PDF-1.7 test payload",
        target_level="B1",
        auto_structure=auto_structure,
        actor_id=actor_id,
        storage=storage,
    )


def _seed_profile(db: Session) -> UUID:
    actor_id = uuid4()
    db.add(Profile(id=actor_id, email=f"{actor_id}@yekola.test"))
    db.commit()
    return actor_id


def test_pdf_import_job_persists_options_and_processes_idempotently(
    test_db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    actor_id = _seed_profile(test_db_session)
    storage = FakePdfStorage()
    job = _create_queued_job(test_db_session, storage, actor_id=actor_id, auto_structure=False)
    assert job.status == "queued"
    assert job.auto_structure is False

    parse_calls: list[tuple[str, bool]] = []

    def parse_pdf(_: bytes, *, file_name: str, target_level: str, auto_structure: bool) -> dict:
        parse_calls.append((file_name, auto_structure))
        return _parsed_pdf(file_name, target_level, auto_structure)

    monkeypatch.setattr(academy_service, "parse_pdf_to_course_draft", parse_pdf)
    service = AcademyService(test_db_session)
    completed = service.process_pdf_import_job(job.id, storage=storage)

    assert completed.status == "completed"
    assert completed.course_id is not None
    assert parse_calls == [("source.pdf", False)]
    assert test_db_session.scalar(
        select(func.count()).select_from(Course).where(Course.source_pdf_key == job.file_key)
    ) == 1

    duplicate_delivery = service.process_pdf_import_job(job.id, storage=storage)
    assert duplicate_delivery.status == "completed"
    assert parse_calls == [("source.pdf", False)]
    assert test_db_session.scalar(
        select(func.count()).select_from(Course).where(Course.source_pdf_key == job.file_key)
    ) == 1


def test_pdf_import_failure_is_persisted_without_partial_course(
    test_db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    actor_id = _seed_profile(test_db_session)
    storage = FakePdfStorage()
    job = _create_queued_job(test_db_session, storage, actor_id=actor_id)

    def parse_failure(*_: object, **__: object) -> dict:
        raise ValueError("unsafe parser detail")

    monkeypatch.setattr(academy_service, "parse_pdf_to_course_draft", parse_failure)
    failed = AcademyService(test_db_session).process_pdf_import_job(job.id, storage=storage)

    assert failed.status == "failed"
    assert failed.error_message == "PDF import failed; verify that the file is a valid, readable PDF."
    assert "unsafe parser detail" not in failed.error_message
    assert failed.course_id is None
    assert test_db_session.scalar(
        select(func.count()).select_from(Course).where(Course.source_pdf_key == job.file_key)
    ) == 0


def test_stale_processing_job_can_be_reclaimed_after_worker_crash(
    test_db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    actor_id = _seed_profile(test_db_session)
    storage = FakePdfStorage()
    job = _create_queued_job(test_db_session, storage, actor_id=actor_id)
    job.status = "processing"
    job.processing_started_at = utc_now() - timedelta(hours=1)
    test_db_session.commit()

    def parse_pdf(_: bytes, *, file_name: str, target_level: str, auto_structure: bool) -> dict:
        return _parsed_pdf(file_name, target_level, auto_structure)

    monkeypatch.setattr(academy_service, "parse_pdf_to_course_draft", parse_pdf)

    reclaimed = AcademyService(test_db_session).process_pdf_import_job(job.id, storage=storage)

    assert reclaimed.status == "completed"
    assert reclaimed.course_id is not None


def test_active_duplicate_delivery_does_not_start_second_processor(
    test_db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    actor_id = _seed_profile(test_db_session)
    storage = FakePdfStorage()
    job = _create_queued_job(test_db_session, storage, actor_id=actor_id)
    job.status = "processing"
    job.processing_started_at = utc_now()
    test_db_session.commit()

    def unexpected_parse(*_: object, **__: object) -> dict:
        raise AssertionError("a live job must not be processed twice")

    monkeypatch.setattr(academy_service, "parse_pdf_to_course_draft", unexpected_parse)
    duplicate = AcademyService(test_db_session).process_pdf_import_job(job.id, storage=storage)

    assert duplicate.status == "processing"


def test_async_pdf_upload_dispatches_job_id_and_returns_accepted(
    client: TestClient,
    make_token: Callable[..., str],
    seed_user_with_role: Callable[..., Profile],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    admin_id = uuid4()
    seed_user_with_role(admin_id, RoleCode.ADMIN)
    storage = FakePdfStorage()
    client.app.dependency_overrides[get_storage_client] = lambda: storage
    monkeypatch.setattr(
        academy_router,
        "get_settings",
        lambda: Settings(PDF_IMPORT_ASYNC_ENABLED=True),
    )
    dispatched: list[UUID] = []
    monkeypatch.setattr(academy_router, "dispatch_pdf_import", dispatched.append)

    response = client.post(
        "/api/v1/admin/courses/import-pdf",
        headers={"Authorization": f"Bearer {make_token(user_id=admin_id)}"},
        files={"file": ("lesson.pdf", b"%PDF-1.7 fake PDF", "application/pdf")},
        data={"targetLevel": "B1", "autoStructure": "false"},
    )

    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "queued"
    assert body["autoStructure"] is False
    assert dispatched == [UUID(body["jobId"])]
    assert len(storage.objects) == 1


def test_sync_pdf_fallback_returns_completed_job(
    client: TestClient,
    make_token: Callable[..., str],
    seed_user_with_role: Callable[..., Profile],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    admin_id = uuid4()
    seed_user_with_role(admin_id, RoleCode.ADMIN)
    storage = FakePdfStorage()
    client.app.dependency_overrides[get_storage_client] = lambda: storage
    monkeypatch.setattr(
        academy_router,
        "get_settings",
        lambda: Settings(PDF_IMPORT_ASYNC_ENABLED=False),
    )

    def parse_pdf(_: bytes, *, file_name: str, target_level: str, auto_structure: bool) -> dict:
        return _parsed_pdf(file_name, target_level, auto_structure)

    monkeypatch.setattr(academy_service, "parse_pdf_to_course_draft", parse_pdf)

    response = client.post(
        "/api/v1/admin/courses/import-pdf",
        headers={"Authorization": f"Bearer {make_token(user_id=admin_id)}"},
        files={"file": ("lesson.pdf", b"%PDF-1.7 fake PDF", "application/pdf")},
        data={"targetLevel": "B1", "autoStructure": "true"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "completed"
    assert response.json()["courseId"] is not None
    assert response.json()["autoStructure"] is True


def test_failed_pdf_dispatch_marks_job_failed_and_cleans_upload(
    client: TestClient,
    make_token: Callable[..., str],
    seed_user_with_role: Callable[..., Profile],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    admin_id = uuid4()
    seed_user_with_role(admin_id, RoleCode.ADMIN)
    storage = FakePdfStorage()
    client.app.dependency_overrides[get_storage_client] = lambda: storage
    monkeypatch.setattr(
        academy_router,
        "get_settings",
        lambda: Settings(PDF_IMPORT_ASYNC_ENABLED=True),
    )

    def dispatch_failure(_: UUID) -> None:
        raise RuntimeError("broker secret or connection details")

    monkeypatch.setattr(academy_router, "dispatch_pdf_import", dispatch_failure)
    response = client.post(
        "/api/v1/admin/courses/import-pdf",
        headers={"Authorization": f"Bearer {make_token(user_id=admin_id)}"},
        files={"file": ("lesson.pdf", b"%PDF-1.7 fake PDF", "application/pdf")},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "failed"
    assert response.json()["errorMessage"] == (
        "PDF import worker is unavailable; retry the import later."
    )
    assert not storage.objects
    assert len(storage.deleted) == 1
