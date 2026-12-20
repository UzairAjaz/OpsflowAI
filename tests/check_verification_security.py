from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from sqlalchemy import delete, select

from api.services.credentials import CredentialError
from app.config import settings
from app.verification.service import verify_incident
from db.models import AuditLog, Incident, ProjectCredential, RepositoryMapping, Tenant
from db.session import SessionLocal


class FakeLogs:
    def __init__(self, messages: list[str]) -> None:
        self.messages = messages
        self.calls: list[dict] = []

    def filter_log_events(self, **kwargs):
        self.calls.append(kwargs)
        return {
            "events": [
                {"message": message, "timestamp": 1_700_000_000_000}
                for message in self.messages
            ]
        }


class FakeAwsSession:
    def __init__(self, messages: list[str]) -> None:
        self.logs = FakeLogs(messages)

    def client(self, name: str):
        assert name == "logs"
        return self.logs


class FakeGitHubClient:
    def __init__(self, merged_at: datetime) -> None:
        self.merged_at = merged_at

    def get_pr(self, number: int) -> dict:
        return {
            "number": number,
            "state": "closed",
            "merged": True,
            "merged_at": self.merged_at.isoformat().replace("+00:00", "Z"),
            "merge_commit_sha": "f" * 40,
        }


def _cleanup(tenant_id: str) -> None:
    with SessionLocal() as session:
        session.execute(delete(AuditLog).where(AuditLog.tenant_id == tenant_id))
        session.execute(delete(Incident).where(Incident.tenant_id == tenant_id))
        session.execute(
            delete(ProjectCredential).where(ProjectCredential.tenant_id == tenant_id)
        )
        session.execute(
            delete(RepositoryMapping).where(RepositoryMapping.tenant_id == tenant_id)
        )
        session.execute(delete(Tenant).where(Tenant.tenant_id == tenant_id))
        session.commit()


