"""
setup_dynamodb.py — create the DynamoDB tables and seed the agent's prompts.

Use this for local DynamoDB or a manual setup; a SAM deploy creates the tables
itself (template.yaml), after which run it with ``--seed-only``.

Usage (from backend/):
  python scripts/setup_dynamodb.py --region ap-southeast-1
  python scripts/setup_dynamodb.py --endpoint http://localhost:8000   # DynamoDB Local
  python scripts/setup_dynamodb.py --seed-only                         # tables already exist
  python scripts/setup_dynamodb.py --no-seed                           # tables only

Table names follow template.yaml (``<name>-<STAGE>``) and honour the same
DYNAMODB_* / AGENT_ID environment variables as the Lambda functions.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from datetime import UTC, datetime

import boto3
from botocore.exceptions import ClientError

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from seed_data import demo_clinic  # noqa: E402

# ── Table / index names (same defaults as src/core/config.py) ─────────────────
STAGE = os.environ.get("STAGE", "dev")
CHAT_HISTORY_TABLE = os.environ.get("DYNAMODB_TABLE", f"chat-conversations-store-{STAGE}")
CHAT_USER_INDEX = os.environ.get("DYNAMODB_USER_INDEX", "UserIdIndex")
PERSONA_MEMORY_TABLE = os.environ.get("DYNAMODB_MEMORY_TABLE", f"user-memories-store-{STAGE}")
PROMPT_TABLE = os.environ.get("DYNAMODB_PROMPT_TABLE", f"prompts-setup-{STAGE}")
PROMPT_AGENT_INDEX = os.environ.get("DYNAMODB_PROMPT_AGENT_INDEX", "AgentIdIndex")
INSIGHT_CONV_TABLE = os.environ.get("DYNAMODB_INSIGHT_CONV_TABLE", f"chat-insights-conv-{STAGE}")
INSIGHT_MSG_TABLE = os.environ.get("DYNAMODB_INSIGHT_MSG_TABLE", f"chat-insights-msg-{STAGE}")
AGENT_ID = os.environ.get("AGENT_ID", "demo-agent")

# ── Billing / capacity ────────────────────────────────────────────────────────
BILLING_MODE = "PAY_PER_REQUEST"  # switch to PROVISIONED if you prefer fixed capacity


# ─────────────────────────────────────────────────────────────────────────────
def get_client(region: str | None, endpoint: str | None):
    kwargs: dict = {}
    if region:
        kwargs["region_name"] = region
    if endpoint:
        kwargs["endpoint_url"] = endpoint
    return boto3.client("dynamodb", **kwargs)


# ─────────────────────────────────────────────────────────────────────────────
def create_chat_history_table(client) -> None:
    """
    Table: CHAT_HISTORY_TABLE
    PK:    conversation_id (S)
    SK:    message_id      (S)
    GSI:   UserIdIndex     — PK: user_id (S), SK: timestamp (S)
    TTL:   ttl attribute
    """
    table_name = CHAT_HISTORY_TABLE
    print(f"[chat_history] Creating table '{table_name}' ...")

    try:
        client.create_table(
            TableName=table_name,
            BillingMode=BILLING_MODE,
            AttributeDefinitions=[
                {"AttributeName": "conversation_id", "AttributeType": "S"},
                {"AttributeName": "message_id", "AttributeType": "S"},
                {"AttributeName": "user_id", "AttributeType": "S"},
                {"AttributeName": "timestamp", "AttributeType": "S"},
            ],
            KeySchema=[
                {"AttributeName": "conversation_id", "KeyType": "HASH"},
                {"AttributeName": "message_id", "KeyType": "RANGE"},
            ],
            GlobalSecondaryIndexes=[
                {
                    "IndexName": CHAT_USER_INDEX,
                    "KeySchema": [
                        {"AttributeName": "user_id", "KeyType": "HASH"},
                        {"AttributeName": "timestamp", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                }
            ],
        )

        # Enable TTL
        waiter = client.get_waiter("table_exists")
        waiter.wait(TableName=table_name)
        client.update_time_to_live(
            TableName=table_name,
            TimeToLiveSpecification={"Enabled": True, "AttributeName": "ttl"},
        )
        print(f"[chat_history] Table '{table_name}' created with TTL enabled.")

    except ClientError as e:
        if e.response["Error"]["Code"] == "ResourceInUseException":
            print(f"[chat_history] Table '{table_name}' already exists — skipped.")
        else:
            raise


# ─────────────────────────────────────────────────────────────────────────────
def create_persona_memory_table(client) -> None:
    """
    Table: PERSONA_MEMORY_TABLE
    PK:    user_id   (S)
    SK:    memory_id (S)
    """
    table_name = PERSONA_MEMORY_TABLE
    print(f"[persona_memory] Creating table '{table_name}' ...")

    try:
        client.create_table(
            TableName=table_name,
            BillingMode=BILLING_MODE,
            AttributeDefinitions=[
                {"AttributeName": "user_id", "AttributeType": "S"},
                {"AttributeName": "memory_id", "AttributeType": "S"},
            ],
            KeySchema=[
                {"AttributeName": "user_id", "KeyType": "HASH"},
                {"AttributeName": "memory_id", "KeyType": "RANGE"},
            ],
        )

        waiter = client.get_waiter("table_exists")
        waiter.wait(TableName=table_name)
        print(f"[persona_memory] Table '{table_name}' created.")

    except ClientError as e:
        if e.response["Error"]["Code"] == "ResourceInUseException":
            print(f"[persona_memory] Table '{table_name}' already exists — skipped.")
        else:
            raise


# ─────────────────────────────────────────────────────────────────────────────
def create_prompt_table(client) -> None:
    """
    Table: PROMPT_TABLE
    PK:    agent_id   (S)  — e.g. "receptionist", "skin-advisor"
    SK:    prompt_id  (S)  — e.g. "PROMPT-{hex}"
    GSI:   AgentIdIndex — PK: agent_id (S), SK: is_active (S)
    Stores versioned system prompts per agent. Only one prompt per agent
    should have is_active = "true" at a time.
    Attributes stored (non-key, no schema needed in DynamoDB):
      prompt_id, agent_id, version, title, content,
      is_active, source, created_at, updated_at
    """
    table_name = PROMPT_TABLE
    print(f"[prompt] Creating table '{table_name}' ...")

    try:
        client.create_table(
            TableName=table_name,
            BillingMode=BILLING_MODE,
            AttributeDefinitions=[
                {"AttributeName": "agent_id", "AttributeType": "S"},
                {"AttributeName": "prompt_id", "AttributeType": "S"},
                {"AttributeName": "is_active", "AttributeType": "S"},
            ],
            KeySchema=[
                {"AttributeName": "agent_id", "KeyType": "HASH"},
                {"AttributeName": "prompt_id", "KeyType": "RANGE"},
            ],
            GlobalSecondaryIndexes=[
                {
                    "IndexName": PROMPT_AGENT_INDEX,
                    "KeySchema": [
                        {"AttributeName": "agent_id", "KeyType": "HASH"},
                        {"AttributeName": "is_active", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                }
            ],
        )

        waiter = client.get_waiter("table_exists")
        waiter.wait(TableName=table_name)
        print(f"[prompt] Table '{table_name}' created.")

    except ClientError as e:
        if e.response["Error"]["Code"] == "ResourceInUseException":
            print(f"[prompt] Table '{table_name}' already exists — skipped.")
        else:
            raise


# ─────────────────────────────────────────────────────────────────────────────
def create_insight_conv_table(client) -> None:
    """
    Table: INSIGHT_CONV_TABLE
    PK:    conversation_id (S) — one item per conversation, overwritten on each update
    TTL:   ttl attribute — auto-expire after 90 days
    """
    table_name = INSIGHT_CONV_TABLE
    print(f"[insight_conv] Creating table '{table_name}' ...")

    try:
        client.create_table(
            TableName=table_name,
            BillingMode=BILLING_MODE,
            AttributeDefinitions=[
                {"AttributeName": "conversation_id", "AttributeType": "S"},
            ],
            KeySchema=[
                {"AttributeName": "conversation_id", "KeyType": "HASH"},
            ],
        )
        waiter = client.get_waiter("table_exists")
        waiter.wait(TableName=table_name)
        client.update_time_to_live(
            TableName=table_name,
            TimeToLiveSpecification={"Enabled": True, "AttributeName": "ttl"},
        )
        print(f"[insight_conv] Table '{table_name}' created with TTL enabled.")

    except ClientError as e:
        if e.response["Error"]["Code"] == "ResourceInUseException":
            print(f"[insight_conv] Table '{table_name}' already exists — skipped.")
        else:
            raise


def create_insight_msg_table(client) -> None:
    """
    Table: INSIGHT_MSG_TABLE
    PK:    conversation_id (S)
    SK:    message_id (S) — one item per message, overwritten on each analysis run
    TTL:   ttl attribute — auto-expire after 90 days
    """
    table_name = INSIGHT_MSG_TABLE
    print(f"[insight_msg] Creating table '{table_name}' ...")

    try:
        client.create_table(
            TableName=table_name,
            BillingMode=BILLING_MODE,
            AttributeDefinitions=[
                {"AttributeName": "conversation_id", "AttributeType": "S"},
                {"AttributeName": "message_id", "AttributeType": "S"},
            ],
            KeySchema=[
                {"AttributeName": "conversation_id", "KeyType": "HASH"},
                {"AttributeName": "message_id", "KeyType": "RANGE"},
            ],
        )
        waiter = client.get_waiter("table_exists")
        waiter.wait(TableName=table_name)
        client.update_time_to_live(
            TableName=table_name,
            TimeToLiveSpecification={"Enabled": True, "AttributeName": "ttl"},
        )
        print(f"[insight_msg] Table '{table_name}' created with TTL enabled.")

    except ClientError as e:
        if e.response["Error"]["Code"] == "ResourceInUseException":
            print(f"[insight_msg] Table '{table_name}' already exists — skipped.")
        else:
            raise


# ─────────────────────────────────────────────────────────────────────────────
# Prompt items to seed — (stable_key, title, content). Titles must match src/agent/prompt_store.py.
def seed_items() -> list[tuple[str, str, str]]:
    return [
        ("base-system-v1", "Base System Prompt", demo_clinic.BASE_SYSTEM),
        ("clinic-info-v1", "Clinic Info", demo_clinic.CLINIC_INFO),
        ("products-catalog-v1", "Products Catalog", json.dumps(demo_clinic.PRODUCTS, ensure_ascii=False, indent=2)),
        ("promotions-v1", "Promotions", json.dumps(demo_clinic.PROMOTIONS, ensure_ascii=False, indent=2)),
        ("prep-tips-v1", "Preparation Tips", json.dumps(demo_clinic.PREP_TIPS, ensure_ascii=False, indent=2)),
    ]


def prompt_id_for(stable_key: str) -> str:
    """Deterministic id so re-running the seed is idempotent."""
    return f"PROMPT-{uuid.uuid5(uuid.NAMESPACE_DNS, stable_key).hex[:12].upper()}"


def seed_prompt_table(region: str | None, endpoint: str | None) -> None:
    """
    Insert the demo prompt items for agent AGENT_ID.
    Uses deterministic prompt_ids so re-running is idempotent — each item is
    only written if it does not already exist (attribute_not_exists condition).
    """
    kwargs: dict = {}
    if region:
        kwargs["region_name"] = region
    if endpoint:
        kwargs["endpoint_url"] = endpoint

    table = boto3.resource("dynamodb", **kwargs).Table(PROMPT_TABLE)
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S")

    items = seed_items()
    print(f"[prompt] Seeding {len(items)} prompt(s) for agent '{AGENT_ID}' into '{PROMPT_TABLE}' ...")
    for stable_key, title, content in items:
        prompt_id = prompt_id_for(stable_key)
        try:
            table.put_item(
                Item={
                    "agent_id": AGENT_ID,
                    "prompt_id": prompt_id,
                    "version": "1",
                    "title": title,
                    "content": content,
                    "is_active": "true",
                    "source": "seed_data/demo_clinic.py",
                    "created_at": now,
                    "updated_at": now,
                },
                # Skip if already exists — preserves any manual edits made in DynamoDB
                ConditionExpression="attribute_not_exists(prompt_id)",
            )
            print(f"[prompt]   ✓ {title} ({prompt_id})")
        except ClientError as e:
            if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
                print(f"[prompt]   - {title} ({prompt_id}) already exists — skipped.")
            else:
                raise


# ─────────────────────────────────────────────────────────────────────────────
def main() -> None:
    parser = argparse.ArgumentParser(description="Create DynamoDB tables and seed demo prompts for the chatbot.")
    parser.add_argument("--region", default=None, help="AWS region (e.g. ap-southeast-1)")
    parser.add_argument("--endpoint", default=None, help="DynamoDB endpoint URL (e.g. http://localhost:8000)")
    parser.add_argument("--no-seed", action="store_true", help="Skip seeding initial prompt data")
    parser.add_argument("--seed-only", action="store_true", help="Only seed prompts (tables already exist)")
    args = parser.parse_args()

    if args.seed_only:
        seed_prompt_table(args.region, args.endpoint)
        return

    client = get_client(args.region, args.endpoint)

    create_chat_history_table(client)
    create_persona_memory_table(client)
    create_prompt_table(client)
    create_insight_conv_table(client)
    create_insight_msg_table(client)

    if not args.no_seed:
        seed_prompt_table(args.region, args.endpoint)

    print("\nAll tables ready.")


if __name__ == "__main__":
    main()
