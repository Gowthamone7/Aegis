"""
Unit & Integration tests for One-Time Hashed User Invite Links (running on aegis_test_db).
"""
from __future__ import annotations

import smtplib
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from eka.api import app
from eka.auth import ADMIN, DEVELOPER, MANAGER
from eka.config import settings
from eka.db import SessionLocal, User, UserInvite
from eka.mailer import send_invite_email


def _mgr_headers(client: TestClient) -> dict[str, str]:
    tok = client.post("/api/login", json={"username": "mgr@acme", "password": "demo123"}).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


def test_manager_invite_rbac_and_tenant_boundaries():
    client = TestClient(app)
    mgr_headers = _mgr_headers(client)
    created_ids: list[int] = []
    try:
        # Manager creates manager invite in own tenant -> 201
        r = client.post(
            "/api/invites",
            headers=mgr_headers,
            json={"email": "newmgr@acme.example", "role": MANAGER, "expires_hours": 48},
        )
        assert r.status_code == 201
        data = r.json()
        created_ids.append(data["id"])
        assert data["tenant"] == "acme"
        assert data["role"] == MANAGER
        assert data["token"]
        assert f"?invite={data['token']}" in data["invite_url"]

        # DB stores only SHA-256 hash, never raw token
        with SessionLocal() as db:
            row = db.get(UserInvite, data["id"])
            assert row is not None
            assert row.token_hash != data["token"]
            assert len(row.token_hash) == 64

        # Manager cannot create admin invite -> 403
        r_admin = client.post("/api/invites", headers=mgr_headers, json={"role": ADMIN})
        assert r_admin.status_code == 403

        # Manager cannot create cross-tenant invite -> 403
        r_cross = client.post("/api/invites", headers=mgr_headers, json={"role": DEVELOPER, "tenant": "globex"})
        assert r_cross.status_code == 403

        # Developer cannot create or list invites -> 403
        dev_tok = client.post("/api/login", json={"username": "dev@acme", "password": "demo123"}).json()["access_token"]
        dev_headers = {"Authorization": f"Bearer {dev_tok}"}
        assert client.post("/api/invites", headers=dev_headers, json={"role": DEVELOPER}).status_code == 403
        assert client.get("/api/invites", headers=dev_headers).status_code == 403

        # Preview returns valid metadata without exposing token_hash
        prev = client.get(f"/api/invites/preview/{data['token']}")
        assert prev.status_code == 200
        prev_body = prev.json()
        assert prev_body["valid"] is True
        assert prev_body["tenant"] == "acme"
        assert prev_body["role"] == MANAGER
        assert prev_body["email"] == "newmgr@acme.example"
        assert "token_hash" not in prev_body

        # GET /api/invites never exposes token_hash
        lst = client.get("/api/invites", headers=mgr_headers)
        assert lst.status_code == 200
        assert all("token_hash" not in row for row in lst.json())
    finally:
        with SessionLocal() as db:
            if created_ids:
                db.query(UserInvite).filter(UserInvite.id.in_(created_ids)).delete(synchronize_session=False)
                db.commit()


def test_signup_with_valid_invite_and_single_use_enforcement():
    client = TestClient(app)
    mgr_headers = _mgr_headers(client)
    uname = f"inv_{uuid.uuid4().hex[:8]}@acme"
    uname2 = f"inv2_{uuid.uuid4().hex[:8]}@acme"
    invite_id = None
    try:
        r_inv = client.post(
            "/api/invites",
            headers=mgr_headers,
            json={"email": "invited@acme.example", "role": MANAGER, "expires_hours": 24},
        )
        assert r_inv.status_code == 201
        inv = r_inv.json()
        invite_id = inv["id"]
        token = inv["token"]

        # Signup passes conflicting tenant & role — invite MUST win
        r_signup = client.post(
            "/api/auth/signup",
            json={
                "username": uname,
                "password": "StrongPassword123!",
                "tenant": "globex",
                "role": ADMIN,
                "invite_token": token,
            },
        )
        assert r_signup.status_code == 201
        user_body = r_signup.json()["user"]
        assert user_body["tenant"] == "acme"
        assert user_body["role"] == MANAGER
        assert user_body["email"] == "invited@acme.example"

        # Invite is now marked used
        with SessionLocal() as db:
            row = db.get(UserInvite, invite_id)
            assert row.used_at is not None
            assert row.used_by_id == user_body["id"]

        # Reusing used invite fails on both preview and signup (410 Gone)
        assert client.get(f"/api/invites/preview/{token}").status_code == 410
        r_reuse = client.post(
            "/api/auth/signup",
            json={"username": uname2, "password": "StrongPassword123!", "invite_token": token},
        )
        assert r_reuse.status_code == 410
    finally:
        with SessionLocal() as db:
            if invite_id is not None:
                db.query(UserInvite).filter(UserInvite.id == invite_id).delete()
            db.query(User).filter(User.username.in_([uname, uname2])).delete(synchronize_session=False)
            db.commit()


