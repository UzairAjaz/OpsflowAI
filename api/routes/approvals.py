from __future__ import annotations

import hashlib
import html
import json
import time
from typing import Any
from urllib.parse import parse_qs

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from api.auth import Principal, ensure_incident_tenant, get_principal, require_role
from api.schemas.approvals import ApprovalQueueItem, ApprovalQueueResponse
from api.security import verify_slack_signature
from api.services.incidents import occurrence_subquery
from api.services.tenancy import tenant_scope
from app.approval_service import is_pending, resume_incident
from app.approval_store import consume_approval_token, is_approval_token_used
from app.approval_tokens import verify_approval_token
from app.config import settings
from db.models import AuditLog, Incident, Tenant
from db.session import SessionLocal
from db.tenant_context import set_tenant_context

router = APIRouter(prefix="/api/v1/approvals", tags=["approvals"])

PENDING_APPROVAL_STATUSES = {"pending", "awaiting_approval", "awaiting_review"}
SLACK_TENANT_BLOCK_PREFIX = "opsflow-tenant:"


class ApprovalDecision(BaseModel):
    approved: bool
    approver: str = "api"
    reason: str | None = Field(default=None, max_length=1000)


def _clean_reason(value: Any) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        value = str(value)
    return value.strip()[:1000]


def _html_page(
    *,
    title: str,
    heading: str,
    message: str,
    tone: str = "success",
    details: dict | None = None,
    extra_html: str = "",
    status_code: int | None = None,
) -> HTMLResponse:
    color = "#166534" if tone == "success" else "#991b1b"
    background = "#f0fdf4" if tone == "success" else "#fef2f2"
    rows = ""
    if details:
        rows = "".join(
            f"<div class='row'><span>{html.escape(str(key))}</span>"
            f"<strong>{html.escape(str(value))}</strong></div>"
            for key, value in details.items()
        )

    body = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(title)}</title>
  <style>
    body {{
      margin: 0;
      min-height: 100vh;
      display: grid;
      place-items: center;
      background: #f8fafc;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      color: #0f172a;
    }}
    .card {{
      width: min(560px, calc(100% - 32px));
      background: white;
      border: 1px solid #e2e8f0;
      border-radius: 16px;
      box-shadow: 0 20px 45px rgba(15, 23, 42, 0.08);
      overflow: hidden;
    }}
    .banner {{
      padding: 28px 32px;
      background: {background};
      border-bottom: 1px solid #e2e8f0;
    }}
    .banner h1 {{ margin: 0; color: {color}; font-size: 24px; }}
    .content {{ padding: 28px 32px; }}
    p {{ line-height: 1.6; margin: 0 0 18px; }}
    .row {{
      display: flex;
      justify-content: space-between;
      gap: 20px;
      padding: 11px 0;
      border-top: 1px solid #f1f5f9;
      font-size: 14px;
    }}
    .row span {{ color: #64748b; }}
    .row strong {{ text-align: right; }}
    .footer {{ margin-top: 24px; color: #94a3b8; font-size: 12px; }}
    .decision-form {{ margin-top: 20px; padding-top: 18px; border-top: 1px solid #e2e8f0; }}
    .field {{ margin-bottom: 14px; }}
    .field label {{ display: block; margin-bottom: 6px; font-size: 13px; font-weight: 600; }}
    .field textarea {{
      width: 100%; box-sizing: border-box; resize: vertical; min-height: 74px;
      border: 1px solid #cbd5e1; border-radius: 10px; padding: 10px 12px;
      font: inherit; font-size: 14px; color: #0f172a;
    }}
    .hint {{ margin: 0 0 16px; color: #64748b; font-size: 12px; }}
    .actions {{ display: flex; gap: 12px; flex-wrap: wrap; }}
    .btn {{
      border: 0; border-radius: 10px; padding: 11px 20px; font: inherit;
      font-size: 14px; font-weight: 600; cursor: pointer;
    }}
    .btn.approve {{ background: #16a34a; color: white; }}
    .btn.reject {{ background: #dc2626; color: white; }}
  </style>
</head>
<body>
  <main class="card">
    <section class="banner"><h1>{html.escape(heading)}</h1></section>
    <section class="content">
      <p>{html.escape(message)}</p>
      {rows}
      {extra_html}
      <div class="footer">OpsFlow AI · Human-in-the-loop approval</div>
    </section>
  </main>
</body>
</html>"""
    if status_code is None:
        status_code = 200 if tone == "success" else 400
    return HTMLResponse(content=body, status_code=status_code)


def _error_page(message: str, status_code: int = 400) -> HTMLResponse:
    return _html_page(
        title="OpsFlow approval error",
        heading="Approval could not be completed",
        message=message,
        tone="error",
        status_code=status_code,
    )


def _confirmation_page(
    token: str,
    incident: Incident,
    token_decision: str,
) -> HTMLResponse:
    details: dict[str, Any] = {
        "Incident": incident.thread_id,
        "Workspace": incident.tenant_id,
        "Service": incident.service,
        "Error": (
            f"{incident.error_class or 'Unknown'}: {incident.error_message or ''}"
        ).strip(": "),
        "Severity": incident.severity,
        "Status": incident.status,
        "Environment": incident.environment or "—",
        "Requested action": token_decision.capitalize(),
    }
    if incident.file_path:
        location = incident.file_path
        if incident.line_number:
            location = f"{location}:{incident.line_number}"
        details["Location"] = location
    if incident.resolved_target_branch:
        details["Target branch"] = incident.resolved_target_branch
    if incident.pr_number:
        details["Draft PR"] = f"#{incident.pr_number}"

    form_html = f"""
      <form method="post" action="/api/v1/approvals/email" class="decision-form">
        <input type="hidden" name="token" value="{html.escape(token, quote=True)}" />
        <div class="field">
          <label for="approval-reason">Reason (optional)</label>
          <textarea id="approval-reason" name="reason" maxlength="1000" rows="3" placeholder="Add a short note for the audit trail"></textarea>
        </div>
        <p class="hint">This approval link can be used only once. Submitting records your decision in the audit log.</p>
        <div class="actions">
          <button type="submit" name="decision" value="approve" class="btn approve">Approve</button>
          <button type="submit" name="decision" value="reject" class="btn reject">Reject</button>
        </div>
      </form>
    """
    return _html_page(
        title="OpsFlow approval confirmation",
        heading="Review approval decision",
        message=(
            "Review the incident details below and choose Approve or Reject. "
            "No action has been recorded yet."
        ),
        tone="success",
        details=details,
        extra_html=form_html,
        status_code=200,
    )


def _decode_email_token(token: str) -> dict | None:
    try:
        payload = jwt.decode(
            token,
            settings.approval_token_secret,
            algorithms=["HS256"],
        )
        expiry = payload.get("e") or payload.get("exp")
        if expiry is not None and int(expiry) < int(time.time()):
            return None
        return payload
    except (jwt.PyJWTError, TypeError, ValueError):
        pass

    return verify_approval_token(token)


def _claims(payload: dict) -> tuple[str, str, str | None, str] | None:
    thread_id = str(
        payload.get("t")
        or payload.get("thread_id")
        or payload.get("incident_id")
        or ""
    ).strip()
    decision = str(payload.get("d") or payload.get("decision") or "").strip().lower()
    tenant_id = payload.get("tenant") or payload.get("tenant_id")
    tenant_id = str(tenant_id).strip() if tenant_id else None

    if not thread_id or decision not in {"approve", "reject"}:
        return None

    token_id = str(payload.get("jti") or "").strip()
    if not token_id:
        token_id = hashlib.sha256(
            json.dumps(payload, sort_keys=True).encode("utf-8")
        ).hexdigest()[:40]

    return thread_id, decision, tenant_id, token_id


def _get_incident(thread_id: str) -> Incident | None:
    with SessionLocal() as session:
        return session.execute(
            select(Incident).where(Incident.thread_id == thread_id)
        ).scalar_one_or_none()


def _load_email_context(
    token: str,
) -> tuple[tuple[str, str, str, str, Incident] | None, HTMLResponse | None]:
    payload = _decode_email_token(token)
    if not payload:
        return None, _error_page("This approval link is invalid or has expired.", 400)

    claims = _claims(payload)
    if claims is None:
        return None, _error_page(
            "This approval link is missing required claims.", 400
        )

    thread_id, token_decision, claim_tenant_id, token_id = claims

    # Email links are unauthenticated. Scope the DB session to the signed
    # tenant claim before looking up the incident.
    set_tenant_context(claim_tenant_id, platform_admin=claim_tenant_id is None)
    incident = _get_incident(thread_id)
    if incident is None:
        return None, _error_page(
            "The incident for this approval link was not found.", 404
        )

    if claim_tenant_id and incident.tenant_id != claim_tenant_id:
        return None, _error_page(
            "This approval link does not belong to this tenant.", 404
        )

    # Always bind follow-up reads/writes to the incident's real tenant.
    set_tenant_context(incident.tenant_id)
    return (thread_id, token_decision, incident.tenant_id, token_id, incident), None


def _decision_from_payload(payload: dict[str, Any], default: str) -> str | None:
    raw: Any = None
    for key in ("decision", "action"):
        value = payload.get(key)
        if value is not None and value != "":
            raw = value
            break
    if raw is None and "approved" in payload:
        raw = payload.get("approved")
    if raw is None:
        return default if default in {"approve", "reject"} else None
    if isinstance(raw, bool):
        return "approve" if raw else "reject"
    value = str(raw).strip().lower()
    if value in {"approve", "approved", "yes", "true"}:
        return "approve"
    if value in {"reject", "rejected", "no", "false"}:
        return "reject"
    return None


def _parse_email_payload(body: bytes, content_type: str) -> dict[str, Any]:
    if not body:
        return {}
    text = body.decode("utf-8", errors="replace")
    if "application/json" in (content_type or "") or text.lstrip().startswith("{"):
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    try:
        form = parse_qs(text, keep_blank_values=True)
    except Exception:
        return {}
    return {key: values[-1] for key, values in form.items() if values}


def _mark_decision_direct(
    thread_id: str,
    *,
    approved: bool,
    approver: str,
    source: str,
    reason: str | None = None,
    tenant_id: str | None = None,
) -> str | None:
    with SessionLocal() as session:
        incident = session.execute(
            select(Incident)
            .where(Incident.thread_id == thread_id)
            .with_for_update()
        ).scalar_one_or_none()
        if incident is None:
            return None
        if tenant_id and incident.tenant_id != tenant_id:
            return None
        if incident.status not in PENDING_APPROVAL_STATUSES:
            return None

        incident.status = "approved" if approved else "rejected"
        if session.get(Tenant, incident.tenant_id) is not None:
            session.add(
                AuditLog(
                    tenant_id=incident.tenant_id,
                    incident_id=incident.incident_id,
                    action="approval.approve" if approved else "approval.reject",
                    actor=approver,
                    details={
                        "thread_id": thread_id,
                        "approved": approved,
                        "approver": approver,
                        "source": source,
                        "reason": _clean_reason(reason),
                    },
                )
            )
        session.commit()
        return incident.status


@router.get("/email", response_class=HTMLResponse)
def email_decision(token: str) -> HTMLResponse:
    """Render an email approval confirmation page without mutating state."""
    context, error = _load_email_context(token)
    if error is not None:
        return error
    assert context is not None
    thread_id, token_decision, tenant_id, token_id, incident = context
    _ = thread_id, tenant_id

    if is_approval_token_used(token_id):
        return _error_page("This approval link has already been used.", 409)
    if incident.status not in PENDING_APPROVAL_STATUSES:
        return _error_page(
            "This approval request is no longer active. "
            f"The incident status is now '{incident.status}'.",
            409,
        )
    return _confirmation_page(token, incident, token_decision)


@router.post("/email", response_class=HTMLResponse)
async def email_decision_submit(
    request: Request,
    token: str | None = None,
) -> HTMLResponse:
    """Apply an email approval decision from a confirmation-page POST."""
    body = await request.body()
    payload = _parse_email_payload(body, request.headers.get("content-type", ""))
    raw_token = str(payload.get("token") or token or "").strip()
    if not raw_token:
        return _error_page("This approval link is missing a token.", 400)

    context, error = _load_email_context(raw_token)
    if error is not None:
        return error
    assert context is not None
    thread_id, token_decision, tenant_id, token_id, incident = context

    if is_approval_token_used(token_id):
        return _error_page("This approval link has already been used.", 409)
    if incident.status not in PENDING_APPROVAL_STATUSES:
        return _error_page(
            "This approval request is no longer active. "
            f"The incident status is now '{incident.status}'.",
            409,
        )

    decision = _decision_from_payload(payload, token_decision)
    if decision is None:
        return _error_page("Choose Approve or Reject to continue.", 400)
    approved = decision == "approve"
    reason = _clean_reason(payload.get("reason"))
    approver = "email"

    used = consume_approval_token(
        token_id=token_id,
        thread_id=thread_id,
        tenant_id=tenant_id,
        decision=decision,
        used_by=approver,
    )
    if not used:
        return _error_page("This approval link has already been used.", 409)

    try:
        pending = is_pending(thread_id=thread_id)
    except Exception:
        pending = False

    incident_status: str | None = None
    if pending:
        try:
            result = resume_incident(
                thread_id=thread_id,
                approved=approved,
                approver=approver,
                source="email",
                reason=reason,
            )
        except Exception:
            return _error_page(
                "The approval was recorded, but the workflow could not be resumed.",
                500,
            )
        if result.get("status") == "resumed":
            incident_status = "approved" if approved else "rejected"
        elif result.get("status") == "no_pending":
            incident_status = _mark_decision_direct(
                thread_id,
                approved=approved,
                approver=approver,
                source="email",
                reason=reason,
                tenant_id=tenant_id,
            )
    else:
        incident_status = _mark_decision_direct(
            thread_id,
            approved=approved,
            approver=approver,
            source="email",
            reason=reason,
            tenant_id=tenant_id,
        )

    if incident_status is None:
        return _error_page(
            "This approval request is no longer active. "
            "The incident may already have been decided.",
            409,
        )

    details: dict[str, Any] = {
        "Incident": thread_id,
        "Tenant": incident.tenant_id,
        "Decision": "Approved" if approved else "Rejected",
        "Actor": approver,
        "Source": "Email",
    }
    if reason:
        details["Reason"] = reason
    return _html_page(
        title="OpsFlow approval recorded",
        heading="Remediation approved" if approved else "Remediation rejected",
        message=(
            "Your decision has been recorded successfully. "
            "You can close this window."
        ),
        details=details,
    )


def _slack_tenant_block_id(tenant_id: str | None) -> str:
    return f"{SLACK_TENANT_BLOCK_PREFIX}{tenant_id or 'unknown'}"


def _slack_payload_fields(
    payload: dict[str, Any], action: dict[str, Any]
) -> tuple[str | None, str | None]:
    thread_id: str | None = None
    tenant_id: str | None = None

    value = action.get("value")
    if isinstance(value, str):
        text = value.strip()
        if text.startswith("{"):
            try:
                encoded = json.loads(text)
            except json.JSONDecodeError:
                encoded = None
            if isinstance(encoded, dict):
                raw_thread = encoded.get("thread_id") or encoded.get("thread")
                raw_tenant = encoded.get("tenant_id") or encoded.get("tenant")
                if isinstance(raw_thread, str) and raw_thread.strip():
                    thread_id = raw_thread.strip()
                if isinstance(raw_tenant, str) and raw_tenant.strip():
                    tenant_id = raw_tenant.strip()
        elif text:
            thread_id = text

    if not tenant_id:
        raw = payload.get("tenant_id") or action.get("tenant_id")
        if isinstance(raw, str) and raw.strip():
            tenant_id = raw.strip()

    if not tenant_id:
        candidates: list[Any] = [action.get("block_id")]
        message = payload.get("message")
        if isinstance(message, dict):
            for block in message.get("blocks") or []:
                if isinstance(block, dict) and block.get("type") == "actions":
                    candidates.append(block.get("block_id"))
        for candidate in candidates:
            if isinstance(candidate, str) and candidate.startswith(
                SLACK_TENANT_BLOCK_PREFIX
            ):
                parsed = candidate[len(SLACK_TENANT_BLOCK_PREFIX) :].strip()
                if parsed and parsed != "unknown":
                    tenant_id = parsed
                    break

    return thread_id, tenant_id


@router.post("/slack/interactions")
async def slack_interactions(request: Request) -> dict:
    body = await request.body()
    if not settings.slack_signing_secret:
        raise HTTPException(
            status_code=401, detail="slack signing secret is not configured"
        )
    if not verify_slack_signature(
        settings.slack_signing_secret,
        request.headers.get("X-Slack-Request-Timestamp"),
        body,
        request.headers.get("X-Slack-Signature"),
    ):
        raise HTTPException(status_code=401, detail="invalid or expired slack signature")

    try:
        text = body.decode("utf-8")
        if text.lstrip().startswith("{"):
            payload = json.loads(text)
        else:
            form = parse_qs(text)
            payload = json.loads(form.get("payload", ["{}"])[0])
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(status_code=400, detail="invalid slack payload")
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="invalid slack payload")

    actions = payload.get("actions") or []
    if not isinstance(actions, list) or not actions or not isinstance(actions[0], dict):
        raise HTTPException(status_code=400, detail="no action in payload")

    action = actions[0]
    action_id = str(action.get("action_id") or "").strip().lower()
    if action_id not in {"approve", "reject"}:
        raise HTTPException(status_code=400, detail="unsupported slack action")
    approved = action_id == "approve"

    thread_id, tenant_id = _slack_payload_fields(payload, action)
    if not thread_id:
        raise HTTPException(status_code=400, detail="missing thread id")
    if not tenant_id:
        raise HTTPException(
            status_code=403, detail="missing verified tenant context"
        )

    with SessionLocal() as session:
        tenant = session.get(Tenant, tenant_id)
        if tenant is None or tenant.status != "active":
            raise HTTPException(status_code=403, detail="workspace is not active")

    set_tenant_context(tenant_id)
    with SessionLocal() as session:
        incident = session.execute(
            select(Incident).where(
                Incident.thread_id == thread_id,
                Incident.tenant_id == tenant_id,
            )
        ).scalar_one_or_none()
    if incident is None:
        raise HTTPException(status_code=404, detail="incident not found")
    if incident.status not in PENDING_APPROVAL_STATUSES:
        raise HTTPException(
            status_code=409,
            detail=(
                "incident is no longer awaiting approval "
                f"(status: {incident.status})"
            ),
        )

    reason = _clean_reason(action.get("reason") or payload.get("reason"))
    user = payload.get("user") if isinstance(payload.get("user"), dict) else {}
    approver = str(user.get("name") or user.get("username") or "slack")

    try:
        pending = await run_in_threadpool(is_pending, thread_id=thread_id)
    except Exception:
        pending = False

    if pending:
        try:
            result = await run_in_threadpool(
                resume_incident,
                thread_id=thread_id,
                approved=approved,
                approver=approver,
                source="slack",
                reason=reason,
            )
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="could not apply slack approval"
            ) from exc
        if result.get("status") == "resumed":
            return result

    incident_status = await run_in_threadpool(
        _mark_decision_direct,
        thread_id,
        approved=approved,
        approver=approver,
        source="slack",
        reason=reason,
        tenant_id=tenant_id,
    )
    if incident_status is None:
        raise HTTPException(
            status_code=409, detail="incident is no longer awaiting approval"
        )
    return {
        "status": "resumed",
        "thread_id": thread_id,
        "approved": approved,
        "approver": approver,
        "source": "slack",
        "reason": reason,
        "graph_status": None,
        "incident_status": incident_status,
    }


@router.get("/me")
async def me(principal: Principal = Depends(get_principal)) -> dict:
    require_role(principal, "viewer", "responder", "approver", "admin")
    return principal.model_dump()


@router.get("/pending", response_model=ApprovalQueueResponse)
def pending_approvals(
    principal: Principal = Depends(get_principal),
) -> ApprovalQueueResponse:
    require_role(principal, "viewer", "responder", "approver", "admin")
    occurrences = occurrence_subquery()
    with SessionLocal() as session:
        statement = (
            select(Incident, occurrences.c.occurrences)
            .outerjoin(
                occurrences,
                occurrences.c.incident_id == Incident.incident_id,
            )
            .where(
                Incident.status.in_(["awaiting_approval", "awaiting_review"])
            )
            .order_by(Incident.created_at.asc())
            .limit(100)
        )
        scope = tenant_scope(principal)
        if scope:
            statement = statement.where(Incident.tenant_id == scope)
        rows = session.execute(statement).all()

    items = [
        ApprovalQueueItem(
            thread_id=incident.thread_id,
            approval_type=(
                "remediation"
                if incident.status == "awaiting_approval"
                else "draft_pr"
            ),
            tenant_id=incident.tenant_id,
            service=incident.service,
            error_class=incident.error_class,
            error_message=incident.error_message,
            severity=incident.severity,
            status=incident.status,
            created_at=incident.created_at,
            approval_requested_at=incident.approval_requested_at,
            pr_number=incident.pr_number,
            pr_url=incident.pr_url,
            ci_status=incident.ci_status,
            fix_status=incident.fix_status,
            occurrences=max(1, int(count or 1)),
        )
        for incident, count in rows
    ]
    return ApprovalQueueResponse(items=items, total=len(items))


@router.get("/{thread_id}")
async def pending(
    thread_id: str,
    principal: Principal = Depends(get_principal),
) -> dict:
    require_role(principal, "viewer", "responder", "approver", "admin")
    ensure_incident_tenant(thread_id, principal.tenant_id)
    return {
        "thread_id": thread_id,
        "pending": await run_in_threadpool(is_pending, thread_id=thread_id),
    }


@router.post("/{thread_id}")
async def decide(
    thread_id: str,
    body: ApprovalDecision,
    principal: Principal = Depends(get_principal),
) -> dict:
    require_role(principal, "approver", "admin")
    ensure_incident_tenant(thread_id, principal.tenant_id)
    approver = (body.approver or principal.subject or "api").strip()
    result = await run_in_threadpool(
        resume_incident,
        thread_id=thread_id,
        approved=body.approved,
        approver=approver,
        source="web",
        reason=_clean_reason(body.reason),
    )
    if result["status"] == "no_pending":
        raise HTTPException(status_code=409, detail="no pending approval")
    return result
