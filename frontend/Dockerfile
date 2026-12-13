# ── Build stage: full install (incl. devDependencies) + `vite build` ─────────
FROM node:20-alpine AS builder
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --legacy-peer-deps
COPY . .
# Inlined into the browser bundle at build time (public value, not a secret).
ARG VITE_API_BASE
ENV VITE_API_BASE=$VITE_API_BASE
RUN npm run build:aws

# ── Production dependencies only ──────────────────────────────────────────────
FROM node:20-alpine AS prod-deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --omit=dev --legacy-peer-deps --no-audit --no-fund && npm cache clean --force

# ── Runtime: non-root user, no devDependencies, no source code ───────────────
FROM node:20-alpine AS runner
WORKDIR /app
ENV NODE_ENV=production
COPY --from=prod-deps --chown=node:node /app/node_modules ./node_modules
COPY --from=builder --chown=node:node /app/dist-aws ./dist-aws
# package.json is required: "type": "module" makes dist-aws/server/server.js load as ESM.
COPY --chown=node:node package.json server.mjs server-utils.mjs ./
USER node
EXPOSE 3000
CMD ["node", "server.mjs"]
