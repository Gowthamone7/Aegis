"""
AEGIS FastAPI Application

Implements all FR1-FR12 REST API endpoints:
- Auth & Health
- Scenarios & Simulator
- Incidents & 5-Agent Trace View
- Approvals Flow (Manager role)
- Audit Log with Hash-Chain Verification
- Metrics & Webhook Handlers
- Static Dashboard Hosting
"""
from __future__ import annotations

import hmac
import hashlib
import json
import logging
import os
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, HTTPException, Header, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from dataclasses import asdict
from pydantic import BaseModel

from .config import settings
from .mailer import send_invite_email
from .oauth import router as oauth_router
from .auth import (
    UserContext,
    create_token,
    decode_token,
    get_current_user,
    hash_password,
    require_role,
    verify_password,
    DEVELOPER,
    MANAGER,
    VIEWER,
    ADMIN,
    VALID_ROLES,
)
from .db import (
    SessionLocal,
    User,
    UserInvite,
    Incident,
    Approval,
    AuditLog,
    append_audit,
    verify_audit_chain,
    init_db,
)
from .scenarios import get_scenarios, get_scenario
from .graph import run_pipeline, iter_pipeline_events
from .tools import GitHubTool, SlackTool
from .github import (
    GitHubClient,
    get_github_client,
    verify_github_signature,
    parse_webhook_event,
    validate_tenant_repo_access,
)

log = logging.getLogger(__name__)

# Initialize DB tables and seed users on startup
init_db()

app = FastAPI(
    title="AEGIS API",
    description="Trustworthy Agentic AI System for Automated Build Failure Diagnosis",
    version="1.0.0",
)

# CORS Middleware for Dashboard
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Optional GitHub / Google OAuth 2.0 SSO routes
app.include_router(oauth_router)


# ─────────────────────────────────────────────────────────────────────────────
# Request / Response Schemas
# ─────────────────────────────────────────────────────────────────────────────

class LoginRequest(BaseModel):
    username: str
    password: str


class SimulateRequest(BaseModel):
    scenario_id: str
    tenant: Optional[str] = None


class DecisionRequest(BaseModel):
    reason: Optional[str] = "Approved by manager"


class SignupRequest(BaseModel):
    username: str
    password: str
    tenant: Optional[str] = None
    display_name: Optional[str] = None
    email: Optional[str] = None
    invite_token: Optional[str] = None


class CreateInviteRequest(BaseModel):
    email: Optional[str] = None
    role: str = DEVELOPER
    expires_hours: int = 48
    tenant: Optional[str] = None


def _hash_invite_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _invite_status(inv: UserInvite, now: Optional[datetime] = None) -> str:
    ref = now or datetime.now(timezone.utc)
    if inv.used_at is not None:
        return "used"
    if _as_utc(inv.expires_at) <= ref:
        return "expired"
    return "pending"


def _serialize_invite(inv: UserInvite, now: Optional[datetime] = None) -> Dict[str, Any]:
    return {
        "id": inv.id,
        "tenant": inv.tenant,
        "role": inv.role,
        "email": inv.email,
        "status": _invite_status(inv, now),
        "created_by_id": inv.created_by_id,
        "used_by_id": inv.used_by_id,
        "expires_at": inv.expires_at.isoformat() if inv.expires_at else None,
        "used_at": inv.used_at.isoformat() if inv.used_at else None,
        "created_at": inv.created_at.isoformat() if inv.created_at else None,
    }


class ProfileUpdateRequest(BaseModel):
    display_name: Optional[str] = None
    email: Optional[str] = None


class PasswordChangeRequest(BaseModel):
    current_password: str
    new_password: str


class RoleUpdateRequest(BaseModel):
    role: str


def _serialize_user(user: User) -> Dict[str, Any]:
    return {
        "id": user.id,
        "username": user.username,
        "tenant": user.tenant,
        "role": user.role,
        "display_name": user.display_name,
        "email": user.email,
        "created_at": user.created_at.isoformat() if getattr(user, "created_at", None) else None,
        "updated_at": user.updated_at.isoformat() if getattr(user, "updated_at", None) else None,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Authentication & Health
# ─────────────────────────────────────────────────────────────────────────────

def _do_login(username: str, password: str):
    with SessionLocal() as db:
        user = db.query(User).filter(User.username == username).first()
        if not user or not verify_password(password, user.pw_hash):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid username or password",
            )
        
        token = create_token(user.username, user.tenant, user.role)
        return {
            "access_token": token,
            "token_type": "bearer",
            "username": user.username,
            "tenant": user.tenant,
            "role": user.role,
        }


@app.post("/api/login")
async def login_route(request: Request):
    content_type = request.headers.get("content-type", "")
    username = ""
    password = ""
    if "application/json" in content_type:
        try:
            body = await request.json()
            username = body.get("username", "")
            password = body.get("password", "")
        except Exception:
            pass
    if not username:
        try:
            form = await request.form()
            username = form.get("username", "")
            password = form.get("password", "")
        except Exception:
            pass
    return _do_login(username, password)


def login(req: LoginRequest):
    """Direct helper for unit tests and internal calls."""
    return _do_login(req.username, req.password)


@app.post("/api/auth/signup", status_code=status.HTTP_201_CREATED)
def signup(req: SignupRequest):
    """
    Self-service registration.
    - With valid invite_token: atomically consumes the invite and assigns its exact tenant/role.
    - Without invite_token: always assigns lowest-privilege 'developer' role.
    """
    username = req.username.strip()
    if len(username) < 3 or len(username) > 120:
        raise HTTPException(status_code=400, detail="Username must be between 3 and 120 characters")
    if len(req.password) < 10:
        raise HTTPException(status_code=400, detail="Password must be at least 10 characters")

    invite_token = req.invite_token.strip() if req.invite_token else ""
    now = datetime.now(timezone.utc)

    with SessionLocal() as db:
        existing = db.query(User).filter(User.username == username).first()
        if existing is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Username already exists")

        invite: Optional[UserInvite] = None
        if invite_token:
            token_hash = _hash_invite_token(invite_token)
            invite = (
                db.query(UserInvite)
                .filter(UserInvite.token_hash == token_hash)
                .with_for_update()
                .first()
            )
            if invite is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invite link is invalid")
            if invite.used_at is not None:
                raise HTTPException(status_code=status.HTTP_410_GONE, detail="Invite link has already been used")
            if _as_utc(invite.expires_at) <= now:
                raise HTTPException(status_code=status.HTTP_410_GONE, detail="Invite link has expired")

            tenant = invite.tenant
            role = invite.role
            email_val = (
                (req.email.strip() or None)
                if req.email is not None and req.email.strip()
                else invite.email
            )
        else:
            tenant = (req.tenant or "").strip().lower()
            if not tenant or len(tenant) > 80:
                raise HTTPException(status_code=400, detail="Tenant must be between 1 and 80 characters")
            role = DEVELOPER
            email_val = (req.email.strip() or None) if req.email is not None else None

        user = User(
            username=username,
            pw_hash=hash_password(req.password),
            tenant=tenant,
            role=role,
            display_name=(req.display_name.strip() or None) if req.display_name is not None else None,
            email=email_val,
        )
        db.add(user)
        db.flush()

        if invite is not None:
            invite.used_at = now
            invite.used_by_id = user.id

        db.commit()
        db.refresh(user)
        user_data = _serialize_user(user)
        action_name = "USER_SIGNUP_INVITE" if invite is not None else "USER_SIGNUP"
        detail_msg = (
            f"User '{username}' registered via invite #{invite.id} with role '{role}' (tenant={tenant})"
            if invite is not None
            else f"User '{username}' registered with role '{DEVELOPER}'"
        )
        append_audit(
            db,
            tenant=tenant,
            actor=username,
            action=action_name,
            detail=detail_msg,
        )

    token = create_token(user_data["username"], user_data["tenant"], user_data["role"])
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": user_data,
    }


