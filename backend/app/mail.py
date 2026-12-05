import smtplib
import ssl
from contextlib import suppress
from email.errors import MessageError
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from .config import Settings


class MailDeliveryError(RuntimeError):
    """Report a failed delivery without exposing credentials or message contents."""


class InvalidMailMessage(MailDeliveryError):
    """Reject a malformed message before contacting Gmail."""


def _app_password(settings: Settings) -> str:
    if settings.google_app_password is None:
        return ""
    return "".join(settings.google_app_password.get_secret_value().split())


def mail_enabled(settings: Settings) -> bool:
    return bool(_app_password(settings))


def send_mail(
    settings: Settings,
    *,
    recipient: str,
    subject: str,
    text_body: str,
    html_body: str | None = None,
    message_id: str | None = None,
) -> None:
    password = _app_password(settings)
    if not password:
        raise MailDeliveryError("Google Workspace email delivery is disabled")

    try:
        sender = Address(addr_spec=settings.google_mail_sender.strip())
        destination = Address(addr_spec=recipient.strip())
        message = EmailMessage()
        message["From"] = Address("AcuityFlow", sender.username, sender.domain)
        message["To"] = destination
        message["Subject"] = subject
        message["Date"] = formatdate()
        message["Message-ID"] = message_id or make_msgid(domain=sender.domain)
        message.set_content(text_body)
        if html_body is not None:
            message.add_alternative(html_body, subtype="html")
    except (MessageError, ValueError, TypeError):
        raise InvalidMailMessage("Invalid email address or message headers") from None

    try:
        connection = smtplib.SMTP("smtp.gmail.com", 587, timeout=10)
        try:
            connection.starttls(context=ssl.create_default_context())
            connection.login(sender.addr_spec, password)
            connection.send_message(
                message,
                from_addr=sender.addr_spec,
                to_addrs=[destination.addr_spec],
            )
        finally:
            with suppress(OSError):
                connection.close()
    except smtplib.SMTPResponseException as exc:
        raise MailDeliveryError(
            f"Google Workspace SMTP rejected the request ({exc.smtp_code})"
        ) from None
    except (OSError, UnicodeError):
        raise MailDeliveryError("Google Workspace SMTP could not deliver the message") from None
