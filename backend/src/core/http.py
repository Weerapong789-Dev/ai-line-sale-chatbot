"""core/http.py — API Gateway (HTTP API v2) request/response helpers."""

from __future__ import annotations

import base64
import json
from decimal import Decimal
from typing import Any

from core.validation import require_object

_JSON_HEADERS = {
    "Content-Type": "application/json; charset=utf-8",
    "Access-Control-Allow-Origin": "*",
}


def json_safe(value: Any) -> Any:
    """Recursively convert DynamoDB ``Decimal`` values to ``float`` for JSON output."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, list):
        return [json_safe(v) for v in value]
    if isinstance(value, dict):
        return {k: json_safe(v) for k, v in value.items()}
    return value


def ok(body: dict) -> dict:
    return {"statusCode": 200, "headers": _JSON_HEADERS, "body": json.dumps(body, ensure_ascii=False)}


def error(status: int, message: str) -> dict:
    return {
        "statusCode": status,
        "headers": _JSON_HEADERS,
        "body": json.dumps({"error": message}, ensure_ascii=False),
    }


def text(status: int, body: str) -> dict:
    """Plain-text response (used by webhook endpoints)."""
    return {"statusCode": status, "body": body}


def raw_body(event: dict) -> bytes:
    """Return the exact request body bytes — needed for webhook signature checks."""
    body = event.get("body") or ""
    if event.get("isBase64Encoded"):
        return base64.b64decode(body)
    return body.encode("utf-8") if isinstance(body, str) else body


def parse_json_body(event: dict) -> dict:
    """
    Parse a JSON object body; a dict body (direct Lambda invocation) is returned as-is.

    Raises ``json.JSONDecodeError`` for malformed JSON and ``BadRequest`` when the
    body is valid JSON but not an object (e.g. ``[]`` or ``"text"``).
    """
    body = event.get("body") or "{}"
    if isinstance(body, dict):
        return body
    if event.get("isBase64Encoded"):
        body = base64.b64decode(body).decode("utf-8")
    return require_object(json.loads(body))


def lower_headers(event: dict) -> dict[str, str]:
    return {k.lower(): v for k, v in (event.get("headers") or {}).items()}


def http_method(event: dict) -> str:
    return (event.get("requestContext", {}).get("http", {}).get("method") or event.get("httpMethod") or "POST").upper()


def route_key(event: dict) -> str:
    """Return ``"METHOD /path"`` for HTTP API v2, REST API v1 or direct invocations."""
    if event.get("routeKey") and event["routeKey"] != "$default":
        return event["routeKey"]
    path = event.get("requestContext", {}).get("http", {}).get("path") or event.get("path") or "/chat"
    stage = event.get("requestContext", {}).get("stage", "")
    if stage and path.startswith(f"/{stage}/"):
        path = path[len(f"/{stage}") :]
    return f"{http_method(event)} {path}"
