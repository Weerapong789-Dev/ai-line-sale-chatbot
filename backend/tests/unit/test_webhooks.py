import base64
import hashlib
import hmac
import json

import pytest

from core.config import get_settings
from handlers import line_webhook, meta_webhook


def _line_sig(body: bytes, secret: str) -> str:
    return base64.b64encode(hmac.new(secret.encode(), body, hashlib.sha256).digest()).decode()


def _meta_sig(body: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


# ── LINE ──────────────────────────────────────────────────────────────────────
def test_line_signature_verification():
    body = b'{"events": []}'
    assert line_webhook.verify_signature(body, _line_sig(body, "s3cret"), "s3cret")
    assert not line_webhook.verify_signature(body, _line_sig(body, "other"), "s3cret")
    # An unset secret must never validate (an empty HMAC key is forgeable).
    assert not line_webhook.verify_signature(body, _line_sig(body, ""), "")


def test_line_handler_rejects_bad_signature(env):
    env.setenv("LINE_CHANNEL_SECRET", "s3cret")
    get_settings.cache_clear()
    resp = line_webhook.lambda_handler({"body": '{"events": []}', "headers": {"X-Line-Signature": "bad"}}, None)
    assert resp["statusCode"] == 401


def test_line_handler_accepts_valid_signature_and_ignores_non_text(env, monkeypatch):
    env.setenv("LINE_CHANNEL_SECRET", "s3cret")
    get_settings.cache_clear()
    called = []
    monkeypatch.setattr(line_webhook, "reply", lambda *a: called.append(a))
    body = json.dumps({"events": [{"type": "follow"}, {"type": "message", "message": {"type": "sticker"}}]})
    event = {"body": body, "headers": {"x-line-signature": _line_sig(body.encode(), "s3cret")}}
    assert line_webhook.lambda_handler(event, None)["statusCode"] == 200
    assert called == []


def test_line_skip_signature_check_is_opt_in(env):
    env.setenv("SKIP_SIGNATURE_CHECK", "true")
    get_settings.cache_clear()
    assert line_webhook.lambda_handler({"body": '{"events": []}', "headers": {}}, None)["statusCode"] == 200


# ── Meta ──────────────────────────────────────────────────────────────────────
def test_meta_signature_verification():
    body = b'{"object": "page"}'
    assert meta_webhook.verify_signature(body, _meta_sig(body, "app"), "app")
    assert not meta_webhook.verify_signature(body, _meta_sig(body, "nope"), "app")
    assert not meta_webhook.verify_signature(body, "md5=abc", "app")


def test_meta_verification_handshake(env):
    env.setenv("META_VERIFY_TOKEN", "verify-me")
    get_settings.cache_clear()
    params = {"hub.mode": "subscribe", "hub.verify_token": "verify-me", "hub.challenge": "42"}
    event = {"requestContext": {"http": {"method": "GET"}}, "queryStringParameters": params}
    assert meta_webhook.lambda_handler(event, None) == {"statusCode": 200, "body": "42"}

    params["hub.verify_token"] = "wrong"
    assert meta_webhook.lambda_handler(event, None)["statusCode"] == 403


def test_meta_verification_fails_without_configured_token(env):
    params = {"hub.mode": "subscribe", "hub.verify_token": "", "hub.challenge": "42"}
    event = {"requestContext": {"http": {"method": "GET"}}, "queryStringParameters": params}
    assert meta_webhook.lambda_handler(event, None)["statusCode"] == 403


def test_meta_post_requires_valid_signature_when_secret_set(env):
    env.setenv("META_APP_SECRET", "app")
    get_settings.cache_clear()
    body = json.dumps({"object": "page", "entry": []})
    bad = {"body": body, "headers": {"X-Hub-Signature-256": "sha256=deadbeef"}}
    good = {"body": body, "headers": {"X-Hub-Signature-256": _meta_sig(body.encode(), "app")}}
    assert meta_webhook.lambda_handler(bad, None)["statusCode"] == 401
    assert meta_webhook.lambda_handler(good, None)["statusCode"] == 200


def _signed_meta_event(env, payload: str, secret: str = "app") -> dict:
    env.setenv("META_APP_SECRET", secret)
    get_settings.cache_clear()
    return {"body": payload, "headers": {"X-Hub-Signature-256": _meta_sig(payload.encode(), secret)}}


def test_meta_post_fails_closed_without_app_secret(env):
    """No META_APP_SECRET configured → every POST is rejected (previously accepted unsigned)."""
    resp = meta_webhook.lambda_handler({"body": json.dumps({"object": "page", "entry": []})}, None)
    assert resp["statusCode"] == 401


def test_meta_post_skip_flag_allows_unsigned_for_local_debugging(env):
    env.setenv("SKIP_SIGNATURE_CHECK", "true")
    get_settings.cache_clear()
    resp = meta_webhook.lambda_handler({"body": json.dumps({"object": "page", "entry": []})}, None)
    assert resp["statusCode"] == 200


def test_meta_post_rejects_unknown_object(env):
    event = _signed_meta_event(env, '{"object": "whatsapp"}')
    assert meta_webhook.lambda_handler(event, None)["statusCode"] == 400


@pytest.mark.parametrize("payload", ["[]", '"text"', "123", "not json"])
def test_meta_post_rejects_non_object_payload(env, payload):
    assert meta_webhook.lambda_handler(_signed_meta_event(env, payload), None)["statusCode"] == 400


def test_meta_post_tolerates_malformed_entries(env):
    payload = json.dumps({"object": "page", "entry": [None, {"messaging": "oops"}, {"messaging": [None]}]})
    assert meta_webhook.lambda_handler(_signed_meta_event(env, payload), None)["statusCode"] == 200


# ── LINE payload / source handling ────────────────────────────────────────────
@pytest.mark.parametrize("payload", ["[]", '{"events": "x"}', '"text"', "{bad json"])
def test_line_rejects_non_object_payload_with_400(env, payload):
    env.setenv("SKIP_SIGNATURE_CHECK", "true")
    get_settings.cache_clear()
    assert line_webhook.lambda_handler({"body": payload, "headers": {}}, None)["statusCode"] == 400


def _text_event(source: dict) -> dict:
    return {"type": "message", "replyToken": "r", "source": source, "message": {"type": "text", "text": "สวัสดี"}}


@pytest.mark.parametrize(
    "source",
    [
        {"type": "group", "groupId": "Cgroup", "userId": "U1"},
        {"type": "room", "roomId": "Rroom", "userId": "U1"},
        {"type": "user"},  # no userId
    ],
)
def test_line_ignores_group_room_and_anonymous_sources(source, monkeypatch):
    """Group/room messages are neither answered, logged nor remembered."""
    import agent.graph

    def fail(*args, **kwargs):
        raise AssertionError("must not be called for non 1:1 chats")

    monkeypatch.setattr(agent.graph, "chat_serverless", fail)
    monkeypatch.setattr(line_webhook, "reply", fail)
    monkeypatch.setattr(line_webhook, "start_loading", fail)
    line_webhook.process_event(_text_event(source))


def test_line_answers_one_to_one_chat_keyed_by_user_id(env, monkeypatch):
    import agent.graph
    from repositories import bot_settings

    calls = {}
    monkeypatch.setattr(bot_settings, "is_bot_enabled", lambda cid: True)
    monkeypatch.setattr(line_webhook, "start_loading", lambda *a, **k: None)
    monkeypatch.setattr(line_webhook, "reply", lambda token, text: calls.update(reply=(token, text)))
    monkeypatch.setattr(agent.graph, "chat_serverless", lambda **kw: calls.update(chat=kw) or "ตอบกลับ")
    line_webhook.process_event(_text_event({"type": "user", "userId": "U123"}))
    assert calls["chat"]["session_id"] == calls["chat"]["user_id"] == "U123"
    assert calls["reply"] == ("r", "ตอบกลับ")
