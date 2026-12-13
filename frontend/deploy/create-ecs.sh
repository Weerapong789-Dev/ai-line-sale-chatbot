#!/usr/bin/env bash
# Deploy the chatbot dashboard to ECS Fargate with an Application Load Balancer.
# Run from the frontend/ directory:
#   bash deploy/create-ecs.sh

set -euo pipefail

AWS_REGION="${AWS_REGION:-ap-southeast-1}"
AWS_ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
REPO_NAME="${REPO_NAME:-chatbot-dashboard}"
IMAGE_TAG="${IMAGE_TAG:-latest}"
ECR_URI="${AWS_ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com/${REPO_NAME}:${IMAGE_TAG}"
SERVICE_NAME="${SERVICE_NAME:-chatbot-dashboard}"
CLUSTER_NAME="${CLUSTER_NAME:-chatbot-dashboard}"
CONTAINER_PORT=3000

# ── Load env vars from .env ──────────────────────────────────────────────────
load_env_var() {
  grep -E "^${1}=" .env 2>/dev/null | cut -d= -f2- || echo ""
}

DYNAMODB_TABLE=$(load_env_var DYNAMODB_PROMPT_TABLE)
DYNAMODB_AGENT=$(load_env_var DYNAMODB_AGENT_ID)
DYNAMODB_INDEX=$(load_env_var DYNAMODB_PROMPT_INDEX)
PROMPT_TABLE="${DYNAMODB_TABLE:-prompts-setup-dev}"

# ── ECS service-linked role (one-time per account) ──────────────────────────
echo "▶ Ensuring ECS service-linked role..."
aws iam create-service-linked-role --aws-service-name ecs.amazonaws.com 2>/dev/null || true

# ── Default VPC & subnets ────────────────────────────────────────────────────
echo "▶ Fetching default VPC..."
VPC_ID=$(aws ec2 describe-vpcs \
  --filters "Name=isDefault,Values=true" \
  --query "Vpcs[0].VpcId" --output text --region "$AWS_REGION")
echo "  VPC: $VPC_ID"

SUBNET_IDS=$(aws ec2 describe-subnets \
  --filters "Name=vpc-id,Values=${VPC_ID}" "Name=mapPublicIpOnLaunch,Values=true" \
  --query "Subnets[*].SubnetId" --output text --region "$AWS_REGION" | tr '\t' ',')
echo "  Subnets: $SUBNET_IDS"

# ── Security groups ──────────────────────────────────────────────────────────
echo "▶ Creating security group for ALB..."
ALB_SG_ID=$(aws ec2 create-security-group \
  --group-name "${SERVICE_NAME}-alb-sg" \
  --description "ALB SG for ${SERVICE_NAME}" \
  --vpc-id "$VPC_ID" \
  --query "GroupId" --output text --region "$AWS_REGION" 2>/dev/null || \
  aws ec2 describe-security-groups \
    --filters "Name=group-name,Values=${SERVICE_NAME}-alb-sg" "Name=vpc-id,Values=${VPC_ID}" \
    --query "SecurityGroups[0].GroupId" --output text --region "$AWS_REGION")
echo "  ALB SG: $ALB_SG_ID"

aws ec2 authorize-security-group-ingress \
  --group-id "$ALB_SG_ID" --protocol tcp --port 80 --cidr 0.0.0.0/0 \
  --region "$AWS_REGION" 2>/dev/null || true
aws ec2 authorize-security-group-ingress \
  --group-id "$ALB_SG_ID" --protocol tcp --port 443 --cidr 0.0.0.0/0 \
  --region "$AWS_REGION" 2>/dev/null || true

echo "▶ Creating security group for ECS tasks..."
TASK_SG_ID=$(aws ec2 create-security-group \
  --group-name "${SERVICE_NAME}-task-sg" \
  --description "Task SG for ${SERVICE_NAME}" \
  --vpc-id "$VPC_ID" \
  --query "GroupId" --output text --region "$AWS_REGION" 2>/dev/null || \
  aws ec2 describe-security-groups \
    --filters "Name=group-name,Values=${SERVICE_NAME}-task-sg" "Name=vpc-id,Values=${VPC_ID}" \
    --query "SecurityGroups[0].GroupId" --output text --region "$AWS_REGION")
echo "  Task SG: $TASK_SG_ID"

