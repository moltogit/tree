# syntax=docker/dockerfile:1.7
# ============================================================================
# Tree API — image multi-stage. Build context MUST be the repository root:
#   docker build -f infra/docker/backend.Dockerfile -t tree-api .
# ============================================================================

FROM python:3.12-slim AS builder

# uv is copied from its official distroless-style image (single static binary).
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# 1) Dependencies only, cached by the lockfile.
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# 2) Application sources + install the project non-editable into .venv.
COPY backend/ ./
RUN uv sync --frozen --no-dev --no-editable

# ============================================================================

FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:/usr/local/bin:/usr/bin:/bin" \
    HOME=/tmp \
    TMPDIR=/tmp \
    TREE_ENV=production

WORKDIR /app

# UID/GID numérico no-root: python:3.12-slim no incluye groupadd/useradd.
# /tmp es 1777 por defecto en debian slim, así que HOME y TMPDIR son escribibles.
COPY --from=builder --chown=1001:1001 /app /app

USER 1001:1001

EXPOSE 8000

# Release/run step: apply reversible migrations before serving HTTP traffic.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn tree_app.infrastructure.http.main:app --host 0.0.0.0 --port 8000"]
