import json

from core.config import get_settings
from handlers import chat_api
from repositories import bot_settings
from repositories.chat_history import ChatHistory
from repositories.dynamodb import scan_all, table
from repositories.persona_memory import PersonaMemory


def _call(method: str, path: str, body: dict | None = None, query: dict | None = None) -> tuple[int, dict]:
    event = {"routeKey": f"{method} {path}", "body": json.dumps(body or {}), "queryStringParameters": query}
    resp = chat_api.lambda_handler(event, None)
    return resp["statusCode"], json.loads(resp["body"])


# ── Repositories ──────────────────────────────────────────────────────────────
def test_chat_history_window_ignores_settings_record(ddb):
    ch = ChatHistory("U1", user_id="U1", agent_id="a", source="line")
    ch.append("user", "สวัสดีค่ะ")
    ch.append("assistant", "สวัสดีค่ะ ยินดีให้บริการ")
    bot_settings.set_bot_enabled("U1", True)  # writes the "#SETTINGS" control item

    assert ch.get_window(limit=10) == [
        {"role": "user", "content": "สวัสดีค่ะ"},
        {"role": "assistant", "content": "สวัสดีค่ะ ยินดีให้บริการ"},
    ]
    assert [m["role"] for m in ch.get_all_messages()] == ["user", "assistant"]


def test_chat_history_recovers_metadata(ddb):
    ChatHistory("C1", user_id="U9", agent_id="agent-x", source="chat").append("user", "hi")
    ch = ChatHistory("C1")
    assert (ch.user_id, ch.agent_id, ch.source) == ("U9", "agent-x", "chat")


def test_bot_settings_default_enabled_and_toggle(ddb):
    assert bot_settings.is_bot_enabled("U2") is True
    bot_settings.set_bot_enabled("U2", False, handoff=True)
    assert bot_settings.is_bot_enabled("U2") is False

    conv = table(get_settings().insight_conv_table).get_item(Key={"conversation_id": "U2"})["Item"]
    assert conv["bot_enabled"] is False
    assert conv["is_agent_ghosting"] is True


def test_persona_memory_block_pins_allergies_first(ddb):
    mem = PersonaMemory("U3")
    mem.save("budget", "งบ 5,000 บาท", score=0.5)
    mem.save("allergy", "แพ้ lidocaine", score=1.0)
    mem.save("skin_type", "ผิวมัน", score=0.9)

    block = PersonaMemory.as_system_block(mem.get_all())
    lines = block.splitlines()
    assert lines[0].startswith("CRITICAL")
    assert lines[1].endswith("แพ้ lidocaine")
    assert block.index("ผิวมัน") < block.index("งบ 5,000 บาท")  # sorted by score


def test_scan_all_follows_pagination():
    class FakeTable:
        def __init__(self):
            self.calls = []

        def scan(self, **kwargs):
            self.calls.append(kwargs)
            if "ExclusiveStartKey" not in kwargs:
                return {"Items": [{"id": 1}], "LastEvaluatedKey": {"id": 1}}
            return {"Items": [{"id": 2}]}

    fake = FakeTable()
    assert scan_all(fake) == [{"id": 1}, {"id": 2}]
    assert fake.calls[1] == {"ExclusiveStartKey": {"id": 1}}


# ── REST API ──────────────────────────────────────────────────────────────────
def test_bot_controls_updates_both_tables(ddb):
    status, body = _call("POST", "/bot-controls", {"conversation_id": "U4", "bot_enabled": False})
    assert (status, body) == (200, {"updated": True})
    assert bot_settings.is_bot_enabled("U4") is False


def test_bot_controls_validation(ddb):
    assert _call("POST", "/bot-controls", {"bot_enabled": True})[0] == 400
    assert _call("POST", "/bot-controls", {"conversation_id": "U4"})[0] == 400


def test_memory_save_and_delete(ddb):
    status, body = _call("POST", "/memory", {"user_id": "U5", "category": "skin_type", "content": "ผิวแห้ง"})
    assert status == 200 and body["memory_id"].startswith("MEM-")
    assert _call("DELETE", "/memory", {"user_id": "U5", "memory_id": body["memory_id"]}) == (200, {"deleted": True})
    assert PersonaMemory("U5").get_all() == []
    assert _call("POST", "/memory", {"user_id": "U5", "category": "x"})[0] == 400


def test_dashboard_data_returns_all_conversations(ddb):
    conv_tbl = table(get_settings().insight_conv_table)
    msg_tbl = table(get_settings().insight_msg_table)
    for i in range(3):
        conv_tbl.put_item(Item={"conversation_id": f"C{i}", "status": "Inquired"})
        msg_tbl.put_item(Item={"conversation_id": f"C{i}", "message_id": "MSG-1", "role": "user"})

    status, body = _call("GET", "/dashboard-data")
    assert status == 200
    assert sorted(c["conversation_id"] for c in body["conversations"]) == ["C0", "C1", "C2"]
    assert len(body["messages"]) == 3


def test_insights_endpoint(ddb):
    assert _call("GET", "/insights", query={})[0] == 400
    assert _call("GET", "/insights", query={"conversation_id": "missing"})[0] == 404


def test_removed_prompt_refresh_route_is_not_found(ddb):
    assert _call("POST", "/prompts/refresh")[0] == 404


def test_chat_requires_message(ddb):
    assert _call("POST", "/chat", {"message": "  "}) == (400, {"error": "message is required"})


def test_invalid_json_body():
    resp = chat_api.lambda_handler({"routeKey": "POST /chat", "body": "{not json"}, None)
    assert resp["statusCode"] == 400
