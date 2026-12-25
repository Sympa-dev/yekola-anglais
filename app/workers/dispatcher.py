from uuid import UUID


def dispatch_pdf_import(job_id: UUID) -> None:
    """Send a durable PDF job ID to Celery; never send PDF bytes through Redis."""
    from app.workers.celery_app import celery_app

    celery_app.send_task(
        "app.workers.tasks.process_pdf_import",
        args=[str(job_id)],
    )


def dispatch_email(
    *,
    to_email: str,
    subject: str,
    text_body: str,
    html_body: str | None = None,
) -> None:
    """Queue an email payload without placing SMTP credentials in task arguments."""
    from app.workers.celery_app import celery_app

    celery_app.send_task(
        "app.workers.email_tasks.send_email",
        kwargs={
            "to_email": to_email,
            "subject": subject,
            "text_body": text_body,
            "html_body": html_body,
        },
    )
