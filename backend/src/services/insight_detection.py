"""
services/insight_detection.py — CRM insight extraction with Claude.

Called after each bot reply (when ``ENABLE_INSIGHT_DETECTION=true``). A small
model labels the conversation and writes two tables:

``chat-insights-conv-<stage>`` (PK ``conversation_id``)
    status, sub_status, sentiment, product interest, pain points, price
    sensitivity, sales strategies, loss/conversion analysis, status journey,
    session timing, lead source, customer name, ghosting flags.
``chat-insights-msg-<stage>`` (PK ``conversation_id``, SK ``message_id``)
    per-message cumulative status/sub_status and response time.
"""

from __future__ import annotations

import json
import time
import urllib.request
from datetime import datetime
from decimal import Decimal

from boto3.dynamodb.conditions import Key

from core.config import TIMEZONE, get_settings
from repositories import bot_settings
from repositories.dynamodb import query_all, scan_all, table

MAX_TOKENS = 8192
ANALYSIS_WINDOW = 60  # most recent messages sent to the model — keeps JSON output < 8k tokens
TTL_DAYS = 90

SYSTEM_PROMPT = """
You are an expert CRM analyst for an aesthetic clinic in Thailand.
Analyse the conversation and return ONE JSON object with two keys: "messages" and "conversation".

"messages" — one entry per message_id, cumulative state AT THAT point:
[{"message_id": "...", "status": "...", "sub_status": "..."}, ...]

"conversation" — full-conversation summary:
{
  "status": "",
  "sub_status": "",
  "sub_status_detail": "",
  "is_converted": "success|failure",
  "sentiment_score": 0.0,
  "product_interest_tags": [],
  "revenue_value": 0,
  "customer_pain_points": [],
  "price_sensitivity_level": "Low|Medium|Medium-High|High",
  "applied_sales_strategies": [],
  "loss_risk_analysis": "",
  "conversion_success_drivers": "",
  "loss_risk_analysis_detail": "",
  "conversion_success_drivers_detail": "",
  "status_level_1": "",
  "status_level_2": "",
  "status_level_3": "",
  "status_level_4": "",
  "status_level_5": ""
}

=== ALLOWED VALUES (use EXACT spelling) ===

STATUS (7 values):
  Inquired | Qualified | Negotiating | Booking | Closed Win | Closed Lost | Observation

SUB_STATUS (10 values):
  Pain Point | Pricing | Objection | Schedule | Deposit | Pending Deposit |
  Ghosting | Product | Appointment | Complaint

PRODUCT_INTEREST_TAGS — pick all that apply from this list only:
  Botox | Filler | Pico Laser | HIFU Lifting | RF Tightening | Biostimulator |
  Skin Booster | IV Drip | Fat Dissolving | Hair Removal | Acne Treatment |
  Consultation | Other

CUSTOMER_PAIN_POINTS — pick all that apply from this list only:
  Acne | Dark Spots | Melasma | Wrinkles | Uneven Skin Tone |
  Large Pores | Dull Skin | Oily Skin | Sensitive Skin | Sagging Skin |
  Skin Texture | Redness | Other

applied_sales_strategies: list of techniques used by the admin, e.g.
  ["Social Proof", "Urgency", "Consultative Selling", "Empathy", "Price Anchoring"]

status_level_1-5: STATUS transitions in chronological order
  - Use STATUS values above only
  - No duplicate consecutive values
  - Stop at final status, fill remaining with ""

=== RULES ===
- messages[].status only moves forward (Inquired → Qualified → Negotiating → Booking → Closed)
- conversation.sub_status: final sub_status at end of conversation
- is_converted: "success" only if status = Closed Win, else "failure"
- sentiment_score: 0.0 = disengaged/angry, 1.0 = enthusiastic/committed
- revenue_value: last quoted/agreed THB price; 0 if none
- product_interest_tags and customer_pain_points: return [] if none detected;
  never invent values outside the allowed lists
- Reply ONLY with valid JSON, no markdown, no explanation
""".strip()

CONV_FIELDS = [
    "status",
    "sub_status",
    "sub_status_detail",
    "is_converted",
    "sentiment_score",
    "product_interest_tags",
    "revenue_value",
    "customer_pain_points",
    "price_sensitivity_level",
    "applied_sales_strategies",
    "loss_risk_analysis",
    "conversion_success_drivers",
    "loss_risk_analysis_detail",
    "conversion_success_drivers_detail",
    "status_level_1",
    "status_level_2",
    "status_level_3",
    "status_level_4",
    "status_level_5",
]


def _conv_table():
    return table(get_settings().insight_conv_table)


def _msg_table():
    return table(get_settings().insight_msg_table)