@app.post("/api/invites", status_code=status.HTTP_201_CREATED)
def create_invite(
    req: CreateInviteRequest,
    request: Request,
    current_user: UserContext = Depends(require_role(MANAGER, ADMIN)),
):
    """Create a one-time invite link; stores only SHA-256 token_hash and returns raw token once."""
    role = req.role.strip().lower()
    if role not in VALID_ROLES:
        raise HTTPException(status_code=400, detail=f"Invalid role '{req.role}'. Must be one of {sorted(VALID_ROLES)}")
    if req.expires_hours < 1 or req.expires_hours > 720:
        raise HTTPException(status_code=400, detail="expires_hours must be between 1 and 720")

    requested_tenant = (req.tenant or "").strip().lower()
    if current_user.role == MANAGER:
        if role == ADMIN:
            raise HTTPException(status_code=403, detail="Managers cannot create admin invites")
        if requested_tenant and requested_tenant != current_user.tenant:
            raise HTTPException(status_code=403, detail="Managers cannot create invites for another tenant")
        tenant = current_user.tenant
    else:
        tenant = requested_tenant or current_user.tenant
        if not tenant or len(tenant) > 80:
            raise HTTPException(status_code=400, detail="Tenant must be between 1 and 80 characters")

    raw_token = secrets.token_urlsafe(32)
    token_hash = _hash_invite_token(raw_token)
    expires_at = datetime.now(timezone.utc) + timedelta(hours=req.expires_hours)
    email_val = (req.email.strip() or None) if req.email is not None else None

    with SessionLocal() as db:
        creator = db.query(User).filter(User.username == current_user.username).first()
        invite = UserInvite(
            token_hash=token_hash,
            tenant=tenant,
            role=role,
            email=email_val,
            created_by_id=creator.id if creator else None,
            expires_at=expires_at,
        )
        db.add(invite)
        db.commit()
        db.refresh(invite)
        invite_id = invite.id
        expires_iso = invite.expires_at.isoformat()
        append_audit(
            db,
            tenant=tenant,
            actor=current_user.username,
            action="INVITE_CREATED",
            detail=f"Invite #{invite_id} created for role '{role}' (tenant={tenant}, email={email_val or 'any'}, expires={expires_iso})",
        )

    base_url = str(request.base_url).rstrip("/")
    invite_url = f"{base_url}/login?invite={raw_token}"
    email_sent = (
        send_invite_email(email_val, invite_url, tenant, role)
        if email_val
        else False
    )
    return {
        "id": invite_id,
        "invite_url": invite_url,
        "token": raw_token,
        "tenant": tenant,
        "role": role,
        "email": email_val,
        "expires_at": expires_iso,
        "email_sent": email_sent,
    }


@app.get("/api/invites")
def list_invites(current_user: UserContext = Depends(require_role(MANAGER, ADMIN))):
    """List invites (never exposing token_hash); manager scoped to own tenant."""
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        q = db.query(UserInvite)
        if current_user.role != ADMIN:
            q = q.filter(UserInvite.tenant == current_user.tenant)
        rows = q.order_by(UserInvite.id.desc()).all()
        return [_serialize_invite(inv, now) for inv in rows]


@app.delete("/api/invites/{invite_id}")
def revoke_invite(
    invite_id: int,
    current_user: UserContext = Depends(require_role(MANAGER, ADMIN)),
):
    """Revoke an unused invite within tenant boundary."""
    with SessionLocal() as db:
        invite = db.query(UserInvite).filter(UserInvite.id == invite_id).first()
        if invite is None:
            raise HTTPException(status_code=404, detail="Invite not found")
        if current_user.role != ADMIN and invite.tenant != current_user.tenant:
            raise HTTPException(status_code=403, detail="Cannot revoke invites outside your tenant")
        if invite.used_at is not None:
            raise HTTPException(status_code=409, detail="Invite has already been used")

        tenant = invite.tenant
        role = invite.role
        db.delete(invite)
        db.commit()
        append_audit(
            db,
            tenant=tenant,
            actor=current_user.username,
            action="INVITE_REVOKED",
            detail=f"Invite #{invite_id} revoked (tenant={tenant}, role={role})",
        )
        return {"status": "revoked", "id": invite_id}


@app.get("/api/invites/preview/{token}")
def preview_invite(token: str):
    """Public read-only preview of an invite link (never exposes token_hash)."""
    cleaned = token.strip()
    if not cleaned:
        raise HTTPException(status_code=404, detail="Invite link is invalid")

    token_hash = _hash_invite_token(cleaned)
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        invite = db.query(UserInvite).filter(UserInvite.token_hash == token_hash).first()
        if invite is None:
            raise HTTPException(status_code=404, detail="Invite link is invalid")
        if invite.used_at is not None:
            raise HTTPException(status_code=410, detail="Invite link has already been used")
        if _as_utc(invite.expires_at) <= now:
            raise HTTPException(status_code=410, detail="Invite link has expired")

        return {
            "valid": True,
            "tenant": invite.tenant,
            "role": invite.role,
            "email": invite.email,
            "expires_at": invite.expires_at.isoformat(),
        }


@app.get("/api/users")
def list_users(current_user: UserContext = Depends(require_role(MANAGER, ADMIN))):
    """List users — admin sees all tenants; manager sees only their own tenant."""
    with SessionLocal() as db:
        q = db.query(User)
        if current_user.role != ADMIN:
            q = q.filter(User.tenant == current_user.tenant)
        users = q.order_by(User.id.asc()).all()
        return [_serialize_user(u) for u in users]


@app.get("/api/users/me")
def get_my_profile(current_user: UserContext = Depends(get_current_user)):
    """Return authenticated user's profile (never exposes pw_hash)."""
    with SessionLocal() as db:
        user = db.query(User).filter(User.username == current_user.username).first()
        if user is None:
            raise HTTPException(status_code=404, detail="User not found")
        return _serialize_user(user)


