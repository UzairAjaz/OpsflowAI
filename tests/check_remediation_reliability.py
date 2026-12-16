from __future__ import annotations

import difflib
import json
import sys
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import delete, select, update

import app.code_fix.runner as code_fix_runner
import app.verification.service as verification_service
from app.code_fix.kill_switch import platform_kill_switch_active
from app.config import settings
from app.revert.service import create_revert_pr
from app.system_settings import GLOBAL_CODE_FIX_KEY, get_bool, set_bool
from app.verification.service import verify_incident, verify_pending
from db.models import (
    AuditLog,
    Incident,
    IngestionCursor,
    ProcessedAlert,
    ProjectEnvironmentRoute,
    RepositoryMapping,
    SystemSetting,
    Tenant,
)
from db.session import SessionLocal
from db.tenant_context import set_tenant_context
from worker.consumers.base import SqsConsumer
from worker.incident_lock import claim_incident, release_incident
from worker.ingestion.cloudwatch_worker import (
    RoutePollResult,
    RouteRef,
    poll_all,
    poll_route,
)

BEFORE_FILE = (
    "def price(x):\n"
    "    return x * 2\n"
    "\n"
    "def shipping(x):\n"
    "    return x + 5\n"
)
FIXED_FILE = BEFORE_FILE.replace("x * 2", "x * 3", 1)
LATER_FILE = (
    "def price(x):\n"
    "    return x * 3\n"
    "\n"
    "def shipping(x):\n"
    "    return x + 7\n"
    "\n"
    "def discount(x):\n"
    "    return x / 10\n"
)
FIX_DIFF = "".join(
    difflib.unified_diff(
        BEFORE_FILE.splitlines(keepends=True),
        FIXED_FILE.splitlines(keepends=True),
        fromfile="a/app/pricing.py",
        tofile="b/app/pricing.py",
        n=3,
    )
)


def _cleanup(tenant_id: str) -> None:
    set_tenant_context(None, platform_admin=True)
    with SessionLocal() as session:
        routes = session.execute(
            select(ProjectEnvironmentRoute.route_id).where(
                ProjectEnvironmentRoute.tenant_id == tenant_id
            )
        ).scalars().all()
        if routes:
            session.execute(
                delete(IngestionCursor).where(IngestionCursor.route_id.in_(routes))
            )
            session.execute(
                delete(ProjectEnvironmentRoute).where(
                    ProjectEnvironmentRoute.route_id.in_(routes)
                )
            )
        session.execute(delete(ProcessedAlert).where(ProcessedAlert.tenant_id == tenant_id))
        session.execute(delete(AuditLog).where(AuditLog.tenant_id == tenant_id))
        session.execute(delete(Incident).where(Incident.tenant_id == tenant_id))
        session.execute(
            delete(RepositoryMapping).where(RepositoryMapping.tenant_id == tenant_id)
        )
        session.execute(delete(Tenant).where(Tenant.tenant_id == tenant_id))
        session.commit()