def test_expired_and_revoked_invites_fail():
    client = TestClient(app)
    mgr_headers = _mgr_headers(client)
    uname = f"exp_{uuid.uuid4().hex[:8]}@acme"
    ids: list[int] = []
    try:
        # Expired invite
        r_exp = client.post("/api/invites", headers=mgr_headers, json={"role": MANAGER, "expires_hours": 1})
        exp_inv = r_exp.json()
        ids.append(exp_inv["id"])
        with SessionLocal() as db:
            row = db.get(UserInvite, exp_inv["id"])
            row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
            db.commit()

        assert client.get(f"/api/invites/preview/{exp_inv['token']}").status_code == 410
        assert client.post(
            "/api/auth/signup",
            json={"username": uname, "password": "StrongPassword123!", "invite_token": exp_inv["token"]},
        ).status_code == 410

        # Revoked invite
        r_rev = client.post("/api/invites", headers=mgr_headers, json={"role": DEVELOPER, "expires_hours": 24})
        rev_inv = r_rev.json()
        ids.append(rev_inv["id"])
        del_resp = client.delete(f"/api/invites/{rev_inv['id']}", headers=mgr_headers)
        assert del_resp.status_code == 200

        assert client.get(f"/api/invites/preview/{rev_inv['token']}").status_code == 404
        assert client.post(
            "/api/auth/signup",
            json={"username": uname, "password": "StrongPassword123!", "invite_token": rev_inv["token"]},
        ).status_code == 404
    finally:
        with SessionLocal() as db:
            if ids:
                db.query(UserInvite).filter(UserInvite.id.in_(ids)).delete(synchronize_session=False)
            db.query(User).filter(User.username == uname).delete()
            db.commit()


def test_normal_signup_without_invite_forces_developer():
    client = TestClient(app)
    uname = f"noinv_{uuid.uuid4().hex[:8]}@acme"
    try:
        r = client.post(
            "/api/auth/signup",
            json={
                "username": uname,
                "password": "StrongPassword123!",
                "tenant": "acme",
                "role": "manager",
            },
        )
        assert r.status_code == 201
        assert r.json()["user"]["role"] == DEVELOPER
    finally:
        with SessionLocal() as db:
            db.query(User).filter(User.username == uname).delete()
            db.commit()


def test_invite_email_unset_smtp_returns_false():
    client = TestClient(app)
    mgr_headers = _mgr_headers(client)
    invite_id = None
    try:
        with patch.object(settings, "smtp_host", ""):
            r = client.post(
                "/api/invites",
                headers=mgr_headers,
                json={"email": "nosmtp@acme.example", "role": DEVELOPER, "expires_hours": 24},
            )
        assert r.status_code == 201
        data = r.json()
        invite_id = data["id"]
        assert data["email_sent"] is False
        assert data["invite_url"]
        assert send_invite_email("nosmtp@acme.example", data["invite_url"], "acme", DEVELOPER) is False
    finally:
        with SessionLocal() as db:
            if invite_id is not None:
                db.query(UserInvite).filter(UserInvite.id == invite_id).delete()
                db.commit()


def test_invite_calls_send_invite_email_when_configured():
    client = TestClient(app)
    mgr_headers = _mgr_headers(client)
    invite_id = None
    try:
        with patch.object(settings, "smtp_host", "smtp.example.com"), patch(
            "eka.api.send_invite_email", return_value=True
        ) as mock_send:
            r = client.post(
                "/api/invites",
                headers=mgr_headers,
                json={"email": "welcome@acme.example", "role": MANAGER, "expires_hours": 48},
            )
        assert r.status_code == 201
        data = r.json()
        invite_id = data["id"]
        assert data["email_sent"] is True
        mock_send.assert_called_once_with(
            "welcome@acme.example", data["invite_url"], "acme", MANAGER
        )
    finally:
        with SessionLocal() as db:
            if invite_id is not None:
                db.query(UserInvite).filter(UserInvite.id == invite_id).delete()
                db.commit()


def test_send_invite_email_sends_and_handles_failure():
    mock_server = MagicMock()
    mock_smtp_cls = MagicMock()
    mock_smtp_cls.return_value.__enter__.return_value = mock_server

    with patch.object(settings, "smtp_host", "smtp.example.com"), patch.object(
        settings, "smtp_port", 587
    ), patch.object(settings, "smtp_user", "bot@example.com"), patch.object(
        settings, "smtp_password", "app-secret"
    ), patch.object(
        settings, "smtp_from", "noreply@aegis.example"
    ), patch.object(
        settings, "smtp_use_tls", True
    ), patch(
        "eka.mailer.smtplib.SMTP", mock_smtp_cls
    ):
        ok = send_invite_email("dev@acme.example", "https://aegis.example/login?invite=tok123", "acme", DEVELOPER)
        assert ok is True
        mock_server.starttls.assert_called_once()
        mock_server.login.assert_called_once_with("bot@example.com", "app-secret")
        sent_msg = mock_server.send_message.call_args.args[0]
        assert sent_msg["To"] == "dev@acme.example"
        assert sent_msg["From"] == "noreply@aegis.example"
        assert "acme" in sent_msg["Subject"]
        assert sent_msg.is_multipart()

    # SMTP failure must be caught and return False
    failing_smtp = MagicMock(side_effect=smtplib.SMTPException("relay denied"))
    with patch.object(settings, "smtp_host", "smtp.example.com"), patch.object(
        settings, "smtp_port", 587
    ), patch("eka.mailer.smtplib.SMTP", failing_smtp):
        assert send_invite_email("dev@acme.example", "https://aegis.example/login?invite=tok123", "acme", DEVELOPER) is False
