"""
Optional SMTP email delivery for AEGIS one-time invite links.

Uses only Python's standard library (smtplib + email.message.EmailMessage).
When SMTP_HOST is empty, delivery is skipped cleanly and returns False.
"""
from __future__ import annotations

import html
import logging
import smtplib
from email.message import EmailMessage

from .config import settings

log = logging.getLogger(__name__)


def send_invite_email(to_email: str, invite_url: str, tenant: str, role: str) -> bool:
    """
    Send a plain-text + HTML invite email via SMTP.

    Returns True if accepted by the SMTP server, False if SMTP is not configured,
    to_email is empty, or delivery fails. Never raises on SMTP/network errors.
    """
    host = (settings.smtp_host or "").strip()
    recipient = (to_email or "").strip()
    if not host or not recipient:
        return False

    sender = (
        (settings.smtp_from or "").strip()
        or (settings.smtp_user or "").strip()
        or "noreply@aegis.local"
    )
    port = int(settings.smtp_port or 587)
    use_tls = bool(settings.smtp_use_tls)

    msg = EmailMessage()
    msg["Subject"] = f"You're invited to join {tenant} on AEGIS as {role}"
    msg["From"] = sender
    msg["To"] = recipient

    plain_body = (
        f"You have been invited to join the '{tenant}' organization on AEGIS "
        f"with the role '{role}'.\n\n"
        f"Accept your one-time invite using this link:\n{invite_url}\n\n"
        "This link can only be used once. If you were not expecting this "
        "invitation, you can safely ignore this email."
    )
    msg.set_content(plain_body)

    esc_tenant = html.escape(tenant)
    esc_role = html.escape(role)
    esc_url = html.escape(invite_url, quote=True)
    html_body = (
        "<html><body style=\"font-family: -apple-system, BlinkMacSystemFont, "
        "'Segoe UI', sans-serif; color: #111827; line-height: 1.5;\">"
        f"<h2 style=\"margin-bottom: 8px;\">You're invited to AEGIS</h2>"
        f"<p>You have been invited to join <strong>{esc_tenant}</strong> "
        f"with the role <strong>{esc_role}</strong>.</p>"
        f"<p style=\"margin: 24px 0;\">"
        f"<a href=\"{esc_url}\" style=\"background:#2563eb;color:#ffffff;"
        "padding:10px 18px;border-radius:6px;text-decoration:none;font-weight:600;\">"
        "Accept Invitation</a></p>"
        f"<p style=\"font-size:12px;color:#4b5563;\">Or copy this one-time link:<br>"
        f"<a href=\"{esc_url}\">{esc_url}</a></p>"
        "<p style=\"font-size:12px;color:#6b7280;\">This link can only be used once. "
        "If you did not expect this invitation, you can ignore this email.</p>"
        "</body></html>"
    )
    msg.add_alternative(html_body, subtype="html")

    try:
        if port == 465:
            server_cm = smtplib.SMTP_SSL(host, port, timeout=15)
        else:
            server_cm = smtplib.SMTP(host, port, timeout=15)

        with server_cm as server:
            if port != 465 and use_tls:
                server.starttls()
            user = (settings.smtp_user or "").strip()
            password = settings.smtp_password or ""
            if user and password:
                server.login(user, password)
            server.send_message(msg)
        return True
    except (smtplib.SMTPException, OSError) as exc:
        log.warning(
            "Failed to send invite email via SMTP host '%s' (tenant=%s, role=%s): %s",
            host,
            tenant,
            role,
            type(exc).__name__,
        )
        return False