aws ec2 authorize-security-group-ingress \
  --group-id "$TASK_SG_ID" --protocol tcp --port "$CONTAINER_PORT" \
  --source-group "$ALB_SG_ID" --region "$AWS_REGION" 2>/dev/null || true

# ── IAM execution role ───────────────────────────────────────────────────────
EXEC_ROLE_NAME="${SERVICE_NAME}-ecs-exec-role"
echo "▶ Ensuring ECS task execution role..."
EXEC_ROLE_ARN=$(aws iam get-role --role-name "$EXEC_ROLE_NAME" \
  --query "Role.Arn" --output text 2>/dev/null || true)

if [[ -z "$EXEC_ROLE_ARN" || "$EXEC_ROLE_ARN" == "None" ]]; then
  EXEC_ROLE_ARN=$(aws iam create-role \
    --role-name "$EXEC_ROLE_NAME" \
    --assume-role-policy-document '{
      "Version":"2012-10-17",
      "Statement":[{
        "Effect":"Allow",
        "Principal":{"Service":"ecs-tasks.amazonaws.com"},
        "Action":"sts:AssumeRole"
      }]
    }' \
    --query "Role.Arn" --output text)
  aws iam attach-role-policy \
    --role-name "$EXEC_ROLE_NAME" \
    --policy-arn "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
  echo "  Created: $EXEC_ROLE_ARN"
else
  echo "  Exists: $EXEC_ROLE_ARN"
fi

# ── IAM task role (runtime DynamoDB access — no static keys in the task) ────
TASK_ROLE_NAME="${SERVICE_NAME}-ecs-task-role"
echo "▶ Ensuring ECS task role..."
TASK_ROLE_ARN=$(aws iam get-role --role-name "$TASK_ROLE_NAME" \
  --query "Role.Arn" --output text 2>/dev/null || true)

if [[ -z "$TASK_ROLE_ARN" || "$TASK_ROLE_ARN" == "None" ]]; then
  TASK_ROLE_ARN=$(aws iam create-role \
    --role-name "$TASK_ROLE_NAME" \
    --assume-role-policy-document '{
      "Version":"2012-10-17",
      "Statement":[{
        "Effect":"Allow",
        "Principal":{"Service":"ecs-tasks.amazonaws.com"},
        "Action":"sts:AssumeRole"
      }]
    }' \
    --query "Role.Arn" --output text)
  aws iam put-role-policy \
    --role-name "$TASK_ROLE_NAME" \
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
  echo "  Created: $TASK_ROLE_ARN"
else
  echo "  Exists: $TASK_ROLE_ARN"
fi

# ── CloudWatch log group ─────────────────────────────────────────────────────
LOG_GROUP="/ecs/${SERVICE_NAME}"
echo "▶ Ensuring CloudWatch log group ${LOG_GROUP}..."
aws logs create-log-group --log-group-name "$LOG_GROUP" \
  --region "$AWS_REGION" 2>/dev/null || true

# ── ECS cluster ──────────────────────────────────────────────────────────────
echo "▶ Ensuring ECS cluster ${CLUSTER_NAME}..."
aws ecs create-cluster --cluster-name "$CLUSTER_NAME" \
  --region "$AWS_REGION" 2>/dev/null || true

