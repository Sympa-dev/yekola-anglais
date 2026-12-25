from uuid import UUID

from app.infrastructure.database.session import get_session_factory
from app.infrastructure.supabase.storage import get_storage_client
from app.modules.academy.service import AcademyService
from app.workers.celery_app import celery_app


@celery_app.task(name="app.workers.tasks.process_pdf_import")
def process_pdf_import(job_id: str) -> dict[str, str | None]:
    """Process a queued PDF import and return a small task result."""
    factory = get_session_factory()
    with factory() as db:
        job = AcademyService(db).process_pdf_import_job(
            UUID(job_id),
            storage=get_storage_client(),
        )
        return {
            "jobId": str(job.id),
            "status": job.status,
            "courseId": str(job.course_id) if job.course_id else None,
        }
