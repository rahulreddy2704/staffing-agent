# syntax=docker/dockerfile:1

# StaffPilot web (Next.js 16).
#   Dev:  docker build --target dev -t staffpilot-web:dev .
#         (mount the source over /app and keep /app/node_modules in a volume)
#   Prod: docker build --target runner --build-arg API_INTERNAL_URL=http://api:8000 -t staffpilot-web .
# The only app setting is API_INTERNAL_URL: where the Next.js server reaches the API.

ARG NODE_VERSION=24

FROM node:${NODE_VERSION}-alpine@sha256:8a32c8cf649a49915a66e81e7a609223c708d0adabf288ee3f4077d765542f85 AS base
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
RUN apk add --no-cache libc6-compat

# Install dependencies once, shared by the dev and build stages.
FROM base AS deps
COPY package.json package-lock.json ./
RUN npm ci

# Development server with hot reload.
FROM deps AS dev
ENV NODE_ENV=development
ENV API_INTERNAL_URL=http://api:8000
COPY . .
EXPOSE 3000
CMD ["npm", "run", "dev", "--", "--hostname", "0.0.0.0"]

# Production build (output: "standalone").
FROM deps AS builder
# next build resolves the /api/* rewrite at build time, so the API URL is needed here too.
ARG API_INTERNAL_URL=http://api:8000
ENV API_INTERNAL_URL=${API_INTERNAL_URL}
COPY . .
RUN mkdir -p public && npm run build

# Minimal runtime image: only the standalone server and static assets.
FROM base AS runner
ARG API_INTERNAL_URL=http://api:8000
ENV NODE_ENV=production \
    PORT=3000 \
    HOSTNAME=0.0.0.0 \
    API_INTERNAL_URL=${API_INTERNAL_URL}
RUN addgroup -S -g 1001 nodejs && adduser -S -u 1001 -G nodejs nextjs
COPY --from=builder --chown=nextjs:nodejs /app/public ./public
COPY --from=builder --chown=nextjs:nodejs /app/.next/standalone ./
COPY --from=builder --chown=nextjs:nodejs /app/.next/static ./.next/static
USER nextjs
EXPOSE 3000
CMD ["node", "server.js"]
