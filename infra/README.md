# Infraestructura local — Tree

Stack reproducible con Docker Compose (12-factor, paridad dev/prod) y scripts de
verificación de scope por hito.

## Servicios y puertos

| Servicio     | Imagen / build                          | Puertos host → contenedor | Healthcheck                                   |
|--------------|-----------------------------------------|---------------------------|-----------------------------------------------|
| `postgres`   | `pgvector/pgvector:pg16`                | `5432 → 5432`             | `pg_isready -U tree -d tree`                  |
| `redis`      | `redis:7-alpine`                        | `6379 → 6379`             | `redis-cli ping`                              |
| `minio`      | `pgsty/silo:latest` (Silo, drop-in de MinIO) | `9000 → 9000`, `9001 → 9001` | `GET /minio/health/live`               |
| `minio-init` | `pgsty/silo:latest` (one-off, profile `init`, trae `mc`) | —       | Crea el bucket `tree-media` y termina (`make init-bucket`) |
| `api`        | `infra/docker/backend.Dockerfile`       | `8000 → 8000`             | `GET /api/v1/health` (python urllib)          |
| `web`        | `infra/docker/frontend.Dockerfile`      | `5173 → 80`               | `GET /` (wget)                                |

- **S3 local:** el servicio `minio` usa Silo (`pgsty/silo:latest`), un fork
  drop-in mantenido de MinIO, porque las imágenes oficiales `minio/minio` y
  `minio/mc` fueron retiradas de Docker Hub en 2026. Mantiene la misma API S3,
  credenciales (`MINIO_ROOT_USER`/`MINIO_ROOT_PASSWORD`), puertos 9000/9001,
  consola en `/` y healthcheck `/minio/health/live`.
- **Credenciales locales por defecto:** Postgres `tree/tree` base `tree`; S3
  `tree/tree-secret`; bucket `tree-media`.
- **Red:** `tree_net` (bridge). **Volúmenes:** `tree_pgdata`, `tree_redisdata`,
  `tree_miniodata`.
- **URLs:**
  - Frontend: <http://localhost:5173> (nginx sirve la SPA y proxya `/api/` → `http://api:8000`).
  - API: <http://localhost:8000/api/v1/health> y `/api/v1/ready`.
  - Consola S3 (Silo): <http://localhost:9001>.

> Las URLs internas del servicio `api` (`postgres`, `redis`, `minio`) están fijadas
> en `docker-compose.yml` para no heredar `localhost` si existe un `.env` local.

`minio-init` es un contenedor one-off bajo el profile `init`: no se inicia con
`docker compose up` porque `--wait` considera fallo que un servicio salga, aunque
termine con código 0. `make up` ejecuta el stack y luego crea el bucket; con
`docker compose up -d --wait --build` directo, crear el bucket después con
`make init-bucket` (equivale a `docker compose --profile init run --rm minio-init`).

## Archivos

- `docker/backend.Dockerfile` — multi-stage `python:3.12-slim` + `uv`, usuario
  no-root numérico (`1001:1001`), `uv sync --frozen --no-dev --no-editable`,
  expone `8000`.
- `docker/frontend.Dockerfile` — multi-stage `node:24-slim` (`pnpm` instalado vía
  npm, sin corepack) y `nginx:stable-alpine`.
- `docker/nginx.conf` — fallback SPA a `index.html`, proxy `/api/` a `http://api:8000`,
  gzip, cache de assets y headers de seguridad.
- `observability/prometheus.yml` — scrape de `api:8000/metrics`.
- `observability/otel-collector.yaml` — collector OTLP HTTP (`4318`) a logging
  y exporter Prometheus (`8889`).
- `observability/alerts.yml` — reglas de error rate, latencia p95 y outbox.
- `observability/grafana-dashboard.json` — dashboard de requests, errores,
  latencia, outbox e IA.
- `observability/README.md` — guía de métricas, endpoints, OTel/collector,
  Prometheus/Grafana, rate limiting y CSP/HSTS.
- `scope-manifest.json` — matriz de archivos permitidos por hito (W0..W4).
- `scripts/check_scope.py` — validador de scope (solo stdlib).

## Comandos

```bash
cp .env.example .env
make up            # docker compose up -d --wait --build + crea bucket S3
make init-bucket   # crea el bucket S3 (profile init, one-off)
make logs
make down

make backend-install
make backend-lint
make backend-test
make backend-dev   # uvicorn :8000

make frontend-install
make frontend-build
make frontend-test
make frontend-dev  # vite :5173

make e2e-install
make e2e-test
make codegen

# Validar cambios contra el scope del hito
make verify-scope SCOPE=W0-M1
python3 infra/scripts/check_scope.py --scope W0-M1 \
  --files infra/docker/backend.Dockerfile
git diff --name-only | python3 infra/scripts/check_scope.py --scope W1-M1
python3 infra/scripts/check_scope.py --list

make verify        # backend-lint + backend-test + frontend-build + frontend-test
```

Los Dockerfiles se construyen con **contexto = raíz del repositorio**:

```bash
docker build -f infra/docker/backend.Dockerfile -t tree-api .
docker build -f infra/docker/frontend.Dockerfile -t tree-web .
```

El contenedor `api` ejecuta `alembic upgrade head` antes de iniciar `uvicorn`, de modo que
`docker compose up -d --wait --build` deja la base de datos migrada sin pasos manuales.
En desarrollo local (sin Docker) corré `make migrate` con `TREE_DATABASE_URL` apuntando a
tu PostgreSQL.
