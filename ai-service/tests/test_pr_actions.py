"""
Unit & Integration tests for In-UI PR Merge / Reject endpoints (on aegis_test_db, GitHub mocked).
"""
from __future__ import annotations

import json
from unittest.mock import patch

from fastapi.testclient import TestClient

from eka.api import app
from eka.db import AuditLog, Incident, SessionLocal
from eka.github.client import GitHubClient


def _tok(client: TestClient, username: str) -> str:
    r = client.post("/api/login", json={"username": username, "password": "demo123"})
    assert r.status_code == 200
    return r.json()["access_token"]


def _seed_pr_incident(tenant: str = "acme", pr_number: int = 42) -> int:
    payload = {
        "pr_number": pr_number,
        "pr_url": f"https://github.com/Gowthamone7/EKA-DevGuard/pull/{pr_number}",
        "pr_repo": "Gowthamone7/EKA-DevGuard",
        "pr_state": "open",
    }
    with SessionLocal() as db:
        inc = Incident(
            tenant=tenant,
            source="pr_action_test",
            title=f"PR Action Test #{pr_number}",
            status="RESOLVED",
            result_json=json.dumps(payload),
        )
        db.add(inc)
        db.commit()
        db.refresh(inc)
        return inc.id


def test_pr_actions_missing_token_return_clean_error():
    client = GitHubClient(token="")
    merge_res = client.merge_pull_request_sync("Gowthamone7/EKA-DevGuard", 22)
    close_res = client.close_pull_request_sync("Gowthamone7/EKA-DevGuard", 22, comment="nope")
    assert merge_res["merged"] is False
    assert "GITHUB_TOKEN" in merge_res["error"]
    assert close_res["closed"] is False
    assert "GITHUB_TOKEN" in close_res["error"]


def test_developer_and_viewer_forbidden_on_pr_actions():
    client = TestClient(app)
    inc_id = _seed_pr_incident("acme", 42)
    try:
        for user in ("dev@acme", "viewer@acme"):
            hdrs = {"Authorization": f"Bearer {_tok(client, user)}"}
            assert client.post(f"/api/incidents/{inc_id}/pr/merge", headers=hdrs).status_code == 403
            assert client.post(f"/api/incidents/{inc_id}/pr/reject", headers=hdrs, json={"reason": "no"}).status_code == 403
    finally:
        with SessionLocal() as db:
            db.query(Incident).filter(Incident.id == inc_id).delete()
            db.commit()


def test_cross_tenant_manager_gets_404():
    client = TestClient(app)
    inc_id = _seed_pr_incident("acme", 43)
    try:
        hdrs = {"Authorization": f"Bearer {_tok(client, 'mgr@globex')}"}
        assert client.post(f"/api/incidents/{inc_id}/pr/merge", headers=hdrs).status_code == 404
        assert client.post(f"/api/incidents/{inc_id}/pr/reject", headers=hdrs, json={"reason": "no"}).status_code == 404
    finally:
        with SessionLocal() as db:
            db.query(Incident).filter(Incident.id == inc_id).delete()
            db.commit()


def test_manager_merges_pr_and_logs_audit():
    client = TestClient(app)
    inc_id = _seed_pr_incident("acme", 44)
    try:
        hdrs = {"Authorization": f"Bearer {_tok(client, 'mgr@acme')}"}
        with patch("eka.github.client.GitHubClient.merge_pull_request_sync") as mock_merge:
            mock_merge.return_value = {"merged": True, "sha": "deadbeef1234", "message": "Merged", "mock": False}
            resp = client.post(
                f"/api/incidents/{inc_id}/pr/merge",
                headers=hdrs,
                json={"merge_method": "squash"},
            )
            assert resp.status_code == 200
            body = resp.json()
            assert body["status"] == "merged"
            assert body["pr_state"] == "merged"
            mock_merge.assert_called_once()

        with SessionLocal() as db:
            inc = db.get(Incident, inc_id)
            assert inc.status == "merged"
            assert json.loads(inc.result_json)["pr_state"] == "merged"
            audit = (
                db.query(AuditLog)
                .filter(AuditLog.action == "PR_MERGED", AuditLog.detail.contains(f"Incident #{inc_id}"))
                .first()
            )
            assert audit is not None
    finally:
        with SessionLocal() as db:
            db.query(Incident).filter(Incident.id == inc_id).delete()
            db.commit()


def test_manager_rejects_pr_with_reason_and_logs_audit():
    client = TestClient(app)
    inc_id = _seed_pr_incident("acme", 45)
    try:
        hdrs = {"Authorization": f"Bearer {_tok(client, 'mgr@acme')}"}
        with patch("eka.github.client.GitHubClient.close_pull_request_sync") as mock_close:
            mock_close.return_value = {"closed": True, "state": "closed", "comment_posted": True, "mock": False}
            resp = client.post(
                f"/api/incidents/{inc_id}/pr/reject",
                headers=hdrs,
                json={"reason": "Heap limit too aggressive"},
            )
            assert resp.status_code == 200
            body = resp.json()
            assert body["status"] == "rejected"
            assert body["pr_state"] == "closed"
            assert body["reason"] == "Heap limit too aggressive"
            mock_close.assert_called_once()

        with SessionLocal() as db:
            inc = db.get(Incident, inc_id)
            assert inc.status == "rejected"
            assert json.loads(inc.result_json)["pr_state"] == "closed"
            audit = (
                db.query(AuditLog)
                .filter(AuditLog.action == "PR_REJECTED", AuditLog.detail.contains(f"Incident #{inc_id}"))
                .first()
            )
            assert audit is not None
            assert "Heap limit too aggressive" in audit.detail
    finally:
        with SessionLocal() as db:
            db.query(Incident).filter(Incident.id == inc_id).delete()
            db.commit()
