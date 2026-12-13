# Architecture

## Overview

```mermaid
flowchart LR
    subgraph Channels
        LINE[LINE Messaging API]
        META[Facebook Messenger / Instagram]
        REST[REST client]
    end

    subgraph AWS["AWS (SAM stack)"]
        APIGW[API Gateway HTTP API]
        LB[LineBotFunction<br/>handlers/line_webhook.py]
        MB[MetaBotFunction<br/>handlers/meta_webhook.py]
        CB[ChatBotFunction<br/>handlers/chat_api.py]
        AG[LangGraph agent<br/>agent/graph.py + agent/tools.py]
        INS[Insight detection<br/>services/insight_detection.py]
        DDB[(DynamoDB<br/>5 tables)]
    end

    CLAUDE[Anthropic Claude API]
    DASH[Dashboard<br/>frontend/ TanStack Start]

    LINE -->|POST /webhook| APIGW
    META -->|GET/POST /meta-webhook| APIGW
    REST -->|POST /chat| APIGW
    APIGW --> LB & MB & CB
    LB & MB & CB --> AG
    AG <-->|tool calls| CLAUDE
    AG <--> DDB
    LB & MB & CB -.->|after reply| INS
    INS <--> CLAUDE
    INS --> DDB
    DASH -->|GET /dashboard-data, POST /bot-controls| APIGW
    DASH -->|server functions: read/update prompts| DDB
```

## Request flow (one customer message)

1. **Webhook in.** LINE calls `POST /webhook`; Meta calls `POST /meta-webhook`.
   The handler verifies the request signature (`X-Line-Signature` /
   `X-Hub-Signature-256`) and **fails closed**: a missing secret or a bad
   signature returns 401. Non-object payloads return 400. LINE group and room
   events are ignored; only 1:1 chats are answered.
2. **Bot switch.** `repositories/bot_settings.is_bot_enabled()` reads the
   `#SETTINGS` control item of the conversation. If an admin (or a booking
   handoff) turned the bot off, the message is only logged and analysed.
3. **Agent turn.** `agent/graph.chat_serverless()`:
   - loads the last `HISTORY_WINDOW` messages from `chat-conversations-store-<stage>`;
   - builds the system prompt from the prompts table (`agent/prompt_store.py`,
     30 s cache; a built-in safe fallback prompt is used if the item can't be
     loaded) plus the customer's long-term memories
     (`repositories/persona_memory.py`, allergies pinned first);
   - runs a LangGraph loop: `assistant` (Claude with tools) ⇄ `tools`, until
     the model answers without a tool call (Claude calls use explicit
     timeouts and one retry);
   - persists the user message and the reply.
4. **Reply.** Sent with the LINE Reply API or the Meta Send API. The LINE
   loading animation or the Messenger typing indicator is shown while the
   agent works.
5. **CRM insight** (when `ENABLE_INSIGHT_DETECTION=true`). After the reply,
   `services/insight_detection.detect_and_store()` sends the transcript to a
   smaller Claude model. That model labels the sales stage, sentiment,
   products of interest, pain points, price sensitivity and sales techniques,
   and the result is upserted into the two insight tables. When the model
   detects a confirmed appointment, the bot is switched off so a human
   follows up.

## Agent tools (`agent/tools.py`)

| Tool                     | Purpose                                                                        | Side effects                                                               |
| ------------------------ | ------------------------------------------------------------------------------ | -------------------------------------------------------------------------- |
| `analyze_skin_concern`   | Keyword rules map a concern to recommended treatments and a promotion category | Saves `skin_type` / `goal` memories                                        |
| `get_product_info`       | Looks up a treatment in the _Products Catalog_ prompt item                     | –                                                                          |
| `get_promotions`         | Filters the _Promotions_ prompt item by category                               | –                                                                          |
| `tag_customer_persona`   | Records the customer type (researcher, advice seeker, …)                       | Saves a `preference` memory                                                |
| `save_customer_detail`   | Saves allergy, skin type, budget, preference or treatment                      | Saves a memory (allergy score 1.0)                                         |
| `create_booking_summary` | Builds the handoff summary (customer data, clinic info, prep tips)             | Saves memories, **disables the bot**, flags the conversation for follow-up |

