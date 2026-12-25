import smtplib

from celery import shared_task

from app.infrastructure.email.smtp import send_smtp_email


@shared_task(
    name="app.workers.email_tasks.send_email",
    autoretry_for=(OSError, smtplib.SMTPException),
    retry_backoff=True,
    retry_backoff_max=300,
    retry_jitter=True,
    max_retries=5,
)
def send_email(
    *,
    to_email: str,
    subject: str,
    text_body: str,
    html_body: str | None = None,
) -> dict[str, str]:
    """Send one transactional email; transient SMTP/network errors are retried by Celery."""
    send_smtp_email(
        to_email=to_email,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
    )
    return {"status": "sent"}
