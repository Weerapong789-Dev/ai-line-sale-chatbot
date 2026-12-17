# LINE Sales Chatbot: a serverless AI sales assistant with an operations dashboard

![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![AWS SAM](https://img.shields.io/badge/AWS-SAM%20%C2%B7%20Lambda%20%C2%B7%20DynamoDB-FF9900?logo=amazonaws&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-Claude-6B4FBB)
![React 19](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![TanStack Start](https://img.shields.io/badge/TanStack-Start-FF4154)
[![CI](https://github.com/Weerapong789-Dev/ai-line-sale-chatbot/actions/workflows/ci.yml/badge.svg)](https://github.com/Weerapong789-Dev/ai-line-sale-chatbot/actions/workflows/ci.yml)
![Tests](https://img.shields.io/badge/tests-98%20pytest%20%C2%B7%2031%20vitest-2EA44F)

An end-to-end **AI sales and customer-engagement system** for chat commerce.
A tool-using Claude agent answers customers on **LINE**, **Facebook
Messenger** and **Instagram** (plus a REST API). It recommends treatments,
remembers each customer's preferences and allergies, collects booking
details, and then **hands the conversation over to a human**. Every
conversation is analysed into CRM insights: sales stage, sentiment, product
interest and pain points. An **operations dashboard** visualises conversion
and lets staff switch the bot on/off per conversation and edit its prompts
and catalog live.

> **Demo data only.** The repository ships with a fictional
> _"Demo Aesthetic Clinic"_: persona, address, phone number, catalog,
> prices and promotions are all made up
> (`backend/scripts/seed_data/demo_clinic.py`). All business content lives
> in DynamoDB, so the bot can be rebranded without code changes.

---

## Contents

- [What makes this project stand out](#what-makes-this-project-stand-out)
- [Serverless architecture](#serverless-architecture)
- [Dashboard preview](#dashboard-preview)
- [Tech stack](#tech-stack)
- [Repository layout](#repository-layout)
- [Getting started](#getting-started)
- [Testing and quality](#testing-and-quality)
- [Known limitations and production checklist](#known-limitations-and-production-checklist)

---

## What makes this project stand out

### 🧠 Agentic sales assistant (LangGraph + Claude)

- **Tool-using agent loop.** A LangGraph `assistant ⇄ tools` loop
  (`backend/src/agent/graph.py`) with six domain tools
  (`backend/src/agent/tools.py`):
  - `analyze_skin_concern`: Thai/English keyword rules that map a concern to
    treatments and a promotion category;
  - `get_product_info` and `get_promotions`: look up the catalog and offers;
  - `tag_customer_persona` and `save_customer_detail`: record what the agent
    learns about the customer;
  - `create_booking_summary`: builds the handoff summary for staff.
- **Automatic human handoff.** `create_booking_summary` builds a structured
  booking summary (customer data, clinic info, preparation tips), **switches
  the bot off** for that conversation, and flags it for staff follow-up.
- **Long-term customer memory** (`repositories/persona_memory.py`). Skin
  type, budget, allergies, preferences and treatments are injected into
  every system prompt, with **allergies always pinned first**. Memories are
  de-duplicated: single-value facts are upserted under a fixed id, and
  repeated facts are not stored twice.
- **Prompts are data, not code.** The persona, clinic info, catalog,
  promotions and prep tips are DynamoDB items per agent, cached for 30 s.
  Admin edits go live without a redeploy. If the prompt can't be loaded, a
  **safe built-in fallback prompt** keeps the guardrails in force.

### 📊 CRM insight pipeline

- After each reply, a smaller Claude model labels the conversation:
  - sales **status and sub-status** (Inquired → Qualified → Negotiating →
    Booking → Closed);
  - **sentiment**, **product interest**, **pain points** and price
    sensitivity;
  - the **sales techniques** used, plus loss-risk and conversion analysis;
  - a five-step **status journey**.
- The results are written per conversation and per message
  (`services/insight_detection.py`). When the model detects a confirmed
  appointment, the bot hands over to a human automatically.

### ☁️ Serverless on AWS (SAM)

- **Three Python 3.12 Lambdas behind one API Gateway HTTP API**
  (`backend/template.yaml`): `chatbot-api-<stage>` (REST and dashboard API),
  `chatbot-line-webhook-<stage>` and `chatbot-meta-webhook-<stage>`.
- **Five DynamoDB tables:** pay-per-request, with encryption at rest,
  point-in-time recovery and TTL where it applies.
- **One-command workflows** through the `Makefile`: `make install` (uv),
  `make check`, `make deploy` (`sam sync` for dev) and `make deploy-prod`
  (`sam deploy --config-env prod` with a change set).

### 🛠️ Operations dashboard

- **Chat Monitor** (`/`): KPIs, funnel, journey flow, trends, lead sources,
  product demand, pain points, chats waiting for an admin, the full message
  log, and a **per-conversation bot on/off switch**.
- **Prompt Admin** (`/admin`): edit the system prompt, clinic info,
  products, promotions and prep tips. Saves are **schema-validated (zod)**,
  only update existing items, and report exactly which sections were saved,
  skipped or failed.

### 🔒 Security and reliability hardening

- **Webhook signature verification that fails closed:**
  `X-Line-Signature` (HMAC-SHA256, constant-time compare) and Meta
  `X-Hub-Signature-256`. A missing secret means the request is rejected.
- **Strict input validation** (`core/validation.py`): message and ID size
  limits, an ID pattern, strict booleans (`"false"` is not truthy), category
  and score bounds, and a 400 (not a 500) for non-object JSON.
- **Pagination everywhere:** DynamoDB scans and queries follow
  `LastEvaluatedKey`, and insight analysis reads the **newest** messages
  first.
- **Bounded Claude calls:** explicit timeouts (25 s for chat, 45 s for
  insight), one retry and a max-token cap, instead of the SDK's 600 s
  default.
- **Hardened Node server:** non-root Docker image with production dependencies only;
  security headers (frame-ancestors/XFO, nosniff, HSTS, …); asset paths
  confined to the build folder; generic error bodies.
- **Clean secret handling:** secrets live only in git-ignored files.
  Deploy commands don't echo them, SAM masks `NoEcho` parameters, and the
  dashboard uses IAM roles (no static AWS keys).

### ✅ Tested and reproducible

- **98 pytest tests** with **moto** (in-memory DynamoDB, no network or API
  key needed) and **31 Vitest tests**.
- ruff (including bandit rules), ESLint + Prettier, TypeScript strict and
  `sam validate --lint`.
- **uv-locked** Python dependencies (`make lock`) and an npm lockfile.

---

## Serverless architecture

```mermaid
flowchart LR
    subgraph Clients
        LINE["LINE Messaging API"]
        META["Messenger / Instagram"]
        REST["REST client"]
        ADMIN["Staff browser"]
    end

    subgraph Hosting["Dashboard hosting (Docker · Node server.mjs)"]
        DASH["TanStack Start SSR<br/>Chat Monitor · Prompt Admin<br/>App Runner or ECS Fargate"]
    end

    subgraph AWS["AWS SAM stack"]
        APIGW["API Gateway<br/>HTTP API"]
        CB["chatbot-api-{stage}<br/>handlers/chat_api.py"]
        LB["chatbot-line-webhook-{stage}<br/>handlers/line_webhook.py"]
        MB["chatbot-meta-webhook-{stage}<br/>handlers/meta_webhook.py"]
        AG["LangGraph agent<br/>assistant ⇄ tools"]
        INS["Insight detection<br/>services/insight_detection.py"]
        subgraph DDB["DynamoDB"]
            T1[("chat-conversations-store")]
            T2[("user-memories-store")]
            T3[("prompts-setup")]
            T4[("chat-insights-conv / -msg")]
        end
    end

    CLAUDE["Anthropic Claude API"]

    LINE -->|"POST /webhook (signed)"| APIGW
    META -->|"GET/POST /meta-webhook (signed)"| APIGW
    REST -->|"POST /chat · /memory · GET /insights"| APIGW
    ADMIN --> DASH
    DASH -->|"GET /dashboard-data · POST /bot-controls"| APIGW
    DASH -->|"server functions: read/update prompts"| T3

    APIGW --> CB & LB & MB
    CB & LB & MB --> AG
    AG <-->|"tool calls"| CLAUDE
    AG <--> T1 & T2 & T3
    CB & LB & MB -.->|"after reply"| INS
    INS <--> CLAUDE
    INS --> T4
```

### Key data flows

1. **Customer message.** LINE or Meta calls the webhook. The handler
   verifies the signature, ignores LINE group/room events, and checks the
   conversation's bot on/off switch (a `#SETTINGS` item).
2. **Agent turn.** `chat_serverless()` loads the latest history window from
   DynamoDB, builds the system prompt (persona from the prompts table plus
   the customer's memories), runs the LangGraph tool loop on Claude, and
   saves both messages.
3. **Reply.** The answer goes out through the LINE Reply API or the Meta Send
   API, with a loading or typing indicator shown while the agent works.
4. **Insight.** If `ENABLE_INSIGHT_DETECTION=true`, the transcript goes to the
   insight model and the labels are upserted into the two insight tables.
5. **Operations.** The dashboard reads `/dashboard-data`, toggles the bot via
   `/bot-controls`, and edits prompt items directly in DynamoDB through
   TanStack Start server functions (using an IAM role).

### DynamoDB data model

| Table                              | Keys                                                                                      | Purpose                                                                                                    |
| ---------------------------------- | ----------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------- |
| `chat-conversations-store-<stage>` | PK `conversation_id`, SK `message_id` (`MSG-<timestamp>`); GSI `UserIdIndex`; TTL 90 days | Message history plus one `#SETTINGS` control item (bot on/off) per conversation                            |
| `user-memories-store-<stage>`      | PK `user_id`, SK `memory_id`                                                              | Persona memory (skin type, allergy, budget, goal, preference, treatment); single-value categories upserted |
| `prompts-setup-<stage>`            | PK `agent_id`, SK `prompt_id`; GSI `AgentIdIndex` (`agent_id`, `is_active`)               | Five prompt items per agent: persona, clinic info, catalog, promotions, prep tips (JSON)                   |
| `chat-insights-conv-<stage>`       | PK `conversation_id`; TTL 90 days                                                         | Conversation-level CRM insight and the `bot_enabled` flag                                                  |
| `chat-insights-msg-<stage>`        | PK `conversation_id`, SK `message_id`; TTL 90 days                                        | Per-message status, sub-status and response time                                                           |

All tables are pay-per-request, with SSE and point-in-time recovery enabled.
The full request flow, tool list and HTTP API reference are in
**[docs/architecture.md](docs/architecture.md)**.

### Environment and deployment setup

| Concern          | How it's done                                                                                                                                                                |
| ---------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Lambda runtime   | Python 3.12, 512 MB, 90 s timeout, `CodeUri: src/` (`template.yaml`)                                                                                                         |
| Configuration    | Every env var is declared in `backend/src/core/config.py`; table names default to `<name>-<STAGE>`                                                                           |
| Local secrets    | `backend/env.json` (git-ignored; template in `env.example.json`), used by `sam local` and the Makefile                                                                       |
| Python toolchain | `uv` virtualenv; locked `src/requirements.txt` and `requirements-dev.txt` (`make lock`)                                                                                      |
| Backend deploy   | `make deploy` → `sam sync` (dev stack `clinic-ai-chatbot`); `make deploy-prod` → `sam deploy --config-env prod` (`samconfig.toml`)                                           |
| Dashboard deploy | `deploy/build-and-push.sh` (ECR) → `deploy/create-apprunner.sh` (App Runner, 0.25 vCPU / 0.5 GB, IAM instance role) or `deploy/create-ecs.sh` (Fargate + ALB, IAM task role) |

---

## Dashboard preview

> All screenshots use **synthetic demo data only**: the fictional _Demo
> Aesthetic Clinic_ prompts and 28 generated "Demo Customer NN"
> conversations, served from DynamoDB Local. No real customer, clinic or
> deployment data appears.

**Chat Monitor: KPIs, filters, conversion funnel, revenue/conversion trend and customer journey**

![Chat Monitor – KPI cards, filters, conversion funnel, revenue and conversion trend, customer journey](docs/images/dashboard-overview.png)

**Chat Monitor: interaction logs and the "waiting for admin" queue with per-conversation bot switches**

![Chat Monitor – interaction logs and chats waiting for admin response with bot on/off toggles](docs/images/dashboard-conversations.png)

**Prompt Admin: edit the persona, clinic info, products, promotions and prep tips stored in DynamoDB**

![Prompt Admin – system prompt editor with section navigation and save to DynamoDB](docs/images/prompt-admin.png)

> ⚠️ **Updating these screenshots?** Capture them from demo data only, and
> blur or redact any real customer names, LINE/Meta user ids, phone
> numbers, message contents, revenue figures, clinic or company names,
> URLs and hostnames (including the browser's address bar and tabs) before
> committing.

**What each page shows** (from `frontend/src/features/dashboard/components/ChatMonitorDashboard.tsx` and `frontend/src/routes/admin.tsx`):

| Page                        | Panels                                                                                                                                                                                                                                                                                                                                                                          |
| --------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Chat Monitor** (`/`)      | KPI cards (Total Conversations, Conversion Rate, Revenue (THB), Awaiting Reply) · Revenue & Conversion Trend · Conversion Funnel · Customer Journey & Conversion Path · Platform Breakdown · Product Demand & Success Rate · Customer Pain Points · Chats Waiting for Admin Response · Interaction Logs, with filters (range, source, status) and a per-conversation bot switch |
| **Prompt Admin** (`/admin`) | Sections for System Prompt · Clinic Info · Products · Promotions · Prep Tips, with reload and save to DynamoDB, and a report of saved, skipped or failed sections                                                                                                                                                                                                               |

---

## Tech stack

| Area             | Stack                                                                                                   |
| ---------------- | ------------------------------------------------------------------------------------------------------- |
| Backend          | Python 3.12, LangGraph, LangChain Anthropic, Anthropic SDK, boto3                                       |
| Infrastructure   | AWS SAM, Lambda, API Gateway (HTTP API), DynamoDB                                                       |
| Channels         | LINE Messaging API, Meta Messenger / Instagram (Graph API)                                              |
| Frontend         | React 19, TanStack Start / Router, Tailwind CSS 4, shadcn/ui (Radix), Recharts, zod, AWS SDK v3         |
| Frontend hosting | Node server (`server.mjs`, srvx) in Docker on AWS App Runner or ECS Fargate                             |
| Quality          | pytest + moto, ruff, Vitest, ESLint + Prettier, TypeScript strict, `sam validate --lint`, uv lock files |

---

## Repository layout

```
.
├── backend/                         AWS SAM application (Python 3.12)
│   ├── template.yaml                3 Lambdas, HTTP API, 5 DynamoDB tables
│   ├── samconfig.toml               SAM CLI defaults (dev / prod)
│   ├── Makefile                     install · lock · lint · test · check · deploy · local runs · seed
│   ├── env.example.json             template for env.json (local secrets, git-ignored)
│   ├── src/                         Lambda code (SAM CodeUri)
│   │   ├── handlers/                chat_api.py · line_webhook.py · meta_webhook.py
│   │   ├── agent/                   graph.py (LangGraph) · tools.py · prompt_store.py
│   │   ├── services/                insight_detection.py (CRM analysis)
│   │   ├── repositories/            chat_history · persona_memory · bot_settings · dynamodb
│   │   ├── core/                    config.py · http.py · validation.py
│   │   └── requirements.in / .txt   direct deps / uv lock
│   ├── scripts/                     setup_dynamodb.py · seed_data/demo_clinic.py (fictional)
│   ├── events/                      sample events for `sam local invoke`
│   ├── notebooks/                   data-exploration notebooks (outputs stripped)
│   └── tests/unit/                  pytest + moto
├── frontend/                        Operations dashboard (TanStack Start)
│   ├── src/routes/                  / (Chat Monitor) · /admin (Prompt Admin)
│   ├── src/features/dashboard/      API client, KPI and chart components
│   ├── src/features/prompt-admin/   zod schema, save logic, DynamoDB server functions, editors
│   ├── src/components/ui/           shadcn/ui primitives
│   ├── server.mjs · server-utils.mjs  production Node server (security headers, API proxy)
│   ├── Dockerfile                   multi-stage, non-root runtime
│   └── deploy/                      ECR push, App Runner, ECS Fargate scripts
└── docs/architecture.md             request flow, tools, tables, API reference
```

---

## Getting started

### Prerequisites

- Python 3.12 and [uv](https://docs.astral.sh/uv/)
- Node.js ≥ 20 and npm
- AWS CLI with credentials, AWS SAM CLI, and Docker (for `sam build` / `sam local`)
- An Anthropic API key, plus a LINE Messaging API channel and/or a Meta app for the channels

### 1. Configure

**Backend:** copy the template and fill in the `YOUR_*` values. The file
is git-ignored.

```bash
cp backend/env.example.json backend/env.json
```

| Variable                                                          | Description                                                                                                             |
| ----------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------- |
| `ANTHROPIC_API_KEY`                                               | Claude API key                                                                                                          |
| `AGENT_ID`                                                        | Agent whose prompts are loaded (default `demo-agent`)                                                                   |
| `ANTHROPIC_MODEL` / `ANTHROPIC_INSIGHT_MODEL`                     | Agent / insight model (defaults `claude-sonnet-4-5` / `claude-haiku-4-5-20251001`)                                      |
| `ANTHROPIC_TIMEOUT_SECONDS` / `ANTHROPIC_INSIGHT_TIMEOUT_SECONDS` | Per-request timeouts (defaults 25 s / 45 s)                                                                             |
| `ANTHROPIC_MAX_RETRIES` / `ANTHROPIC_MAX_TOKENS`                  | Retries per call (default 1) / agent reply token cap (default 1024)                                                     |
| `STAGE` · `DYNAMODB_*`                                            | Table-name suffix and table/index overrides (default `<table>-<STAGE>`)                                                 |
| `HISTORY_WINDOW`                                                  | Past messages sent to the model (default 20)                                                                            |
| `ENABLE_INSIGHT_DETECTION`                                        | `true` to run CRM analysis after each reply                                                                             |
| `LINE_CHANNEL_SECRET` / `LINE_CHANNEL_ACCESS_TOKEN`               | LINE channel credentials                                                                                                |
| `META_VERIFY_TOKEN` / `META_APP_SECRET`                           | Meta handshake token / App Secret. **Required:** without `META_APP_SECRET` every Meta POST is rejected (401)            |
| `FB_PAGE_ACCESS_TOKEN` / `IG_PAGE_ACCESS_TOKEN`                   | Meta page tokens (`IG_*` falls back to `FB_*`)                                                                          |
| `SKIP_SIGNATURE_CHECK`                                            | `true` disables LINE and Meta signature checks. **Local debugging only;** default `false`, and not a template parameter |

**Frontend:** create `frontend/.env` (git-ignored):

```dotenv
# Browser: backend API base URL (leave empty to use same-origin / the dev proxy)
VITE_API_BASE=https://<api-id>.execute-api.<region>.amazonaws.com/dev
# Optional branding
VITE_CLINIC_NAME=Demo Aesthetic Clinic
VITE_ASSISTANT_NAME=Mali

# Server-side (Prompt Admin server functions; credentials from the AWS default chain)
AWS_REGION=ap-southeast-1
DYNAMODB_PROMPT_TABLE=prompts-setup-dev
DYNAMODB_PROMPT_INDEX=AgentIdIndex
DYNAMODB_AGENT_ID=demo-agent

# server.mjs only: proxy target for /dashboard-data and /bot-controls
API_BASE=
```

### 2. Run locally

```bash
# Backend
cd backend
make install          # uv venv (Python 3.12) + locked dev dependencies
make check            # ruff + pytest + sam validate --lint
make local-api        # sam local start-api on http://127.0.0.1:3000 (Docker; uses env.json and your AWS tables)
make setup-db         # create the 5 tables + seed demo prompts
# DynamoDB Local: .venv/bin/python scripts/setup_dynamodb.py --endpoint http://localhost:8000

# Frontend
cd frontend
npm install
npm run dev           # /dashboard-data and /bot-controls are proxied to 127.0.0.1:3000
```

### 3. Deploy

```bash
# Backend
cd backend
make deploy           # dev: sam sync → stack "clinic-ai-chatbot"
make seed-prompts     # first deploy only
make deploy-prod      # prod: sam build + sam deploy --config-env prod (change set, confirmation)

# Dashboard (AWS)
cd frontend
bash deploy/build-and-push.sh      # build the Docker image, push to ECR
bash deploy/create-apprunner.sh    # App Runner + IAM instance role
# or: bash deploy/create-ecs.sh    # ECS Fargate + ALB + IAM task role
```

The stack outputs `WebhookEndpoint` (for the LINE Developers console) and
`MetaWebhookEndpoint` (for the Meta App Dashboard).

> **Cloudflare Workers.** `wrangler.jsonc` and `npm run build` come from the
> project template, and the build succeeds, but Workers deployment is **not
> supported**. Prompt Admin needs the AWS SDK default credential chain,
> which a Worker doesn't have. Use the Docker image (`npm run build:aws`).

---

## Testing and quality

| Suite                  | Command                                                       | Covers                                                                                                                                                                                                                                                                        |
| ---------------------- | ------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Backend tests (98)     | `cd backend && make test`                                     | Fail-closed LINE/Meta signatures, payload and input validation, REST routes, newest-first history, memory upsert, prompt seeding and fallback prompt, agent tools, chat turn (fake LLM), LLM client limits, insight detection, group-chat handling. moto DynamoDB, no network |
| Backend lint           | `make lint` · `ruff format --check .`                         | ruff: pycodestyle, pyflakes, isort, bugbear, pyupgrade, bandit subset                                                                                                                                                                                                         |
| Template               | `make validate`                                               | `sam validate --lint`                                                                                                                                                                                                                                                         |
| Frontend tests (31)    | `npm test`                                                    | API normalisation, prompt serializers, Prompt Admin schema and partial-save reporting, server path and security-header helpers                                                                                                                                                |
| Frontend static checks | `npm run typecheck` · `npm run lint` · `npm run format:check` | `tsc --noEmit` (strict), ESLint, Prettier                                                                                                                                                                                                                                     |
| Builds                 | `npm run build` · `npm run build:aws`                         | Cloudflare and Node/AWS bundles                                                                                                                                                                                                                                               |

---

## Known limitations and production checklist

This is a portfolio project. These limits are deliberate and documented;
address them before any public production deployment.

- **No authentication or authorization.** The REST API (`/chat`,
  `/memory`, `/insights`, `/dashboard-data`, `/bot-controls`) and the
  dashboard, including Prompt Admin, which writes to DynamoDB, have no
  login. Anyone with the URLs can read transcripts and memories,
  impersonate a customer on `/chat`, switch the bot off or rewrite prompts.
  Input validation doesn't replace auth. **Before production:** add a
  Cognito/JWT or Lambda authorizer (keep only the signed webhooks public),
  and put the dashboard behind authentication over HTTPS
  (`deploy/create-ecs.sh` creates an HTTP-only ALB).
- **CORS and throttling are permissive.** The API sends
  `Access-Control-Allow-Origin: *`, and no API Gateway throttling is
  configured, while every `/chat` call costs Claude tokens. Restrict CORS
  to the dashboard origin, and set stage throttling and billing alerts.
- **Insight detection is synchronous.** It runs in the same invocation after
  the reply (up to 45 s per Claude call). Webhook replies are already sent,
  but `POST /chat` waits and can hit the ~30 s API Gateway HTTP API timeout.
  `/dashboard-data` (a scan plus one query per conversation) hits the same
  limit as data grows. Move analysis to SQS/EventBridge and paginate the
  dashboard API.
- **Webhooks have no idempotency.** Platform retries can cause duplicate
  replies. De-duplicate on `webhookEventId` / Meta `mid` with a conditional
  write, and acknowledge before processing.
- **Bot on/off switching is one-way.** A booking handoff or an
  `Appointment` label switches the bot off until an admin turns it back on,
  so a misclassification silences it. If the on/off lookup fails, the bot
  answers anyway (fail-open, logged).
- **Retention needs configuring.** History and insight items expire after
  90 days, but **persona memories have no TTL by default** (names, allergies,
  budgets), and logs contain platform user ids. Add a TTL or retention
  policy and a deletion process.
- **Secrets are stored as Lambda environment variables** (`NoEcho`
  parameters). Move them to SSM Parameter Store (SecureString) or Secrets
  Manager.
- **Only 1:1 chats.** LINE group and room events are ignored entirely: not
  answered, logged or remembered.
- **The recommendation logic is rule-based.** Keyword rules (Thai/English)
  in `agent/tools.py`; the booking reference is a short convenience hash,
  not a secure id.

### Manual setup before publishing or deploying

- [ ] **Rotate any credential that was ever stored in plain text:** the
      Anthropic key, the LINE channel secret and token, and AWS access keys.
      Keep real values only in the git-ignored `backend/env.json` and
      `frontend/.env`.
- [ ] Check that `frontend/.env.example` contains **placeholders only**.
- [ ] Set your git identity (e.g. a GitHub noreply email) and branch name
      (`git branch -m main`). Before the first commit, run
      `git status --untracked-files=all` and confirm no `env.json` or `.env`
      file is listed.
- [ ] Before production: add an API authorizer, a CORS allowlist and
      throttling, dashboard auth over HTTPS, secrets in SSM or Secrets
      Manager, and a memory-table TTL.

## License

Released under the [MIT License](LICENSE).