## DynamoDB tables

All tables are created by `backend/template.yaml` (pay-per-request, SSE, PITR)
or by `backend/scripts/setup_dynamodb.py`.

| Table                              | Keys                                                                                        | Contents                                                                                                                                                                                                                       |
| ---------------------------------- | ------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `chat-conversations-store-<stage>` | PK `conversation_id`, SK `message_id`; GSI `UserIdIndex` (`user_id`, `timestamp`); TTL 90 d | Every message (`MSG-<timestamp>`) plus one `#SETTINGS` control item per conversation                                                                                                                                           |
| `user-memories-store-<stage>`      | PK `user_id`, SK `memory_id`                                                                | Persona memories: `skin_type`, `allergy`, `treatment`, `goal`, `preference`, `budget`. `skin_type` / `budget` are single-value (fixed `memory_id`, replaced on update); other categories are de-duplicated by content. No TTL. |
| `prompts-setup-<stage>`            | PK `agent_id`, SK `prompt_id`; GSI `AgentIdIndex` (`agent_id`, `is_active`)                 | Five prompt items per agent: _Base System Prompt_, _Clinic Info_, _Products Catalog_ (JSON), _Promotions_ (JSON), _Preparation Tips_ (JSON)                                                                                    |
| `chat-insights-conv-<stage>`       | PK `conversation_id`; TTL 90 d                                                              | Conversation-level CRM insight plus `bot_enabled`                                                                                                                                                                              |
| `chat-insights-msg-<stage>`        | PK `conversation_id`, SK `message_id`; TTL 90 d                                             | Per-message status / sub-status and response time                                                                                                                                                                              |

## HTTP API

IDs (`session_id`, `user_id`, `conversation_id`, `memory_id`) must match
`[A-Za-z0-9_.:-]{1,128}`. Invalid input and non-object JSON bodies return 400.

| Method   | Path                         | Lambda  | Description                                                                              |
| -------- | ---------------------------- | ------- | ---------------------------------------------------------------------------------------- |
| POST     | `/chat`                      | ChatBot | `{message (≤ 2000 chars), session_id?, user_id?}` → `{reply, session_id, user_id}`       |
| POST     | `/memory`                    | ChatBot | `{user_id, category (one of 6), content (≤ 500), score? (0–1), source?}` → `{memory_id}` |
| DELETE   | `/memory`                    | ChatBot | `{user_id, memory_id}` → `{deleted: true}`                                               |
| GET      | `/insights?conversation_id=` | ChatBot | Insight record and its message labels                                                    |
| GET      | `/dashboard-data`            | ChatBot | All conversations and messages, for the dashboard                                        |
| POST     | `/bot-controls`              | ChatBot | `{conversation_id, bot_enabled: true\|false}` (strict boolean) → `{updated: true}`       |
| POST     | `/webhook`                   | LineBot | LINE Messaging API webhook                                                               |
| GET/POST | `/meta-webhook`              | MetaBot | Meta verification handshake / message events                                             |

## Dashboard (`frontend/`)

- **`/` Chat Monitor.** KPIs, funnel, status journey, lead sources, pain
  points, at-risk / waiting conversations, and a per-conversation bot on/off
  switch (`features/dashboard`). It reads `GET /dashboard-data`.
- **`/admin` Prompt Admin.** Edits the five prompt items
  (`features/prompt-admin`). TanStack Start _server functions_ read and update
  DynamoDB directly with the AWS SDK default credential chain (an IAM role in
  App Runner / ECS). Save requests are validated with a zod schema
  (`schema.ts`). Updates only touch existing items
  (`attribute_exists(prompt_id)`), and the UI reports any section that was
  skipped or failed. The bot picks up edits within the 30 s prompt cache.
- **Production server.** `server.mjs` serves the SSR app on Node (App Runner
  or ECS) as a non-root user. It adds security headers (frame-ancestors / XFO,
  nosniff, referrer and permissions policy, HSTS), serves only files inside
  `dist-aws/client/assets`, and returns generic error bodies. It also proxies
  the two API paths the dashboard calls (`/dashboard-data`, `/bot-controls`)
  to the API when `API_BASE` is set (30 s timeout).