def _make_revert_client(
    *,
    incident_id: uuid.UUID,
    current_content: str,
    raise_on_branch: bool = False,
):
    class FakeGitHubClient:
        instances: list["FakeGitHubClient"] = []

        def __init__(self, **kwargs) -> None:
            self.kwargs = kwargs
            self.calls: list[tuple] = []
            self.blobs: list[str] = []
            self.state_seen: tuple[str | None, str | None] | None = None
            self.pr_body = ""
            FakeGitHubClient.instances.append(self)

        def get_branch_sha(self, branch: str) -> str:
            self.calls.append(("get_branch_sha", branch))
            with SessionLocal() as session:
                row = session.get(Incident, incident_id)
                assert row is not None
                self.state_seen = (row.status, row.revert_status)
            if raise_on_branch:
                raise RuntimeError("simulated git revert failure")
            return "c" * 40

        def get_commit(self, sha: str) -> dict:
            self.calls.append(("get_commit", sha))
            if sha == "b" * 40:
                return {
                    "sha": sha,
                    "parents": [{"sha": "a" * 40}],
                    "commit": {"tree": {"sha": "tree-fix"}},
                }
            return {
                "sha": sha,
                "parents": [],
                "commit": {"tree": {"sha": "tree-base"}},
            }

        def get_file_at_sha(self, path: str, sha: str) -> tuple[str, str]:
            self.calls.append(("get_file_at_sha", path, sha))
            if sha == "c" * 40:
                return current_content, "blob-current"
            if sha == "a" * 40:
                return BEFORE_FILE, "blob-before"
            if sha == "b" * 40:
                return FIXED_FILE, "blob-fixed"
            raise AssertionError(f"unexpected ref {sha}")

        def create_blob(self, content: str) -> str:
            self.calls.append(("create_blob",))
            self.blobs.append(content)
            return "blob-new"

        def create_tree(self, base_tree_sha: str, path: str, blob_sha: str) -> str:
            self.calls.append(("create_tree", base_tree_sha, path, blob_sha))
            return "tree-new"

        def create_commit(self, *, message: str, tree_sha: str, parent_sha: str) -> str:
            self.calls.append(("create_commit", parent_sha, tree_sha))
            return "d" * 40

        def create_branch(self, *, branch: str, sha: str) -> None:
            self.calls.append(("create_branch", branch, sha))

        def open_draft_pr(self, *, title: str, body: str, head: str, base: str):
            self.calls.append(("open_draft_pr", head, base))
            self.pr_body = body
            return SimpleNamespace(
                number=77,
                url="https://github.com/example/reliability/pull/77",
            )

    return FakeGitHubClient


def _add_incident(
    *,
    tenant_id: str,
    mapping_id: uuid.UUID,
    status: str = "resurfaced",
    verification_status: str | None = "resurfaced",
    pr_number: int | None = 1,
    patch_diff: str | None = FIX_DIFF,
    fix_commit_sha: str | None = "b" * 40,
    fix_status: str | None = "resurfaced",
) -> uuid.UUID:
    with SessionLocal() as session:
        incident = Incident(
            thread_id=f"inc-rel-{uuid.uuid4().hex[:8]}",
            source="cloudwatch",
            service="reliability-service",
            tenant_id=tenant_id,
            error_class="TypeError",
            error_message="reliability test incident",
            file_path="app/pricing.py",
            line_number=2,
            severity="high",
            status=status,
            commit_sha="a" * 40,
            fix_commit_sha=fix_commit_sha,
            patch_diff=patch_diff,
            branch_name="opsflow/fix-reliability",
            resolved_target_branch="main",
            pr_number=pr_number,
            pr_url="https://github.com/example/reliability/pull/1",
            merged_at=datetime.now(timezone.utc)
            if verification_status == "resurfaced"
            else None,
            merge_commit_sha="e" * 40 if verification_status == "resurfaced" else None,
            verification_status=verification_status,
            fix_status=fix_status,
            repository_mapping_id=mapping_id,
        )
        session.add(incident)
        session.commit()
        return incident.incident_id


