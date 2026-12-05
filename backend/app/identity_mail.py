import logging
from html import escape
from typing import Literal

from .config import Settings
from .mail import MailDeliveryError, mail_enabled, send_mail

logger = logging.getLogger(__name__)

CredentialKind = Literal["invite", "reset", "legacy-invite", "legacy-reset", "verify"]

_TEMPLATES = {
    "invite": (
        "Your AcuityFlow invitation",
        (
            "You’ve been invited to AcuityFlow. Sign out of any other AcuityFlow account, "
            "then use your invitation token to set your password."
        ),
        "Accept invitation",
        "/#/invitation",
        "This token expires in 7 days.",
    ),
    "reset": (
        "Reset your AcuityFlow password",
        (
            "An AcuityFlow administrator issued a password reset for your account. "
            "Sign out of AcuityFlow before using your reset token."
        ),
        "Reset password",
        "/#/password-reset",
        "This token expires in 15 minutes. If you weren’t expecting a reset, contact your administrator.",
    ),
    "legacy-invite": (
        "Your AcuityFlow invitation",
        (
            "You’ve been invited to AcuityFlow. On your AcuityFlow API host, POST to "
            "/api/v1/invitations/<token>/accept with your email and new password in the JSON body."
        ),
        None,
        None,
        "This token expires in 7 days.",
    ),
    "legacy-reset": (
        "Reset your AcuityFlow password",
        (
            "A password reset was requested for your AcuityFlow account. On your AcuityFlow API host, POST to "
            "/api/v1/auth/password-reset/complete with your token and new password in the JSON body."
        ),
        None,
        None,
        "This token expires in 30 minutes. If you weren’t expecting a reset, you can ignore this message.",
    ),
    "verify": (
        "Verify your AcuityFlow email address",
        (
            "Verify your address to activate your AcuityFlow workspace. On your AcuityFlow API host, POST to "
            "/api/v1/auth/verify-email with your token, email and new password in the JSON body."
        ),
        None,
        None,
        "This token expires in 7 days. If you didn’t request a workspace, you can ignore this message.",
    ),
}


def deliver_credential(
    settings: Settings, *, recipient: str, token: str, kind: CredentialKind
) -> Literal["LOCAL_ONLY", "EMAIL_SENT", "EMAIL_FAILED"]:
    if not mail_enabled(settings):
        return "LOCAL_ONLY"

    subject, intro, action, path, expiry = _TEMPLATES[kind]
    origin = settings.frontend_origin.rstrip("/")
    url = f"{origin}{path}" if path else None
    token_line = f"One-time token: {token}"
    paragraphs = [intro]
    if url:
        paragraphs.append(f"{action}: {url}")
    paragraphs.extend([token_line, expiry])
    text_body = "\n\n".join(paragraphs)
    html_body = f"<h1>{escape(subject)}</h1><p>{escape(intro)}</p>"
    if url and action:
        html_body += f'<p><a href="{escape(url, quote=True)}">{escape(action)}</a></p>'
    html_body += f"<p>One-time token: <code>{escape(token)}</code></p><p>{escape(expiry)}</p>"

    try:
        send_mail(
            settings, recipient=recipient, subject=subject, text_body=text_body, html_body=html_body
        )
    except MailDeliveryError:
        logger.warning("Could not deliver AcuityFlow credential email for %s", kind)
        return "EMAIL_FAILED"
    return "EMAIL_SENT"
