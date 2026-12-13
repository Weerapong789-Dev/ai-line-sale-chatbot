"""Shared fixtures: isolated env vars, cache resets and an in-memory DynamoDB (moto)."""

from __future__ import annotations

import pytest

TEST_ENV = {
    "AWS_DEFAULT_REGION": "ap-southeast-1",
    "AWS_REGION": "ap-southeast-1",
    "AWS_ACCESS_KEY_ID": "testing",
    "AWS_SECRET_ACCESS_KEY": "testing",
    "AWS_SESSION_TOKEN": "testing",
    "STAGE": "test",
    "AGENT_ID": "test-agent",
    "ANTHROPIC_API_KEY": "test-key",
}

# Variables a developer may have exported locally that would change behaviour under test.
_CLEARED = [
    "AWS_PROFILE",
    "DYNAMODB_TABLE",
    "DYNAMODB_MEMORY_TABLE",
    "DYNAMODB_PROMPT_TABLE",
    "DYNAMODB_INSIGHT_CONV_TABLE",
    "DYNAMODB_INSIGHT_MSG_TABLE",
    "LINE_CHANNEL_SECRET",
    "LINE_CHANNEL_ACCESS_TOKEN",
    "SKIP_SIGNATURE_CHECK",
    "META_VERIFY_TOKEN",
    "META_APP_SECRET",
    "FB_PAGE_ACCESS_TOKEN",
    "IG_PAGE_ACCESS_TOKEN",
    "ENABLE_INSIGHT_DETECTION",
    "HISTORY_WINDOW",
]


def _reset_caches() -> None:
    from agent import prompt_store
    from core.config import get_settings
    from repositories.dynamodb import table

    get_settings.cache_clear()
    table.cache_clear()
    prompt_store.clear_cache()


@pytest.fixture(autouse=True)
def env(monkeypatch):
    for name in _CLEARED:
        monkeypatch.delenv(name, raising=False)
    for name, value in TEST_ENV.items():
        monkeypatch.setenv(name, value)
    _reset_caches()
    yield monkeypatch
    _reset_caches()


@pytest.fixture
def ddb(env):
    """moto-backed DynamoDB with every table created by scripts/setup_dynamodb.py."""
    import importlib

    from moto import mock_aws

    with mock_aws():
        import setup_dynamodb

        setup_dynamodb = importlib.reload(setup_dynamodb)  # pick up STAGE/AGENT_ID from env
        client = setup_dynamodb.get_client("ap-southeast-1", None)
        setup_dynamodb.create_chat_history_table(client)
        setup_dynamodb.create_persona_memory_table(client)
        setup_dynamodb.create_prompt_table(client)
        setup_dynamodb.create_insight_conv_table(client)
        setup_dynamodb.create_insight_msg_table(client)
        yield setup_dynamodb
        _reset_caches()
