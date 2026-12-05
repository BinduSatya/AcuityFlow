import smtplib
import ssl
from unittest.mock import Mock

import pytest

from app.config import Settings
from app.mail import MailDeliveryError, mail_enabled, send_mail


def test_google_mail_sends_one_multipart_message_after_starttls(monkeypatch):
    monkeypatch.setenv("GOOGLE_APP_PASSWORD", "abcd efgh ijkl mnop")
    monkeypatch.setenv("GOOGLE_MAIL_SENDER", "sender@example.com")
    settings = Settings(_env_file=None)
    smtp = Mock()
    monkeypatch.setattr("app.mail.smtplib.SMTP", smtp)

    send_mail(
        settings,
        recipient="recipient@example.com",
        subject="Daily check-in",
        text_body="Your check-in is ready.",
        html_body="<p>Your check-in is ready.</p>",
        message_id="<checkin-123@example.com>",
    )

    smtp.assert_called_once_with("smtp.gmail.com", 587, timeout=10)
    connection = smtp.return_value
    assert [call[0] for call in connection.method_calls] == [
        "starttls",
        "login",
        "send_message",
        "close",
    ]
    context = connection.starttls.call_args.kwargs["context"]
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname
    connection.login.assert_called_once_with("sender@example.com", "abcdefghijklmnop")
    message = connection.send_message.call_args.args[0]
    assert connection.send_message.call_args.kwargs == {
        "from_addr": "sender@example.com",
        "to_addrs": ["recipient@example.com"],
    }
    assert message["From"] == "AcuityFlow <sender@example.com>"
    assert message["To"] == "recipient@example.com"
    assert message["Message-ID"] == "<checkin-123@example.com>"
    assert message.get_body(("plain",)).get_content().strip() == "Your check-in is ready."
    assert message.get_body(("html",)).get_content().strip() == "<p>Your check-in is ready.</p>"


def test_google_mail_without_credentials_leaves_smtp_disabled(monkeypatch):
    smtp = Mock()
    monkeypatch.setattr("app.mail.smtplib.SMTP", smtp)
    settings = Settings(google_app_password="", _env_file=None)

    assert not mail_enabled(settings)
    with pytest.raises(MailDeliveryError, match="disabled"):
        send_mail(settings, recipient="recipient@example.com", subject="Subject", text_body="Text")

    smtp.assert_not_called()


@pytest.mark.parametrize("recipient", ["", "recipient@example.com,other@example.com"])
def test_google_mail_rejects_invalid_or_multiple_envelope_recipients(monkeypatch, recipient):
    smtp = Mock()
    monkeypatch.setattr("app.mail.smtplib.SMTP", smtp)
    settings = Settings(google_app_password="test-secret", _env_file=None)

    with pytest.raises(MailDeliveryError, match="Invalid email address"):
        send_mail(settings, recipient=recipient, subject="Subject", text_body="Text")

    smtp.assert_not_called()


def test_google_mail_sanitizes_smtp_diagnostics(monkeypatch):
    smtp = Mock()
    smtp.return_value.login.side_effect = smtplib.SMTPAuthenticationError(
        535, b"Diagnostic containing a credential"
    )
    monkeypatch.setattr("app.mail.smtplib.SMTP", smtp)
    settings = Settings(google_app_password="test-secret", _env_file=None)

    with pytest.raises(
        MailDeliveryError, match=r"^Google Workspace SMTP rejected the request \(535\)$"
    ):
        send_mail(settings, recipient="recipient@example.com", subject="Subject", text_body="Text")

    smtp.return_value.send_message.assert_not_called()
    smtp.return_value.close.assert_called_once()
