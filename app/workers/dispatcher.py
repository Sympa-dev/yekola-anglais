from uuid import UUID


def dispatch_pdf_import(job_id: UUID) -> None:
    """Send a durable PDF job ID to Celery; never send PDF bytes through Redis."""
    from app.workers.celery_app import celery_app

    celery_app.send_task(
        "app.workers.tasks.process_pdf_import",
        args=[str(job_id)],
    )