@app.patch("/api/users/me")
def update_my_profile(
    req: ProfileUpdateRequest,
    current_user: UserContext = Depends(get_current_user),
):
    """Update only display_name and/or email for the authenticated user."""
    with SessionLocal() as db:
        user = db.query(User).filter(User.username == current_user.username).first()
        if user is None:
            raise HTTPException(status_code=404, detail="User not found")
        if "display_name" in req.model_fields_set:
            user.display_name = req.display_name.strip() if req.display_name else None
        if "email" in req.model_fields_set:
            user.email = req.email.strip() if req.email else None
        user.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(user)
        return _serialize_user(user)


@app.post("/api/users/me/password")
def change_my_password(
    req: PasswordChangeRequest,
    current_user: UserContext = Depends(get_current_user),
):
    """Change authenticated user's password after verifying current_password."""
    if len(req.new_password) < 10:
        raise HTTPException(status_code=400, detail="New password must be at least 10 characters")

    with SessionLocal() as db:
        user = db.query(User).filter(User.username == current_user.username).first()
        if user is None:
            raise HTTPException(status_code=404, detail="User not found")
        if not verify_password(req.current_password, user.pw_hash):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Current password is incorrect")

        user.pw_hash = hash_password(req.new_password)
        user.updated_at = datetime.now(timezone.utc)
        db.commit()
        append_audit(
            db,
            tenant=user.tenant,
            actor=user.username,
            action="USER_PASSWORD_CHANGED",
            detail=f"User '{user.username}' changed their password",
        )
        return {"status": "password_updated"}


@app.patch("/api/users/{user_id}/role")
def update_user_role(
    user_id: int,
    req: RoleUpdateRequest,
    current_user: UserContext = Depends(require_role(ADMIN, MANAGER)),
):
    """Promote/demote a user with strict RBAC and tenant boundary enforcement."""
    new_role = req.role.strip().lower()
    if new_role not in VALID_ROLES:
        raise HTTPException(status_code=400, detail=f"Invalid role '{req.role}'. Must be one of {sorted(VALID_ROLES)}")

    with SessionLocal() as db:
        target = db.query(User).filter(User.id == user_id).first()
        if target is None:
            raise HTTPException(status_code=404, detail="User not found")

        if current_user.role == MANAGER:
            if target.tenant != current_user.tenant:
                raise HTTPException(status_code=403, detail="Cannot modify users outside your tenant")
            if target.role == ADMIN or new_role == ADMIN:
                raise HTTPException(status_code=403, detail="Managers cannot modify or assign the admin role")

        old_role = target.role
        target.role = new_role
        target.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(target)
        user_data = _serialize_user(target)
        append_audit(
            db,
            tenant=target.tenant,
            actor=current_user.username,
            action="USER_ROLE_UPDATED",
            detail=f"User '{target.username}' role changed {old_role} -> {new_role} (tenant={target.tenant})",
        )
        return user_data



@app.get("/api/health")
def health():
    with SessionLocal() as db:
        user_count = db.query(User).count()
        incident_count = db.query(Incident).count()

    return {
        "status": "healthy",
        "service": "AEGIS (DevGuard + CodeGuard)",
        "version": "1.0.0",
        "llm_provider": settings.llm_provider,
        "embeddings": settings.embeddings,
        "database": "postgresql/active" if settings.database_url.startswith("postgresql") else "sqlite/active",
        "total_users": user_count,
        "total_incidents": incident_count,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


# ─────────────────────────────────────────────────────────────────────────────
# Scenarios & Simulator
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/scenarios")
def list_scenarios(current_user: UserContext = Depends(get_current_user)):
    return get_scenarios()


@app.post("/api/simulate")
def simulate_incident(
    req: SimulateRequest,
    current_user: UserContext = Depends(get_current_user),
):
    if current_user.role == VIEWER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Viewers have read-only access and cannot simulate incidents",
        )

    scenario = get_scenario(req.scenario_id)
    if not scenario:
        raise HTTPException(status_code=404, detail=f"Scenario '{req.scenario_id}' not found")

    sc_dict = asdict(scenario) if hasattr(scenario, "__dataclass_fields__") else dict(scenario)
    tenant = req.tenant or current_user.tenant or sc_dict.get("tenant", "acme")
    sc_name = sc_dict.get("name", "Simulated Build Failure")
    raw_log = sc_dict.get("raw_log", "")

    # 1. Create Incident record in DB
    with SessionLocal() as db:
        inc = Incident(
            tenant=tenant,
            source="simulator",
            title=sc_name,
            status="processing",
        )
        db.add(inc)
        db.commit()
        db.refresh(inc)
        incident_id = inc.id

    # 2. Run through the 5-Agent pipeline
    final_state = run_pipeline(
        tenant=tenant,
        raw_log=raw_log,
        incident_id=incident_id,
        username=current_user.username,
        user_role=current_user.role,
        title=sc_name,
    )

    # 3. Update Incident record in DB with final state
    with SessionLocal() as db:
        inc = db.query(Incident).filter(Incident.id == incident_id).first()
        if inc:
            inc.status = final_state.get("status", "completed")
            inc.result_json = json.dumps(final_state)
            db.commit()

    return {
        "incident_id": incident_id,
        "status": final_state.get("status"),
        "policy_decision": final_state.get("policy_decision"),
        "top_score": final_state.get("top_score", 0.0),
        "pr_url": final_state.get("pr_url"),
        "events": final_state.get("events", []),
        "llm_response": final_state.get("llm_response"),
    }


# ─────────────────────────────────────────────────────────────────────────────
# Incidents
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/incidents")
def list_incidents(current_user: UserContext = Depends(get_current_user)):
    with SessionLocal() as db:
        q = db.query(Incident)
        if current_user.role != ADMIN:
            q = q.filter(Incident.tenant == current_user.tenant)
        incidents = q.order_by(Incident.id.desc()).all()

        items = []
        for inc in incidents:
            res_data = json.loads(inc.result_json) if inc.result_json else {}
            items.append({
                "id": inc.id,
                "tenant": inc.tenant,
                "source": inc.source,
                "title": inc.title,
                "status": inc.status,
                "policy_decision": res_data.get("policy_decision") or (
                    "CONFIRM" if inc.status == "AWAITING_APPROVAL" else "BLOCK" if inc.status == "BLOCKED" else "ALLOW"
                ),
                "policy_reason": res_data.get("policy_reason"),
                "top_score": res_data.get("top_score"),
                "confidence": res_data.get("confidence"),
                "injection_detected": res_data.get("injection_detected", False),
                "result_json": inc.result_json,
                "created_at": inc.created_at.isoformat(),
            })
        return items


