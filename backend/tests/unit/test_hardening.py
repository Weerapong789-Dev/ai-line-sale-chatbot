"""Tests for the security / reliability hardening (input validation, limits, upserts, fallbacks)."""

import json

import pytest

from agent import prompt_store
from core.config import get_settings
from core.validation import MAX_MESSAGE_CHARS
from handlers import chat_api
from repositories import bot_settings
from repositories.chat_history import ChatHistory
from repositories.persona_memory import PersonaMemory, single_value_memory_id


def _call(method: str, path: str, body=None, raw: str | None = None, query: dict | None = None):
    event = {
        "routeKey": f"{method} {path}",
        "body": raw if raw is not None else json.dumps(body if body is not None else {}),
        "queryStringParameters": query,
    }
    resp = chat_api.lambda_handler(event, None)
    return resp["statusCode"], json.loads(resp["body"])


# ── Non-object / malformed bodies ─────────────────────────────────────────────
@pytest.mark.parametrize("raw", ["[]", '"text"', "42", "null"])
def test_non_object_json_body_is_400_not_500(raw):
    status, body = _call("POST", "/bot-controls", raw=raw)
    if raw == "null":  # `null` body is treated as empty → field validation error
        assert status == 400
    else:
        assert (status, body) == (400, {"error": "JSON body must be a JSON object"})


# ── /bot-controls strict boolean ──────────────────────────────────────────────
@pytest.mark.parametrize("value", ["false", "true", 0, 1, None, "", []])
def test_bot_controls_rejects_non_boolean(ddb, value):
    status, body = _call("POST", "/bot-controls", {"conversation_id": "U1", "bot_enabled": value})
    assert status == 400 and "boolean" in body["error"]
    assert bot_settings.is_bot_enabled("U1") is True  # unchanged


def test_bot_controls_string_false_no_longer_enables_bot(ddb):
    bot_settings.set_bot_enabled("U2", False)
    _call("POST", "/bot-controls", {"conversation_id": "U2", "bot_enabled": "false"})
    assert bot_settings.is_bot_enabled("U2") is False


@pytest.mark.parametrize("cid", ["has space", "a/b", "x" * 129, 123])
def test_bot_controls_rejects_invalid_conversation_id(ddb, cid):
    assert _call("POST", "/bot-controls", {"conversation_id": cid, "bot_enabled": True})[0] == 400


# ── /memory validation ────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "patch, fragment",
    [
        ({"category": "shoe_size"}, "category must be one of"),
        ({"score": 1.5}, "score"),
        ({"score": -0.1}, "score"),
        ({"score": "high"}, "score"),
        ({"score": True}, "score"),
        ({"content": "x" * 501}, "at most 500"),
        ({"content": 123}, "must be a string"),
        ({"user_id": "bad id"}, "user_id"),
        ({"source": "s" * 33}, "at most 32"),
    ],
)
def test_memory_validation(ddb, patch, fragment):
    body = {"user_id": "U3", "category": "allergy", "content": "แพ้ยาชา", "score": 0.9, **patch}
    status, resp = _call("POST", "/memory", body)
    assert status == 400 and fragment in resp["error"]
    assert PersonaMemory("U3").get_all() == []


def test_memory_accepts_valid_payload(ddb):
    status, resp = _call("POST", "/memory", {"user_id": "U3", "category": "allergy", "content": "แพ้ยาชา"})
    assert status == 200 and resp["memory_id"].startswith("MEM-")


# ── /chat limits ──────────────────────────────────────────────────────────────
def test_chat_rejects_oversized_message(ddb):
    status, resp = _call("POST", "/chat", {"message": "x" * (MAX_MESSAGE_CHARS + 1)})
    assert status == 400 and str(MAX_MESSAGE_CHARS) in resp["error"]


@pytest.mark.parametrize("field", ["session_id", "user_id"])
def test_chat_rejects_invalid_ids(ddb, field):
    assert _call("POST", "/chat", {"message": "hi", field: "../../etc"})[0] == 400


def test_chat_rejects_non_string_message(ddb):
    assert _call("POST", "/chat", {"message": {"nested": True}})[0] == 400


def test_insights_rejects_invalid_id_without_echoing_it(ddb):
    status, resp = _call("GET", "/insights", query={"conversation_id": "<script>"})
    assert status == 400 and "<script>" not in resp["error"]


