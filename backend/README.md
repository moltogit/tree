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

## Snapshots (W2-M2)

- `GET /api/v1/trees/{tree_id}/snapshots` — lista snapshots (más recientes primero).
- `POST /api/v1/trees/{tree_id}/snapshots` — crea un snapshot manual (`label`/`reason` opcionales).
- `POST /api/v1/trees/{tree_id}/snapshots/{snapshot_id}/restore` — restaura el árbol de forma
  atómica y crea automáticamente un snapshot de respaldo (`reason="pre_restore"`), limpiando
  `undo_entries` y conservando `share_links`.

Para integraciones futuras (W2-M4 GEDCOM import), usar el servicio expuesto por
`DatabaseResources` antes de mutar el grafo:

```python
backup = await resources.snapshot_service.create_snapshot(
    tree_id, reason="gedcom_import", label="Antes de importar GEDCOM"
)
```

## Migraciones

```bash
uv run alembic revision -m "descripcion"
uv run alembic upgrade head
```

`alembic/env.py` es asíncrono, lee `TREE_DATABASE_URL` desde settings y lo normaliza al driver
`asyncpg`. En la ola 0 no se definen tablas.


## Observabilidad y hardening (W4-M4)

- `GET /metrics` (raíz, sin auth ni OpenAPI) expone métricas Prometheus 0.0.4:
  requests y duración por route template, outbox procesado/pendiente, AI
  queries y `tree_build_info`. Se desactiva con `TREE_METRICS_ENABLED=false`
  (responde 404 `ProblemDetails`). Detalle en `infra/observability/README.md`.
- Tracing OTel opcional: `TREE_OTEL_ENABLED=true` +
  `TREE_OTEL_ENDPOINT=http://localhost:4318`; si faltan las dependencias OTel
  degrada a no-op con warning. Los logs structlog agregan `trace_id` cuando hay
  span activo (conservan `correlation_id` y `tree_id`).
- Rate limiting por cliente con `TREE_RATE_LIMIT_PER_MINUTE` (default 600; 0 o
  negativo desactiva). Usa Redis (`INCR` + `EXPIRE 60s`) y cae a memoria si
  Redis no está disponible. Exentos: `/metrics`, `/health`, `/ready` y
  preflight `OPTIONS`. Excedido: `429` `ProblemDetails` con
  `code="rate_limited"` y `Retry-After`.
- Headers de seguridad en API y nginx: CSP, HSTS, Permissions-Policy,
  Cross-Origin-Resource-Policy, además de nosniff/DENY/Referrer-Policy.
- El endpoint `GET /api/v1/trees/{tree_id}/subgraph` para árboles completos usa
  un lector streaming de bajo costo (`SubgraphReader`) cuando hay recursos de
  base de datos, manteniendo exactamente el contrato; los subgrafos con
  `root_person_id` usan `TreeService`/repositorios con SQL directo.

## Tests de carga

```bash
cd backend
TREE_TEST_DATABASE_URL='postgresql://user:pass@host:5432/db' uv run pytest -s tests/load
```

Ver `tests/load/README.md` para el dataset de 5.000 nodos, umbrales y tiempos
esperados.
