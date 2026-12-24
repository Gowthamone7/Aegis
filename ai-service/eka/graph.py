"""
EKA 5-Agent Pipeline Execution

Runs the sequential 5-agent pipeline:
START -> research -> context_builder -> reasoning -> security -> executor -> END
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, TypedDict

from .agents import (
    research_agent,
    context_builder_agent,
    reasoning_agent,
    security_agent,
    executor_agent,
)

log = logging.getLogger(__name__)


def run_pipeline(
    tenant: str,
    raw_log: str,
    incident_id: int | str = 1,
    username: str = "developer",
    user_role: str = "developer",
    title: str = "Build Failure",
) -> Dict[str, Any]:
    """Runs an incident through the full 5-agent pipeline synchronously and reliably."""
    state: Dict[str, Any] = {
        "incident_id": incident_id,
        "tenant": tenant,
        "username": username,
        "user_role": user_role,
        "title": title,
        "raw_log": raw_log,
        "events": [],
        "injection_detected": False,
        "escalate_flag": False,
    }

    # Node 1: Research Agent
    state = research_agent(state)

    # Node 2 & 3: Context Builder & Reasoning (skip if injection detected)
    if not state.get("injection_detected"):
        state = context_builder_agent(state)
        state = reasoning_agent(state)

    # Node 4: Security Agent (Guardrails, RBAC, Policy Engine)
    state = security_agent(state)

    # Node 5: Executor Agent (Action Execution or Queuing)
    state = executor_agent(state)

    return state


def iter_pipeline_events(
    tenant: str,
    raw_log: str,
    incident_id: int | str = 1,
    username: str = "developer",
    user_role: str = "developer",
    title: str = "Build Failure",
):
    """
    Generator yielding structured progress events for each of the 5 pipeline stages:
    research -> context_builder -> reasoning -> security -> executor.
    Yields ("agent_step", payload) after each stage and ("final_state", state) at the end.
    """
    from datetime import datetime, timezone

    state: Dict[str, Any] = {
        "incident_id": incident_id,
        "tenant": tenant,
        "username": username,
        "user_role": user_role,
        "title": title,
        "raw_log": raw_log,
        "events": [],
        "injection_detected": False,
        "escalate_flag": False,
    }

    def _step_payload(step: int, stage: str, agent_name: str, ev: Optional[Dict[str, Any]] = None, extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        ev_data = ev or {}
        payload: Dict[str, Any] = {
            "step": step,
            "stage": stage,
            "agent": ev_data.get("agent", agent_name),
            "action": ev_data.get("action", "completed"),
            "detail": ev_data.get("detail", ""),
            "timestamp": ev_data.get("timestamp", datetime.now(timezone.utc).isoformat()),
            "status": state.get("status"),
            "replayed": False,
        }
        if extra:
            payload.update({k: v for k, v in extra.items() if v is not None})
        return payload

    # Stage 1: Research Agent
    prev_len = len(state["events"])
    state = research_agent(state)
    ev1 = state["events"][-1] if len(state["events"]) > prev_len else None
    yield "agent_step", _step_payload(
        1,
        "research",
        "Research Agent",
        ev1,
        {"confidence": state.get("top_score")},
    )

    # Stage 2: Context Builder Agent
    if not state.get("injection_detected"):
        prev_len = len(state["events"])
        state = context_builder_agent(state)
        ev2 = state["events"][-1] if len(state["events"]) > prev_len else None
        yield "agent_step", _step_payload(2, "context_builder", "Context Builder Agent", ev2)
    else:
        yield "agent_step", _step_payload(
            2,
            "context_builder",
            "Context Builder Agent",
            {"action": "skipped_injection", "detail": "Skipped repository context inspection due to detected prompt injection."},
        )

    # Stage 3: Reasoning Agent
    if not state.get("injection_detected"):
        prev_len = len(state["events"])
        state = reasoning_agent(state)
        ev3 = state["events"][-1] if len(state["events"]) > prev_len else None
        llm_resp = state.get("llm_response") or {}
        yield "agent_step", _step_payload(
            3,
            "reasoning",
            "Reasoning Agent",
            ev3,
            {
                "provider": llm_resp.get("provider"),
                "model": llm_resp.get("model"),
                "fallback_used": llm_resp.get("fallback_used"),
                "confidence": state.get("confidence", state.get("top_score")),
            },
        )
    else:
        yield "agent_step", _step_payload(
            3,
            "reasoning",
            "Reasoning Agent",
            {"action": "skipped_injection", "detail": "Skipped LLM reasoning due to detected prompt injection."},
        )

    # Stage 4: Security Agent
    prev_len = len(state["events"])
    state = security_agent(state)
    ev4 = state["events"][-1] if len(state["events"]) > prev_len else None
    yield "agent_step", _step_payload(
        4,
        "security",
        "Security Agent",
        ev4,
        {
            "policy_decision": state.get("policy_decision"),
            "confidence": state.get("top_score"),
        },
    )

    # Stage 5: Executor Agent
    prev_len = len(state["events"])
    state = executor_agent(state)
    ev5 = state["events"][-1] if len(state["events"]) > prev_len else None
    yield "agent_step", _step_payload(
        5,
        "executor",
        "Executor Agent",
        ev5,
        {
            "policy_decision": state.get("policy_decision"),
            "pr_url": state.get("pr_url"),
            "confidence": state.get("confidence", state.get("top_score")),
        },
    )

    yield "final_state", state
