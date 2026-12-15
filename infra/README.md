# Infraestructura local — Tree

Stack reproducible con Docker Compose (12-factor, paridad dev/prod) y scripts de
verificación de scope por hito.

## Servicios y puertos

| Servicio     | Imagen / build                          | Puertos host → contenedor | Healthcheck                                   |
|--------------|-----------------------------------------|---------------------------|-----------------------------------------------|
| `postgres`   | `pgvector/pgvector:pg16`                | `5432 → 5432`             | `pg_isready -U tree -d tree`                  |
| `redis`      | `redis:7-alpine`                        | `6379 → 6379`             | `redis-cli ping`                              |
| `minio`      | `minio/minio`                           | `9000 → 9000`, `9001 → 9001` | `GET /minio/health/live`                  |
| `minio-init` | `minio/mc` (one-shot)                   | —                         | Crea el bucket `tree-media` y termina (`restart: "no"`) |
| `api`        | `infra/docker/backend.Dockerfile`       | `8000 → 8000`             | `GET /api/v1/health` (python urllib)          |
| `web`        | `infra/docker/frontend.Dockerfile`      | `5173 → 80`               | `GET /` (wget)                                |

- **Credenciales locales por defecto:** Postgres `tree/tree` base `tree`; MinIO
  `tree/tree-secret`; bucket `tree-media`.
- **Red:** `tree_net` (bridge). **Volúmenes:** `tree_pgdata`, `tree_redisdata`,
  `tree_miniodata`.
- **URLs:**
  - Frontend: <http://localhost:5173> (nginx sirve la SPA y proxya `/api/` → `http://api:8000`).
  - API: <http://localhost:8000/api/v1/health> y `/api/v1/ready`.
  - MinIO consola: <http://localhost:9001>.

> Las URLs internas del servicio `api` (`postgres`, `redis`, `minio`) están fijadas
> en `docker-compose.yml` para no heredar `localhost` si existe un `.env` local.

## Archivos

- `docker/backend.Dockerfile` — multi-stage `python:3.12-slim` + `uv`, usuario
  no-root (`tree`), `uv sync --frozen --no-dev`, expone `8000`.
- `docker/frontend.Dockerfile` — multi-stage `node:24-slim` (corepack + pnpm) y
  `nginx:stable-alpine`.
- `docker/nginx.conf` — fallback SPA a `index.html`, proxy `/api/` a `http://api:8000`,
  gzip, cache de assets y headers de seguridad.
- `scope-manifest.json` — matriz de archivos permitidos por hito (W0..W4).
- `scripts/check_scope.py` — validador de scope (solo stdlib).

## Comandos

```bash
cp .env.example .env
make up            # docker compose up -d --wait --build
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
