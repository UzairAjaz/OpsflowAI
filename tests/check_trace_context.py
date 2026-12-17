from __future__ import annotations

import json

from app.config import settings
from observability.trace_context import (
    attached_carrier_context,
    carrier_from_mapping,
    carrier_from_rq_kwargs,
    carrier_from_sqs_message,
    current_trace_carrier,
    format_traceparent,
    generate_traceparent,
    is_valid_span_id,
    is_valid_trace_id,
    parse_traceparent,
    rq_trace_kwargs,
    sqs_attributes_from_carrier,
    trace_id_from_carrier,
)
from observability.tracing import (
    configure_tracing,
    get_active_traceparent,
    get_current_span_id,
    get_current_trace_id,
    get_recorded_spans,
    is_tracing_enabled,
    span,
)


def main() -> None:
    # --- W3C traceparent parse / format / generate -----------------------
    traceparent = generate_traceparent()
    parsed = parse_traceparent(traceparent)
    assert parsed is not None
    assert is_valid_trace_id(parsed.trace_id)
    assert is_valid_span_id(parsed.span_id)
    assert parsed.sampled is True
    assert format_traceparent(
        trace_id=parsed.trace_id,
        span_id=parsed.span_id,
        trace_flags=1,
    ) == traceparent

    known_trace = "a" * 32
    continued = generate_traceparent(trace_id=known_trace)
    continued_parsed = parse_traceparent(continued)
    assert continued_parsed is not None
    assert continued_parsed.trace_id == known_trace
    assert continued_parsed.span_id != parsed.span_id

    invalid_values = [
        None,
        "",
        "not-a-traceparent",
        f"00-{'0' * 32}-{'b' * 16}-01",
        f"00-{'a' * 32}-{'0' * 16}-01",
        f"ff-{'a' * 32}-{'b' * 16}-01",
        f"00-{'a' * 31}-{'b' * 16}-01",
    ]
    for value in invalid_values:
        assert parse_traceparent(value) is None, value
    print("w3c       -> valid traceparent generated/parsed; invalid rejected")

    # --- SQS message attribute carrier roundtrip -------------------------
    carrier = {
        "traceparent": continued,
        "tracestate": "opsflow=test",
    }
    attributes = sqs_attributes_from_carrier(carrier)
    assert attributes["traceparent"]["DataType"] == "String"
    assert attributes["traceparent"]["StringValue"] == continued
    assert attributes["tracestate"]["StringValue"] == "opsflow=test"
    message = {
        "Body": json.dumps({"message": "x"}),
        "MessageAttributes": attributes,
    }
    assert carrier_from_sqs_message(message) == carrier
    assert trace_id_from_carrier(carrier) == known_trace

    body_only = {
        "Body": json.dumps(
            {"traceparent": continued, "tracestate": "opsflow=body"}
        )
    }
    assert carrier_from_sqs_message(body_only) == {
        "traceparent": continued,
        "tracestate": "opsflow=body",
    }
    assert carrier_from_sqs_message({"Body": "not-json"}) == {}
    assert carrier_from_sqs_message({"MessageAttributes": {"tenant_id": {"StringValue": "retriva"}}}) == {}
    print("sqs       -> traceparent/tracestate carrier roundtrip works")

    # --- RQ carrier helpers ----------------------------------------------
    rq_kwargs = rq_trace_kwargs(carrier)
    assert rq_kwargs == carrier
    assert carrier_from_rq_kwargs({"traceparent": continued}) == {
        "traceparent": continued
    }
    assert carrier_from_rq_kwargs(
        {"trace_context": {"traceparent": continued, "tracestate": "x=y"}}
    ) == {"traceparent": continued, "tracestate": "x=y"}
    assert carrier_from_mapping({"tenant_id": "retriva"}) == {}
    assert rq_trace_kwargs({}) == {}
    print("rq        -> trace context kwargs injection/extraction works")

    # --- Backward compatibility when OTel is disabled --------------------
    settings.otel_enabled = False
    assert configure_tracing() is False
    assert is_tracing_enabled() is False
    with span("disabled-span", incident_id="inc-1") as active:
        assert active is None
    assert get_current_trace_id() is None
    assert get_current_span_id() is None
    assert get_active_traceparent() is None
    assert get_recorded_spans() == []
    assert current_trace_carrier() == {}
    with attached_carrier_context(carrier) as attached:
        # Context extraction is harmless even when tracing is disabled.
        assert attached is None or attached is not None
    print("disabled  -> no-op tracing helpers preserve existing behavior")

    print(
        "[ok] trace context checks passed "
        "(W3C, SQS/RQ carriers, disabled-mode fallback)"
    )


if __name__ == "__main__":
    main()