# ── Newest-first history for insight detection ────────────────────────────────
def test_get_all_messages_returns_latest_window_in_order(ddb, monkeypatch):
    from repositories import chat_history

    ids = iter(range(1, 10_000))

    class FixedClock:
        @staticmethod
        def now(tz=None):
            from datetime import datetime, timedelta

            return datetime(2026, 1, 1, tzinfo=tz) + timedelta(seconds=next(ids))

    monkeypatch.setattr(chat_history, "datetime", FixedClock)
    ch = ChatHistory("U-long", user_id="U-long", agent_id="a", source="line")
    for i in range(1, 211):
        ch.append("user", f"msg {i}")
    bot_settings.set_bot_enabled("U-long", True)  # "#SETTINGS" must never be returned

    msgs = ch.get_all_messages(limit=200)
    assert len(msgs) == 200
    assert msgs[0]["message"] == "msg 11" and msgs[-1]["message"] == "msg 210"
    assert [m["message_id"] for m in msgs] == sorted(m["message_id"] for m in msgs)


# ── Memory upsert / de-duplication ────────────────────────────────────────────
def test_single_value_category_is_replaced_not_appended(ddb):
    mem = PersonaMemory("U-mem")
    first = mem.save("skin_type", "ผิวมัน", score=0.8)
    second = mem.save("skin_type", "ผิวแห้ง", score=0.9)
    assert first == second == single_value_memory_id("skin_type")

    items = mem.get_by_category("skin_type")
    assert len(items) == 1 and items[0]["content"] == "ผิวแห้ง"
    assert items[0]["created_at"] <= items[0]["updated_at"]


def test_multi_value_category_deduplicates_same_fact(ddb):
    mem = PersonaMemory("U-dup")
    a = mem.save("allergy", "แพ้  Lidocaine", score=0.9)
    b = mem.save("allergy", "แพ้ lidocaine ", score=1.0)  # same fact, different spacing/case
    c = mem.save("allergy", "แพ้ Retinol", score=1.0)
    assert a == b and a != c
    allergies = {m["memory_id"]: m for m in mem.get_by_category("allergy")}
    assert len(allergies) == 2
    assert float(allergies[a]["score"]) == 1.0  # kept the higher score


def test_repeated_tool_calls_do_not_grow_memory(ddb):
    from agent import tools

    ddb.seed_prompt_table("ap-southeast-1", None)
    tools.current_user_id.set("U-tool")
    for _ in range(3):
        tools.analyze_skin_concern.invoke({"concern": "หน้ามัน เป็นสิว"})
    categories = [m["category"] for m in PersonaMemory("U-tool").get_all()]
    assert sorted(categories) == ["goal", "skin_type"]


# ── Fallback system prompt ────────────────────────────────────────────────────
def test_fallback_prompt_when_dynamodb_fails(env, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("DynamoDB unavailable")

    monkeypatch.setattr(prompt_store, "query_all", boom)
    assert prompt_store.base_system() == prompt_store.FALLBACK_SYSTEM_PROMPT


def test_fallback_prompt_when_base_prompt_missing(ddb):
    # Tables exist but nothing is seeded for this agent.
    assert prompt_store.base_system() == prompt_store.FALLBACK_SYSTEM_PROMPT
    from agent import graph

    assert graph.build_system_prompt("anonymous").startswith("You are the customer-service assistant")


# ── LLM client limits ─────────────────────────────────────────────────────────
def test_chat_llm_uses_explicit_timeout_and_retries(env, monkeypatch):
    import langchain_anthropic

    from agent import graph

    captured = {}
    monkeypatch.setattr(langchain_anthropic, "ChatAnthropic", lambda **kw: captured.update(kw))
    env.setenv("ANTHROPIC_TIMEOUT_SECONDS", "12")
    get_settings.cache_clear()
    graph.build_llm()
    assert captured["timeout"] == 12.0
    assert captured["max_retries"] == 1
    assert captured["max_tokens"] == 1024


def test_insight_client_uses_explicit_timeout_and_retries(env, monkeypatch):
    import anthropic

    from services import insight_detection

    captured = {}
    monkeypatch.setattr(anthropic, "Anthropic", lambda **kw: captured.update(kw))
    insight_detection.build_client()
    assert captured == {"timeout": 45.0, "max_retries": 1}


def test_invalid_numeric_env_falls_back_to_default(env):
    env.setenv("HISTORY_WINDOW", "lots")
    env.setenv("ANTHROPIC_TIMEOUT_SECONDS", "-5")
    get_settings.cache_clear()
    s = get_settings()
    assert s.history_window == 20 and s.chat_timeout_seconds == 25.0
