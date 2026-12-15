# Tree E2E (Playwright)

Smoke tests de UI y API para el stack completo de Tree.

## Prerequisitos

- Node.js 24+
- pnpm (la versión está fijada en `packageManager`: pnpm 12)
- Docker con Compose v2

## Correr localmente

Desde la raíz del repositorio, levantar el stack y luego ejecutar Playwright:

```bash
cp -n .env.example .env
docker compose up -d --wait --build

cd e2e
pnpm install --frozen-lockfile
pnpm exec playwright install --with-deps chromium

E2E_BASE_URL=http://localhost:5173 \
E2E_API_URL=http://localhost:8000/api/v1 \
pnpm test
```

Al terminar, bajar el stack y limpiar volúmenes:

```bash
docker compose down -v
```

## Variables de entorno

| Variable | Default | Descripción |
| --- | --- | --- |
| `E2E_BASE_URL` | `http://localhost:5173` | URL base del frontend |
| `E2E_API_URL` | `http://localhost:8000/api/v1` | URL base de la API |

## Scripts útiles

```bash
pnpm typecheck                  # valida tipos con tsc --noEmit
pnpm exec playwright test --list # lista tests sin levantar navegador ni stack
pnpm test                       # corre los smoke tests (requiere stack arriba)
```

Los artefactos de fallos quedan en `test-results/` y el reporte HTML en
`playwright-report/` (ambos ignorados por git).
