"""
Unit tests for EKA Authentication & Authorization
"""
import pytest
from eka.auth import (
    create_token,
    decode_token,
    hash_password,
    verify_password,
    DEVELOPER,
    MANAGER,
    VIEWER,
    ADMIN,
)


def test_password_hashing():
    pw = "demo123"
    hashed = hash_password(pw)
    assert hashed != pw
    assert verify_password(pw, hashed) is True
    assert verify_password("wrongpw", hashed) is False


def test_jwt_create_and_decode():
    token = create_token("dev@acme", "acme", DEVELOPER)
    assert token is not None
    payload = decode_token(token)
    assert payload["sub"] == "dev@acme"
    assert payload["tenant"] == "acme"
    assert payload["role"] == DEVELOPER


def test_jwt_invalid_token():
    with pytest.raises(Exception):
        decode_token("invalid.token.signature")


# ─────────────────────────────────────────────────────────────────────────────
# Phase 4 Auth, Signup, Profile, RBAC & Safe Seeding Tests (on aegis_test_db)
# ─────────────────────────────────────────────────────────────────────────────

import uuid
from unittest.mock import MagicMock, patch
from fastapi.testclient import TestClient
from eka.api import app
from eka.config import Settings, settings
from eka.db import SessionLocal, User, init_db


def _unique_username(prefix: str = "u") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}@acme"


