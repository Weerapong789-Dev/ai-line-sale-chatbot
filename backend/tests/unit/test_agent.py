from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from agent import graph, prompt_store, tools
from repositories import bot_settings
from repositories.chat_history import ChatHistory
from repositories.persona_memory import PersonaMemory


@pytest.fixture
def seeded(ddb):
    """DynamoDB with the fictional demo-clinic prompts seeded for AGENT_ID=test-agent."""
    ddb.seed_prompt_table("ap-southeast-1", None)
    return ddb


def test_seeded_prompts_are_loaded_by_prompt_store(seeded):
    prompts = prompt_store.load_prompts()
    assert set(prompts) == {
        prompt_store.TITLE_BASE_SYSTEM,
        prompt_store.TITLE_CLINIC_INFO,
        prompt_store.TITLE_PRODUCTS,
        prompt_store.TITLE_PROMOTIONS,
        prompt_store.TITLE_PREP_TIPS,
    }
    assert "Demo Aesthetic Clinic" in prompt_store.clinic_info()
    assert "botox" in prompt_store.products()
    assert prompt_store.prep_tips()["botox"][0] == "Botox"


def test_seed_is_idempotent(seeded):
    seeded.seed_prompt_table("ap-southeast-1", None)  # second run must not raise or duplicate
    prompt_store.clear_cache()
    assert len(prompt_store.load_prompts()) == 5


def test_every_recommended_treatment_exists_in_demo_catalog(seeded):
    for _, treatments, _, _ in tools.CONCERN_RULES:
        for treatment in treatments:
            info = tools.get_product_info.invoke({"product_name": treatment})
            assert not info.startswith("ไม่พบข้อมูล"), treatment


def test_analyze_skin_concern_saves_memory(seeded):
    tools.current_user_id.set("U-skin")
    result = tools.analyze_skin_concern.invoke({"concern": "หน้ามัน เป็นสิวอักเสบ"})
    assert "Pico Laser" in result
    categories = {m["category"] for m in PersonaMemory("U-skin").get_all()}
    assert categories == {"skin_type", "goal"}


def test_get_promotions_filters_by_category(seeded):
    out = tools.get_promotions.invoke({"category": "lifting"})
    assert "Lift & Firm" in out and "Glow Starter" not in out
    assert "ไม่พบโปรโมชัน" in tools.get_promotions.invoke({"category": "unknown"})


def test_save_customer_detail_rejects_unknown_type(seeded):
    assert tools.save_customer_detail.invoke({"detail_type": "shoe_size", "value": "40"}).startswith("[ERROR]")


def test_booking_summary_hands_off_to_human(seeded):
    tools.current_user_id.set("U-book")
    tools.current_session_id.set("U-book")
    summary = tools.create_booking_summary.invoke(
        {
            "customer_name": "Somchai",
            "phone": "080-000-0000",
            "services": "Botox",
            "preferred_dates": "Sat",
            "preferred_time": "14:00",
            "notes": "แพ้ยาชา",
        }
    )
    assert "Ref: CST-" in summary and "Demo Aesthetic Clinic" in summary
    assert bot_settings.is_bot_enabled("U-book") is False
    assert "allergy" in {m["category"] for m in PersonaMemory("U-book").get_all()}


def test_booking_ref_is_deterministic():
    assert tools.booking_ref("a", "1", "x") == tools.booking_ref("a", "1", "x")


def test_build_system_prompt_appends_memory(seeded):
    PersonaMemory("U-mem").save("allergy", "แพ้ Retinol")
    prompt = graph.build_system_prompt("U-mem")
    assert prompt.startswith(prompt_store.base_system())
    assert "[CUSTOMER MEMORY]" in prompt and "แพ้ Retinol" in prompt
    assert graph.build_system_prompt("anonymous") == prompt_store.base_system()


def test_chat_serverless_uses_history_once_and_persists_turn(seeded, monkeypatch):
    received = []

    class FakeGraph:
        def invoke(self, state):
            received.append(state)
            return {"messages": [*state["messages"], AIMessage(content=[{"type": "text", "text": "ยินดีค่ะ"}])]}

    monkeypatch.setattr(graph, "get_graph", lambda: FakeGraph())
    ChatHistory("U-chat", user_id="U-chat", agent_id="test-agent", source="line").append("user", "ก่อนหน้า")

    for _ in range(2):  # two warm invocations must not accumulate duplicate context
        reply = graph.chat_serverless("สนใจ Botox", session_id="U-chat", user_id="U-chat", source="line")
        assert reply == "ยินดีค่ะ"

    first, second = (s["messages"] for s in received)
    assert [type(m) for m in first] == [HumanMessage, HumanMessage]
    assert len(second) == len(first) + 2  # previous turn's user + assistant only
    assert len(ChatHistory("U-chat").get_all_messages()) == 5


def test_get_graph_builds_without_network(monkeypatch):
    fake_llm = SimpleNamespace(bind_tools=lambda t: SimpleNamespace(invoke=lambda m: AIMessage(content="ok")))
    import langchain_anthropic

    monkeypatch.setattr(langchain_anthropic, "ChatAnthropic", lambda **kw: fake_llm)
    graph.get_graph.cache_clear()
    try:
        result = graph.get_graph().invoke({"messages": [HumanMessage(content="hi")], "user_id": "anonymous"})
        assert result["messages"][-1].content == "ok"
    finally:
        graph.get_graph.cache_clear()
