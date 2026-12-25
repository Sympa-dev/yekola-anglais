import sys
import types
from unittest.mock import Mock

import pytest

import app.infrastructure.email.smtp as smtp_module
from app.core.config import Settings
from app.infrastructure.email.smtp import EmailConfigurationError, send_smtp_email


class FakeSMTP:
    def __init__(self, *args, **kwargs) -> None:
        self.connection_args = args
        self.connection_kwargs = kwargs
        self.calls: list[tuple] = []
        self.message = None

    def __enter__(self):
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def ehlo(self) -> None:
        self.calls.append(("ehlo",))

    def starttls(self, *, context) -> None:
        self.calls.append(("starttls", context))

    def login(self, username: str, password: str) -> None:
        self.calls.append(("login", username, password))

    def send_message(self, message) -> None:
        self.message = message
        self.calls.append(("send_message",))


@pytest.fixture

def smtp_settings() -> Settings:
    return Settings(
        SMTP_HOST="smtp.test.invalid",
        SMTP_PORT=587,
        SMTP_USER="worker@example.com",
        SMTP_PASSWORD="test-only-password",
        SMTP_USE_TLS=True,
        EMAIL_FROM="noreply@example.com",
    )


def test_send_smtp_email_uses_starttls_auth_and_multipart(
    monkeypatch: pytest.MonkeyPatch,
    smtp_settings: Settings,
) -> None:
    fake_smtp = FakeSMTP()

    def smtp_factory(*args, **kwargs):
        fake_smtp.connection_args = args
        fake_smtp.connection_kwargs = kwargs
        return fake_smtp

    monkeypatch.setattr(smtp_module.smtplib, "SMTP", smtp_factory)
    monkeypatch.setattr(smtp_module.ssl, "create_default_context", lambda: "test-tls-context")

    send_smtp_email(
        to_email="learner@example.com",
        subject="Welcome",
        text_body="Welcome to YeKola.",
        html_body="<p>Welcome to YeKola.</p>",
        settings=smtp_settings,
    )

    assert fake_smtp.connection_args == ("smtp.test.invalid", 587)
    assert fake_smtp.connection_kwargs["timeout"] == 15
    assert fake_smtp.calls == [
        ("ehlo",),
        ("starttls", "test-tls-context"),
        ("ehlo",),
        ("login", "worker@example.com", "test-only-password"),
        ("send_message",),
    ]
    assert fake_smtp.message["From"] == "noreply@example.com"
    assert fake_smtp.message["To"] == "learner@example.com"
    assert fake_smtp.message["Subject"] == "Welcome"
    assert fake_smtp.message.get_body(preferencelist=("plain",)).get_content().strip() == (
        "Welcome to YeKola."
    )
    assert fake_smtp.message.get_body(preferencelist=("html",)).get_content().strip() == (
        "<p>Welcome to YeKola.</p>"
    )


def test_send_smtp_email_rejects_missing_config_and_invalid_recipient(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    no_host = Settings(SMTP_HOST=None)
    with pytest.raises(EmailConfigurationError, match="SMTP_HOST"):
        send_smtp_email(
            to_email="learner@example.com",
            subject="Welcome",
            text_body="Hello",
            settings=no_host,
        )

    smtp_factory = Mock()
    monkeypatch.setattr(smtp_module.smtplib, "SMTP", smtp_factory)
    with pytest.raises(ValueError, match="recipient"):
        send_smtp_email(
            to_email="not-an-email",
            subject="Welcome",
            text_body="Hello",
            settings=Settings(SMTP_HOST="smtp.test.invalid"),
        )
    smtp_factory.assert_not_called()


def test_celery_email_task_delegates_to_smtp_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.workers import email_tasks

    deliver = Mock()
    monkeypatch.setattr(email_tasks, "send_smtp_email", deliver)

    result = email_tasks.send_email.run(
        to_email="learner@example.com",
        subject="Welcome",
        text_body="Hello",
        html_body="<p>Hello</p>",
    )

    assert result == {"status": "sent"}
    deliver.assert_called_once_with(
        to_email="learner@example.com",
        subject="Welcome",
        text_body="Hello",
        html_body="<p>Hello</p>",
    )
    assert email_tasks.send_email.max_retries == 5


def test_dispatch_email_queues_payload_without_smtp_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_celery_app = types.ModuleType("app.workers.celery_app")
    fake_celery_app.celery_app = types.SimpleNamespace(send_task=Mock())
    monkeypatch.setitem(sys.modules, "app.workers.celery_app", fake_celery_app)

    from app.workers.dispatcher import dispatch_email

    dispatch_email(
        to_email="learner@example.test",
        subject="Welcome",
        text_body="Hello",
    )

    fake_celery_app.celery_app.send_task.assert_called_once_with(
        "app.workers.email_tasks.send_email",
        kwargs={
            "to_email": "learner@example.test",
            "subject": "Welcome",
            "text_body": "Hello",
            "html_body": None,
        },
    )
