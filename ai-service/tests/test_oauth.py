"""
Unit & Integration tests for optional GitHub & Google OAuth 2.0 SSO (running on aegis_test_db).
All outbound httpx calls are mocked.
"""
from __future__ import annotations

import uuid
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient

from eka.api import app
from eka.auth import DEVELOPER, MANAGER, decode_token, hash_password
from eka.config import settings
from eka.db import SessionLocal, User


def _mock_response(payload: dict | list, status_code: int = 200) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = payload
    resp.raise_for_status.return_value = None
    return resp


def test_oauth_providers_unset_vs_configured():
    client = TestClient(app)

    with patch.object(settings, "github_client_id", ""), patch.object(
        settings, "github_client_secret", ""
    ), patch.object(settings, "google_client_id", ""), patch.object(
        settings, "google_client_secret", ""
    ):
        r = client.get("/api/auth/oauth/providers")
        assert r.status_code == 200
        assert r.json() == {"github": False, "google": False}
        assert client.get("/api/auth/oauth/github/login", follow_redirects=False).status_code == 503
        assert client.get("/api/auth/oauth/google/login", follow_redirects=False).status_code == 503

    with patch.object(settings, "github_client_id", "gh-id"), patch.object(
        settings, "github_client_secret", "gh-secret"
    ), patch.object(settings, "google_client_id", "g-id"), patch.object(
        settings, "google_client_secret", "g-secret"
    ):
        r = client.get("/api/auth/oauth/providers")
        assert r.status_code == 200
        assert r.json() == {"github": True, "google": True}


def test_github_login_redirect_and_state_cookie():
    client = TestClient(app)
    with patch.object(settings, "github_client_id", "gh-client-123"), patch.object(
        settings, "github_client_secret", "gh-secret-456"
    ), patch.object(settings, "oauth_redirect_base_url", "http://localhost:8000"):
        r = client.get("/api/auth/oauth/github/login", follow_redirects=False)

    assert r.status_code == 302
    loc = urlparse(r.headers["location"])
    assert loc.scheme == "https"
    assert loc.netloc == "github.com"
    assert loc.path == "/login/oauth/authorize"
    qs = parse_qs(loc.query)
    assert qs["client_id"] == ["gh-client-123"]
    assert qs["redirect_uri"] == ["http://localhost:8000/api/auth/oauth/github/callback"]
    assert len(qs["state"][0]) >= 20

    set_cookie = r.headers.get("set-cookie", "")
    assert "aegis_oauth_state=github:" in set_cookie
    assert qs["state"][0] in set_cookie
    assert "httponly" in set_cookie.lower()
    assert "samesite=lax" in set_cookie.lower()


def test_oauth_callback_rejects_invalid_state():
    client = TestClient(app)
    client.cookies.set("aegis_oauth_state", "github:expected")
    with patch.object(settings, "github_client_id", "gh-id"), patch.object(
        settings, "github_client_secret", "gh-secret"
    ):
        r = client.get(
            "/api/auth/oauth/github/callback?code=abc&state=wrong",
            follow_redirects=False,
        )
    assert r.status_code == 400


def test_github_callback_creates_new_developer_user():
    client = TestClient(app)
    email = f"ghnew_{uuid.uuid4().hex[:8]}@example.com"
    state = "test-state-create"
    client.cookies.set("aegis_oauth_state", f"github:{state}")

    mock_http = MagicMock()
    mock_http.post.return_value = _mock_response({"access_token": "gh-access-tok"})
    mock_http.get.side_effect = [
        _mock_response({"login": "ghnew", "name": "GitHub New"}),
        _mock_response([{"email": email, "primary": True, "verified": True}]),
    ]
    mock_client_cm = MagicMock()
    mock_client_cm.return_value.__enter__.return_value = mock_http

    try:
        with patch.object(settings, "github_client_id", "gh-id"), patch.object(
            settings, "github_client_secret", "gh-secret"
        ), patch.object(settings, "oauth_default_tenant", "acme"), patch.object(
            settings, "oauth_redirect_base_url", "http://localhost:8000"
        ), patch(
            "eka.oauth.httpx.Client", mock_client_cm
        ):
            r = client.get(
                f"/api/auth/oauth/github/callback?code=valid-code&state={state}",
                follow_redirects=False,
            )

        assert r.status_code == 302
        loc = urlparse(r.headers["location"])
        assert loc.path == "/login"
        frag = parse_qs(loc.fragment)
        token = frag["oauth_token"][0]
        claims = decode_token(token)
        assert claims["sub"] == email
        assert claims["tenant"] == "acme"
        assert claims["role"] == DEVELOPER

        with SessionLocal() as db:
            user = db.query(User).filter(User.username == email).first()
            assert user is not None
            assert user.tenant == "acme"
            assert user.role == DEVELOPER
            assert user.email == email
            assert user.display_name == "GitHub New"
            assert user.pw_hash.startswith("$2")
    finally:
        with SessionLocal() as db:
            db.query(User).filter(User.username == email).delete()
            db.commit()


