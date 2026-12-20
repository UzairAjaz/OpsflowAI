from __future__ import annotations

import base64
import gzip
import importlib.util
import json
import os
import pathlib

HANDLER_PATH = (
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

_spec = importlib.util.spec_from_file_location("opsflow_cloudwatch_handler", HANDLER_PATH)
assert _spec is not None and _spec.loader is not None
handler_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(handler_module)

TRACEBACK = "\n".join(
    [
        "Traceback (most recent call last):",
        '  File "/app/app/usage.py", line 4, in average_cost_per_request',
        "    return total_cost_usd / request_count",
        "ZeroDivisionError: division by zero",
    ]
)
COMMIT = "adfb01a6beca302dfc574fe57c4b8539638f272b"


def check_parse_raw() -> None:
    record = handler_module.parse_raw_log(TRACEBACK)
    assert record is not None
    assert record["error_class"] == "ZeroDivisionError"
    assert record["file"] == "/app/app/usage.py"
    assert record["line"] == 4
    assert record["source_format"] == "raw"
    assert record["raw_log"] == TRACEBACK
    assert record["message"] == "ZeroDivisionError: division by zero"
    print("raw traceback ->", record["error_class"], record["file"], record["line"])

    access = handler_module.parse_raw_log(
        'INFO:     127.0.0.1:5000 - "GET /api/query HTTP/1.1" 500 Internal Server Error'
    )
    assert access is not None
    assert access["status_code"] == 500
    assert access["path"] == "/api/query"
    assert access["level"] == "ERROR"
    print("raw uvicorn 5xx ->", access["status_code"], access["path"])

    plain = handler_module.parse_raw_log("ERROR: database connection exhausted")
    assert plain is not None
    assert plain["level"] == "ERROR"
    assert "database connection exhausted" in plain["message"]
    print("raw plain error ->", plain["message"])

    assert handler_module.parse_raw_log("INFO: service started") is None
    print("raw info line -> skipped")


def check_message_fields() -> None:
    record = handler_module.parse_raw_log(TRACEBACK)
    assert record is not None
    message = handler_module.build_alert_message(
        record,
        {"logGroup": "/opsflow/retriva-api", "logStream": "retriva-api"},
        {"timestamp": 1_700_000_000_000, "id": "raw-1"},
        "retriva-api",
    )
    assert message["analysis_only"] is True
    assert message["source_format"] == "raw"
    assert message["raw_log"] == TRACEBACK
    print("raw without commit -> analysis_only", message["analysis_only"])

    with_sha = f"commit_sha={COMMIT}\n{TRACEBACK}"
    record = handler_module.parse_raw_log(with_sha)
    assert record is not None
    message = handler_module.build_alert_message(
        record,
        {"logGroup": "/opsflow/retriva-api", "logStream": "retriva-api"},
        {"timestamp": 1_700_000_000_000, "id": "raw-2"},
        "retriva-api",
    )
    assert message["commit_sha"] == COMMIT
    assert message["analysis_only"] is False
    print("raw with commit+file+line -> analysis_only", message["analysis_only"])


def check_handler() -> None:
    json_record = {
        "level": "ERROR",
        "message": "division by zero",
        "error_class": "ZeroDivisionError",
        "file": "app/usage.py",
        "line": 4,
        "commit_sha": COMMIT,
        "service": "retriva-api",
        "environment": "staging",
    }
    payload = {
        "messageType": "DATA_MESSAGE",
        "logGroup": "/opsflow/retriva-api",
        "logStream": "retriva-api",
        "logEvents": [
            {
                "id": "1",
                "timestamp": 1_700_000_000_000,
                "message": json.dumps(json_record),
            },
            {
                "id": "2",
                "timestamp": 1_700_000_000_001,
                "message": "Traceback (most recent call last):",
            },
            {
                "id": "3",
                "timestamp": 1_700_000_000_002,
                "message": '  File "/app/app/usage.py", line 4, in average_cost_per_request',
            },
            {
                "id": "4",
                "timestamp": 1_700_000_000_003,
                "message": "    return total_cost_usd / request_count",
            },
            {
                "id": "5",
                "timestamp": 1_700_000_000_004,
                "message": "ZeroDivisionError: division by zero",
            },
            {
                "id": "6",
                "timestamp": 1_700_000_000_005,
                "message": "INFO: health check passed",
            },
        ],
    }
    event = {
        "awslogs": {
            "data": base64.b64encode(
                gzip.compress(json.dumps(payload).encode("utf-8"))
            ).decode("ascii")
        }
    }

    captured: list[dict] = []
    original_send = handler_module._send_batch
    handler_module._send_batch = lambda messages: (
        captured.extend(messages),
        len(messages),
    )[1]
    try:
        result = handler_module.handler(event, None)
    finally:
        handler_module._send_batch = original_send

    assert result["forwarded"] == 2, result
    assert captured[0]["source_format"] == "json"
    assert captured[0]["analysis_only"] is False
    assert captured[1]["source_format"] == "raw"
    assert captured[1]["analysis_only"] is True
    assert captured[1]["error_class"] == "ZeroDivisionError"
    print("handler batch ->", result["forwarded"], "forwarded,", len(captured), "captured")


def main() -> None:
    check_parse_raw()
    check_message_fields()
    check_handler()
    print("lambda raw fallback: PASS")


if __name__ == "__main__":
    main()
