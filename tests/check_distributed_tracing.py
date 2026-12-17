from __future__ import annotations

import base64
import contextlib
import gzip
import importlib.util
import io
import json
import os
import pathlib
import uuid
from unittest.mock import patch

import httpx

from app.code_fix.context import CodeContext
from app.code_fix.llm import generate_patch
from app.config import settings
from integrations.github_app import GitHubAppClient
from observability.logging import configure_logging, get_logger
from observability.trace_context import (
    carrier_from_sqs_message,
    generate_traceparent,
    parse_traceparent,
)
from observability.tracing import (
    configure_tracing,
    get_active_traceparent,
    get_current_trace_id,
    get_recorded_spans,
    span,
)
from worker.consumers.base import SqsConsumer
from worker.ingestion.cloudwatch_worker import FixDispatcher
from worker.queue import enqueue_code_fix, enqueue_incident
from worker.tasks import handle_new_alert, run_code_fix_job


class FakeSqsClient:
    def __init__(self, messages: list[dict]) -> None:
        self.messages = messages
        self.receive_kwargs: list[dict] = []
        self.deleted: list[str] = []

    def receive_message(self, **kwargs):
        self.receive_kwargs.append(kwargs)
        if self.messages:
            return {"Messages": [self.messages.pop(0)]}
        return {"Messages": []}

    def delete_message(self, **kwargs):
        self.deleted.append(kwargs["ReceiptHandle"])

    def change_message_visibility(self, **kwargs):
        return None


class FakeQueue:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def enqueue(self, func, *args, **kwargs):
        self.calls.append((func, args, kwargs))
        return object()


class FakeResponse:
    def __init__(self, payload: dict, status_code: int = 200) -> None:
        self._payload = payload
        self.status_code = status_code

    def json(self) -> dict:
        return self._payload

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(
                f"HTTP {self.status_code}",
                request=httpx.Request("GET", "http://github.local"),
                response=httpx.Response(self.status_code),
            )


class FakeHttpClient:
    def __init__(self) -> None:
        self.response = FakeResponse({"ok": True})

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def request(self, *args, **kwargs):
        return self.response


