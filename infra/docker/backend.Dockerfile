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
    TREE_ENV=production

RUN groupadd --system --gid 1001 tree \
    && useradd --system --uid 1001 --gid tree --create-home --shell /usr/sbin/nologin tree

# Keep uv available so the documented `uv run --no-sync uvicorn ...` command works
# without touching the network or the installed virtualenv.
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv

WORKDIR /app

COPY --from=builder --chown=tree:tree /app /app

USER tree

EXPOSE 8000

CMD ["uv", "run", "--no-sync", "uvicorn", "tree_app.infrastructure.http.main:app", "--host", "0.0.0.0", "--port", "8000"]