# ── Pure helpers ──────────────────────────────────────────────────────────────
def to_dynamo(value):
    """Recursively convert ``float`` → ``Decimal`` (boto3 rejects floats)."""
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, list):
        return [to_dynamo(v) for v in value]
    if isinstance(value, dict):
        return {k: to_dynamo(v) for k, v in value.items()}
    return value


def _parse_ts(value) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value))
    except (ValueError, TypeError):
        return None


def build_transcript(messages: list[dict]) -> str:
    lines = []
    for msg in messages:
        mid = str(msg.get("message_id", ""))
        if mid.startswith("#"):  # control records such as #SETTINGS
            continue
        speaker = "Admin" if msg.get("role") in ("admin", "assistant") else "Client"
        content = str(msg.get("message") or msg.get("content", ""))
        if content.startswith("<img"):
            content = "[image]"
        ts = str(msg.get("timestamp", ""))[:16]
        prefix = f"[{ts}] {mid} " if (ts or mid) else ""
        lines.append(f"{prefix}{speaker}: {content}")
    return "\n".join(lines)


def parse_model_json(text: str) -> dict:
    """Parse the model's JSON reply, tolerating a ```json fenced block."""
    cleaned = text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    return json.loads(cleaned)


def compute_session_info(messages: list[dict], fetch_display_name=None) -> dict:
    """Derive session fields from the raw messages (not from the model)."""
    stamps = [t for t in (_parse_ts(m.get("timestamp", "")) for m in messages) if t is not None]
    if stamps:
        start, end = min(stamps), max(stamps)
        handling = Decimal(str(round((end - start).total_seconds() / 60, 1)))
        start_str, end_str = start.strftime("%Y-%m-%dT%H:%M:%S"), end.strftime("%Y-%m-%dT%H:%M:%S")
    else:
        start_str = end_str = ""
        handling = Decimal("0.0")

    # Whoever spoke last is waiting for the other side.
    last_role = messages[-1].get("role", "") if messages else ""
    lead_source = str(messages[0].get("source", "")) if messages else ""
    raw_user_id = next((str(m.get("user_id", "")) for m in messages if m.get("role") == "user"), "")
    if lead_source == "line" and fetch_display_name is not None:
        customer_name = fetch_display_name(raw_user_id)
    else:
        customer_name = raw_user_id

    return {
        "session_start_time": start_str,
        "session_end_time": end_str,
        "handling_time_total": handling,
        "lead_source": lead_source,
        "customer_name": customer_name,
        "agent_id": next((str(m["agent_id"]) for m in messages if m.get("agent_id")), ""),
        "is_user_ghosting": last_role in ("admin", "assistant"),
        "is_agent_ghosting": last_role == "user",
    }


def compute_handle_times(messages: list[dict]) -> dict[str, Decimal]:
    """``{message_id: minutes since the previous message}``."""
    result: dict[str, Decimal] = {}
    prev: datetime | None = None
    for msg in messages:
        mid = str(msg.get("message_id", ""))
        ts = _parse_ts(msg.get("timestamp", ""))
        diff = Decimal(str(round((ts - prev).total_seconds() / 60, 2))) if ts and prev else Decimal("0.0")
        if ts is not None:
            prev = ts
        if mid:
            result[mid] = diff
    return result


