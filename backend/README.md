# Tree backend

API HTTP de Tree con arquitectura hexagonal (dominio puro, aplicación con puertos/casos de uso,
infraestructura con FastAPI, SQLAlchemy, Redis, S3 y proveedores de IA).

## Requisitos

- Python 3.12
- [`uv`](https://docs.astral.sh/uv/)

## Puesta en marcha

```bash
cd backend
uv sync --all-extras
uv run uvicorn tree_app.infrastructure.http.main:app --host 0.0.0.0 --port 8000
```

Endpoints de salud (prefijo por defecto `/api/v1`):

- `GET /api/v1/health` — liveness
- `GET /api/v1/ready` — readiness (DB/Redis; devuelve `503` con `ProblemDetails` si falla)

La configuración se lee del entorno con prefijo `TREE_` (ver `.env.example` en la raíz).

## Calidad

```bash
uv run ruff check .
uv run mypy --strict src
uv run lint-imports
uv run pytest
```

## Migraciones

```bash
uv run alembic revision -m "descripcion"
uv run alembic upgrade head
```

`alembic/env.py` es asíncrono, lee `TREE_DATABASE_URL` desde settings y lo normaliza al driver
`asyncpg`. En la ola 0 no se definen tablas.
