#!/usr/bin/env bash
# Build Docker image and push to Amazon ECR.
# Run from the frontend/ directory:
#   bash deploy/build-and-push.sh

set -euo pipefail

AWS_REGION="${AWS_REGION:-ap-southeast-1}"
AWS_ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
REPO_NAME="${REPO_NAME:-chatbot-dashboard}"
IMAGE_TAG="${IMAGE_TAG:-latest}"
ECR_URI="${AWS_ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com/${REPO_NAME}"

echo "▶ Creating ECR repository (skip if exists)..."
aws ecr create-repository \
  --repository-name "$REPO_NAME" \
  --region "$AWS_REGION" \
  --image-scanning-configuration scanOnPush=true \
  2>/dev/null || echo "  (already exists)"

echo "▶ Logging into ECR..."
aws ecr get-login-password --region "$AWS_REGION" | \
  docker login --username AWS --password-stdin "${AWS_ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com"

VITE_API_BASE=$(grep -E '^VITE_API_BASE=' .env 2>/dev/null | cut -d= -f2- || echo "")

echo "▶ Building Docker image..."
docker build --platform linux/amd64 \
  --build-arg VITE_API_BASE="${VITE_API_BASE}" \
  -t "${REPO_NAME}:${IMAGE_TAG}" .

echo "▶ Tagging and pushing to ECR..."
docker tag "${REPO_NAME}:${IMAGE_TAG}" "${ECR_URI}:${IMAGE_TAG}"
docker push "${ECR_URI}:${IMAGE_TAG}"

echo ""
echo "✓ Image pushed: ${ECR_URI}:${IMAGE_TAG}"
echo ""
echo "Next step:"
echo "  bash deploy/create-apprunner.sh"