# ── External calls ────────────────────────────────────────────────────────────
def fetch_line_display_name(user_id: str) -> str:
    """LINE profile display name; falls back to the user id on any failure."""
    token = get_settings().line_channel_access_token
    if not user_id or not user_id.startswith("U") or not token:
        return user_id
    try:
        req = urllib.request.Request(
            f"https://api.line.me/v2/bot/profile/{user_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            return json.loads(resp.read()).get("displayName", user_id)
    except Exception:  # noqa: BLE001
        return user_id


def build_client():
    """Anthropic client with explicit timeout / bounded retries (no 600 s SDK default)."""
    import anthropic  # imported lazily: only needed when detection is enabled

    settings = get_settings()
    return anthropic.Anthropic(timeout=settings.insight_timeout_seconds, max_retries=settings.llm_max_retries)


def analyse(transcript: str) -> dict:
    resp = build_client().messages.create(
        model=get_settings().insight_model,
        max_tokens=MAX_TOKENS,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": f"Conversation:\n\n{transcript}"}],
    )
    return parse_model_json(resp.content[0].text)


# ── Writers ───────────────────────────────────────────────────────────────────
def _store_conversation(conversation_id: str, conv: dict, session_info: dict, count: int, now: str, ttl: int) -> None:
    attrs: dict = {"updated_at": now, "ttl": ttl, "message_count": count, **session_info}
    for field in CONV_FIELDS:
        if conv.get(field) is not None:
            attrs[field] = to_dynamo(conv[field])

    # update_item (not put_item) so the admin-controlled bot_enabled flag is preserved.
    names = {f"#f{i}": k for i, k in enumerate(attrs)}
    values = {f":v{i}": v for i, v in enumerate(attrs.values())}
    _conv_table().update_item(
        Key={"conversation_id": conversation_id},
        UpdateExpression="SET " + ", ".join(f"#f{i} = :v{i}" for i in range(len(attrs))),
        ExpressionAttributeNames=names,
        ExpressionAttributeValues=values,
    )


def _store_messages(conversation_id: str, messages: list[dict], labels: list[dict], ttl: int) -> None:
    label_map = {lbl["message_id"]: lbl for lbl in labels if lbl.get("message_id")}
    handle_times = compute_handle_times(messages)
    with _msg_table().batch_writer() as batch:
        for msg in messages:
            mid = str(msg.get("message_id", ""))
            if not mid:
                continue
            label = label_map.get(mid, {})
            batch.put_item(
                Item={
                    "conversation_id": conversation_id,
                    "message_id": mid,
                    "timestamp": str(msg.get("timestamp", "")),
                    "role": str(msg.get("role", "")),
                    "user_id": str(msg.get("user_id", "")),
                    "agent_id": str(msg.get("agent_id", "")),
                    "source": str(msg.get("source", "")),
                    "message": str(msg.get("message", "")),
                    "status": label.get("status", ""),
                    "sub_status": label.get("sub_status", ""),
                    "handle_time": handle_times.get(mid, Decimal("0.0")),
                    "ttl": ttl,
                }
            )


# ── Public API ────────────────────────────────────────────────────────────────
def detect_and_store(
    conversation_id: str,
    messages: list[dict],
    customer_name: str = "",
    agent_id: str = "",
    source: str = "",
) -> dict | None:
    """Analyse a conversation and upsert both insight tables. Returns the model output or ``None``."""
    if not messages:
        return None

    try:
        result = analyse(build_transcript(messages[-ANALYSIS_WINDOW:]))
        conv = result.get("conversation", {})
        labels = result.get("messages", [])
    except Exception as e:  # noqa: BLE001
        print(f"[insight_detection] Analysis error for {conversation_id}: {e}")
        return None

    try:
        now = datetime.now(TIMEZONE).strftime("%Y-%m-%dT%H:%M:%S")
        ttl = int(time.time()) + TTL_DAYS * 86_400

        session_info = compute_session_info(messages, fetch_display_name=fetch_line_display_name)
        if customer_name:
            session_info["customer_name"] = customer_name
        if agent_id:
            session_info["agent_id"] = agent_id
        if source:
            session_info["lead_source"] = source

        # Business rule: once an appointment is confirmed a human must follow up,
        # so the bot is switched off for this conversation.
        if conv.get("sub_status") == "Appointment":
            session_info["is_agent_ghosting"] = True
            session_info["is_user_ghosting"] = False
            try:
                bot_settings.set_bot_enabled(conversation_id, False)
            except Exception as e:  # noqa: BLE001
                print(f"[insight_detection] Failed to disable bot for {conversation_id}: {e}")

        _store_conversation(conversation_id, conv, session_info, len(messages), now, ttl)
        _store_messages(conversation_id, messages, labels, ttl)
        return result
    except Exception as e:  # noqa: BLE001
        print(f"[insight_detection] Store error for {conversation_id}: {e}")
        return None


def _messages_for(conversation_id: str) -> list[dict]:
    return query_all(
        _msg_table(),
        KeyConditionExpression=Key("conversation_id").eq(conversation_id),
        ScanIndexForward=True,
    )


def get_insight(conversation_id: str) -> dict | None:
    """Conversation-level record plus its per-message labels, or ``None``."""
    try:
        conv_item = _conv_table().get_item(Key={"conversation_id": conversation_id}).get("Item")
        if conv_item is None:
            return None
        return {"conversation": conv_item, "messages": _messages_for(conversation_id)}
    except Exception as e:  # noqa: BLE001
        print(f"[insight_detection] Fetch error for {conversation_id}: {e}")
        return None


def get_all_insights() -> dict:
    """Every conversation and message for the dashboard (all scan/query pages)."""
    try:
        conversations = scan_all(_conv_table())
        messages: list[dict] = []
        for conv in conversations:
            messages.extend(_messages_for(conv["conversation_id"]))
        return {"conversations": conversations, "messages": messages}
    except Exception as e:  # noqa: BLE001
        print(f"[insight_detection] Fetch all error: {e}")
        return {"conversations": [], "messages": []}
