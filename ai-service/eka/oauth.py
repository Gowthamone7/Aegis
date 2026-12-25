"""
Optional OAuth 2.0 SSO Router (GitHub & Google) for AEGIS.

Endpoints:
  GET /api/auth/oauth/providers
  GET /api/auth/oauth/{provider}/login
  GET /api/auth/oauth/{provider}/callback

Uses httpx directly with CSRF state stored in an HttpOnly, SameSite=Lax cookie.
Issues the exact same HS256 JWT used by password login via redirect fragment
(/login#oauth_token=...) so tokens are not leaked in HTTP server logs.
"""
from __future__ import annotations

import hmac
import logging
import secrets
from typing import Optional
from urllib.parse import quote, urlencode

import httpx
from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy import func

from .auth import DEVELOPER, create_token, hash_password
from .config import settings
from .db import SessionLocal, User, append_audit

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth/oauth", tags=["oauth"])

_STATE_COOKIE_NAME = "aegis_oauth_state"
_STATE_COOKIE_PATH = "/api/auth/oauth"
_STATE_MAX_AGE = 600
_VALID_PROVIDERS = ("github", "google")


def _provider_enabled(provider: str) -> bool:
    if provider == "github":
        return bool(settings.github_client_id.strip() and settings.github_client_secret.strip())
    if provider == "google":
        return bool(settings.google_client_id.strip() and settings.google_client_secret.strip())
    return False


def _validate_provider(provider: str) -> str:
    p = provider.strip().lower()
    if p not in _VALID_PROVIDERS:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Unknown OAuth provider '{provider}'")
    if not _provider_enabled(p):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"OAuth provider '{p}' is not configured",
        )
    return p


def _callback_url(provider: str) -> str:
    base = (settings.oauth_redirect_base_url or "http://localhost:8000").rstrip("/")
    return f"{base}/api/auth/oauth/{provider}/callback"


def _login_redirect_base() -> str:
    return f"{(settings.oauth_redirect_base_url or 'http://localhost:8000').rstrip('/')}/login"


def _cookie_is_secure() -> bool:
    return (settings.oauth_redirect_base_url or "").strip().lower().startswith("https://")


def _build_authorize_url(provider: str, state: str) -> str:
    redirect_uri = _callback_url(provider)
    if provider == "github":
        params = {
            "client_id": settings.github_client_id.strip(),
            "redirect_uri": redirect_uri,
            "scope": "read:user user:email",
            "state": state,
        }
        return f"https://github.com/login/oauth/authorize?{urlencode(params)}"
    params = {
        "client_id": settings.google_client_id.strip(),
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "access_type": "online",
        "prompt": "select_account",
    }
    return f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(params)}"


def _exchange_github_code(client: httpx.Client, code: str) -> tuple[str, Optional[str]]:
    token_resp = client.post(
        "https://github.com/login/oauth/access_token",
        headers={"Accept": "application/json"},
        data={
            "client_id": settings.github_client_id.strip(),
            "client_secret": settings.github_client_secret.strip(),
            "code": code,
            "redirect_uri": _callback_url("github"),
        },
    )
    token_resp.raise_for_status()
    token_data = token_resp.json()
    access_token = (token_data.get("access_token") or "").strip()
    if not access_token:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="GitHub OAuth token exchange did not return an access token",
        )

    auth_headers = {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/vnd.github+json",
    }
    user_resp = client.get("https://api.github.com/user", headers=auth_headers)
    user_resp.raise_for_status()
    user_data = user_resp.json()
    display_name = (user_data.get("name") or user_data.get("login") or "").strip() or None

    emails_resp = client.get("https://api.github.com/user/emails", headers=auth_headers)
    emails_resp.raise_for_status()
    emails_data = emails_resp.json()

    verified_email: Optional[str] = None
    if isinstance(emails_data, list):
        for entry in emails_data:
            if entry.get("primary") and entry.get("verified") and entry.get("email"):
                verified_email = str(entry["email"]).strip().lower()
                break
        if not verified_email:
            for entry in emails_data:
                if entry.get("verified") and entry.get("email"):
                    verified_email = str(entry["email"]).strip().lower()
                    break

    if not verified_email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No verified email address found on GitHub account",
        )

    return verified_email, display_name


