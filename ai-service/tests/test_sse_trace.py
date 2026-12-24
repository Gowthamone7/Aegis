"""
Tests for Live Streaming 5-Agent Trace via Server-Sent Events (on aegis_test_db).
"""
from __future__ import annotations

import json

from fastapi.testclient import TestClient

from eka.api import app
from eka.db import Approval, Incident, SessionLocal


def _parse_sse(raw_text: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for block in raw_text.split("\n\n"):
        if not block.strip():
            continue
        ev_name = "message"
        data_lines: list[str] = []
        for line in block.split("\n"):
            if line.startswith("event:"):
                ev_name = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].strip())
        if data_lines:
            events.append((ev_name, json.loads("\n".join(data_lines))))
    return events


def _login_token(client: TestClient, username: str) -> str:
    resp = client.post("/api/login", json={"username": username, "password": "demo123"})
    assert resp.status_code == 200
    return resp.json()["access_token"]


def test_sse_unauthenticated_returns_401():
    client = TestClient(app)
    resp = client.get("/api/incidents/1/stream")
    assert resp.status_code == 401


def test_sse_cross_tenant_returns_404():
    client = TestClient(app)
    inc_id = None
    try:
        with SessionLocal() as db:
            inc = Incident(tenant="globex", source="sse_test", title="Globex Incident", status="open")
            db.add(inc)
            db.commit()
            db.refresh(inc)
            inc_id = inc.id

        acme_tok = _login_token(client, "dev@acme")
        resp = client.get(
            f"/api/incidents/{inc_id}/stream",
            headers={"Authorization": f"Bearer {acme_tok}"},
        )
        assert resp.status_code == 404
    finally:
        if inc_id is not None:
            with SessionLocal() as db:
                db.query(Incident).filter(Incident.id == inc_id).delete()
                db.commit()


def test_sse_completed_incident_replays_all_five_stages():
    client = TestClient(app)
    inc_id = None
    try:
        result_payload = {
            "status": "AWAITING_APPROVAL",
            "policy_decision": "CONFIRM",
            "top_score": 0.82,
            "confidence": 0.82,
            "llm_response": {"provider": "offline", "model": "offline-rule-engine-v1", "fallback_used": False},
            "events": [
                {"agent": "Research Agent", "action": "retrieval_complete", "detail": "Found 3 chunks", "timestamp": "2026-12-24T12:00:00+00:00"},
                {"agent": "Context Builder Agent", "action": "context_built", "detail": "Read 3 files", "timestamp": "2026-12-24T12:00:01+00:00"},
                {"agent": "Reasoning Agent", "action": "diagnosis_generated", "detail": "Provider: offline, Pattern: oom", "timestamp": "2026-12-24T12:00:02+00:00"},
                {"agent": "Security Agent", "action": "decision_confirm", "detail": "Requires approval", "timestamp": "2026-12-24T12:00:03+00:00"},
                {"agent": "Executor Agent", "action": "approval_queued", "detail": "Queued", "timestamp": "2026-12-24T12:00:04+00:00"},
            ],
        }
        with SessionLocal() as db:
            inc = Incident(
                tenant="acme",
                source="sse_test",
                title="Replay OOM",
                status="AWAITING_APPROVAL",
                result_json=json.dumps(result_payload),
            )
            db.add(inc)
            db.commit()
            db.refresh(inc)
            inc_id = inc.id

        acme_tok = _login_token(client, "dev@acme")
        resp = client.get(
            f"/api/incidents/{inc_id}/stream",
            headers={"Authorization": f"Bearer {acme_tok}"},
        )
        assert resp.status_code == 200
        assert "text/event-stream" in resp.headers.get("content-type", "")

        events = _parse_sse(resp.text)
        names = [e[0] for e in events]
        assert names == ["agent_step", "agent_step", "agent_step", "agent_step", "agent_step", "complete"]

        stages = [e[1]["stage"] for e in events[:5]]
        assert stages == ["research", "context_builder", "reasoning", "security", "executor"]
        assert all(e[1]["replayed"] is True for e in events[:5])

        complete_data = events[5][1]
        assert complete_data["incident_id"] == inc_id
        assert complete_data["status"] == "AWAITING_APPROVAL"
        assert complete_data["confidence"] == 0.82
        assert complete_data["replayed"] is True
    finally:
        if inc_id is not None:
            with SessionLocal() as db:
                db.query(Incident).filter(Incident.id == inc_id).delete()
                db.commit()


def test_sse_live_stream_executes_all_five_stages_and_persists():
    client = TestClient(app)
    inc_id = None
    try:
        with SessionLocal() as db:
            inc = Incident(
                tenant="acme",
                source="sse_test",
                title="Live Stream OOM",
                status="open",
                result_json=json.dumps({"raw_log": "ERROR java.lang.OutOfMemoryError: Java heap space"}),
            )
            db.add(inc)
            db.commit()
            db.refresh(inc)
            inc_id = inc.id

        acme_tok = _login_token(client, "dev@acme")
        resp = client.get(
            f"/api/incidents/{inc_id}/stream?token={acme_tok}",
        )
        assert resp.status_code == 200
        assert "text/event-stream" in resp.headers.get("content-type", "")

        events = _parse_sse(resp.text)
        names = [e[0] for e in events]
        assert names == ["agent_step", "agent_step", "agent_step", "agent_step", "agent_step", "complete"]

        stages = [e[1]["stage"] for e in events[:5]]
        assert stages == ["research", "context_builder", "reasoning", "security", "executor"]
        assert all(e[1]["replayed"] is False for e in events[:5])
        assert events[5][1]["replayed"] is False
    finally:
        if inc_id is not None:
            with SessionLocal() as db:
                db.query(Approval).filter(Approval.incident_id == inc_id).delete(synchronize_session=False)
                db.query(Incident).filter(Incident.id == inc_id).delete()
                db.commit()