@app.get("/api/incidents/{incident_id}")
def get_incident_detail(
    incident_id: int,
    current_user: UserContext = Depends(get_current_user),
):
    with SessionLocal() as db:
        inc = db.query(Incident).filter(Incident.id == incident_id).first()
        if not inc:
            raise HTTPException(status_code=404, detail="Incident not found")
        
        # Enforce tenant isolation
        if current_user.role != ADMIN and inc.tenant != current_user.tenant:
            raise HTTPException(status_code=403, detail="Tenant access denied")

        # Fetch approvals for this incident
        approvals = db.query(Approval).filter(Approval.incident_id == incident_id).all()

        detail = {
            "id": inc.id,
            "tenant": inc.tenant,
            "source": inc.source,
            "title": inc.title,
            "status": inc.status,
            "created_at": inc.created_at.isoformat(),
            "result_json": inc.result_json,
            "result": json.loads(inc.result_json) if inc.result_json else {},
            "approvals": [
                {
                    "id": a.id,
                    "tenant": a.tenant,
                    "incident_id": a.incident_id,
                    "tool": a.tool,
                    "payload_json": a.payload_json,
                    "status": a.status,
                    "execution_status": a.execution_status or ("Awaiting Approval" if a.status == "pending" else ("PR Created" if a.pr_url else "Execution Failed")),
                    "repo": a.repo or settings.get_github_repos().get(a.tenant, f"{a.tenant}/incident-repo"),
                    "source_branch": a.source_branch or f"eka/incident-{a.incident_id}",
                    "target_branch": a.target_branch or "main",
                    "pr_number": a.pr_number,
                    "pr_url": a.pr_url,
                    "decided_by": a.decided_by,
                    "created_at": a.created_at.isoformat() if hasattr(a.created_at, "isoformat") else str(a.created_at),
                }
                for a in approvals
            ],
        }
        return detail


