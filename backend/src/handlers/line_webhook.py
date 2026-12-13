"""
handlers/line_webhook.py — LINE Messaging API webhook (POST /webhook).

Flow: verify X-Line-Signature → for each 1:1 text message: check the per-conversation
bot switch → show the loading animation → run the agent → reply with the
reply token → (optionally) run CRM insight detection after the reply is sent.

Heavy modules (LangGraph, Anthropic SDK) are imported lazily so LINE's webhook
verification gets a fast 200 on a cold start.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import traceback
import urllib.error
import urllib.request
from typing import Any

from core import http
from core.config import get_settings

LINE_REPLY_URL = "https://api.line.me/v2/bot/message/reply"
LINE_LOADING_URL = "https://api.line.me/v2/bot/chat/loading/start"
LINE_MAX_TEXT = 5000


def verify_signature(body: bytes, signature: str, channel_secret: str) -> bool:
    """LINE signs each request body with HMAC-SHA256 using the channel secret."""
    if not channel_secret or not signature:
        return False
    digest = hmac.new(channel_secret.encode("utf-8"), body, hashlib.sha256).digest()
    return hmac.compare_digest(base64.b64encode(digest).decode("utf-8"), signature)


def _post_line(url: str, payload: dict, timeout: int) -> None:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {get_settings().line_channel_access_token}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout):
        pass


def start_loading(chat_id: str, seconds: int = 30) -> None:
    """Show LINE's typing/loading animation while the agent works."""
    if not get_settings().line_channel_access_token or not chat_id:
        return
    try:
        _post_line(LINE_LOADING_URL, {"chatId": chat_id, "loadingSeconds": seconds}, timeout=5)
    except Exception as e:  # noqa: BLE001
        print(f"[LINE loading] error: {e}")


def reply(reply_token: str, text: str) -> None:
    if len(text) >= LINE_MAX_TEXT:
        text = text[: LINE_MAX_TEXT - 4] + "..."
    try:
        _post_line(
            LINE_REPLY_URL,
            {"replyToken": reply_token, "messages": [{"type": "text", "text": text}]},
            timeout=10,
        )
    except urllib.error.HTTPError as e:
        print(f"[LINE reply] HTTP error {e.code}: {e.read().decode()}")
    except Exception as e:  # noqa: BLE001
        print(f"[LINE reply] error: {e}")


def _run_insight_detection(conversation_id: str) -> None:
    if not get_settings().enable_insight_detection:
        return
    try:
        from repositories.chat_history import ChatHistory
        from services.insight_detection import detect_and_store

        messages = ChatHistory(conversation_id, user_id=conversation_id, source="line").get_all_messages()
        detect_and_store(conversation_id=conversation_id, messages=messages, source="line")
    except Exception:  # noqa: BLE001
        traceback.print_exc()


def process_event(event: dict) -> None:
    """
    Handle one LINE webhook event. Only text messages from 1:1 chats are answered.

    Group and multi-person room events are ignored entirely (not answered, logged
    or remembered): keying memory by groupId would merge different customers'
    data, and a sales bot should not reply to every message in a group.
    """
    if not isinstance(event, dict) or event.get("type") != "message":
        return
    source = event.get("source") or {}
    if source.get("type") != "user" or not source.get("userId"):
        return
    msg = event.get("message", {})
    if msg.get("type") != "text":
        return  # image / sticker / etc.

    text = (msg.get("text") or "").strip()
    reply_token = event.get("replyToken", "")
    conversation_id = source["userId"]
    if not text or not reply_token:
        return

    # Admin (or a booking handoff) can switch the bot off per conversation:
    # the message is still logged and analysed, but not answered.
    try:
        from repositories import bot_settings

        if not bot_settings.is_bot_enabled(conversation_id):
            print(f"[LINE] bot disabled for {conversation_id} — logging only")
            from repositories.chat_history import ChatHistory

            ChatHistory(conversation_id, user_id=conversation_id, source="line").append("user", text)
            _run_insight_detection(conversation_id)
            return
    except Exception as e:  # noqa: BLE001
        print(f"[LINE] bot_enabled check error: {e}")

    start_loading(conversation_id, seconds=30)

    from agent.graph import chat_serverless

    reply_text = chat_serverless(message=text, session_id=conversation_id, user_id=conversation_id, source="line")
    reply(reply_token, reply_text)
    _run_insight_detection(conversation_id)  # after the reply → no user-visible latency


def lambda_handler(event: dict, context: Any) -> dict:
    try:
        body = http.raw_body(event)
        settings = get_settings()

        if settings.skip_signature_check:
            print("[LINE webhook] WARNING: SKIP_SIGNATURE_CHECK=true — local debugging only")
        else:
            signature = http.lower_headers(event).get("x-line-signature", "")
            if not verify_signature(body, signature, settings.line_channel_secret):
                print(f"[LINE webhook] invalid signature (secret configured: {bool(settings.line_channel_secret)})")
                return http.text(401, "Invalid signature")

        payload = json.loads(body.decode("utf-8"))
        events = payload.get("events") if isinstance(payload, dict) else None
        if not isinstance(events, list):
            return http.text(400, "Invalid payload")

        for line_event in events:
            try:
                process_event(line_event)
            except Exception:  # noqa: BLE001 — keep processing the other events
                traceback.print_exc()

        # LINE expects HTTP 200 for every accepted delivery.
        return http.text(200, "OK")

    except (json.JSONDecodeError, UnicodeDecodeError):
        return http.text(400, "Invalid JSON")
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        return http.text(500, "Internal server error")