def test_github_callback_logs_in_existing_user_without_overwriting_role():
    client = TestClient(app)
    uname = f"existing_mgr_{uuid.uuid4().hex[:8]}@globex"
    email = f"existing_{uuid.uuid4().hex[:8]}@globex.example"
    state = "test-state-existing"
    client.cookies.set("aegis_oauth_state", f"github:{state}")

    with SessionLocal() as db:
        db.add(
            User(
                username=uname,
                email=email,
                display_name="Existing Manager",
                tenant="globex",
                role=MANAGER,
                pw_hash=hash_password("StrongPassword123!"),
            )
        )
        db.commit()

    mock_http = MagicMock()
    mock_http.post.return_value = _mock_response({"access_token": "gh-access-tok"})
    mock_http.get.side_effect = [
        _mock_response({"login": "existing", "name": "Different GH Name"}),
        _mock_response([{"email": email.upper(), "primary": True, "verified": True}]),
    ]
    mock_client_cm = MagicMock()
    mock_client_cm.return_value.__enter__.return_value = mock_http

    try:
        with patch.object(settings, "github_client_id", "gh-id"), patch.object(
            settings, "github_client_secret", "gh-secret"
        ), patch.object(settings, "oauth_default_tenant", "acme"), patch(
            "eka.oauth.httpx.Client", mock_client_cm
        ):
            r = client.get(
                f"/api/auth/oauth/github/callback?code=valid-code&state={state}",
                follow_redirects=False,
            )

        assert r.status_code == 302
        frag = parse_qs(urlparse(r.headers["location"]).fragment)
        claims = decode_token(frag["oauth_token"][0])
        assert claims["sub"] == uname
        assert claims["tenant"] == "globex"
        assert claims["role"] == MANAGER

        with SessionLocal() as db:
            user = db.query(User).filter(User.username == uname).first()
            assert user is not None
            assert user.tenant == "globex"
            assert user.role == MANAGER
    finally:
        with SessionLocal() as db:
            db.query(User).filter(User.username == uname).delete()
            db.commit()


def test_google_callback_verified_and_unverified_email():
    client = TestClient(app)
    email = f"guser_{uuid.uuid4().hex[:8]}@example.com"
    state = "test-state-google"
    client.cookies.set("aegis_oauth_state", f"google:{state}")

    # Unverified email -> 400
    mock_http_bad = MagicMock()
    mock_http_bad.post.return_value = _mock_response({"access_token": "g-tok"})
    mock_http_bad.get.return_value = _mock_response({"email": email, "email_verified": False})
    mock_cm_bad = MagicMock()
    mock_cm_bad.return_value.__enter__.return_value = mock_http_bad

    with patch.object(settings, "google_client_id", "g-id"), patch.object(
        settings, "google_client_secret", "g-secret"
    ), patch("eka.oauth.httpx.Client", mock_cm_bad):
        r_bad = client.get(
            f"/api/auth/oauth/google/callback?code=code1&state={state}",
            follow_redirects=False,
        )
    assert r_bad.status_code == 400

    # Verified email -> 302 + new developer user
    client.cookies.set("aegis_oauth_state", f"google:{state}")
    mock_http_ok = MagicMock()
    mock_http_ok.post.return_value = _mock_response({"access_token": "g-tok"})
    mock_http_ok.get.return_value = _mock_response(
        {"email": email, "email_verified": True, "name": "Google User"}
    )
    mock_cm_ok = MagicMock()
    mock_cm_ok.return_value.__enter__.return_value = mock_http_ok

    try:
        with patch.object(settings, "google_client_id", "g-id"), patch.object(
            settings, "google_client_secret", "g-secret"
        ), patch.object(settings, "oauth_default_tenant", "acme"), patch(
            "eka.oauth.httpx.Client", mock_cm_ok
        ):
            r_ok = client.get(
                f"/api/auth/oauth/google/callback?code=code2&state={state}",
                follow_redirects=False,
            )
        assert r_ok.status_code == 302
        frag = parse_qs(urlparse(r_ok.headers["location"]).fragment)
        claims = decode_token(frag["oauth_token"][0])
        assert claims["sub"] == email
        assert claims["role"] == DEVELOPER
        assert claims["tenant"] == "acme"
    finally:
        with SessionLocal() as db:
            db.query(User).filter(User.username == email).delete()
            db.commit()
