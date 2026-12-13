"""
agent/graph.py — LangGraph sales agent and the ``chat_serverless`` entry point.

Graph: ``assistant`` (Claude with tools bound) ⇄ ``tools`` until the model stops
calling tools. The compiled graph is built lazily and reused across warm Lambda
invocations. It is deliberately compiled *without* a checkpointer: conversation
history is loaded from DynamoDB (``ChatHistory``) on every turn, and an
in-memory checkpointer shared by a warm container would re-append that history
to the previous turn's state, duplicating context on each message.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langgraph.graph import StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode, tools_condition
from typing_extensions import TypedDict

from agent import prompt_store
from agent.tools import ANONYMOUS_IDS, TOOLS, current_session_id, current_user_id
from core.config import get_settings
from repositories.chat_history import ChatHistory
from repositories.persona_memory import PersonaMemory


class AgentState(TypedDict):
    messages: Annotated[list, add_messages]
    user_id: str


def build_system_prompt(user_id: str) -> str:
    """Base prompt from DynamoDB plus the customer's memories (if any)."""
    base = prompt_store.base_system()
    if not user_id or user_id in ANONYMOUS_IDS:
        return base
    try:
        memories = PersonaMemory(user_id).get_all()
        if memories:
            return f"{base}\n\n[CUSTOMER MEMORY]\n{PersonaMemory.as_system_block(memories)}"
    except Exception as e:  # noqa: BLE001
        print(f"[build_system_prompt] PersonaMemory load error: {e}")
    return base


def build_llm():
    """Claude chat model with explicit timeout / retry / output limits (no 600 s SDK default)."""
    from langchain_anthropic import ChatAnthropic  # heavy import — keep out of module load

    settings = get_settings()
    return ChatAnthropic(
        model=settings.chat_model,
        timeout=settings.chat_timeout_seconds,
        max_retries=settings.llm_max_retries,
        max_tokens=settings.chat_max_tokens,
    )


@lru_cache(maxsize=1)
def get_graph():
    """Compile the agent graph once per Lambda container."""
    llm_with_tools = build_llm().bind_tools(TOOLS)

    def assistant_node(state: AgentState) -> dict:
        user_id = state.get("user_id", "anonymous")
        current_user_id.set(user_id)  # visible to tool calls in this turn
        messages = [SystemMessage(content=build_system_prompt(user_id)), *state["messages"]]
        return {"messages": [llm_with_tools.invoke(messages)]}

    builder = StateGraph(AgentState)
    builder.add_node("assistant", assistant_node)
    builder.add_node("tools", ToolNode(TOOLS))
    builder.set_entry_point("assistant")
    builder.add_conditional_edges("assistant", tools_condition)
    builder.add_edge("tools", "assistant")
    return builder.compile()


def _to_lc_messages(history: list[dict]) -> list:
    return [
        HumanMessage(content=h["content"]) if h["role"] == "user" else AIMessage(content=h["content"])
        for h in history
        if h.get("role") in ("user", "assistant")
    ]


def _reply_text(message) -> str:
    """Claude may return content blocks; keep only the text parts."""
    content = message.content
    if isinstance(content, str):
        return content
    return "".join(block.get("text", "") for block in content if isinstance(block, dict))


def chat_serverless(
    message: str,
    session_id: str,
    user_id: str,
    history: list[dict] | None = None,
    agent_id: str | None = None,
    source: str = "chat",
) -> str:
    """
    Stateless chat turn for AWS Lambda.

    1. Load the last ``HISTORY_WINDOW`` messages from DynamoDB (unless ``history`` is given).
    2. Expose user/session to the tools via context variables.
    3. Run the agent graph (multi-step tool use supported).
    4. Persist the user message and the reply, and return the reply text.
    """
    settings = get_settings()
    agent_id = agent_id or settings.agent_id

    ch: ChatHistory | None = None
    try:
        ch = ChatHistory(session_id, user_id=user_id, agent_id=agent_id, source=source)
    except Exception as e:  # noqa: BLE001
        print(f"[chat] ChatHistory init error: {e}")

    if history is None:
        history = ch.get_window(limit=settings.history_window) if ch else []

    current_user_id.set(user_id)
    current_session_id.set(session_id)

    result = get_graph().invoke(
        {"messages": [*_to_lc_messages(history), HumanMessage(content=message)], "user_id": user_id},
    )
    reply = _reply_text(result["messages"][-1])

    if ch is not None:
        try:
            ch.append("user", message)
            ch.append("assistant", reply)
        except Exception as e:  # noqa: BLE001
            print(f"[chat] ChatHistory save error: {e}")

    return reply
