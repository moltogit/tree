# Observabilidad — Tree API

Artefactos listos para Prometheus, OpenTelemetry Collector y Grafana. El
`docker-compose.yml` raíz no se modifica desde W4-M4; el orquestador puede
agregar un profile `observability` montando estos archivos.

## Métricas Prometheus

El backend expone `GET /metrics` en la raíz (fuera de `/api/v1`, sin auth y sin
figurar en el OpenAPI para no alterar el contrato). Formato de exposición
Prometheus `0.0.4`, `text/plain; version=0.0.4; charset=utf-8`.

Métricas disponibles:

| Métrica | Tipo | Etiquetas | Descripción |
|---|---|---|---|
| `tree_http_requests_total` | counter | `method`, `path`, `status` | Requests HTTP atendidos. `path` usa el route template (p. ej. `/api/v1/trees/{tree_id}/subgraph`) para mantener baja cardinalidad; métodos desconocidos se normalizan a `OTHER`. |
| `tree_http_request_duration_seconds` | histogram | `method`, `path` (y `le` en buckets) | Duración de requests con buckets `0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10` + `+Inf`, `_sum` y `_count`. |
| `tree_outbox_events_processed_total` | counter | — | Eventos del outbox procesados correctamente. |
| `tree_outbox_pending_events` | gauge | — | Eventos pendientes en el outbox. |
| `tree_ai_queries_total` | counter | — | Consultas Graph-RAG ejecutadas. |
| `tree_build_info` | gauge | `version` | Versión de la API (siempre `1`). |

`GET /metrics` se excluye del middleware de métricas para evitar feedback de
scraping. Los requests que terminan en 4xx/5xx (incluidos 404, 422, 429 y 500)
se registran por status. Si `TREE_METRICS_ENABLED=false`, `/metrics` responde
`404` con `ProblemDetails`.

## Tracing OpenTelemetry (opcional)

Se activa con:

```bash
TREE_OTEL_ENABLED=true
TREE_OTEL_ENDPOINT=http://otel-collector:4318
```

`setup_tracing()` configura un `TracerProvider` con
`Resource(service.name="tree-api")`, `BatchSpanProcessor` +
`OTLPSpanExporter` (OTLP HTTP; se agrega `/v1/traces` si el endpoint no lo
incluye) e instrumenta FastAPI. Al apagar la aplicación se llama a
`shutdown_tracing()`.

La integración es opcional: si `TREE_OTEL_ENABLED=false` no se importa ningún
paquete OTel. Si está activo pero faltan `opentelemetry-sdk`,
`opentelemetry-exporter-otlp-proto-http` u
`opentelemetry-instrumentation-fastapi`, se loguea `otel_dependencies_missing`
y la API arranca sin tracing. El logging structlog agrega `trace_id` cuando hay
un span activo, manteniendo `correlation_id` y `tree_id`.

Para el collector:

```bash
docker run --rm -p 4318:4318 -p 8889:8889 \
  -v "$PWD/infra/observability/otel-collector.yaml:/etc/otelcol/config.yaml" \
  otel/opentelemetry-collector-contrib:latest
```

El pipeline `traces` exporta a `logging`; el pipeline `metrics` exporta a
`logging` y al exporter Prometheus en `:8889`.

## Prometheus, alertas y Grafana

1. Prometheus scrapea `api:8000/metrics` cada 15s (`prometheus.yml`).
2. `alerts.yml` define reglas para:
   - error rate 5xx alto (`> 5%` durante 5m),
   - p95 de latencia `> 200ms` durante 5m,
   - backlog de outbox (`> 1000` eventos durante 10m) y worker detenido.
3. Importar `grafana-dashboard.json` en Grafana (Dashboards → Import → subir
   JSON) y elegir el datasource Prometheus cuando lo pida (`DS_PROMETHEUS`). El
   dashboard incluye request rate, error rate, p50/p95 latency, outbox y AI
   queries.

## Hardening HTTP y rate limiting

- `SecurityHeadersMiddleware` agrega `X-Content-Type-Options: nosniff`,
  `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`,
  `Content-Security-Policy` compatible con React Flow/Tailwind y uploads
  prefirmadas a S3/Silo local, `Strict-Transport-Security`,
  `Permissions-Policy` y `Cross-Origin-Resource-Policy: same-site`.
  nginx aplica los mismos headers a la SPA.
- `TREE_SECURITY_HEADERS=false` desactiva los headers del API.
- Rate limit por cliente (`X-Forwarded-For` primer valor o IP de conexión):
  `TREE_RATE_LIMIT_PER_MINUTE` (default `600`; `0` o negativo desactiva).
  Usa contador atómico Redis (`INCR` + `EXPIRE 60s`) si `TREE_REDIS_URL` está
  configurado; si Redis falla o no hay URL, cae a un limiter en memoria con
  ventana deslizante y lock. `/metrics`, `/health`, `/ready` (con y sin prefijo
  API) y preflight `OPTIONS` están exentos. Al exceder responde `429`
  `application/problem+json` con `code="rate_limited"` y `Retry-After`.

En Compose, para la suite E2E se recomienda subir el límite (por ejemplo
`TREE_RATE_LIMIT_PER_MINUTE=5000`) porque muchas pruebas salen desde la misma
IP en pocos segundos.
