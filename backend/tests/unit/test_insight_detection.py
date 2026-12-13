from decimal import Decimal

from core.config import get_settings
from repositories import bot_settings
from repositories.dynamodb import table
from services import insight_detection as insight

MESSAGES = [
    {"message_id": "#SETTINGS", "bot_enabled": True},
    {
        "message_id": "MSG-1",
        "timestamp": "2026-01-01T10:00:00",
        "role": "user",
        "user_id": "C1",
        "agent_id": "a",
        "source": "chat",
        "message": "สนใจ Botox ค่ะ",
    },
    {
        "message_id": "MSG-2",
        "timestamp": "2026-01-01T10:03:00",
        "role": "assistant",
        "user_id": "C1",
        "agent_id": "a",
        "source": "chat",
        "message": "ได้เลยค่ะ",
    },
]
REAL = MESSAGES[1:]


def test_build_transcript_skips_control_records():
    transcript = insight.build_transcript(MESSAGES)
    assert "#SETTINGS" not in transcript
    assert transcript.splitlines()[0].endswith("Client: สนใจ Botox ค่ะ")
    assert transcript.splitlines()[1].endswith("Admin: ได้เลยค่ะ")


def test_parse_model_json_accepts_fenced_output():
    assert insight.parse_model_json('```json\n{"a": 1}\n```') == {"a": 1}


def test_session_info_and_handle_times():
    info = insight.compute_session_info(REAL)
    assert info["handling_time_total"] == Decimal("3.0")
    assert info["lead_source"] == "chat"
    assert info["is_user_ghosting"] is True and info["is_agent_ghosting"] is False
    assert insight.compute_handle_times(REAL) == {"MSG-1": Decimal("0.0"), "MSG-2": Decimal("3.0")}


def test_detect_and_store_writes_tables_and_hands_off_on_appointment(ddb, monkeypatch):
    model_output = {
        "conversation": {"status": "Booking", "sub_status": "Appointment", "sentiment_score": 0.9},
        "messages": [{"message_id": "MSG-1", "status": "Inquired", "sub_status": "Product"}],
    }
    monkeypatch.setattr(insight, "analyse", lambda transcript: model_output)

    assert insight.detect_and_store("C1", REAL) == model_output

    conv = table(get_settings().insight_conv_table).get_item(Key={"conversation_id": "C1"})["Item"]
    assert conv["status"] == "Booking"
    assert conv["sentiment_score"] == Decimal("0.9")
    assert conv["is_agent_ghosting"] is True
    assert bot_settings.is_bot_enabled("C1") is False

    data = insight.get_all_insights()
    assert [m["message_id"] for m in data["messages"]] == ["MSG-1", "MSG-2"]
    assert insight.get_insight("C1")["messages"][0]["status"] == "Inquired"


def test_detect_and_store_survives_model_errors(ddb, monkeypatch):
    def boom(_):
        raise RuntimeError("model down")

    monkeypatch.setattr(insight, "analyse", boom)
    assert insight.detect_and_store("C2", REAL) is None
    assert insight.detect_and_store("C3", []) is None
