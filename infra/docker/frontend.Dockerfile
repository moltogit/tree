# syntax=docker/dockerfile:1.7
# ============================================================================
# Tree Web — build estático con pnpm y runtime nginx.
# Build context MUST be the repository root:
#   docker build -f infra/docker/frontend.Dockerfile -t tree-web .
# ============================================================================

FROM node:24-slim AS builder

ENV PNPM_HOME="/pnpm" \
    PATH="/pnpm:$PATH" \
    COREPACK_ENABLE_DOWNLOAD_PROMPT=0

RUN corepack enable

WORKDIR /app

# 1) Dependencias según lockfile (capa cacheable).
COPY frontend/package.json frontend/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile

# 2) Código fuente y build de producción (produce /app/dist).
COPY frontend/ ./
RUN pnpm build

# ============================================================================

FROM nginx:stable-alpine AS runtime

# Configuración SPA + proxy /api/ hacia el servicio api.
COPY infra/docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=builder /app/dist /usr/share/nginx/html

EXPOSE 80

HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=5 \
    CMD wget -q -O /dev/null http://localhost/ || exit 1

CMD ["nginx", "-g", "daemon off;"]
