"""
Optional email delivery for AEGIS one-time invite links.

Uses only Python's standard library (urllib.request for Resend HTTP API,
smtplib + email.message.EmailMessage for generic SMTP).
When SMTP_HOST (and RESEND_API_KEY) are empty, delivery is skipped cleanly
and returns False.
"""
from __future__ import annotations

import html
import json
import logging
import os
import smtplib
import urllib.error
import urllib.request
from email.message import EmailMessage

from .config import settings

log = logging.getLogger(__name__)


def _send_via_resend_api(
    api_key: str,
    sender: str,
    recipient: str,
    subject: str,
    plain_body: str,
    html_body: str,
    tenant: str,
    role: str,
) -> bool:
    payload = {
        "from": sender,
        "to": [recipient],
        "subject": subject,
        "text": plain_body,
        "html": html_body,
    }
    req = urllib.request.Request(
        "https://api.resend.com/emails",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "aegis-mailer/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return 200 <= resp.status < 300
    except (urllib.error.URLError, OSError) as exc:
        log.warning(
            "Failed to send invite email via Resend HTTP API (tenant=%s, role=%s): %s",
            tenant,
            role,
            type(exc).__name__,
        )
        return False


def send_invite_email(to_email: str, invite_url: str, tenant: str, role: str) -> bool:
    """
    Send a plain-text + HTML invite email via Resend HTTP API or SMTP.

    Returns True if accepted, False if not configured, to_email is empty,
    or delivery fails. Never raises on network/SMTP errors.
    """
    host = (settings.smtp_host or "").strip()
    recipient = (to_email or "").strip()
    resend_key = (os.getenv("RESEND_API_KEY") or "").strip()
    password = settings.smtp_password or ""

    if not recipient or (not host and not resend_key):
        return False

    sender = (
        (settings.smtp_from or "").strip()
        or (settings.smtp_user or "").strip()
        or "noreply@aegis.local"
    )
    subject = f"You're invited to join {tenant} on AEGIS as {role}"

    plain_body = (
        f"You have been invited to join the '{tenant}' organization on AEGIS "
        f"with the role '{role}'.\n\n"
        f"Accept your one-time invite using this link:\n{invite_url}\n\n"
        "This link can only be used once. If you were not expecting this "
        "invitation, you can safely ignore this email."
    )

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

    # Use Resend HTTPS API (port 443) when configured for Resend
    if resend_key or host.lower() == "smtp.resend.com":
        api_key = resend_key or password
        if not api_key:
            return False
        return _send_via_resend_api(
            api_key=api_key,
            sender=sender,
            recipient=recipient,
            subject=subject,
            plain_body=plain_body,
            html_body=html_body,
            tenant=tenant,
            role=role,
        )

    port = int(settings.smtp_port or 587)
    use_tls = bool(settings.smtp_use_tls)

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = recipient
    msg.set_content(plain_body)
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