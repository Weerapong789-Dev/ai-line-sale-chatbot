import base64
import json
from decimal import Decimal

from core import http
from core.config import get_settings


def test_table_names_follow_stage(env):
    s = get_settings()
    assert s.stage == "test"
    assert s.chat_table == "chat-conversations-store-test"
    assert s.prompt_table == "prompts-setup-test"
    assert s.insight_conv_table == "chat-insights-conv-test"
    assert s.agent_id == "test-agent"


def test_env_overrides_and_flags(env):
    env.setenv("DYNAMODB_TABLE", "custom-table")
    env.setenv("ENABLE_INSIGHT_DETECTION", "TRUE")
    env.setenv("HISTORY_WINDOW", "7")
    get_settings.cache_clear()
    s = get_settings()
    assert s.chat_table == "custom-table"
    assert s.enable_insight_detection is True
    assert s.history_window == 7
    assert s.skip_signature_check is False  # secure default


def test_route_key_strips_stage_prefix():
    event = {"requestContext": {"http": {"method": "get", "path": "/dev/dashboard-data"}, "stage": "dev"}}
    assert http.route_key(event) == "GET /dashboard-data"
    assert http.route_key({"routeKey": "POST /chat"}) == "POST /chat"


def test_body_parsing_handles_base64_and_dict():
    payload = {"message": "hi"}
    encoded = base64.b64encode(json.dumps(payload).encode()).decode()
    assert http.parse_json_body({"body": encoded, "isBase64Encoded": True}) == payload
    assert http.parse_json_body({"body": payload}) == payload
    assert http.raw_body({"body": encoded, "isBase64Encoded": True}) == json.dumps(payload).encode()


def test_json_safe_converts_decimals():
    assert http.json_safe({"a": [Decimal("1.5"), {"b": Decimal("2")}]}) == {"a": [1.5, {"b": 2.0}]}