def main() -> None:
    suffix = uuid.uuid4().hex[:8]
    tenant_id = f"verify-sec-{suffix}"
    service = f"verify-service-{suffix}"
    log_group = f"/opsflow/verify/{suffix}"
    now = datetime.now(timezone.utc)
    old_log_source = settings.verification_log_source
    settings.verification_log_source = "cloudwatch"

    with SessionLocal() as session:
        session.add(
            Tenant(
                tenant_id=tenant_id,
                name=f"Verify Security {suffix}",
                slug=tenant_id,
            )
        )
        session.flush()
        mapping = RepositoryMapping(
            tenant_id=tenant_id,
            service=service,
            repo_full_name="example/verify-security",
            repo_path="",
            target_branch="main",
            log_group=log_group,
            enabled=True,
        )
        session.add(mapping)
        session.commit()
        mapping_id = mapping.mapping_id
        assert (
            session.execute(
                select(ProjectCredential).where(
                    ProjectCredential.tenant_id == tenant_id,
                    ProjectCredential.project_id == mapping_id,
                )
            ).scalar_one_or_none()
            is None
        )

    def add_incident(
        *,
        error_class: str = "KeyError",
        file_path: str = "app/pricing.py",
        line: int = 11,
        error_fingerprint: str | None = None,
    ) -> uuid.UUID:
        incident_id = uuid.uuid4()
        with SessionLocal() as session:
            session.add(
                Incident(
                    incident_id=incident_id,
                    thread_id=f"inc-vs-{uuid.uuid4().hex[:8]}",
                    source="cloudwatch",
                    service=service,
                    tenant_id=tenant_id,
                    error_class=error_class,
                    error_message="verification test incident",
                    file_path=file_path,
                    line_number=line,
                    severity="high",
                    status="pending",
                    pr_number=101,
                    pr_url="https://github.com/example/verify-security/pull/101",
                    repository_mapping_id=mapping_id,
                    error_fingerprint=error_fingerprint
                    or f"{service}|{error_class}|/app/{file_path}|{line}",
                )
            )
            session.commit()
        return incident_id

    def run_verification(
        incident_id: uuid.UUID,
        *,
        messages: list[str] | None = None,
        merged_at: datetime | None = None,
        now_value: datetime | None = None,
        credentials_error: Exception | None = None,
        aws_session=None,
    ) -> dict:
        merged = merged_at or (now - timedelta(minutes=30))
        fake_logs = aws_session or FakeAwsSession(messages or [])
        with patch(
            "app.verification.service._client",
            return_value=FakeGitHubClient(merged),
        ), patch(
            "app.verification.service.send_gmail_event",
            return_value=None,
        ), patch(
            "app.verification.service.create_revert_pr",
            return_value={"status": "exists"},
        ) as revert_mock, patch(
            "app.verification.service.aws_session_for_project",
            side_effect=credentials_error,
            return_value=fake_logs,
        ) as creds_mock:
            result = verify_incident(incident_id, now=now_value or now)
            result["_creds_called"] = creds_mock.called
            result["_revert_called"] = revert_mock.called
            return result

    try:
        # --- 1. Missing tenant credentials fail closed, no platform fallback
        missing_incident = add_incident()
        with patch(
            "boto3.Session",
            side_effect=AssertionError("platform AWS profile must not be used"),
        ), patch(
            "app.verification.service._client",
            side_effect=AssertionError("GitHub must not be called without credentials"),
        ):
            result = verify_incident(missing_incident, now=now)
        assert result["status"] == "missing_credentials", result
        assert result.get("error") is not None
        with SessionLocal() as session:
            incident = session.get(Incident, missing_incident)
            assert incident is not None
            assert incident.verification_status == "missing_credentials"
            assert incident.status == "missing_credentials"
            audit = session.execute(
                select(AuditLog)
                .where(
                    AuditLog.incident_id == missing_incident,
                    AuditLog.action == "verification.missing_credentials",
                )
            ).scalar_one_or_none()
            assert audit is not None
            assert "credential" in audit.details.get("error", "").lower()
        print("no creds  -> missing_credentials; platform AWS fallback not used")

        # --- 2. Invalid/unreadable tenant credentials also fail closed -----
        invalid_incident = add_incident()
        merged_at = now - timedelta(minutes=30)
        with patch(
            "app.verification.service._client",
            side_effect=AssertionError("GitHub must not be called with invalid credentials"),
        ), patch(
            "app.verification.service.aws_session_for_project",
            side_effect=CredentialError("Stored credentials could not be decrypted.", 500),
        ), patch(
            "boto3.Session",
            side_effect=AssertionError("platform AWS profile must not be used"),
        ):
            invalid = verify_incident(invalid_incident, now=now)
        assert invalid["status"] == "missing_credentials", invalid
        with SessionLocal() as session:
            incident = session.get(Incident, invalid_incident)
            assert incident is not None
            assert incident.verification_status == "missing_credentials"
        print("bad creds -> missing_credentials; invalid credentials fail closed")

        # --- 3. Mismatched fingerprints => inconclusive, never auto-resolved
        mismatch_incident = add_incident(
            error_class="KeyError", file_path="app/pricing.py", line=11
        )
        mismatch_message = json.dumps(
            {
                "level": "ERROR",
                "service": service,
                "error_class": "TypeError",
                "file": "/app/app/pricing.py",
                "line": 11,
                "message": "different failure",
            }
        )
        mismatch = run_verification(
            mismatch_incident,
            messages=[mismatch_message],
            merged_at=now - timedelta(minutes=30),
            now_value=now,
        )
        assert mismatch["status"] == "inconclusive", mismatch
        assert mismatch["_revert_called"] is False
        with SessionLocal() as session:
            incident = session.get(Incident, mismatch_incident)
            assert incident is not None
            assert incident.verification_status == "inconclusive"
            assert incident.status == "inconclusive"
            assert incident.resolved_at is None
            audit = session.execute(
                select(AuditLog).where(
                    AuditLog.incident_id == mismatch_incident,
                    AuditLog.action == "verification.inconclusive",
                )
            ).scalar_one_or_none()
            assert audit is not None
            assert audit.details["observed_fingerprints"] == [
                f"{service}|TypeError|app/pricing.py|11"
            ]
            assert audit.details["expected_fingerprint"] == (
                f"{service}|KeyError|app/pricing.py|11"
            )
        print("mismatch  -> inconclusive; incident not auto-resolved")

        # --- 4. Changed/unparseable log format -> inconclusive, fail closed -
        format_incident = add_incident()
        format_result = run_verification(
            format_incident,
            messages=["Traceback (most recent call last):\nRuntimeError: boom"],
            merged_at=now - timedelta(minutes=30),
            now_value=now,
        )
        assert format_result["status"] == "inconclusive", format_result
        with SessionLocal() as session:
            incident = session.get(Incident, format_incident)
            assert incident is not None
            assert incident.verification_status == "inconclusive"
            assert incident.status == "inconclusive"
        print("format    -> unparseable log format yields inconclusive")

        # --- 5. Valid tenant credentials + normalized matching fingerprint -
        match_incident = add_incident(
            error_class="KeyError",
            file_path="app/pricing.py",
            line=11,
            error_fingerprint=f"{service}|KeyError|/app/app/pricing.py|11",
        )
        matching_message = json.dumps(
            {
                "level": "ERROR",
                "service": service,
                "error_class": "KeyError",
                "file": "/app/app/pricing.py",
                "line_number": 11,
                "message": "customer_id missing",
            }
        )
        matched_session = FakeAwsSession([matching_message])
        matched = run_verification(
            match_incident,
            aws_session=matched_session,
            merged_at=now - timedelta(minutes=30),
            now_value=now,
        )
        assert matched["status"] == "resurfaced", matched
        assert matched["_revert_called"] is True
        assert matched_session.logs.calls[0]["logGroupName"] == log_group
        with SessionLocal() as session:
            incident = session.get(Incident, match_incident)
            assert incident is not None
            assert incident.verification_status == "resurfaced"
            assert incident.status == "resurfaced"
            assert incident.fix_status == "resurfaced"
        print("matched   -> normalized path/fingerprint match triggers resurface")

        # --- 6. Happy path with valid tenant credentials and clean logs ----
        clean_incident = add_incident()
        clean_session = FakeAwsSession([])
        with patch(
            "app.verification.service.send_gmail_event",
            return_value=None,
        ) as mail_mock:
            clean = run_verification(
                clean_incident,
                aws_session=clean_session,
                merged_at=now - timedelta(minutes=30),
                now_value=now,
            )
        _ = mail_mock
        assert clean["status"] == "resolved", clean
        assert clean["_creds_called"] is True
        assert clean_session.logs.calls[0]["logGroupName"] == log_group
        with SessionLocal() as session:
            incident = session.get(Incident, clean_incident)
            assert incident is not None
            assert incident.verification_status == "verified"
            assert incident.status == "resolved"
            assert incident.resolved_at is not None
        print("happy     -> tenant credentials + clean logs resolve at deadline")

        print(
            "[ok] verification fail-closed checks passed "
            "(no platform fallback, missing/bad creds, fingerprint alignment, inconclusive)"
        )
    finally:
        settings.verification_log_source = old_log_source
        _cleanup(tenant_id)
        with SessionLocal() as session:
            remaining = session.execute(
                select(Incident).where(Incident.tenant_id == tenant_id)
            ).scalars().all()
            assert remaining == []


if __name__ == "__main__":
    main()
