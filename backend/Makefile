# ══════════════════════════════════════════════════════════════════════════════
#  LINE Sales Chatbot — backend
#  Prerequisites: Python 3.12, uv, AWS SAM CLI, Docker (for sam build), AWS credentials
# ══════════════════════════════════════════════════════════════════════════════

STAGE       ?= dev
REGION      ?= ap-southeast-1
STACK_NAME  ?= clinic-ai-chatbot
ACCOUNT_ID  := $(shell aws sts get-caller-identity --query Account --output text 2>/dev/null)
S3_BUCKET   ?= $(STACK_NAME)-$(ACCOUNT_ID)-$(REGION)
VENV_BIN    := .venv/bin

# Secrets/config for deploys are read from the git-ignored env.json (same file `sam local` uses).
ENV_VAR = $(shell [ -f env.json ] && python3 -c "import json,sys; d=json.load(open('env.json')); \
	print(d.get('$(1)', {}).get('$(2)', '$(3)'))")

DEPLOY_PARAMS = \
	Stage=$(STAGE) \
	AgentId=$(call ENV_VAR,ChatBotFunction,AGENT_ID,demo-agent) \
	AnthropicApiKey=$(call ENV_VAR,ChatBotFunction,ANTHROPIC_API_KEY,) \
	LineChannelSecret=$(call ENV_VAR,LineBotFunction,LINE_CHANNEL_SECRET,) \
	LineChannelAccessToken=$(call ENV_VAR,LineBotFunction,LINE_CHANNEL_ACCESS_TOKEN,) \
	MetaVerifyToken=$(call ENV_VAR,MetaBotFunction,META_VERIFY_TOKEN,) \
	MetaAppSecret=$(call ENV_VAR,MetaBotFunction,META_APP_SECRET,) \
	FbPageAccessToken=$(call ENV_VAR,MetaBotFunction,FB_PAGE_ACCESS_TOKEN,) \
	IgPageAccessToken=$(call ENV_VAR,MetaBotFunction,IG_PAGE_ACCESS_TOKEN,) \
	HistoryWindow=$(call ENV_VAR,ChatBotFunction,HISTORY_WINDOW,20) \
	EnableInsightDetection=$(call ENV_VAR,ChatBotFunction,ENABLE_INSIGHT_DETECTION,false)

.PHONY: install lock lint format test check validate build deploy deploy-prod \
        local-api local-chat local-webhook setup-db seed-prompts logs-chat logs-line clean

# ── Development ───────────────────────────────────────────────────────────────
install:
	uv venv --python 3.12 .venv
	uv pip sync --python $(VENV_BIN)/python requirements-dev.txt

# Re-generate the pinned lock files after editing src/requirements.in or requirements-dev.in.
lock:
	uv pip compile src/requirements.in -o src/requirements.txt --universal --python-version 3.12
	uv pip compile requirements-dev.in -o requirements-dev.txt --universal --python-version 3.12

lint:
	$(VENV_BIN)/ruff check .

format:
	$(VENV_BIN)/ruff format . && $(VENV_BIN)/ruff check --fix .

test:
	$(VENV_BIN)/pytest

check: lint test validate

# ── Build / deploy ────────────────────────────────────────────────────────────
validate:
	sam validate --lint

build:
	sam build --cached --parallel --use-container

# The deploy recipes are prefixed with "@" so make does not echo the command line,
# which contains the secret parameter values. SAM itself prints NoEcho parameters as "***".
deploy:
	@aws s3 mb s3://$(S3_BUCKET) --region $(REGION) 2>/dev/null || true
	@echo "sam sync --stack-name $(STACK_NAME) --region $(REGION) (parameters from env.json, not shown)"
	@sam sync --stack-name $(STACK_NAME) --region $(REGION) \
		--capabilities CAPABILITY_IAM CAPABILITY_NAMED_IAM CAPABILITY_AUTO_EXPAND \
		--use-container --s3-bucket $(S3_BUCKET) \
		--parameter-overrides $(DEPLOY_PARAMS)

# Production uses `sam deploy` (CloudFormation change set + confirmation),
# not `sam sync`, which AWS recommends for development stacks only.
deploy-prod: STAGE = prod
deploy-prod: build
	@echo "sam deploy --config-env prod (parameters from env.json, not shown)"
	@sam deploy --config-env prod --parameter-overrides $(DEPLOY_PARAMS)

# ── Local runs (sam local, Docker) ────────────────────────────────────────────
local-api: build
	sam local start-api --env-vars env.json --port 3000 --warm-containers EAGER

local-chat: build
	sam local invoke ChatBotFunction --env-vars env.json --event events/chat_event.json

local-webhook: build
	sam local invoke LineBotFunction --env-vars env.json --event events/line_event.json

# ── Data ──────────────────────────────────────────────────────────────────────
setup-db:
	$(VENV_BIN)/python scripts/setup_dynamodb.py --region $(REGION)

seed-prompts:
	$(VENV_BIN)/python scripts/setup_dynamodb.py --region $(REGION) --seed-only

# ── Logs ──────────────────────────────────────────────────────────────────────
logs-chat:
	sam logs --name ChatBotFunction --stack-name $(STACK_NAME) --tail

logs-line:
	sam logs --name LineBotFunction --stack-name $(STACK_NAME) --tail

clean:
	rm -rf .aws-sam/ .pytest_cache/ .ruff_cache/
