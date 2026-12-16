from __future__ import annotations

import hashlib
import hmac
import time

from app.config import settings

SIGNATURE_HEADER = settings.webhook_signature_header
SLACK_MAX_CLOCK_SKEW_SECONDS = 300

def _digest(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()

def sign_payload(secret: str, body: bytes) -> str:

    return f"sha256={_digest(secret, body)}"

def verify_hmac_sha256(secret: str, body: bytes, signature_header: str | None) -> bool:

    if not signature_header:
        return False
    provided = signature_header.split("=", 1)[-1].strip()
    if not provided:
        return False
    return hmac.compare_digest(_digest(secret, body), provided)

def verify_slack_signature(
    signing_secret: str, timestamp: str | None, body: bytes, signature: str | None
) -> bool:
    """Verify a Slack request signature, failing closed on missing config.

    Slack signs ``v0:{timestamp}:{raw_body}`` with the app signing secret.
    Reject missing secrets, missing headers, malformed timestamps, stale
    requests outside the 5-minute clock-skew window, and invalid signatures.
    """
    if not signing_secret:
        return False
    if not timestamp or not signature:
        return False
    try:
        request_timestamp = int(timestamp)
    except (TypeError, ValueError):
        return False
    if abs(int(time.time()) - request_timestamp) > SLACK_MAX_CLOCK_SKEW_SECONDS:
        return False
    base = b"v0:" + timestamp.encode() + b":" + body
    expected = "v0=" + hmac.new(
        signing_secret.encode(), base, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature)

def parse_tenant_api_keys(raw: str) -> dict[str, str]:

    mapping: dict[str, str] = {}
    for pair in raw.split(","):
        pair = pair.strip()
        if not pair or ":" not in pair:
            continue

        parts = pair.split(":")
        if len(parts) >= 3:
            tenant, _role, *key_parts = parts
            key = ":".join(key_parts)
        else:
            tenant, key = parts

        if tenant.strip() and key.strip():
            mapping[key.strip()] = tenant.strip()
    return mapping

def authenticate_api_key(raw_keys: str, api_key: str | None) -> str | None:

    mapping = parse_tenant_api_keys(raw_keys)
    if not mapping:
        return "default"
    if api_key and api_key in mapping:
        return mapping[api_key]
    return None
