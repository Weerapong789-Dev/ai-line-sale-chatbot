#!/usr/bin/env bash
# Create (or update) an AWS App Runner service for the chatbot dashboard.
# Run from the frontend/ directory:
#   bash deploy/create-apprunner.sh

set -euo pipefail

AWS_REGION="${AWS_REGION:-ap-southeast-1}"
AWS_ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
REPO_NAME="${REPO_NAME:-chatbot-dashboard}"
IMAGE_TAG="${IMAGE_TAG:-latest}"
ECR_URI="${AWS_ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com/${REPO_NAME}:${IMAGE_TAG}"
SERVICE_NAME="${SERVICE_NAME:-chatbot-dashboard}"

# ── Load env vars from .env ──────────────────────────────────────────────────
load_env_var() {
  grep -E "^${1}=" .env 2>/dev/null | cut -d= -f2- || echo ""
}

DYNAMODB_TABLE=$(load_env_var DYNAMODB_PROMPT_TABLE)
DYNAMODB_AGENT=$(load_env_var DYNAMODB_AGENT_ID)
DYNAMODB_INDEX=$(load_env_var DYNAMODB_PROMPT_INDEX)
API_BASE_VAL=$(load_env_var API_BASE)

PROMPT_TABLE="${DYNAMODB_TABLE:-prompts-setup-dev}"

# ── IAM role for App Runner to pull from ECR ────────────────────────────────
ROLE_NAME="AppRunnerECRAccessRole"
ROLE_ARN=$(aws iam get-role --role-name "$ROLE_NAME" --query "Role.Arn" --output text 2>/dev/null || true)

if [[ -z "$ROLE_ARN" ]]; then
  echo "▶ Creating IAM role ${ROLE_NAME}..."
  ROLE_ARN=$(aws iam create-role \
    --role-name "$ROLE_NAME" \
    --assume-role-policy-document '{
      "Version":"2012-10-17",
      "Statement":[{
        "Effect":"Allow",
        "Principal":{"Service":"build.apprunner.amazonaws.com"},
        "Action":"sts:AssumeRole"
      }]
    }' \
    --query "Role.Arn" --output text)
  aws iam attach-role-policy \
    --role-name "$ROLE_NAME" \
    --policy-arn "arn:aws:iam::aws:policy/service-role/AWSAppRunnerServicePolicyForECRAccess"
  echo "  Created: $ROLE_ARN"
else
  echo "▶ IAM role ${ROLE_NAME} already exists."
fi

# ── IAM instance role for DynamoDB access (runtime — no static keys) ────────
INSTANCE_ROLE_NAME="${SERVICE_NAME}-apprunner-instance-role"
INSTANCE_ROLE_ARN=$(aws iam get-role --role-name "$INSTANCE_ROLE_NAME" --query "Role.Arn" --output text 2>/dev/null || true)

if [[ -z "$INSTANCE_ROLE_ARN" ]]; then
  echo "▶ Creating IAM instance role ${INSTANCE_ROLE_NAME}..."
  INSTANCE_ROLE_ARN=$(aws iam create-role \
    --role-name "$INSTANCE_ROLE_NAME" \
    --assume-role-policy-document '{
      "Version":"2012-10-17",
      "Statement":[{
        "Effect":"Allow",
        "Principal":{"Service":"tasks.apprunner.amazonaws.com"},
        "Action":"sts:AssumeRole"
      }]
    }' \
    --query "Role.Arn" --output text)
  aws iam put-role-policy \
    --role-name "$INSTANCE_ROLE_NAME" \
    --policy-name "DynamoDBPromptAccess" \
    --policy-document "{
      \"Version\":\"2012-10-17\",
      \"Statement\":[{
        \"Effect\":\"Allow\",
        \"Action\":[\"dynamodb:Query\",\"dynamodb:GetItem\",\"dynamodb:PutItem\",\"dynamodb:UpdateItem\"],
        \"Resource\":[
          \"arn:aws:dynamodb:${AWS_REGION}:${AWS_ACCOUNT_ID}:table/${PROMPT_TABLE}\",
          \"arn:aws:dynamodb:${AWS_REGION}:${AWS_ACCOUNT_ID}:table/${PROMPT_TABLE}/index/*\"
        ]
      }]
    }"
  echo "  Created: $INSTANCE_ROLE_ARN"
else
  echo "▶ IAM instance role ${INSTANCE_ROLE_NAME} already exists."
fi

# ── Create App Runner service ────────────────────────────────────────────────
CONFIG=$(cat <<JSON
{
  "ServiceName": "${SERVICE_NAME}",
  "SourceConfiguration": {
    "ImageRepository": {
      "ImageIdentifier": "${ECR_URI}",
      "ImageConfiguration": {
        "Port": "3000",
        "RuntimeEnvironmentVariables": {
          "NODE_ENV": "production",
          "PORT": "3000",
          "AWS_REGION": "${AWS_REGION}",
          "DYNAMODB_PROMPT_TABLE": "${PROMPT_TABLE}",
          "DYNAMODB_AGENT_ID": "${DYNAMODB_AGENT:-demo-agent}",
          "DYNAMODB_PROMPT_INDEX": "${DYNAMODB_INDEX:-AgentIdIndex}",
          "API_BASE": "${API_BASE_VAL}"
        }
      },
      "ImageRepositoryType": "ECR"
    },
    "AuthenticationConfiguration": {
      "AccessRoleArn": "${ROLE_ARN}"
    },
    "AutoDeploymentsEnabled": false
  },
  "InstanceConfiguration": {
    "Cpu": "0.25 vCPU",
    "Memory": "0.5 GB",
    "InstanceRoleArn": "${INSTANCE_ROLE_ARN}"
  },
  "HealthCheckConfiguration": {
    "Protocol": "HTTP",
    "Path": "/",
    "HealthyThreshold": 1,
    "UnhealthyThreshold": 3,
    "Interval": 10,
    "Timeout": 5
  }
}
JSON
)

echo "▶ Creating App Runner service '${SERVICE_NAME}'..."
SERVICE_ARN=$(aws apprunner create-service \
  --cli-input-json "$CONFIG" \
  --region "$AWS_REGION" \
  --query "Service.ServiceArn" \
  --output text)

echo ""
echo "✓ App Runner service created!"
echo "  ARN:    $SERVICE_ARN"
echo "  Status: deploying (takes ~2 min)..."
echo ""
echo "Check status:"
echo "  aws apprunner describe-service --service-arn $SERVICE_ARN --region $AWS_REGION --query 'Service.{Status:Status,URL:ServiceUrl}'"