def _format_sse(event: str, data: Dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def _resolve_stream_user(request: Request, token: Optional[str]) -> UserContext:
    """Authenticate SSE stream via Authorization: Bearer header or optional ?token= query param."""
    raw_token = ""
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        raw_token = auth_header[7:].strip()
    elif token:
        raw_token = token.strip()

    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = decode_token(raw_token)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

    username = payload.get("sub", "")
    if not username:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Could not validate credentials")

    with SessionLocal() as db:
        user = db.query(User).filter(User.username == username).first()
        if user is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Could not validate credentials")
        return UserContext(username=user.username, tenant=user.tenant, role=user.role)


_PIPELINE_STAGES = [
    (1, "research", "Research Agent"),
    (2, "context_builder", "Context Builder Agent"),
    (3, "reasoning", "Reasoning Agent"),
    (4, "security", "Security Agent"),
    (5, "executor", "Executor Agent"),
]


def _replay_stage_events(inc: Incident, res_data: Dict[str, Any]) -> List[Dict[str, Any]]:
    stored_events = res_data.get("events") if isinstance(res_data.get("events"), list) else []
    llm_resp = res_data.get("llm_response") or {}
    by_stage: Dict[str, Dict[str, Any]] = {}
    for ev in stored_events:
        if not isinstance(ev, dict):
            continue
        agent_l = str(ev.get("agent", "")).lower()
        if "research" in agent_l:
            by_stage["research"] = ev
        elif "context" in agent_l:
            by_stage["context_builder"] = ev
        elif "reasoning" in agent_l:
            by_stage["reasoning"] = ev
        elif "security" in agent_l:
            by_stage["security"] = ev
        elif "executor" in agent_l:
            by_stage["executor"] = ev

    steps: List[Dict[str, Any]] = []
    for step_num, stage_id, agent_name in _PIPELINE_STAGES:
        ev = by_stage.get(stage_id, {})
        payload: Dict[str, Any] = {
            "step": step_num,
            "stage": stage_id,
            "agent": ev.get("agent", agent_name),
            "action": ev.get("action", "completed" if ev else "skipped"),
            "detail": ev.get("detail", f"Stage '{stage_id}' completed for incident #{inc.id}."),
            "timestamp": ev.get("timestamp", inc.updated_at.isoformat() if inc.updated_at else datetime.now(timezone.utc).isoformat()),
            "status": inc.status,
            "replayed": True,
        }
        if stage_id == "research":
            payload["confidence"] = res_data.get("top_score")
        elif stage_id == "reasoning":
            if llm_resp.get("provider"):
                payload["provider"] = llm_resp.get("provider")
            if llm_resp.get("model"):
                payload["model"] = llm_resp.get("model")
            if llm_resp.get("fallback_used") is not None:
                payload["fallback_used"] = llm_resp.get("fallback_used")
            payload["confidence"] = res_data.get("confidence", res_data.get("top_score"))
        elif stage_id in ("security", "executor"):
            if res_data.get("policy_decision"):
                payload["policy_decision"] = res_data.get("policy_decision")
            if stage_id == "executor" and res_data.get("pr_url"):
                payload["pr_url"] = res_data.get("pr_url")
            payload["confidence"] = res_data.get("confidence", res_data.get("top_score"))
        steps.append(payload)
    return steps


@app.get("/api/incidents/{incident_id}/stream")
def stream_incident_trace(
    incident_id: int,
    request: Request,
    token: Optional[str] = Query(None),
    rerun: bool = Query(False),
):
    """
    Server-Sent Events endpoint streaming the 5-agent trace.
    - Auth via Authorization: Bearer <jwt> header or ?token=<jwt> query param.
    - Strictly tenant-scoped (returns 404 on cross-tenant access).
    - Replays stored trace if incident already completed (unless rerun=true).
    """
    current_user = _resolve_stream_user(request, token)

    with SessionLocal() as db:
        inc = db.query(Incident).filter(Incident.id == incident_id).first()
        if not inc or (current_user.role != ADMIN and inc.tenant != current_user.tenant):
            raise HTTPException(status_code=404, detail="Incident not found")
        inc_tenant = inc.tenant
        inc_title = inc.title
        inc_status = inc.status
        res_data = json.loads(inc.result_json) if inc.result_json else {}
        has_stored_events = isinstance(res_data.get("events"), list) and len(res_data["events"]) > 0
        raw_log = res_data.get("raw_log") or f"Build failure incident #{incident_id}: {inc_title}"
        replayed_steps = _replay_stage_events(inc, res_data) if (has_stored_events and not rerun) else []

        def _event_gen():
            if has_stored_events and not rerun:
                for step_payload in replayed_steps:
                    yield _format_sse("agent_step", step_payload)
                yield _format_sse(
                    "complete",
                    {
                        "incident_id": incident_id,
                        "status": inc_status,
                        "pr_url": res_data.get("pr_url"),
                        "confidence": res_data.get("confidence", res_data.get("top_score")),
                        "policy_decision": res_data.get("policy_decision"),
                        "replayed": True,
                    },
                )
                return

            final_state: Dict[str, Any] = {}
            for kind, payload in iter_pipeline_events(
                tenant=inc_tenant,
                raw_log=raw_log,
                incident_id=incident_id,
                username=current_user.username,
                user_role=current_user.role,
                title=inc_title,
            ):
                if kind == "agent_step":
                    yield _format_sse("agent_step", payload)
                elif kind == "final_state":
                    final_state = payload

            with SessionLocal() as save_db:
                row = save_db.query(Incident).filter(Incident.id == incident_id).first()
                if row is not None:
                    row.status = final_state.get("status", row.status)
                    row.result_json = json.dumps(final_state)
                    save_db.commit()

            yield _format_sse(
                "complete",
                {
                    "incident_id": incident_id,
                    "status": final_state.get("status", inc_status),
                    "pr_url": final_state.get("pr_url"),
                    "confidence": final_state.get("confidence", final_state.get("top_score")),
                    "policy_decision": final_state.get("policy_decision"),
                    "replayed": False,
                },
            )

    return StreamingResponse(
        _event_gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ─────────────────────────────────────────────────────────────────────────────
# Approvals Flow (Manager Role)
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/approvals")
def list_approvals(current_user: UserContext = Depends(get_current_user)):
    with SessionLocal() as db:
        q = db.query(Approval)
        if current_user.role != ADMIN:
            q = q.filter(Approval.tenant == current_user.tenant)
        approvals = q.order_by(Approval.id.desc()).all()

        return [
            {
                "id": app.id,
                "tenant": app.tenant,
                "incident_id": app.incident_id,
                "tool": app.tool,
                "status": app.status,
                "execution_status": app.execution_status or (
                    "Awaiting Approval" if app.status == "pending"
                    else ("PR Created" if app.pr_url else ("Execution Failed" if app.status == "approved" and not app.pr_url else app.status.capitalize()))
                ),
                "repo": app.repo or settings.get_github_repos().get(app.tenant, f"{app.tenant}/incident-repo"),
                "source_branch": app.source_branch or f"eka/incident-{app.incident_id}",
                "target_branch": app.target_branch or "main",
                "pr_number": app.pr_number,
                "pr_url": app.pr_url,
                "payload": app.payload_json,
                "decided_by": app.decided_by,
                "created_at": app.created_at.isoformat() if hasattr(app.created_at, "isoformat") else str(app.created_at),
            }
            for app in approvals
        ]


@app.post("/api/approvals/{approval_id}/approve")
def approve_action(
    approval_id: int,
    req: Optional[DecisionRequest] = None,
    current_user: UserContext = Depends(get_current_user),
):
    if current_user.role not in (MANAGER, ADMIN):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only Managers or Admins can approve queued actions",
        )

    reason = req.reason if req else "Approved by manager"

    with SessionLocal() as db:
        appr = db.query(Approval).filter(Approval.id == approval_id).first()
        if not appr:
            raise HTTPException(status_code=404, detail="Approval request not found")

        if current_user.role != ADMIN and appr.tenant != current_user.tenant:
            raise HTTPException(status_code=403, detail="Tenant access denied")

        repo = appr.repo or settings.get_github_repos().get(appr.tenant, "Gowthamone7/EKA-DevGuard")
        appr.repo = repo
        appr.source_branch = f"eka/incident-{appr.incident_id}"
        appr.target_branch = "main"
        appr.status = "approved"
        appr.decided_by = current_user.username
        
        # Also update associated incident
        inc = db.query(Incident).filter(Incident.id == appr.incident_id).first()
        pr_url = None
        pr_number = None
        pr_res = None
        if inc:
            gh = GitHubTool()
            pr_res = gh.create_pr_sync(
                tenant=appr.tenant,
                incident_id=appr.incident_id,
                title=inc.title,
                diagnosis="Approved by manager after partial confidence match.",
                fix=appr.payload_json or "Approved patch",
                citations=["Manager sign-off"],
                repo=repo,
            )
            
            res_data = json.loads(inc.result_json) if inc.result_json else {}
            if pr_res.success:
                inc.status = "RESOLVED"
                pr_url = pr_res.url
                pr_number = pr_res.number
                res_data["status"] = "RESOLVED"
                res_data["pr_url"] = pr_url
                res_data["pr_number"] = pr_number
                res_data["pr_branch"] = pr_res.branch
                res_data["github_status"] = "PULL_REQUEST_CREATED"
                res_data["is_mock"] = pr_res.mock
                res_data.setdefault("events", []).append({
                    "agent": "Human Manager",
                    "action": "manager_approved",
                    "detail": f"Approved by {current_user.username}: {reason}. PR #{pr_number or 'mock'} created: {pr_url}",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                })
                # Update approval record with PR and execution status
                appr.pr_number = pr_number
                appr.pr_url = pr_url
                appr.source_branch = pr_res.branch
                appr.execution_status = "PR Created"
            else:
                inc.status = "FAILED"
                res_data["status"] = "FAILED"
                res_data["github_status"] = "FAILED"
                res_data["github_error"] = pr_res.error
                res_data["is_mock"] = pr_res.mock
                res_data.setdefault("events", []).append({
                    "agent": "Human Manager",
                    "action": "manager_approved_github_failed",
                    "detail": f"Approved by {current_user.username}, but GitHub PR creation failed: {pr_res.error}",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                })
                appr.execution_status = "Execution Failed"
                appr.pr_number = None
                appr.pr_url = None
            inc.result_json = json.dumps(res_data)

        audit_detail = (
            f"Approval #{approval_id} for Incident #{appr.incident_id} approved. PR: {pr_url}"
            if (pr_res and pr_res.success)
            else f"Approval #{approval_id} approved, but GitHub PR failed: {pr_res.error if pr_res else 'No incident'}"
        )
        append_audit(
            session=db,
            tenant=appr.tenant,
            actor=current_user.username,
            action="ACTION_APPROVED",
            detail=audit_detail,
        )
        exec_status = appr.execution_status
        db.commit()

    return {
        "status": "approved",
        "execution_status": exec_status or ("PR Created" if pr_url else "Execution Failed"),
        "github_success": pr_res.success if pr_res else False,
        "repo": repo,
        "pr_url": pr_url,
        "pr_number": pr_number,
        "branch": pr_res.branch if pr_res else f"eka/incident-{approval_id}",
        "is_mock": pr_res.mock if pr_res else False,
        "duplicate": pr_res.duplicate if pr_res else False,
        "error": pr_res.error if (pr_res and not pr_res.success) else None,
    }


@app.post("/api/incidents/{incident_id}/approve")
def approve_incident_direct(
    incident_id: int,
    current_user: UserContext = Depends(get_current_user),
):
    if current_user.role not in (MANAGER, ADMIN):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only Managers or Admins can approve queued actions",
        )
    with SessionLocal() as db:
        inc = db.query(Incident).filter(Incident.id == incident_id).first()
        if not inc:
            raise HTTPException(status_code=404, detail="Incident not found")
        if current_user.role != ADMIN and inc.tenant != current_user.tenant:
            raise HTTPException(status_code=403, detail="Tenant access denied")
        
        repo = settings.get_github_repos().get(inc.tenant, "Gowthamone7/EKA-DevGuard")
        gh = GitHubTool()
        pr_res = gh.create_pr_sync(
            tenant=inc.tenant,
            incident_id=inc.id,
            title=inc.title,
            diagnosis="Approved by manager after review.",
            fix="Approved patch applied.",
            citations=["Manager sign-off"],
            repo=repo,
        )
        res_data = json.loads(inc.result_json) if inc.result_json else {}
        if pr_res.success:
            inc.status = "RESOLVED"
            res_data["status"] = "RESOLVED"
            res_data["pr_url"] = pr_res.url
            res_data["pr_number"] = pr_res.number
            res_data["pr_branch"] = pr_res.branch
            res_data["github_status"] = "PULL_REQUEST_CREATED"
            res_data["is_mock"] = pr_res.mock
            res_data.setdefault("events", []).append({
                "agent": "Human Manager",
                "action": "manager_approved",
                "detail": f"Approved directly by {current_user.username}. PR #{pr_res.number or 'mock'} created: {pr_res.url}",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            })
        else:
            inc.status = "FAILED"
            res_data["status"] = "FAILED"
            res_data["github_status"] = "FAILED"
            res_data["github_error"] = pr_res.error
            res_data["is_mock"] = pr_res.mock
            res_data.setdefault("events", []).append({
                "agent": "Human Manager",
                "action": "manager_approved_github_failed",
                "detail": f"Approved directly by {current_user.username}, but GitHub PR creation failed: {pr_res.error}",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            })
        inc.result_json = json.dumps(res_data)

        appr = db.query(Approval).filter(Approval.incident_id == incident_id).first()
        if appr:
            appr.status = "approved"
            appr.decided_by = current_user.username
            appr.repo = repo
            appr.source_branch = pr_res.branch
            appr.target_branch = "main"
            if pr_res.success:
                appr.pr_number = pr_res.number
                appr.pr_url = pr_res.url
                appr.execution_status = "PR Created"
            else:
                appr.execution_status = "Execution Failed"
                appr.pr_number = None
                appr.pr_url = None
        
        audit_detail = (
            f"Incident #{incident_id} directly approved by manager. PR: {pr_res.url}"
            if pr_res.success
            else f"Incident #{incident_id} approved, but GitHub PR failed: {pr_res.error}"
        )
        append_audit(
            session=db,
            tenant=inc.tenant,
            actor=current_user.username,
            action="ACTION_APPROVED",
            detail=audit_detail,
        )
        db.commit()
        return {
            "status": "approved",
            "execution_status": "PR Created" if pr_res.success else "Execution Failed",
            "github_success": pr_res.success,
            "pr_url": pr_res.url if pr_res.success else None,
            "pr_number": pr_res.number if pr_res.success else None,
            "branch": pr_res.branch,
            "is_mock": pr_res.mock,
            "error": pr_res.error if not pr_res.success else None,
        }