def _exchange_google_code(client: httpx.Client, code: str) -> tuple[str, Optional[str]]:
    token_resp = client.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": settings.google_client_id.strip(),
            "client_secret": settings.google_client_secret.strip(),
            "code": code,
            "redirect_uri": _callback_url("google"),
            "grant_type": "authorization_code",
        },
    )
    token_resp.raise_for_status()
    token_data = token_resp.json()
    access_token = (token_data.get("access_token") or "").strip()
    if not access_token:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Google OAuth token exchange did not return an access token",
        )

    info_resp = client.get(
        "https://openidconnect.googleapis.com/v1/userinfo",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    info_resp.raise_for_status()
    info = info_resp.json()

    raw_email = (info.get("email") or "").strip().lower()
    if not raw_email or not info.get("email_verified"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Google account does not have a verified email address",
        )

    display_name = (info.get("name") or "").strip() or None
    return raw_email, display_name


@router.get("/providers")
def get_oauth_providers():
    """Return which OAuth 2.0 providers are currently configured."""
    return {
        "github": _provider_enabled("github"),
        "google": _provider_enabled("google"),
    }


@router.get("/{provider}/login")
def oauth_login(provider: str):
    """Redirect the browser to the provider's authorize URL with a CSRF state cookie."""
    p = _validate_provider(provider)
    state = secrets.token_urlsafe(32)
    authorize_url = _build_authorize_url(p, state)
    resp = RedirectResponse(url=authorize_url, status_code=status.HTTP_302_FOUND)
    resp.set_cookie(
        key=_STATE_COOKIE_NAME,
        value=f"{p}:{state}",
        max_age=_STATE_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=_cookie_is_secure(),
        path=_STATE_COOKIE_PATH,
    )
    return resp


@router.get("/{provider}/callback")
def oauth_callback(
    provider: str,
    request: Request,
    code: Optional[str] = None,
    state: Optional[str] = None,
    error: Optional[str] = None,
):
    """Validate CSRF state, exchange code, provision/match user, and redirect with JWT."""
    p = _validate_provider(provider)

    if error:
        resp = RedirectResponse(
            url=f"{_login_redirect_base()}?oauth_error={quote(error)}",
            status_code=status.HTTP_302_FOUND,
        )
        resp.delete_cookie(_STATE_COOKIE_NAME, path=_STATE_COOKIE_PATH)
        return resp

    cookie_state = request.cookies.get(_STATE_COOKIE_NAME) or ""
    expected_cookie = f"{p}:{state}" if state else ""
    if not code or not state or not hmac.compare_digest(cookie_state, expected_cookie):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired OAuth state parameter",
        )

    try:
        with httpx.Client(timeout=15.0) as client:
            if p == "github":
                email, display_name = _exchange_github_code(client, code)
            else:
                email, display_name = _exchange_google_code(client, code)
    except HTTPException:
        raise
    except httpx.HTTPError as exc:
        log.warning("OAuth callback HTTP error for provider '%s': %s", p, type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to communicate with {p} OAuth provider",
        )

    with SessionLocal() as db:
        user = db.query(User).filter(User.username == email).first()
        if user is None:
            user = db.query(User).filter(func.lower(User.email) == email).first()

        if user is None:
            default_tenant = (settings.oauth_default_tenant or "acme").strip().lower()
            user = User(
                username=email,
                email=email,
                display_name=(display_name or email.split("@", 1)[0])[:120],
                tenant=default_tenant,
                role=DEVELOPER,
                pw_hash=hash_password(secrets.token_urlsafe(32)),
            )
            db.add(user)
            db.commit()
            db.refresh(user)
            append_audit(
                db,
                tenant=user.tenant,
                actor=user.username,
                action="OAUTH_SIGNUP",
                detail=f"New user provisioned via {p} OAuth (tenant={user.tenant}, role={user.role})",
            )
        else:
            append_audit(
                db,
                tenant=user.tenant,
                actor=user.username,
                action="OAUTH_LOGIN",
                detail=f"User signed in via {p} OAuth (tenant={user.tenant}, role={user.role})",
            )

        token = create_token(user.username, user.tenant, user.role)

    resp = RedirectResponse(
        url=f"{_login_redirect_base()}#oauth_token={quote(token, safe='')}",
        status_code=status.HTTP_302_FOUND,
    )
    resp.delete_cookie(_STATE_COOKIE_NAME, path=_STATE_COOKIE_PATH)
    return resp