def test_signup_ignores_role_escalation_and_blocks_duplicates():
    client = TestClient(app)
    uname = _unique_username("signup")
    try:
        resp = client.post(
            "/api/auth/signup",
            json={
                "username": uname,
                "password": "StrongPassword123!",
                "tenant": "acme",
                "role": "admin",  # attempted self-escalation
                "display_name": "New Dev",
                "email": "newdev@acme.example",
            },
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["user"]["role"] == DEVELOPER
        assert data["user"]["tenant"] == "acme"
        assert "pw_hash" not in data["user"]
        assert data["access_token"]

        # Verify bcrypt hash stored in DB (never plaintext)
        with SessionLocal() as db:
            row = db.query(User).filter(User.username == uname).first()
            assert row is not None
            assert row.pw_hash.startswith("$2")
            assert row.role == DEVELOPER

        # Duplicate signup must return 409 Conflict
        dup = client.post(
            "/api/auth/signup",
            json={"username": uname, "password": "StrongPassword123!", "tenant": "acme"},
        )
        assert dup.status_code == 409
    finally:
        with SessionLocal() as db:
            db.query(User).filter(User.username == uname).delete()
            db.commit()


def test_profile_get_and_patch_allow_list():
    client = TestClient(app)
    uname = _unique_username("profile")
    try:
        signup = client.post(
            "/api/auth/signup",
            json={"username": uname, "password": "StrongPassword123!", "tenant": "acme"},
        )
        token = signup.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        # Unauthenticated rejected
        assert client.get("/api/users/me").status_code == 401

        # GET /api/users/me never exposes pw_hash
        me = client.get("/api/users/me", headers=headers)
        assert me.status_code == 200
        assert me.json()["username"] == uname
        assert "pw_hash" not in me.json()

        # PATCH allows only display_name and email; ignores role/tenant/username
        upd = client.patch(
            "/api/users/me",
            headers=headers,
            json={
                "display_name": "Updated Name",
                "email": "updated@acme.example",
                "role": "admin",
                "tenant": "globex",
            },
        )
        assert upd.status_code == 200
        body = upd.json()
        assert body["display_name"] == "Updated Name"
        assert body["email"] == "updated@acme.example"
        assert body["role"] == DEVELOPER
        assert body["tenant"] == "acme"
    finally:
        with SessionLocal() as db:
            db.query(User).filter(User.username == uname).delete()
            db.commit()


def test_password_change_flow():
    client = TestClient(app)
    uname = _unique_username("pwchg")
    try:
        signup = client.post(
            "/api/auth/signup",
            json={"username": uname, "password": "InitialPassword123!", "tenant": "acme"},
        )
        token = signup.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        # Wrong current password rejected
        bad = client.post(
            "/api/users/me/password",
            headers=headers,
            json={"current_password": "WrongPassword!", "new_password": "NewStrongPassword123!"},
        )
        assert bad.status_code == 401

        # Valid change succeeds
        ok = client.post(
            "/api/users/me/password",
            headers=headers,
            json={"current_password": "InitialPassword123!", "new_password": "NewStrongPassword123!"},
        )
        assert ok.status_code == 200
        assert ok.json()["status"] == "password_updated"

        # Old password rejected, new password works
        assert client.post("/api/login", json={"username": uname, "password": "InitialPassword123!"}).status_code == 401
        assert client.post("/api/login", json={"username": uname, "password": "NewStrongPassword123!"}).status_code == 200
    finally:
        with SessionLocal() as db:
            db.query(User).filter(User.username == uname).delete()
            db.commit()


def test_role_update_rbac_cross_tenant_and_live_db_recheck():
    client = TestClient(app)
    acme_dev = _unique_username("acmedev")
    globex_dev = f"gdev_{uuid.uuid4().hex[:10]}@globex"
    try:
        s1 = client.post("/api/auth/signup", json={"username": acme_dev, "password": "StrongPassword123!", "tenant": "acme"})
        dev_id = s1.json()["user"]["id"]
        dev_token = s1.json()["access_token"]

        s2 = client.post("/api/auth/signup", json={"username": globex_dev, "password": "StrongPassword123!", "tenant": "globex"})
        globex_id = s2.json()["user"]["id"]

        # Developer cannot promote anyone
        r_dev = client.patch(
            f"/api/users/{dev_id}/role",
            headers={"Authorization": f"Bearer {dev_token}"},
            json={"role": "manager"},
        )
        assert r_dev.status_code == 403

        # Seeded acme manager login
        mgr_login = client.post("/api/login", json={"username": "mgr@acme", "password": "demo123"})
        mgr_headers = {"Authorization": f"Bearer {mgr_login.json()['access_token']}"}

        # Manager cannot promote across tenants
        r_cross = client.patch(f"/api/users/{globex_id}/role", headers=mgr_headers, json={"role": "manager"})
        assert r_cross.status_code == 403

        # Manager cannot assign admin role
        r_admin = client.patch(f"/api/users/{dev_id}/role", headers=mgr_headers, json={"role": "admin"})
        assert r_admin.status_code == 403

        # Manager can promote same-tenant developer -> manager
        r_ok = client.patch(f"/api/users/{dev_id}/role", headers=mgr_headers, json={"role": "manager"})
        assert r_ok.status_code == 200
        assert r_ok.json()["role"] == MANAGER

        # DB re-check in get_current_user reflects promoted role immediately on OLD token
        me_after = client.get("/api/users/me", headers={"Authorization": f"Bearer {dev_token}"})
        assert me_after.status_code == 200
        assert me_after.json()["role"] == MANAGER
    finally:
        with SessionLocal() as db:
            db.query(User).filter(User.username.in_([acme_dev, globex_dev])).delete(synchronize_session=False)
            db.commit()


def test_seed_demo_users_disabled_by_default_and_prod_jwt_validation():
    # init_db() skips seed_demo_users when settings.seed_demo_users is False
    prev = settings.seed_demo_users
    settings.seed_demo_users = False
    try:
        with patch("eka.db.seed_demo_users") as mock_seed:
            init_db()
            mock_seed.assert_not_called()
    finally:
        settings.seed_demo_users = prev

    # Weak/default JWT secret rejected in prod/staging
    with pytest.raises(Exception):
        Settings(ENV="prod", JWT_SECRET="changeme-dev-only")
    with pytest.raises(Exception):
        Settings(ENV="staging", JWT_SECRET="too-short")
    # Strong 32+ byte secret accepted
    strong = Settings(ENV="prod", JWT_SECRET="a" * 32)
    assert len(strong.jwt_secret) == 32


def test_list_users_rbac_and_tenant_scoping():
    client = TestClient(app)
    admin_uname = _unique_username("sysadmin")
    try:
        # Seed a temporary admin user in aegis_test_db
        from eka.auth import hash_password

        with SessionLocal() as db:
            db.add(
                User(
                    username=admin_uname,
                    pw_hash=hash_password("StrongAdminPass123!"),
                    tenant="acme",
                    role=ADMIN,
                    display_name="Test Admin",
                )
            )
            db.commit()

        # Developer -> 403
        dev_tok = client.post("/api/login", json={"username": "dev@acme", "password": "demo123"}).json()["access_token"]
        assert client.get("/api/users", headers={"Authorization": f"Bearer {dev_tok}"}).status_code == 403

        # Viewer -> 403
        viewer_tok = client.post("/api/login", json={"username": "viewer@acme", "password": "demo123"}).json()["access_token"]
        assert client.get("/api/users", headers={"Authorization": f"Bearer {viewer_tok}"}).status_code == 403

        # Manager -> 200, only own tenant, never pw_hash
        mgr_tok = client.post("/api/login", json={"username": "mgr@acme", "password": "demo123"}).json()["access_token"]
        r_mgr = client.get("/api/users", headers={"Authorization": f"Bearer {mgr_tok}"})
        assert r_mgr.status_code == 200
        mgr_rows = r_mgr.json()
        assert len(mgr_rows) >= 3
        assert all(u["tenant"] == "acme" for u in mgr_rows)
        assert all("pw_hash" not in u for u in mgr_rows)

        # Admin -> 200, sees all tenants, never pw_hash
        adm_tok = client.post("/api/login", json={"username": admin_uname, "password": "StrongAdminPass123!"}).json()["access_token"]
        r_adm = client.get("/api/users", headers={"Authorization": f"Bearer {adm_tok}"})
        assert r_adm.status_code == 200
        adm_rows = r_adm.json()
        tenants = {u["tenant"] for u in adm_rows}
        assert "acme" in tenants and "globex" in tenants
        assert all("pw_hash" not in u for u in adm_rows)
    finally:
        with SessionLocal() as db:
            db.query(User).filter(User.username == admin_uname).delete()
            db.commit()