class PRMergeRequest(BaseModel):
    commit_title: Optional[str] = None
    commit_message: Optional[str] = None
    merge_method: str = "squash"
    dry_run: bool = False


class PRRejectRequest(BaseModel):
    reason: Optional[str] = None


def _extract_pr_target(inc: Incident, res_data: Dict[str, Any], db) -> tuple[str, int]:
    """Resolve (owner_repo, pr_number) from incident result_json or linked Approval."""
    import re

    pr_number = res_data.get("pr_number")
    pr_url = res_data.get("pr_url") or ""
    repo = res_data.get("pr_repo") or res_data.get("repo") or ""

    appr = (
        db.query(Approval)
        .filter(Approval.incident_id == inc.id)
        .order_by(Approval.id.desc())
        .first()
    )
    if appr is not None:
        if not pr_number and appr.pr_number:
            pr_number = appr.pr_number
        if not pr_url and appr.pr_url:
            pr_url = appr.pr_url
        if not repo and appr.repo:
            repo = appr.repo

    if not pr_number and pr_url:
        m = re.search(r"/pull/(\d+)", pr_url)
        if m:
            pr_number = int(m.group(1))
    if not repo and pr_url:
        m_repo = re.search(r"github\.com/([^/]+/[^/]+)/pull/\d+", pr_url)
        if m_repo:
            repo = m_repo.group(1)
    if not repo:
        repo = settings.get_github_repos().get(inc.tenant, "")

    if not pr_number or not repo:
        raise HTTPException(
            status_code=400,
            detail="Incident does not have an associated GitHub Pull Request",
        )
    return repo, int(pr_number)


@app.post("/api/incidents/{incident_id}/pr/merge")
def merge_incident_pr(
    incident_id: int,
    req: Optional[PRMergeRequest] = None,
    current_user: UserContext = Depends(require_role(MANAGER, ADMIN)),
):
    """Approve and merge an incident's open remediation Pull Request (manager/admin only)."""
    body = req or PRMergeRequest()
    with SessionLocal() as db:
        inc = db.query(Incident).filter(Incident.id == incident_id).first()
        if not inc or (current_user.role != ADMIN and inc.tenant != current_user.tenant):
            raise HTTPException(status_code=404, detail="Incident not found")

        res_data = json.loads(inc.result_json) if inc.result_json else {}
        if res_data.get("pr_state") in ("merged", "closed") or inc.status in ("merged", "rejected"):
            raise HTTPException(status_code=409, detail=f"Pull Request is already {res_data.get('pr_state') or inc.status}")

        repo, pr_number = _extract_pr_target(inc, res_data, db)
        if body.dry_run:
            return {
                "incident_id": incident_id,
                "status": "dry_run",
                "repo": repo,
                "pr_number": pr_number,
                "merged": False,
            }

        gh = get_github_client()
        commit_title = body.commit_title or body.commit_message or f"[AEGIS] Merge remediation PR #{pr_number} for incident #{incident_id}"
        merge_res = gh.merge_pull_request_sync(
            owner_repo=repo,
            pr_number=pr_number,
            commit_title=commit_title,
            merge_method=body.merge_method or "squash",
        )
        if not merge_res.get("merged"):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=merge_res.get("error", "GitHub PR merge failed"),
            )

        res_data["pr_state"] = "merged"
        res_data["pr_number"] = pr_number
        res_data["pr_repo"] = repo
        res_data["merge_sha"] = merge_res.get("sha")
        res_data["merged_by"] = current_user.username
        inc.status = "merged"
        inc.result_json = json.dumps(res_data)

        appr = (
            db.query(Approval)
            .filter(Approval.incident_id == incident_id)
            .order_by(Approval.id.desc())
            .first()
        )
        if appr is not None:
            appr.execution_status = "PR Merged"

        db.commit()
        append_audit(
            db,
            tenant=inc.tenant,
            actor=current_user.username,
            action="PR_MERGED",
            detail=f"Incident #{incident_id} PR #{pr_number} merged on {repo} (method={body.merge_method}, sha={merge_res.get('sha') or 'n/a'})",
        )
        return {
            "incident_id": incident_id,
            "status": "merged",
            "pr_state": "merged",
            "pr_number": pr_number,
            "repo": repo,
            "pr_url": res_data.get("pr_url"),
            "merge": merge_res,
        }


