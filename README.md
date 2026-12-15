# Tree

Plataforma genealógica basada en grafos, editable por manipulación directa (drag & drop),
compartible en un clic con privacidad automática, compatible con GEDCOM y con motor Graph-RAG
y resolución semántica de entidades.

- **Backend:** Python 3.12 · FastAPI · Pydantic v2 · SQLAlchemy 2 (async) · Alembic
- **Frontend:** TypeScript 5 · React 19 · Vite · Tailwind CSS · `@xyflow/react` · `elkjs` ·
  `zustand` · `@tanstack/react-query` · `cmdk` · `sonner`
- **Datos:** PostgreSQL 16 + `pgvector` · Redis 7 + ARQ · MinIO (S3)
- **IA:** adaptadores intercambiables Ollama / OpenAI / Gemini / DeterministicFake

## Arranque rápido

```bash
cp .env.example .env
docker compose up -d --wait        # postgres, redis, minio, api, worker, web
# API:      http://localhost:8000/api/v1/health
# Frontend: http://localhost:5173
```

Desarrollo local sin Docker:

```bash
make backend-dev      # uvicorn con reload
make frontend-dev     # vite
make test             # pytest + vitest
```

## Estructura

```text
tree/
├── contracts/          # OpenAPI 3.1 + JSON Schemas + eventos (fuente única de verdad)
├── backend/src/tree_app/
│   ├── domain/         # Núcleo puro (sin frameworks)
│   ├── application/    # Casos de uso, puertos, DTOs
│   └── infrastructure/ # FastAPI, Postgres, Redis, MinIO, GEDCOM, LLM, Outbox
├── frontend/src/
│   ├── core/           # Tipos OpenAPI, Undo/Redo, layout ELK
│   ├── features/       # canvas, quick-actions, inspector, sharing, gedcom, ai-chat, dedup, analytics
│   └── shared/         # Design system, cliente HTTP optimista, toasts
├── infra/              # Dockerfiles, compose, observabilidad, scripts
├── e2e/                # Playwright (funcional + gestos UX)
├── .agent/             # Estado de olas y reglas UX (orquestador)
└── .github/workflows/  # CI/CD y quality gates
```

## Principios

1. **UX-First (P0):** ver [`.agent/UX-RULES.md`](.agent/UX-RULES.md).
2. **Arquitectura hexagonal:** fronteras verificadas con `import-linter` y
   `eslint-plugin-boundaries`.
3. **Contract-first:** `contracts/openapi.yaml` se congela al abrir cada ola; los tipos TS se
   generan desde él.
4. **12-Factor:** configuración por entorno, procesos stateless, paridad dev/prod con Docker
   Compose.

## Estado de olas

El avance autónomo vive en [`.agent/wave-state.json`](.agent/wave-state.json).