def _load_lambda_handler():
    handler_path = (
        pathlib.Path(__file__).resolve().parents[1]
        / "lambda"
        / "cloudwatch_forwarder"
        / "handler.py"
    )
    os.environ.setdefault(
        "ALERT_QUEUE_URL",
        "https://sqs.ap-southeast-2.amazonaws.com/000000000000/test",
    )
    os.environ.setdefault("AWS_DEFAULT_REGION", "ap-southeast-2")
    os.environ.setdefault("AWS_REGION", "ap-southeast-2")
    os.environ.setdefault("AWS_ACCESS_KEY_ID", "test")
    os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "test")
    os.environ.setdefault("AWS_EC2_METADATA_DISABLED", "true")
    os.environ.setdefault("SERVICE_NAME", "retriva-api")
    os.environ.setdefault("ENVIRONMENT", "staging")
    os.environ.setdefault("DEFAULT_TENANT_ID", "retriva")
    spec = importlib.util.spec_from_file_location(
        "opsflow_tracing_lambda_handler",
        handler_path,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> None:
    settings.otel_enabled = True
    settings.otel_exporter = "memory"
    settings.otel_trace_sample_ratio = 1.0
    assert configure_tracing() is True

    # --- Core spans, parent/child relationship, and log correlation -----
    with span(
        "root.trace-test",
        kind="internal",
        attributes={"incident_id": "inc-trace-1"},
    ) as root:
        root_trace_id = get_current_trace_id()
        root_span_id = root.get_span_context().span_id
        active_traceparent = get_active_traceparent()
        assert active_traceparent is not None
        parsed_active = parse_traceparent(active_traceparent)
        assert parsed_active is not None
        assert parsed_active.trace_id == root_trace_id
        assert parsed_active.span_id == f"{root_span_id:016x}"

        with span("child.trace-test") as child:
            assert get_current_trace_id() == root_trace_id
            child_span_id = child.get_span_context().span_id

        configure_logging("INFO")
        log_buffer = io.StringIO()
        with contextlib.redirect_stdout(log_buffer):
            get_logger(stage="trace-test", probe="ok").info("traced log line")
        log_payload = json.loads(
            [line for line in log_buffer.getvalue().splitlines() if line.strip()][-1]
        )
        assert log_payload["trace_id"] == root_trace_id
        assert log_payload["span_id"] == f"{root_span_id:016x}"
        assert log_payload["probe"] == "ok"

    spans_by_name = {item.name: item for item in get_recorded_spans()}
    assert "root.trace-test" in spans_by_name
    assert "child.trace-test" in spans_by_name
    root_span = spans_by_name["root.trace-test"]
    child_span = spans_by_name["child.trace-test"]
    assert f"{root_span.context.trace_id:032x}" == root_trace_id
    assert f"{child_span.context.trace_id:032x}" == root_trace_id
    assert child_span.parent is not None
    assert child_span.parent.span_id == root_span.context.span_id
    assert root_span.attributes.get("incident_id") == "inc-trace-1"
    print("core      -> parent/child spans share trace_id; logs carry trace/span IDs")

    # --- SQS consumer extracts traceparent from message attributes ------
    trace_id = "1" * 32
    traceparent = generate_traceparent(trace_id=trace_id)
    handler_observations: list[dict] = []

    def sqs_handler(message):
        handler_observations.append(
            {
                "trace_id": get_current_trace_id(),
                "carrier": carrier_from_sqs_message(message),
            }
        )
        with span("sqs.handler.child"):
            pass

    sqs_message = {
        "MessageId": "msg-trace-1",
        "ReceiptHandle": "receipt-trace-1",
        "Body": json.dumps({"source": "cloudwatch"}),
        "Attributes": {"ApproximateReceiveCount": "1"},
        "MessageAttributes": {
            "traceparent": {"DataType": "String", "StringValue": traceparent},
            "tracestate": {"DataType": "String", "StringValue": "opsflow=test"},
        },
    }
    client = FakeSqsClient([sqs_message])
    consumer = object.__new__(SqsConsumer)
    consumer.client = client
    consumer.queue_url = "https://sqs.example/opsflow-alerts"
    consumer.handler = sqs_handler
    consumer.max_messages = 1
    consumer.wait_time_seconds = 0
    consumer.visibility_timeout_seconds = 0
    consumer.heartbeat_seconds = 120
    with patch(
        "worker.consumers.base.platform_kill_switch_active",
        return_value=False,
    ):
        processed = consumer.run(once=True)
    assert processed == 1
    assert len(handler_observations) == 1
    assert handler_observations[0]["trace_id"] == trace_id
    assert "All" in client.receive_kwargs[0]["MessageAttributeNames"]
    assert client.deleted == ["receipt-trace-1"]

    sqs_spans = [
        item
        for item in get_recorded_spans()
        if item.name in {"sqs.alert.process", "sqs.handler.child"}
    ]
    by_name = {item.name: item for item in sqs_spans}
    assert "sqs.alert.process" in by_name and "sqs.handler.child" in by_name
    assert f"{by_name['sqs.alert.process'].context.trace_id:032x}" == trace_id
    assert f"{by_name['sqs.handler.child'].context.trace_id:032x}" == trace_id
    assert (
        by_name["sqs.handler.child"].parent.span_id
        == by_name["sqs.alert.process"].context.span_id
    )
    assert by_name["sqs.alert.process"].attributes.get("messaging.system") == "aws_sqs"
    assert by_name["sqs.alert.process"].attributes.get("messaging.message.id") == "msg-trace-1"
    print("sqs       -> consumer span continues remote traceparent and requests attributes")

    # --- RQ enqueue injects trace context; task worker resumes it --------
    queue = FakeQueue()
    with patch("worker.queue.get_queue", return_value=queue):
        with span("api.webhook.trace-test") as webhook_span:
            webhook_trace_id = get_current_trace_id()
            webhook_traceparent = get_active_traceparent()
            enqueue_incident("sig-trace", {"raw_log": "x"}, tenant_id="retriva")
            enqueue_code_fix("incident-id", "retriva")
        assert webhook_traceparent is not None
        assert len(queue.calls) == 2
        for index, (_func, args, kwargs) in enumerate(queue.calls):
            assert kwargs["traceparent"] == webhook_traceparent
            if index == 0:
                assert kwargs["tenant_id"] == "retriva"
            else:
                assert args[1] == "retriva"

    task_observations: list[dict] = []

    def fake_task_impl(alert_signature, payload, graph=None, tenant_id=None):
        task_observations.append(
            {
                "trace_id": get_current_trace_id(),
                "alert_signature": alert_signature,
            }
        )
        with span("task.child"):
            pass
        return {"status": "skipped", "incident_id": ""}

    with patch("worker.tasks._handle_new_alert_impl", side_effect=fake_task_impl):
        result = handle_new_alert(
            "sig-trace",
            {"raw_log": "x"},
            traceparent=webhook_traceparent,
        )
    assert result["status"] == "skipped"
    assert task_observations == [
        {"trace_id": webhook_trace_id, "alert_signature": "sig-trace"}
    ]
    rq_spans = [
        item
        for item in get_recorded_spans()
        if item.name in {"rq.alert.process", "task.child"}
    ]
    rq_by_name = {item.name: item for item in rq_spans}
    assert f"{rq_by_name['rq.alert.process'].context.trace_id:032x}" == webhook_trace_id
    assert rq_by_name["task.child"].parent.span_id == rq_by_name["rq.alert.process"].context.span_id
    webhook_span_context = webhook_span.get_span_context()
    assert rq_by_name["rq.alert.process"].parent.span_id == webhook_span_context.span_id

    fix_observations: list[str | None] = []

    def fake_run_code_fix(incident_id, *, tenant_id=None, force=False):
        fix_observations.append(get_current_trace_id())
        return {"status": "ok", "incident_id": str(incident_id)}

    with patch(
        "worker.tasks.platform_kill_switch_active",
        return_value=False,
    ), patch(
        "app.code_fix.runner.run_code_fix",
        side_effect=fake_run_code_fix,
    ):
        result = run_code_fix_job(
            str(uuid.uuid4()),
            "retriva",
            traceparent=webhook_traceparent,
        )
    assert result["status"] == "ok"
    assert fix_observations == [webhook_trace_id]
    print("rq        -> traceparent injected on enqueue and restored in worker tasks")

    # --- ThreadPoolExecutor in CloudWatch poller copies contextvars ------
    worker_observations: list[str | None] = []

    def fake_background_fix(incident_id, *, tenant_id=None):
        worker_observations.append(get_current_trace_id())
        with span("background.fix"):
            pass
        return {"status": "ok"}

    dispatcher = FixDispatcher(max_workers=1)
    try:
        with patch(
            "worker.ingestion.cloudwatch_worker.run_code_fix",
            side_effect=fake_background_fix,
        ):
            with span("cloudwatch.event.trace-test"):
                poll_trace_id = get_current_trace_id()
                future = dispatcher.submit(uuid.uuid4(), "retriva")
                future.result(timeout=5)
    finally:
        dispatcher.shutdown(wait=True)
    assert worker_observations == [poll_trace_id]
    background_spans = [
        item for item in get_recorded_spans() if item.name == "background.fix"
    ]
    assert background_spans
    assert f"{background_spans[-1].context.trace_id:032x}" == poll_trace_id
    print("threads   -> FixDispatcher copies trace context into worker threads")

    # --- Lambda forwarder injects traceparent into SQS attributes --------
    lambda_module = _load_lambda_handler()
    incoming_trace_id = "2" * 32
    incoming_traceparent = generate_traceparent(trace_id=incoming_trace_id)
    cloudwatch_payload = {
        "messageType": "DATA_MESSAGE",
        "logGroup": "/opsflow/retriva-api",
        "logStream": "retriva-api",
        "logEvents": [
            {
                "id": "evt-trace-1",
                "timestamp": 1_700_000_000_000,
                "message": json.dumps(
                    {
                        "level": "ERROR",
                        "message": "trace propagation test",
                        "error_class": "RuntimeError",
                        "file": "app/worker.py",
                        "line": 7,
                        "commit_sha": "c" * 40,
                        "traceparent": incoming_traceparent,
                        "tracestate": "opsflow=lambda",
                        "service": "retriva-api",
                        "environment": "staging",
                    }
                ),
            }
        ],
    }
    lambda_event = {
        "awslogs": {
            "data": base64.b64encode(
                gzip.compress(json.dumps(cloudwatch_payload).encode("utf-8"))
            ).decode("ascii")
        }
    }
    captured: list[dict] = []
    original_send = lambda_module._send_batch
    lambda_module._send_batch = lambda messages: (
        captured.extend(messages),
        len(messages),
    )[1]
    try:
        lambda_module.handler(lambda_event, None)
    finally:
        lambda_module._send_batch = original_send
    assert len(captured) == 1
    forwarded = captured[0]
    forwarded_parsed = parse_traceparent(forwarded.get("traceparent"))
    assert forwarded_parsed is not None
    assert forwarded_parsed.trace_id == incoming_trace_id
    assert forwarded.get("tracestate") == "opsflow=lambda"
    attributes = lambda_module._message_attributes(forwarded)
    assert "traceparent" in attributes
    assert attributes["traceparent"]["StringValue"] == forwarded["traceparent"]
    assert attributes["tracestate"]["StringValue"] == "opsflow=lambda"
    assert len(attributes) <= 10
    print("lambda    -> W3C traceparent/tracestate injected into SQS attributes")

    # --- GitHub API + LLM spans are emitted with safe attributes ---------
    github_client = object.__new__(GitHubAppClient)
    github_client.api_url = "https://api.github.test"
    github_client.repo = "example/repo"
    github_client._token = "token-should-not-appear"
    github_client._token_expires_at = 0.0
    with patch.object(github_client, "installation_token", return_value="secret-token"), patch(
        "integrations.github_app.httpx.Client",
        return_value=FakeHttpClient(),
    ), patch.object(settings, "github_retry_attempts", 1):
        with span("github.test.parent"):
            parent_trace_id = get_current_trace_id()
            github_client._request("GET", "/commits/abc")
    github_spans = [
        item for item in get_recorded_spans()
        if item.name == "github.api.request"
        and f"{item.context.trace_id:032x}" == parent_trace_id
    ]
    assert github_spans
    github_attrs = github_spans[-1].attributes
    assert github_attrs.get("http.request.method") == "GET"
    assert github_attrs.get("github.route") == "/commits/abc"
    assert github_attrs.get("http.response.status_code") == 200
    assert "secret-token" not in json.dumps(dict(github_attrs), default=str)

    context = CodeContext(
        file_path="app/sample.py",
        content="def divide(x):\n    return 1 / x\n",
        blob_sha="blob",
        line=2,
        start_line=1,
        end_line=2,
        snippet="   1: def divide(x):\n   2:     return 1 / x",
    )
    valid_patch = json.dumps(
        {
            "file_path": "app/sample.py",
            "unified_diff": "",
            "search": "    return 1 / x",
            "replace": "    return 0 if x == 0 else 1 / x",
            "explanation": "handle zero safely",
            "test_plan": [],
        }
    )
    with patch(
        "app.code_fix.llm.httpx.post",
        return_value=FakeResponse({"message": {"content": valid_patch}}),
    ), patch("app.llm_guardrails.time.sleep"):
        with span("llm.test.parent"):
            llm_trace_id = get_current_trace_id()
            generate_patch(
                context,
                {
                    "error_class": "ZeroDivisionError",
                    "message": "division by zero",
                    "environment": "staging",
                    "commit_sha": "a" * 40,
                    "stack_trace": "",
                },
            )
    llm_spans = [
        item for item in get_recorded_spans()
        if item.name in {"llm.generate_patch", "llm.patch.request"}
        and f"{item.context.trace_id:032x}" == llm_trace_id
    ]
    assert {item.name for item in llm_spans} >= {"llm.generate_patch", "llm.patch.request"}
    print("clients   -> GitHub and Ollama spans emitted without secret attributes")

    print(
        "[ok] distributed tracing checks passed "
        "(core spans, SQS, RQ, Lambda, threads, GitHub, LLM)"
    )


if __name__ == "__main__":
    main()