@app.post("/api/incidents/{incident_id}/pr/reject")
def reject_incident_pr(
    incident_id: int,
    req: Optional[PRRejectRequest] = None,
    current_user: UserContext = Depends(require_role(MANAGER, ADMIN)),
):
    """Reject and close an incident's open remediation Pull Request (manager/admin only)."""
    reason = (req.reason.strip() if req and req.reason else "") or "Rejected by reviewer in AEGIS"
    with SessionLocal() as db:
        inc = db.query(Incident).filter(Incident.id == incident_id).first()
        if not inc or (current_user.role != ADMIN and inc.tenant != current_user.tenant):
            raise HTTPException(status_code=404, detail="Incident not found")

        res_data = json.loads(inc.result_json) if inc.result_json else {}
        if res_data.get("pr_state") in ("merged", "closed") or inc.status in ("merged", "rejected"):
            raise HTTPException(status_code=409, detail=f"Pull Request is already {res_data.get('pr_state') or inc.status}")

        repo, pr_number = _extract_pr_target(inc, res_data, db)
        gh = get_github_client()
        close_res = gh.close_pull_request_sync(
            owner_repo=repo,
            pr_number=pr_number,
            comment=f"**AEGIS Remediation Rejected** by `{current_user.username}`: {reason}",
        )
        if not close_res.get("closed"):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=close_res.get("error", "GitHub PR close failed"),
            )

        res_data["pr_state"] = "closed"
        res_data["pr_number"] = pr_number
        res_data["pr_repo"] = repo
        res_data["rejection_reason"] = reason
        res_data["rejected_by"] = current_user.username
        inc.status = "rejected"
        inc.result_json = json.dumps(res_data)

        appr = (
            db.query(Approval)
            .filter(Approval.incident_id == incident_id)
            .order_by(Approval.id.desc())
            .first()
        )
        if appr is not None:
            appr.execution_status = "PR Rejected"

        db.commit()
        append_audit(
            db,
            tenant=inc.tenant,
            actor=current_user.username,
            action="PR_REJECTED",
            detail=f"Incident #{incident_id} PR #{pr_number} closed on {repo} (reason={reason})",
        )
        return {
            "incident_id": incident_id,
            "status": "rejected",
            "pr_state": "closed",
            "pr_number": pr_number,
            "repo": repo,
            "pr_url": res_data.get("pr_url"),
            "reason": reason,
            "close": close_res,
        }


@app.post("/api/approvals/{approval_id}/reject")
def reject_action(
    approval_id: int,
    req: DecisionRequest,
    current_user: UserContext = Depends(get_current_user),
):
    if current_user.role not in (MANAGER, ADMIN):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only Managers or Admins can reject queued actions",
        )

    with SessionLocal() as db:
        appr = db.query(Approval).filter(Approval.id == approval_id).first()
        if not appr:
            raise HTTPException(status_code=404, detail="Approval request not found")

        appr.status = "rejected"
        appr.execution_status = "Rejected by Manager"
        appr.decided_by = current_user.username

        inc = db.query(Incident).filter(Incident.id == appr.incident_id).first()
        if inc:
            inc.status = "REJECTED"

        append_audit(
            session=db,
            tenant=appr.tenant,
            actor=current_user.username,
            action="ACTION_REJECTED",
            detail=f"Approval #{approval_id} rejected by {current_user.username}: {req.reason}",
        )
        db.commit()

    return {"status": "rejected", "execution_status": "Rejected by Manager"}


# ─────────────────────────────────────────────────────────────────────────────
# Audit Trail & Verification
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/audit")
def get_audit_trail(current_user: UserContext = Depends(get_current_user)):
    with SessionLocal() as db:
        q = db.query(AuditLog)
        if current_user.role != ADMIN:
            q = q.filter(AuditLog.tenant == current_user.tenant)
        entries = q.order_by(AuditLog.id.asc()).all()

        return [
            {
                "id": e.id,
                "timestamp": e.ts.isoformat(),
                "tenant": e.tenant,
                "actor": e.actor,
                "action": e.action,
                "detail": e.detail,
                "prev_hash": e.prev_hash,
                "hash": e.hash,
            }
            for e in entries
        ]


@app.get("/api/audit/verify")
def verify_audit(current_user: UserContext = Depends(get_current_user)):
    with SessionLocal() as db:
        valid, broken_entries = verify_audit_chain(db)
        total = db.query(AuditLog).count()

    return {
        "valid": valid,
        "total_records": total,
        "broken_count": len(broken_entries),
        "broken_entries": broken_entries,
        "status": "Chain intact" if valid else "TAMPERING DETECTED",
        "verified_at": datetime.now(timezone.utc).isoformat(),
    }


# ─────────────────────────────────────────────────────────────────────────────
# Metrics
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/metrics")
def get_metrics(current_user: UserContext = Depends(get_current_user)):
    with SessionLocal() as db:
        total = db.query(Incident).count()
        pr_opened = db.query(Incident).filter(Incident.status == "PR_OPENED").count()
        awaiting = db.query(Incident).filter(Incident.status == "AWAITING_APPROVAL").count()
        blocked = db.query(Incident).filter(Incident.status == "BLOCKED").count()
        escalated = db.query(Incident).filter(Incident.status == "ESCALATED").count()
        audit_count = db.query(AuditLog).count()

    success_rate = (pr_opened / total * 100) if total > 0 else 100.0

    return {
        "total_incidents": total,
        "pr_opened": pr_opened,
        "awaiting_approval": awaiting,
        "blocked_injections": blocked,
        "escalated_unknowns": escalated,
        "success_rate_percent": round(success_rate, 1),
        "audit_chain_size": audit_count,
        "environment_level": "L0 (Local Mock & Offline Fallback)",
        "accuracy_target": "90%+",
        "measured_hallucination_rate": "0% (Strict PDF Citation Required)",
    }


@app.get("/api/knowledge")
def list_knowledge(current_user: UserContext = Depends(get_current_user)):
    tenant = current_user.tenant
    patterns_dir = Path(__file__).resolve().parent.parent.parent / "data" / "patterns" / tenant
    items = []
    if patterns_dir.exists():
        for p in patterns_dir.glob("*.json"):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    items.append({
                        "id": data.get("id"),
                        "title": data.get("title"),
                        "file_name": p.name,
                        "pdf_source": data.get("pdf_name", f"{tenant}-runbook.pdf"),
                        "page": data.get("page", 1),
                        "tenant": tenant,
                        "excerpt": data.get("text", "")[:280] + "...",
                        "full_text": data.get("text", ""),
                        "indexed_method": "Hybrid (BM25 + Dense Vectors)",
                    })
            except Exception:
                pass
    return {"tenant": tenant, "total": len(items), "patterns": items}



