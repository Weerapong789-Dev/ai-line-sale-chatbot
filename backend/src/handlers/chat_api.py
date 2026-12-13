"""
handlers/chat_api.py — REST API Lambda (API Gateway HTTP API v2).

Routes
  POST   /chat            start or continue a conversation
  POST   /memory          save a persona memory
  DELETE /memory          delete a persona memory
  GET    /insights        CRM insight for one conversation (?conversation_id=)
  GET    /dashboard-data  all conversations + messages for the dashboard
  POST   /bot-controls    enable / disable the bot for one conversation

Security note: these routes have no authentication — see README "Known limitations".
"""

from __future__ import annotations

import json
import traceback
from typing import Any

from core import http, validation
from core.config import get_settings
from repositories import bot_settings
from repositories.chat_history import ChatHistory
from repositories.persona_memory import CATEGORIES, PersonaMemory


def _run_insight_detection(conversation_id: str, user_id: str, source: str) -> None:
    """Run CRM analysis after a reply (when enabled). Never fails the request."""
    if not get_settings().enable_insight_detection:
        return
    try:
        from services.insight_detection import detect_and_store

        messages = ChatHistory(conversation_id, user_id=user_id, source=source).get_all_messages()
        detect_and_store(conversation_id=conversation_id, messages=messages, source=source)
    except Exception:  # noqa: BLE001
        traceback.print_exc()


def handle_chat(body: dict) -> dict:
    message = validation.text_field(body, "message", max_chars=validation.MAX_MESSAGE_CHARS)
    session_id = validation.id_field(body, "session_id", required=False) or ChatHistory.new_conversation_id()
    user_id = validation.id_field(body, "user_id", required=False) or session_id

    from agent.graph import chat_serverless  # heavy import (LangGraph / Anthropic)

    reply = chat_serverless(message=message, session_id=session_id, user_id=user_id)
    _run_insight_detection(session_id, user_id, "chat")
    return http.ok({"reply": reply, "session_id": session_id, "user_id": user_id})


def handle_save_memory(body: dict) -> dict:
    user_id = validation.id_field(body, "user_id")
    category = validation.text_field(body, "category", max_chars=32)
    if category not in CATEGORIES:
        raise validation.BadRequest(f"category must be one of: {', '.join(CATEGORIES)}")
    content = validation.text_field(body, "content", max_chars=validation.MAX_MEMORY_CONTENT_CHARS)
    score = validation.score_field(body)
    source = validation.text_field(
        body, "source", max_chars=validation.MAX_SOURCE_CHARS, required=False, default="line"
    )

    memory_id = PersonaMemory(user_id).save(category=category, content=content, score=score, source=source)
    return http.ok({"memory_id": memory_id})


def handle_delete_memory(body: dict) -> dict:
    user_id = validation.id_field(body, "user_id")
    memory_id = validation.id_field(body, "memory_id")
    PersonaMemory(user_id).forget(memory_id)
    return http.ok({"deleted": True})


def handle_get_insight(params: dict) -> dict:
    conversation_id = validation.id_field(params, "conversation_id")

    from services.insight_detection import get_insight

    item = get_insight(conversation_id)
    if item is None:
        return http.error(404, "No insight found for this conversation")
    return http.ok(http.json_safe(item))


def handle_dashboard_data() -> dict:
    from services.insight_detection import get_all_insights

    data = get_all_insights()
    return http.ok(
        {
            "conversations": http.json_safe(data["conversations"]),
            "messages": http.json_safe(data["messages"]),
        }
    )


def handle_bot_controls(body: dict) -> dict:
    conversation_id = validation.id_field(body, "conversation_id")
    bot_enabled = validation.bool_field(body, "bot_enabled")
    bot_settings.set_bot_enabled(conversation_id, bot_enabled)
    return http.ok({"updated": True})


def lambda_handler(event: dict, context: Any) -> dict:
    """Entry point for API Gateway HTTP API v2, REST API v1 and direct invocation."""
    try:
        route = http.route_key(event)

        if route == "GET /insights":
            return handle_get_insight(event.get("queryStringParameters") or {})
        if route == "GET /dashboard-data":
            return handle_dashboard_data()

        body = http.parse_json_body(event)
        if route in ("POST /chat", "POST /"):
            return handle_chat(body)
        if route == "POST /memory":
            return handle_save_memory(body)
        if route == "DELETE /memory":
            return handle_delete_memory(body)
        if route == "POST /bot-controls":
            return handle_bot_controls(body)

        # Direct Lambda invocation without API Gateway: treat {"message": ...} as a chat turn.
        if "message" in body:
            return handle_chat(body)
        return http.error(404, f"Route not found: {route}")

    except json.JSONDecodeError:
        return http.error(400, "Invalid JSON body")
    except validation.BadRequest as e:
        return http.error(400, str(e))
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        return http.error(500, "Internal server error")
