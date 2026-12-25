import smtplib
import ssl
from email.message import EmailMessage
from typing import Any

from email_validator import EmailNotValidError, validate_email

from app.core.config import Settings, get_settings


class EmailConfigurationError(ValueError):
    """Raised when SMTP delivery cannot be safely configured."""


def _validated_address(value: str, field_name: str) -> str:
    try:
        return validate_email(value, check_deliverability=False).normalized
    except EmailNotValidError as exc:
        raise ValueError(f"Invalid {field_name} email address") from exc


def send_smtp_email(
    *,
    to_email: str,
    subject: str,
    text_body: str,
    html_body: str | None = None,
    settings: Settings | None = None,
) -> None:
    """Deliver one plain-text/optional-HTML message using configured SMTP."""
    config = settings or get_settings()
    host = config.SMTP_HOST.strip() if config.SMTP_HOST else ""
    if not host:
        raise EmailConfigurationError("SMTP_HOST must be configured before sending email")
    if config.SMTP_USE_TLS and config.SMTP_USE_SSL:
        raise EmailConfigurationError("Choose STARTTLS or SMTP-over-SSL, not both")

    username = config.SMTP_USER.strip() if config.SMTP_USER else ""
    password = config.SMTP_PASSWORD or ""
    if bool(username) != bool(password):
        raise EmailConfigurationError("SMTP_USER and SMTP_PASSWORD must be configured together")
    if not subject.strip():
        raise ValueError("Email subject must not be empty")
    if not text_body and not html_body:
        raise ValueError("Email must contain a text or HTML body")

    message = EmailMessage()
    message["From"] = _validated_address(config.EMAIL_FROM, "sender")
    message["To"] = _validated_address(to_email, "recipient")
    message["Subject"] = subject.strip()
    message.set_content(text_body)
    if html_body:
        message.add_alternative(html_body, subtype="html")

    if config.SMTP_USE_SSL:
        connection: Any = smtplib.SMTP_SSL(
            host,
            config.SMTP_PORT,
            timeout=config.SMTP_TIMEOUT_SECONDS,
            context=ssl.create_default_context(),
        )
    else:
        connection = smtplib.SMTP(
            host,
            config.SMTP_PORT,
            timeout=config.SMTP_TIMEOUT_SECONDS,
        )

    with connection as smtp:
        smtp.ehlo()
        if config.SMTP_USE_TLS:
            smtp.starttls(context=ssl.create_default_context())
            smtp.ehlo()
        if username:
            smtp.login(username, password)
        smtp.send_message(message)