# ── Task definition ──────────────────────────────────────────────────────────
echo "▶ Registering ECS task definition..."
TASK_DEF_ARN=$(aws ecs register-task-definition \
  --family "$SERVICE_NAME" \
  --network-mode awsvpc \
  --requires-compatibilities FARGATE \
  --cpu "256" \
  --memory "512" \
  --execution-role-arn "$EXEC_ROLE_ARN" \
  --task-role-arn "$TASK_ROLE_ARN" \
  --container-definitions "[
    {
      \"name\": \"${SERVICE_NAME}\",
      \"image\": \"${ECR_URI}\",
      \"portMappings\": [{\"containerPort\": ${CONTAINER_PORT}, \"protocol\": \"tcp\"}],
      \"environment\": [
        {\"name\": \"NODE_ENV\",             \"value\": \"production\"},
        {\"name\": \"PORT\",                 \"value\": \"${CONTAINER_PORT}\"},
        {\"name\": \"AWS_REGION\",           \"value\": \"${AWS_REGION}\"},
        {\"name\": \"DYNAMODB_PROMPT_TABLE\",\"value\": \"${PROMPT_TABLE}\"},
        {\"name\": \"DYNAMODB_AGENT_ID\",    \"value\": \"${DYNAMODB_AGENT:-demo-agent}\"},
        {\"name\": \"DYNAMODB_PROMPT_INDEX\",\"value\": \"${DYNAMODB_INDEX:-AgentIdIndex}\"}
      ],
      \"logConfiguration\": {
        \"logDriver\": \"awslogs\",
        \"options\": {
          \"awslogs-group\":         \"${LOG_GROUP}\",
          \"awslogs-region\":        \"${AWS_REGION}\",
          \"awslogs-stream-prefix\": \"ecs\"
        }
      },
      \"essential\": true
    }
  ]" \
  --region "$AWS_REGION" \
  --query "taskDefinition.taskDefinitionArn" --output text)
echo "  Task def: $TASK_DEF_ARN"

# ── Application Load Balancer ────────────────────────────────────────────────
SUBNET_LIST="${SUBNET_IDS//,/ }"
echo "▶ Creating ALB..."
ALB_ARN=$(aws elbv2 create-load-balancer \
  --name "${SERVICE_NAME}-alb" \
  --subnets $SUBNET_LIST \
  --security-groups "$ALB_SG_ID" \
  --scheme internet-facing \
  --type application \
  --query "LoadBalancers[0].LoadBalancerArn" --output text \
  --region "$AWS_REGION" 2>/dev/null || \
  aws elbv2 describe-load-balancers \
    --names "${SERVICE_NAME}-alb" \
    --query "LoadBalancers[0].LoadBalancerArn" --output text \
    --region "$AWS_REGION")
echo "  ALB ARN: $ALB_ARN"

ALB_DNS=$(aws elbv2 describe-load-balancers \
  --load-balancer-arns "$ALB_ARN" \
  --query "LoadBalancers[0].DNSName" --output text --region "$AWS_REGION")
echo "  ALB DNS: $ALB_DNS"

echo "▶ Creating target group..."
TG_ARN=$(aws elbv2 create-target-group \
  --name "${SERVICE_NAME}-tg" \
  --protocol HTTP \
  --port "$CONTAINER_PORT" \
  --vpc-id "$VPC_ID" \
  --target-type ip \
  --health-check-path "/" \
  --health-check-interval-seconds 30 \
  --healthy-threshold-count 2 \
  --unhealthy-threshold-count 3 \
  --query "TargetGroups[0].TargetGroupArn" --output text \
  --region "$AWS_REGION" 2>/dev/null || \
  aws elbv2 describe-target-groups \
    --names "${SERVICE_NAME}-tg" \
    --query "TargetGroups[0].TargetGroupArn" --output text \
    --region "$AWS_REGION")
echo "  Target group: $TG_ARN"

echo "▶ Creating ALB listener..."
aws elbv2 create-listener \
  --load-balancer-arn "$ALB_ARN" \
  --protocol HTTP --port 80 \
  --default-actions "Type=forward,TargetGroupArn=${TG_ARN}" \
  --region "$AWS_REGION" 2>/dev/null || true

# ── ECS service ──────────────────────────────────────────────────────────────
echo "▶ Creating ECS service..."
aws ecs create-service \
  --cluster "$CLUSTER_NAME" \
  --service-name "$SERVICE_NAME" \
  --task-definition "$TASK_DEF_ARN" \
  --desired-count 1 \
  --launch-type FARGATE \
  --network-configuration "awsvpcConfiguration={subnets=[${SUBNET_IDS}],securityGroups=[${TASK_SG_ID}],assignPublicIp=ENABLED}" \
  --load-balancers "targetGroupArn=${TG_ARN},containerName=${SERVICE_NAME},containerPort=${CONTAINER_PORT}" \
  --region "$AWS_REGION" \
  --query "service.serviceArn" --output text > /dev/null

echo ""
echo "✓ ECS Fargate service deployed!"
echo ""
echo "  URL (HTTP):  http://${ALB_DNS}"
echo ""
echo "  Waiting for task to start (~60s)..."
aws ecs wait services-stable \
  --cluster "$CLUSTER_NAME" \
  --services "$SERVICE_NAME" \
  --region "$AWS_REGION"
echo ""
echo "✓ Service is RUNNING at: http://${ALB_DNS}"
