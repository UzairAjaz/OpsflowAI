from __future__ import annotations

import hashlib
import hmac
import json
import time
import uuid
from urllib.parse import urlencode

from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

from api.auth import create_access_token
from api.main import app
from api.security import verify_slack_signature
from app.approval_service import resume_incident
from app.approval_tokens import sign_approval_token, verify_approval_token
from app.config import settings
from db.models import (
    ApprovalTokenUse,
    AuditLog,
    Incident,
    Membership,
    Tenant,
    User,
)
from db.session import SessionLocal


def _slack_headers(secret: str, body: bytes, timestamp: int | None = None) -> dict[str, str]:
    ts = str(int(time.time()) if timestamp is None else timestamp)
    base = b"v0:" + ts.encode() + b":" + body
    signature = "v0=" + hmac.new(secret.encode(), base, hashlib.sha256).hexdigest()
    return {
        "Content-Type": "application/x-www-form-urlencoded",
        "X-Slack-Request-Timestamp": ts,
        "X-Slack-Signature": signature,
    }


def _slack_body(payload: dict) -> bytes:
    return urlencode({"payload": json.dumps(payload)}).encode("utf-8")


class _FakeGraph:
    class _Snapshot:
        next = ("approval",)

    def get_state(self, config):  # noqa: ANN001
        return self._Snapshot()

    def invoke(self, command, config):  # noqa: ANN001
        return {"status": "approved"}


def _cleanup(tenant_id: str) -> None:
    with SessionLocal() as session:
        session.execute(
            delete(ApprovalTokenUse).where(ApprovalTokenUse.tenant_id == tenant_id)
        )
        session.execute(delete(AuditLog).where(AuditLog.tenant_id == tenant_id))
        session.execute(delete(Incident).where(Incident.tenant_id == tenant_id))
        session.execute(
            delete(Membership).where(Membership.tenant_id == tenant_id)
        )
        session.execute(delete(User).where(User.tenant_id == tenant_id))
        session.execute(delete(Tenant).where(Tenant.tenant_id == tenant_id))
        session.commit()