def main() -> None:
    suffix = uuid.uuid4().hex[:8]
    tenant_id = f"reliability-{suffix}"
    service = f"reliability-service-{suffix}"
    log_group = f"/opsflow/reliability/{suffix}"

    set_tenant_context(None, platform_admin=True)
    with SessionLocal() as session:
        session.add(
            Tenant(
                tenant_id=tenant_id,
                name=f"Reliability {suffix}",
                slug=tenant_id,
            )
        )
        session.flush()
        mapping = RepositoryMapping(
            tenant_id=tenant_id,
            service=service,
            repo_full_name="example/reliability",
            repo_path="",
            target_branch="main",
            log_group=log_group,
            ingestion_mode="cloudwatch_poll",
            enabled=True,
        )
        session.add(mapping)
        session.flush()
        mapping_id = mapping.mapping_id
        session.commit()

    original_system_enabled = None
    original_system_reason = None
    with SessionLocal() as session:
        row = session.get(SystemSetting, GLOBAL_CODE_FIX_KEY)
        if row is not None and isinstance(row.value, dict):
            original_system_enabled = bool(row.value.get("enabled", True))
            original_system_reason = row.value.get("reason")

    try:
        # --- 1 & 2. Revert is surgical and commits 'reverting' first ---
        success_id = _add_incident(
            tenant_id=tenant_id,
            mapping_id=mapping_id,
        )
        fake_client = _make_revert_client(
            incident_id=success_id,
            current_content=LATER_FILE,
        )
        with patch("app.revert.service.GitHubAppClient", fake_client):
            created = create_revert_pr(success_id, reason="surgical test")
        assert created["status"] == "created", created
        instance = fake_client.instances[0]
        assert instance.state_seen == ("reverting", "reverting"), instance.state_seen
        assert instance.blobs, "no revert blob created"
        reverted = instance.blobs[0]
        assert "return x * 2" in reverted, reverted
        assert "return x * 3" not in reverted, reverted
        assert "return x + 7" in reverted, reverted
        assert "def discount(x):" in reverted, reverted
        assert reverted != BEFORE_FILE, "revert restored the entire old file"
        with SessionLocal() as session:
            row = session.get(Incident, success_id)
            assert row is not None
            assert row.status == "resurfaced"
            assert row.revert_status == "draft"
            assert row.revert_pr_number == 77
            audit = session.execute(
                select(AuditLog).where(
                    AuditLog.incident_id == success_id,
                    AuditLog.action == "revert.pr_opened",
                )
            ).scalar_one_or_none()
            assert audit is not None
        print("revert    -> inverse diff preserves later legitimate changes")

        # Failure must keep status='reverting' + revert_status='failed' and
        # must not raise into the caller/worker.
        conflict_file = FIXED_FILE.replace("return x * 3", "return x * 4", 1)
        conflict_id = _add_incident(
            tenant_id=tenant_id,
            mapping_id=mapping_id,
        )
        conflict_client = _make_revert_client(
            incident_id=conflict_id,
            current_content=conflict_file,
        )
        with patch("app.revert.service.GitHubAppClient", conflict_client):
            failed = create_revert_pr(conflict_id, reason="conflict test")
        assert failed["status"] == "revert_failed", failed
        assert conflict_client.instances[0].state_seen == (
            "reverting",
            "reverting",
        )
        assert conflict_client.instances[0].blobs == []
        with SessionLocal() as session:
            row = session.get(Incident, conflict_id)
            assert row is not None
            assert row.status == "reverting"
            assert row.revert_status == "failed"
            audit = session.execute(
                select(AuditLog).where(
                    AuditLog.incident_id == conflict_id,
                    AuditLog.action == "revert.failed",
                )
            ).scalar_one_or_none()
            assert audit is not None
        print("revert    -> failed revert persists state without crashing")

        remote_fail_id = _add_incident(
            tenant_id=tenant_id,
            mapping_id=mapping_id,
        )
        remote_client = _make_revert_client(
            incident_id=remote_fail_id,
            current_content=LATER_FILE,
            raise_on_branch=True,
        )
        with patch("app.revert.service.GitHubAppClient", remote_client):
            remote_failed = create_revert_pr(remote_fail_id, reason="remote fail")
        assert remote_failed["status"] == "revert_failed", remote_failed
        assert remote_client.instances[0].state_seen == (
            "reverting",
            "reverting",
        )
        with SessionLocal() as session:
            row = session.get(Incident, remote_fail_id)
            assert row is not None and row.status == "reverting"
            assert row.revert_status == "failed"
        print("revert    -> remote failure keeps reverting state and returns result")

        # --- Per-incident lock behavior -----------------------------------
        lock_id = _add_incident(
            tenant_id=tenant_id,
            mapping_id=mapping_id,
            status="pending",
            verification_status=None,
            fix_status=None,
        )
        now = datetime.now(timezone.utc)
        assert claim_incident(lock_id, now=now) is True
        assert claim_incident(lock_id, now=now) is False
        with patch(
            "app.verification.service._client",
            side_effect=AssertionError("locked incident must not be processed"),
        ):
            locked = verify_incident(lock_id, now=now)
        assert locked["status"] == "locked", locked
        with SessionLocal() as session:
            session.execute(
                update(Incident)
                .where(Incident.incident_id == lock_id)
                .values(processing_lock_at=now - timedelta(minutes=11))
            )
            session.commit()
        assert claim_incident(lock_id, now=now) is True
        release_incident(lock_id)
        with SessionLocal() as session:
            row = session.get(Incident, lock_id)
            assert row is not None
            assert row.processing_lock is False
            assert row.processing_lock_at is None
        print("lock      -> duplicate and stale-lock claims handled")

        # --- 3. Poller pagination and cursor advancement ------------------
        with SessionLocal() as session:
            route1 = ProjectEnvironmentRoute(
                mapping_id=mapping_id,
                tenant_id=tenant_id,
                source_log_group=f"{log_group}/one",
                target_branch="main",
                environment="production",
            )
            route2 = ProjectEnvironmentRoute(
                mapping_id=mapping_id,
                tenant_id=tenant_id,
                source_log_group=f"{log_group}/two",
                target_branch="main",
                environment="production",
            )
            session.add_all([route1, route2])
            session.commit()
            ref1 = RouteRef(route1.route_id, tenant_id, mapping_id)
            ref2 = RouteRef(route2.route_id, tenant_id, mapping_id)

        def make_event(event_id: str, timestamp_ms: int, marker: str) -> dict:
            return {
                "eventId": event_id,
                "timestamp": timestamp_ms,
                "logStreamName": "reliability-stream",
                "message": json.dumps(
                    {
                        "level": "ERROR",
                        "message": f"pagination failure {marker}",
                        "error_class": "ZeroDivisionError",
                        "file": "/app/app/worker.py",
                        "line": 6,
                        "commit_sha": "a" * 40,
                        "trace_id": f"trace-{marker}",
                    }
                ),
            }

        base_dt = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)
        t1_ms = int((base_dt - timedelta(seconds=90)).timestamp() * 1000)
        t2_ms = int((base_dt - timedelta(seconds=30)).timestamp() * 1000)
        event1 = make_event("event-one", t1_ms, "one")
        event2 = make_event("event-two", t2_ms, "two")

        class PagedLogs:
            def __init__(self, pages: list[dict]) -> None:
                self.pages = list(pages)
                self.calls: list[dict] = []

            def filter_log_events(self, **kwargs):
                self.calls.append(dict(kwargs))
                return self.pages.pop(0)

        class PagedSession:
            def __init__(self, pages: list[dict]) -> None:
                self.logs = PagedLogs(pages)

            def client(self, name: str):
                assert name == "logs"
                return self.logs

        paged = PagedSession(
            [
                {"events": [event1], "nextToken": "page-2"},
                {"events": [event2]},
            ]
        )
        with patch(
            "worker.ingestion.cloudwatch_worker.get_aws_credential",
            return_value=object(),
        ), patch(
            "worker.ingestion.cloudwatch_worker.aws_session_for_project",
            return_value=paged,
        ):
            result = poll_route(ref1, now=base_dt)
        assert result.error is None, result.error
        assert result.events == 2, result
        assert result.incidents == 2, result
        assert len(paged.logs.calls) == 2, paged.logs.calls
        assert "nextToken" not in paged.logs.calls[0]
        assert paged.logs.calls[1]["nextToken"] == "page-2"
        with SessionLocal() as session:
            incidents = session.execute(
                select(Incident).where(
                    Incident.tenant_id == tenant_id,
                    Incident.log_group == f"{log_group}/one",
                )
            ).scalars().all()
            assert len(incidents) == 2, len(incidents)
            cursor = session.get(IngestionCursor, ref1.route_id)
            assert cursor is not None
            assert cursor.last_event_timestamp == datetime.fromtimestamp(
                t2_ms / 1000, tz=timezone.utc
            )
            assert cursor.last_event_id == "event-two"
        print("poller    -> followed nextToken and ingested all pages")

        # Failed event processing must not advance an existing cursor.
        failed_event = make_event(
            "event-three",
            t2_ms + 10_000,
            "three",
        )
        failing = PagedSession([{"events": [failed_event]}])
        with patch(
            "worker.ingestion.cloudwatch_worker.get_aws_credential",
            return_value=object(),
        ), patch(
            "worker.ingestion.cloudwatch_worker.aws_session_for_project",
            return_value=failing,
        ), patch(
            "worker.ingestion.cloudwatch_worker.ingest_code_alert",
            side_effect=RuntimeError("ingest failed"),
        ):
            failed_poll = poll_route(ref1, now=base_dt + timedelta(minutes=1))
        assert failed_poll.error == "event_processing_failed", failed_poll
        assert failed_poll.failed == 1
        with SessionLocal() as session:
            cursor = session.get(IngestionCursor, ref1.route_id)
            assert cursor is not None
            assert cursor.last_event_timestamp == datetime.fromtimestamp(
                t2_ms / 1000, tz=timezone.utc
            )
            assert cursor.last_event_id == "event-two"
            mapping_row = session.get(RepositoryMapping, mapping_id)
            assert mapping_row is not None
            assert mapping_row.ingestion_status == "error"
        print("poller    -> failed events leave cursor untouched")

        # Zero-event poll must not jump the cursor to now.
        zero_event = PagedSession([{"events": []}])
        zero_now = base_dt + timedelta(minutes=2)
        with patch(
            "worker.ingestion.cloudwatch_worker.get_aws_credential",
            return_value=object(),
        ), patch(
            "worker.ingestion.cloudwatch_worker.aws_session_for_project",
            return_value=zero_event,
        ):
            empty_poll = poll_route(ref2, now=zero_now)
        assert empty_poll.error is None, empty_poll.error
        with SessionLocal() as session:
            cursor = session.get(IngestionCursor, ref2.route_id)
            assert cursor is not None
            assert cursor.last_event_timestamp is None
            assert cursor.last_event_id is None
            assert cursor.last_polled_at == zero_now
        print("poller    -> zero-event poll does not jump cursor to now")

        # --- 4. Worker exception isolation --------------------------------
        iso_bad = _add_incident(
            tenant_id=tenant_id,
            mapping_id=mapping_id,
            status="verifying",
            verification_status="pending",
            pr_number=201,
            patch_diff=None,
            fix_commit_sha=None,
            fix_status="merged",
        )
        iso_good = _add_incident(
            tenant_id=tenant_id,
            mapping_id=mapping_id,
            status="verifying",
            verification_status="pending",
            pr_number=202,
            patch_diff=None,
            fix_commit_sha=None,
            fix_status="merged",
        )
        seen: list[uuid.UUID] = []

        def fake_verify(incident_id, *, now=None):
            seen.append(incident_id)
            if incident_id == iso_bad:
                raise RuntimeError("incident exploded")
            return {"status": "pending", "incident_id": str(incident_id)}

        with patch.object(verification_service, "verify_incident", side_effect=fake_verify):
            results = verify_pending()
        assert iso_bad in seen and iso_good in seen, seen
        assert any(
            item["status"] == "error"
            and item["incident_id"] == str(iso_bad)
            for item in results
        ), results
        assert any(
            item["status"] == "pending"
            and item["incident_id"] == str(iso_good)
            for item in results
        ), results

        # Route-level isolation in poll_all.
        refs = [
            RouteRef(uuid.uuid4(), tenant_id, mapping_id),
            RouteRef(uuid.uuid4(), tenant_id, mapping_id),
        ]

        def fake_poll_route(ref, *, dispatcher=None, now=None):
            if ref.route_id == refs[0].route_id:
                raise RuntimeError("route exploded")
            return RoutePollResult(ref.route_id, ref.tenant_id, ref.mapping_id)

        with patch(
            "worker.ingestion.cloudwatch_worker._active_route_refs",
            return_value=refs,
        ), patch(
            "worker.ingestion.cloudwatch_worker.poll_route",
            side_effect=fake_poll_route,
        ):
            route_results = poll_all()
        assert len(route_results) == 2, route_results
        assert route_results[0].error == "poll_crashed"
        assert route_results[1].error is None

        # SQS batch continues after one message handler throws.
        handled: list[str] = []
        deleted: list[str] = []

        class FakeSqsClient:
            def __init__(self) -> None:
                self.received = 0

            def receive_message(self, **kwargs):
                self.received += 1
                if self.received == 1:
                    return {
                        "Messages": [
                            {"ReceiptHandle": "r1", "MessageId": "m1", "Body": "bad"},
                            {"ReceiptHandle": "r2", "MessageId": "m2", "Body": "good"},
                        ]
                    }
                raise StopIteration("poll finished")

            def delete_message(self, **kwargs):
                deleted.append(kwargs["ReceiptHandle"])

            def change_message_visibility(self, **kwargs):
                return None

        def sqs_handler(message):
            handled.append(message["Body"])
            if message["Body"] == "bad":
                raise RuntimeError("alert exploded")

        consumer = object.__new__(SqsConsumer)
        consumer.client = FakeSqsClient()
        consumer.queue_url = "queue"
        consumer.handler = sqs_handler
        consumer.max_messages = 2
        consumer.wait_time_seconds = 0
        consumer.visibility_timeout_seconds = 0
        consumer.heartbeat_seconds = 120
        try:
            consumer.run(once=False)
        except StopIteration:
            pass
        assert handled == ["bad", "good"], handled
        assert deleted == ["r2"], deleted
        print("worker    -> failed incident/route/message does not stop batch")

        # --- 5. Platform kill switch stops all worker processing ----------
        with SessionLocal() as session:
            set_bool(
                session,
                GLOBAL_CODE_FIX_KEY,
                False,
                actor="reliability-test",
                reason="kill switch test",
            )
            session.commit()
        assert platform_kill_switch_active() is True

        with patch(
            "worker.ingestion.cloudwatch_worker._active_route_refs",
            side_effect=AssertionError("must not fetch tenant routes"),
        ):
            assert poll_all() == []
        with patch(
            "worker.ingestion.cloudwatch_worker.get_aws_credential",
            side_effect=AssertionError("must not fetch tenant credentials"),
        ):
            paused_route = poll_route(ref1, now=base_dt)
        assert paused_route.error == "platform_kill_switch"
        with patch(
            "app.verification.service.SessionLocal",
            side_effect=AssertionError("must not query tenant incidents"),
        ):
            assert verify_pending() == []
        paused_verify = verify_incident(iso_good)
        assert paused_verify["status"] == "paused", paused_verify
        with patch(
            "app.code_fix.runner.SessionLocal",
            side_effect=AssertionError("must not load tenant incident"),
        ):
            paused_fix = code_fix_runner.run_code_fix(iso_good, tenant_id=tenant_id)
        assert paused_fix["status"] == "platform_kill_switch", paused_fix
        with patch(
            "worker.tasks.SessionLocal",
            side_effect=AssertionError("must not resolve tenant alert"),
        ):
            from worker.tasks import handle_new_alert

            assert handle_new_alert("sig", {})["status"] == "paused"

        paused_sqs_client = SimpleNamespace(
            receive_message=lambda **kwargs: (_ for _ in ()).throw(
                AssertionError("must not receive SQS alerts")
            )
        )
        paused_consumer = object.__new__(SqsConsumer)
        paused_consumer.client = paused_sqs_client
        paused_consumer.queue_url = "queue"
        paused_consumer.handler = lambda message: None
        paused_consumer.max_messages = 1
        paused_consumer.wait_time_seconds = 0
        paused_consumer.visibility_timeout_seconds = 0
        paused_consumer.heartbeat_seconds = 120
        assert paused_consumer.run(once=True) == 0

        # Worker main loops exit immediately on --once while paused.
        with patch.object(sys, "argv", ["worker", "--once"]), patch(
            "app.verification.worker.verify_pending",
            side_effect=AssertionError("verification worker must stay paused"),
        ):
            from app.verification import worker as verification_worker

            verification_worker.main()
        with patch.object(sys, "argv", ["worker", "--once", "--skip-fix"]), patch(
            "worker.ingestion.cloudwatch_worker.poll_all",
            side_effect=AssertionError("polling worker must stay paused"),
        ):
            from worker.ingestion import cloudwatch_worker

            cloudwatch_worker.main()

        print("killswitch-> platform switch stops polling/verification/SQS/fix loops")

        print(
            "[ok] Task 7 remediation reliability checks passed "
            "(surgical revert, cursor pagination, isolation, locks, kill switch)"
        )
    finally:
        set_tenant_context(None, platform_admin=True)
        with SessionLocal() as session:
            set_bool(
                session,
                GLOBAL_CODE_FIX_KEY,
                True if original_system_enabled is None else original_system_enabled,
                actor="reliability-test",
                reason=original_system_reason,
            )
            session.commit()
        _cleanup(tenant_id)
        set_tenant_context(None)
        with SessionLocal() as session:
            remaining = session.execute(
                select(Incident).where(Incident.tenant_id == tenant_id)
            ).scalars().all()
            assert remaining == []


if __name__ == "__main__":
    main()
