"""
handlers/meta_webhook.py — Facebook Messenger & Instagram Direct webhook.

  GET  /meta-webhook  verification handshake (returns hub.challenge)
  POST /meta-webhook  message events (object = "page" or "instagram")

POST requests must carry a valid ``X-Hub-Signature-256`` header (HMAC-SHA256 of
the raw body keyed with the Meta App Secret, ``META_APP_SECRET``). The check
fails closed: without a configured secret every POST is rejected, unless
``SKIP_SIGNATURE_CHECK=true`` is set for local debugging (same flag as LINE).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import traceback
import urllib.error
import urllib.request
from typing import Any

from core import http
from core.config import get_settings

GRAPH_API_URL = "https://graph.facebook.com/v21.0/me/messages"
MAX_CHARS = {"facebook": 2000, "instagram": 1000}


def verify_signature(body: bytes, header: str, app_secret: str) -> bool:
    """Validate ``X-Hub-Signature-256: sha256=<hex>``."""
    if not app_secret or not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.removeprefix("sha256="))


def _access_token(platform: str) -> str:
    s = get_settings()
    if platform == "instagram":
        return s.ig_page_access_token or s.fb_page_access_token
    return s.fb_page_access_token


def _send(payload: dict, platform: str, timeout: int) -> None:
    token = _access_token(platform)
    if not token:
        return
    req = urllib.request.Request(
        f"{GRAPH_API_URL}?access_token={token}",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout):
        pass


def send_action(recipient_id: str, action: str, platform: str) -> None:
    """Send a sender_action such as ``typing_on``."""
    try:
        _send({"recipient": {"id": recipient_id}, "sender_action": action}, platform, timeout=5)
    except Exception as e:  # noqa: BLE001
        print(f"[Meta action] error sending '{action}': {e}")


def send_text(recipient_id: str, text: str, platform: str) -> None:
    max_len = MAX_CHARS.get(platform, 2000)
    if len(text) > max_len:
        text = text[: max_len - 3] + "..."
    try:
        _send(
            {"recipient": {"id": recipient_id}, "messaging_type": "RESPONSE", "message": {"text": text}},
            platform,
            timeout=10,
        )
    except urllib.error.HTTPError as e:
        print(f"[Meta send] HTTP {e.code}: {e.read().decode()}")
    except Exception as e:  # noqa: BLE001
        print(f"[Meta send] error: {e}")


def handle_verification(event: dict) -> dict:
    params = event.get("queryStringParameters") or {}
    expected = get_settings().meta_verify_token
    if params.get("hub.mode") == "subscribe" and expected and params.get("hub.verify_token") == expected:
        return http.text(200, params.get("hub.challenge", ""))
    print("[Meta webhook] verification failed")
    return http.text(403, "Forbidden")


def _run_insight_detection(sender_id: str, platform: str) -> None:
    if not get_settings().enable_insight_detection:
        return
    try:
        from repositories.chat_history import ChatHistory
        from services.insight_detection import detect_and_store

        messages = ChatHistory(sender_id, user_id=sender_id, source=platform).get_all_messages()
        detect_and_store(sender_id, messages, source=platform)
    except Exception as e:  # noqa: BLE001
        print(f"[insight] error: {e}")


def process_messaging(messaging: dict, platform: str) -> None:
    """Handle one messaging object; echoes, receipts and attachments are ignored."""
    msg = messaging.get("message", {})
    if msg.get("is_echo") or "delivery" in messaging or "read" in messaging:
        return
    text = (msg.get("text") or "").strip()
    sender_id = messaging.get("sender", {}).get("id", "")
    if not text or not sender_id:
        return

    try:
        from repositories import bot_settings

        if not bot_settings.is_bot_enabled(sender_id):
            print(f"[Meta] bot disabled for {sender_id} — logging only")
            from repositories.chat_history import ChatHistory

            ChatHistory(sender_id, user_id=sender_id, source=platform).append("user", text)
            _run_insight_detection(sender_id, platform)
            return
    except Exception as e:  # noqa: BLE001
        print(f"[Meta] bot_enabled check error: {e}")

    send_action(sender_id, "typing_on", platform)

    from agent.graph import chat_serverless

    reply_text = chat_serverless(message=text, session_id=sender_id, user_id=sender_id, source=platform)
    if reply_text:
        send_text(sender_id, reply_text, platform)
    _run_insight_detection(sender_id, platform)


def handle_messages(event: dict) -> dict:
    body = http.raw_body(event)
    settings = get_settings()
    if settings.skip_signature_check:
        print("[Meta webhook] WARNING: SKIP_SIGNATURE_CHECK=true — local debugging only")
    elif not settings.meta_app_secret:
        print("[Meta webhook] META_APP_SECRET is not configured — rejecting request")
        return http.text(401, "Signature verification is not configured")
    else:
        signature = http.lower_headers(event).get("x-hub-signature-256", "")
        if not verify_signature(body, signature, settings.meta_app_secret):
            print("[Meta webhook] invalid X-Hub-Signature-256")
            return http.text(401, "Invalid signature")

    try:
        payload = json.loads(body.decode("utf-8") or "{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return http.text(400, "Invalid JSON")
    if not isinstance(payload, dict):
        return http.text(400, "Invalid payload")

    obj = payload.get("object", "")
    if obj not in ("page", "instagram"):
        return http.text(400, "Unknown object type")
    platform = "facebook" if obj == "page" else "instagram"

    entries = payload.get("entry", [])
    for entry in entries if isinstance(entries, list) else []:
        messagings = entry.get("messaging", []) if isinstance(entry, dict) else []
        for messaging in messagings if isinstance(messagings, list) else []:
            try:
                process_messaging(messaging, platform)
            except Exception:  # noqa: BLE001
                traceback.print_exc()

    return http.text(200, "OK")  # Meta expects 200 for every accepted delivery


def lambda_handler(event: dict, context: Any) -> dict:
    try:
        if http.http_method(event) == "GET":
            return handle_verification(event)
        return handle_messages(event)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        return http.text(500, "Internal server error")