def main() -> None:
    suffix = uuid.uuid4().hex[:8]
    tenant_id = f"approval-sec-{suffix}"
    old_dev_mode = settings.auth_dev_mode
    old_slack_secret = settings.slack_signing_secret
    settings.auth_dev_mode = False
    client = TestClient(app, raise_server_exceptions=False)
    thread_ids: list[str] = []

    web_user_id = uuid.uuid4()
    with SessionLocal() as session:
        session.add(
            Tenant(
                tenant_id=tenant_id,
                name=f"Approval Security {suffix}",
                slug=tenant_id,
                status="active",
            )
        )
        session.flush()
        session.add(
            User(
                user_id=web_user_id,
                tenant_id=tenant_id,
                email=f"web-approver-{suffix}@example.com",
                display_name="Web Approver",
                role="approver",
                is_active=True,
            )
        )
        session.flush()
        session.add(
            Membership(
                membership_id=uuid.uuid4(),
                user_id=web_user_id,
                tenant_id=tenant_id,
                role="approver",
                status="active",
            )
        )
        session.commit()

    def add_incident(status: str, *, service: str = "approval-api") -> str:
        thread_id = f"inc-as-{uuid.uuid4().hex[:8]}"
        thread_ids.append(thread_id)
        with SessionLocal() as session:
            session.add(
                Incident(
                    thread_id=thread_id,
                    source="cloudwatch",
                    service=service,
                    tenant_id=tenant_id,
                    error_class="RuntimeError",
                    error_message="simulated approval test incident",
                    severity="high",
                    status=status,
                    environment="production",
                    analysis_only=False,
                )
            )
            session.commit()
        return thread_id

    def incident_status(thread_id: str) -> str:
        with SessionLocal() as session:
            row = session.execute(
                select(Incident).where(Incident.thread_id == thread_id)
            ).scalar_one()
            return row.status

    def approval_audits(thread_id: str) -> list[AuditLog]:
        with SessionLocal() as session:
            return session.execute(
                select(AuditLog)
                .join(Incident, Incident.incident_id == AuditLog.incident_id)
                .where(Incident.thread_id == thread_id)
                .order_by(AuditLog.created_at.asc())
            ).scalars().all()

    try:
        # --- Slack signature helper: fail closed + timestamp freshness ----
        body = b"payload=%7B%7D"
        assert verify_slack_signature("", str(int(time.time())), body, "v0=abc") is False
        secret = "slack-test-secret-" + suffix
        current_ts = int(time.time())
        valid_headers = _slack_headers(secret, body, current_ts)
        assert verify_slack_signature(
            secret,
            valid_headers["X-Slack-Request-Timestamp"],
            body,
            valid_headers["X-Slack-Signature"],
        )
        old_ts = current_ts - 301
        old_headers = _slack_headers(secret, body, old_ts)
        assert not verify_slack_signature(
            secret,
            old_headers["X-Slack-Request-Timestamp"],
            body,
            old_headers["X-Slack-Signature"],
        )
        assert not verify_slack_signature(secret, "not-a-timestamp", body, "v0=abc")
        assert not verify_slack_signature(secret, str(current_ts), body, None)

        # --- Email GET renders confirmation only, POST mutates ------------
        approval_thread = add_incident("awaiting_approval")
        approve_token = sign_approval_token(
            approval_thread, "approve", tenant_id=tenant_id
        )
        token_payload = verify_approval_token(approve_token)
        assert token_payload is not None
        token_id = str(token_payload["jti"])

        get_page = client.get(
            "/api/v1/approvals/email", params={"token": approve_token}
        )
        assert get_page.status_code == 200, get_page.text
        html = get_page.text
        assert "<form" in html and 'method="post"' in html
        assert 'value="approve"' in html and 'value="reject"' in html
        assert "Approve" in html and "Reject" in html
        assert approval_thread in html
        assert incident_status(approval_thread) == "awaiting_approval"
        with SessionLocal() as session:
            assert session.get(ApprovalTokenUse, token_id) is None
            assert not approval_audits(approval_thread)

        post = client.post(
            "/api/v1/approvals/email",
            data={
                "token": approve_token,
                "decision": "approve",
                "reason": "Verified fix and tests",
            },
        )
        assert post.status_code == 200, post.text
        assert "Remediation approved" in post.text
        assert incident_status(approval_thread) == "approved"
        audits = approval_audits(approval_thread)
        assert len(audits) == 1
        assert audits[0].action == "approval.approve"
        assert audits[0].actor == "email"
        assert audits[0].details["source"] == "email"
        assert audits[0].details["reason"] == "Verified fix and tests"

        # One-time token: GET and POST replay must fail without new mutations.
        replay_get = client.get(
            "/api/v1/approvals/email", params={"token": approve_token}
        )
        assert replay_get.status_code == 409, replay_get.text
        replay_post = client.post(
            "/api/v1/approvals/email",
            data={"token": approve_token, "decision": "approve"},
        )
        assert replay_post.status_code == 409, replay_post.text
        assert incident_status(approval_thread) == "approved"
        assert len(approval_audits(approval_thread)) == 1

        # --- Email rejects resolved incidents before consuming token ------
        resolved_thread = add_incident("resolved")
        resolved_token = sign_approval_token(
            resolved_thread, "approve", tenant_id=tenant_id
        )
        resolved_payload = verify_approval_token(resolved_token)
        assert resolved_payload is not None
        resolved_token_id = str(resolved_payload["jti"])
        resolved_get = client.get(
            "/api/v1/approvals/email", params={"token": resolved_token}
        )
        assert resolved_get.status_code == 409, resolved_get.text
        resolved_post = client.post(
            "/api/v1/approvals/email",
            data={"token": resolved_token, "decision": "approve"},
        )
        assert resolved_post.status_code == 409, resolved_post.text
        assert incident_status(resolved_thread) == "resolved"
        with SessionLocal() as session:
            assert session.get(ApprovalTokenUse, resolved_token_id) is None
        assert not approval_audits(resolved_thread)

        # --- JSON POST, awaiting_review allowed, reason recorded ----------
        review_thread = add_incident("awaiting_review")
        reject_token = sign_approval_token(
            review_thread, "reject", tenant_id=tenant_id
        )
        review_post = client.post(
            "/api/v1/approvals/email",
            json={
                "token": reject_token,
                "decision": "reject",
                "reason": "Too risky for production",
            },
        )
        assert review_post.status_code == 200, review_post.text
        assert "Remediation rejected" in review_post.text
        assert incident_status(review_thread) == "rejected"
        review_audits = approval_audits(review_thread)
        assert len(review_audits) == 1
        assert review_audits[0].action == "approval.reject"
        assert review_audits[0].details["source"] == "email"
        assert review_audits[0].details["reason"] == "Too risky for production"

        # --- POST without explicit decision uses token's signed decision --
        pending_thread = add_incident("pending")
        pending_token = sign_approval_token(
            pending_thread, "reject", tenant_id=tenant_id
        )
        pending_post = client.post(
            "/api/v1/approvals/email",
            data={"token": pending_token},
        )
        assert pending_post.status_code == 200, pending_post.text
        assert incident_status(pending_thread) == "rejected"
        pending_audits = approval_audits(pending_thread)
        assert pending_audits[0].details["source"] == "email"
        assert pending_audits[0].details["reason"] == ""

        # --- Email token bound to a different tenant is rejected ----------
        foreign_thread = add_incident("awaiting_approval")
        foreign_token = sign_approval_token(
            foreign_thread, "approve", tenant_id=f"other-{suffix}"
        )
        foreign_get = client.get(
            "/api/v1/approvals/email", params={"token": foreign_token}
        )
        assert foreign_get.status_code == 404, foreign_get.text
        foreign_post = client.post(
            "/api/v1/approvals/email",
            data={"token": foreign_token, "decision": "approve"},
        )
        assert foreign_post.status_code == 404, foreign_post.text
        assert incident_status(foreign_thread) == "awaiting_approval"

        # --- Slack fails closed without secret ----------------------------
        slack_thread = add_incident("awaiting_approval")
        slack_payload = {
            "tenant_id": tenant_id,
            "user": {"name": "Slack Reviewer"},
            "actions": [
                {
                    "action_id": "approve",
                    "value": slack_thread,
                    "reason": "Approved in Slack",
                }
            ],
        }
        slack_body = _slack_body(slack_payload)
        settings.slack_signing_secret = ""
        no_secret = client.post(
            "/api/v1/approvals/slack/interactions",
            content=slack_body,
            headers=_slack_headers(secret, slack_body),
        )
        assert no_secret.status_code in {401, 403}, no_secret.text
        assert incident_status(slack_thread) == "awaiting_approval"

        settings.slack_signing_secret = secret
        stale = client.post(
            "/api/v1/approvals/slack/interactions",
            content=slack_body,
            headers=_slack_headers(secret, slack_body, int(time.time()) - 301),
        )
        assert stale.status_code in {401, 403}, stale.text
        assert incident_status(slack_thread) == "awaiting_approval"

        bad_sig = client.post(
            "/api/v1/approvals/slack/interactions",
            content=slack_body,
            headers=_slack_headers("wrong-secret", slack_body),
        )
        assert bad_sig.status_code in {401, 403}, bad_sig.text
        assert incident_status(slack_thread) == "awaiting_approval"

        # --- Slack requires a verified tenant binding ---------------------
        no_tenant_payload = {**slack_payload, "tenant_id": None}
        no_tenant_body = _slack_body(no_tenant_payload)
        missing_tenant = client.post(
            "/api/v1/approvals/slack/interactions",
            content=no_tenant_body,
            headers=_slack_headers(secret, no_tenant_body),
        )
        assert missing_tenant.status_code in {400, 403}, missing_tenant.text
        assert incident_status(slack_thread) == "awaiting_approval"

        wrong_tenant_payload = {**slack_payload, "tenant_id": f"other-{suffix}"}
        wrong_tenant_body = _slack_body(wrong_tenant_payload)
        wrong_tenant = client.post(
            "/api/v1/approvals/slack/interactions",
            content=wrong_tenant_body,
            headers=_slack_headers(secret, wrong_tenant_body),
        )
        assert wrong_tenant.status_code in {403, 404}, wrong_tenant.text
        assert incident_status(slack_thread) == "awaiting_approval"

        # --- Valid signed Slack approval mutates + logs source/reason -----
        slack_body = _slack_body(slack_payload)
        slack_ok = client.post(
            "/api/v1/approvals/slack/interactions",
            content=slack_body,
            headers=_slack_headers(secret, slack_body),
        )
        assert slack_ok.status_code == 200, slack_ok.text
        assert incident_status(slack_thread) == "approved"
        slack_audits = approval_audits(slack_thread)
        assert len(slack_audits) == 1
        assert slack_audits[0].action == "approval.approve"
        assert slack_audits[0].actor == "Slack Reviewer"
        assert slack_audits[0].details["source"] == "slack"
        assert slack_audits[0].details["reason"] == "Approved in Slack"

        # --- Slack block_id tenant binding + reject action + unknown action
        block_thread = add_incident("awaiting_approval")
        block_body = _slack_body(
            {
                "user": {"name": "Slack Reviewer"},
                "actions": [
                    {
                        "action_id": "reject",
                        "value": block_thread,
                        "block_id": f"opsflow-tenant:{tenant_id}",
                        "reason": "Unsafe migration",
                    }
                ],
            }
        )
        block_post = client.post(
            "/api/v1/approvals/slack/interactions",
            content=block_body,
            headers=_slack_headers(secret, block_body),
        )
        assert block_post.status_code == 200, block_post.text
        assert incident_status(block_thread) == "rejected"
        block_audits = approval_audits(block_thread)
        assert block_audits[0].action == "approval.reject"
        assert block_audits[0].details["source"] == "slack"
        assert block_audits[0].details["reason"] == "Unsafe migration"

        invalid_action_thread = add_incident("awaiting_approval")
        invalid_body = _slack_body(
            {
                "tenant_id": tenant_id,
                "actions": [
                    {"action_id": "delete_everything", "value": invalid_action_thread}
                ],
            }
        )
        invalid_action = client.post(
            "/api/v1/approvals/slack/interactions",
            content=invalid_body,
            headers=_slack_headers(secret, invalid_body),
        )
        assert invalid_action.status_code == 400, invalid_action.text
        assert incident_status(invalid_action_thread) == "awaiting_approval"

        # --- Web/API endpoint passes source=web + reason and logs it ------
        web_thread = add_incident("awaiting_approval")
        web_token = create_access_token(
            tenant_id=tenant_id,
            subject=f"web-approver-{suffix}@example.com",
            role="approver",
            user_id=web_user_id,
            email=f"web-approver-{suffix}@example.com",
        )

        def _fake_resume(**kwargs):  # noqa: ANN003
            return resume_incident(**kwargs, graph=_FakeGraph())

        from unittest.mock import patch

        with patch("api.routes.approvals.resume_incident", side_effect=_fake_resume):
            web_post = client.post(
                f"/api/v1/approvals/{web_thread}",
                headers={"Authorization": f"Bearer {web_token}"},
                json={
                    "approved": True,
                    "approver": "web-approver@example.com",
                    "reason": "Reviewed in OpsFlow",
                },
            )
        assert web_post.status_code == 200, web_post.text
        assert incident_status(web_thread) == "approved"
        web_audits = approval_audits(web_thread)
        assert len(web_audits) == 1
        assert web_audits[0].details["source"] == "web"
        assert web_audits[0].details["reason"] == "Reviewed in OpsFlow"

        print(
            "[ok] approval security checks passed "
            "(GET non-mutating, POST decision, one-time token, status guard, "
            "Slack fail-closed/freshness/tenant binding, source+reason audit)"
        )
    finally:
        settings.slack_signing_secret = old_slack_secret
        settings.auth_dev_mode = old_dev_mode
        _cleanup(tenant_id)
        with SessionLocal() as session:
            remaining = session.execute(
                select(func.count())
                .select_from(Incident)
                .where(Incident.tenant_id == tenant_id)
            ).scalar_one()
            assert remaining == 0


if __name__ == "__main__":
    main()