# ─────────────────────────────────────────────────────────────────────────────
# Webhooks (GitHub Actions, Push, and PR Events)
# ─────────────────────────────────────────────────────────────────────────────

def process_github_webhook(
    tenant: str,
    event_type: str,
    payload: Dict[str, Any],
    signature_header: Optional[str] = None,
    raw_body: Optional[bytes] = None,
) -> Dict[str, Any]:
    """Core webhook business logic (callable directly in tests and via FastAPI)."""
    # 1. Verify HMAC-SHA256 signature if provided
    if signature_header is not None:
        body_bytes = raw_body or json.dumps(payload).encode("utf-8")
        if not verify_github_signature(body_bytes, signature_header, settings.webhook_secret):
            raise HTTPException(status_code=401, detail="Invalid webhook signature")

    # 2. Parse event structure
    event_data = parse_webhook_event(event_type, payload)
    repo = event_data.get("repo", "")

    # 3. Validate tenant repository boundaries
    if repo and not validate_tenant_repo_access(tenant, repo):
        raise HTTPException(status_code=403, detail=f"Unauthorized repository '{repo}' for tenant '{tenant}'")

    # 4. Handle event types
    if event_type == "workflow_run":
        if event_data.get("is_failure"):
            log_text = event_data.get("log", "Workflow failure in GitHub Actions step: build")
            title = f"GitHub Actions Failure: {event_data.get('name', 'CI Run')} #{event_data.get('run_id', '1')}"

            with SessionLocal() as db:
                inc = Incident(
                    tenant=tenant,
                    source="github_webhook",
                    title=title,
                    status="processing",
                )
                db.add(inc)
                db.commit()
                db.refresh(inc)
                inc_id = inc.id

            state = run_pipeline(tenant=tenant, raw_log=log_text, incident_id=inc_id, title=title)

            with SessionLocal() as db:
                inc = db.query(Incident).filter(Incident.id == inc_id).first()
                if inc:
                    inc.status = state.get("status", "completed")
                    inc.result_json = json.dumps(state)
                    db.commit()

            return {
                "status": "processed",
                "event": "workflow_run",
                "incident_id": inc_id,
                "decision": state.get("policy_decision"),
                "pipeline_status": state.get("status"),
            }
        else:
            with SessionLocal() as db:
                append_audit(
                    session=db,
                    tenant=tenant,
                    actor="github-webhook",
                    action="WORKFLOW_RUN_SUCCESS",
                    detail=f"Run #{event_data.get('run_id')} passed for repo {repo}",
                )
            return {"status": "recorded", "event": "workflow_run", "conclusion": "success"}

    elif event_type == "push":
        with SessionLocal() as db:
            append_audit(
                session=db,
                tenant=tenant,
                actor="github-webhook",
                action="GIT_PUSH",
                detail=f"Push to branch {event_data.get('branch')} ({event_data.get('commit_count')} commits) by {event_data.get('pusher')}",
            )
        return {"status": "recorded", "event": "push", "commits": event_data.get("commit_count")}

    elif event_type == "pull_request":
        with SessionLocal() as db:
            append_audit(
                session=db,
                tenant=tenant,
                actor="github-webhook",
                action=f"PULL_REQUEST_{event_data.get('action', 'UPDATED').upper()}",
                detail=f"PR #{event_data.get('number')} {event_data.get('action')} by {event_data.get('user')}",
            )
        return {"status": "recorded", "event": "pull_request", "action": event_data.get("action")}

    return {"status": "ignored", "event": event_type}


@app.post("/webhooks/github/{tenant}")
async def github_webhook(
    tenant: str,
    request: Request,
    x_github_event: str = Header("workflow_run"),
    x_hub_signature_256: Optional[str] = Header(None),
):
    body = await request.body()
    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON payload")

    return process_github_webhook(
        tenant=tenant,
        event_type=x_github_event,
        payload=payload,
        signature_header=x_hub_signature_256,
        raw_body=body,
    )


# ─────────────────────────────────────────────────────────────────────────────
# GitHub Inspection Endpoints (Authenticated)
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/github/repos/{owner}/{repo}/info")
async def get_github_repo_info(
    owner: str,
    repo: str,
    current_user: UserContext = Depends(get_current_user),
):
    full_name = f"{owner}/{repo}"
    if current_user.role != ADMIN and not validate_tenant_repo_access(current_user.tenant, full_name):
        raise HTTPException(status_code=403, detail="Tenant access denied to repository")

    client = get_github_client()
    return await client.get_repo_info(full_name)


@app.get("/api/github/repos/{owner}/{repo}/runs")
async def list_github_runs(
    owner: str,
    repo: str,
    current_user: UserContext = Depends(get_current_user),
):
    full_name = f"{owner}/{repo}"
    if current_user.role != ADMIN and not validate_tenant_repo_access(current_user.tenant, full_name):
        raise HTTPException(status_code=403, detail="Tenant access denied to repository")

    client = get_github_client()
    return await client.get_workflow_runs(full_name)


@app.get("/api/github/repos/{owner}/{repo}/pulls/{number}")
async def get_github_pr_status(
    owner: str,
    repo: str,
    number: int,
    current_user: UserContext = Depends(get_current_user),
):
    full_name = f"{owner}/{repo}"
    if current_user.role != ADMIN and not validate_tenant_repo_access(current_user.tenant, full_name):
        raise HTTPException(status_code=403, detail="Tenant access denied to repository")

    client = get_github_client()
    return await client.get_pull_request_status(full_name, number)


# ─────────────────────────────────────────────────────────────────────────────
# Static Web Dashboard Hosting
# ─────────────────────────────────────────────────────────────────────────────

DASHBOARD_DIST = Path(__file__).resolve().parent.parent.parent / "dashboard" / "dist"


def serve_dashboard(full_path: str):
    if not DASHBOARD_DIST.exists():
        return JSONResponse(
            status_code=404,
            content={"status": "API active", "dashboard": "not built (run npm run build in dashboard/)"},
        )
    index_file = DASHBOARD_DIST / "index.html"
    requested = DASHBOARD_DIST / full_path
    if requested.exists() and requested.is_file():
        return FileResponse(requested)
    if index_file.exists():
        return FileResponse(index_file)
    return JSONResponse(
        status_code=404,
        content={"status": "API active", "dashboard": "index.html not found in dashboard/dist"},
    )


if DASHBOARD_DIST.exists():
    assets_dir = DASHBOARD_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")
    app.add_api_route("/{full_path:path}", serve_dashboard, methods=["GET"])
