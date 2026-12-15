# Tree Frontend

Scaffold Vite + React 19 + TypeScript 5 (strict) + Tailwind CSS v4, listo para el lienzo
infinito de las próximas olas. Sin formularios, sin modales y sin pasos de configuración:
el primer render muestra la tarjeta raíz sobre el canvas.

## Scripts

```bash
pnpm install    # instalar dependencias
pnpm dev        # Vite en http://localhost:5173 (proxy /api -> http://localhost:8000)
pnpm build      # typecheck + build de producción
pnpm preview    # servir build en el puerto 5173
pnpm lint       # ESLint (flat config + fronteras de arquitectura)
pnpm typecheck  # tsc --noEmit
pnpm test       # Vitest + Testing Library (jsdom)
pnpm codegen    # regenerar src/core/api-types.ts desde ../contracts/openapi.yaml
```

## Estructura

```text
frontend/
├── index.html
├── vite.config.ts          # React + Tailwind v4, alias @ -> src, proxy /api
├── vitest.config.ts        # jsdom + globals + setup jest-dom
├── eslint.config.js        # reglas + boundaries
└── src/
    ├── app/                # composición (App) y providers
    ├── core/               # tipos OpenAPI generados, config, comandos y layout (W1)
    ├── features/           # canvas (tarjeta raíz + salud de API); futuras features
    ├── shared/             # cliente HTTP tipado y UI base
    └── test/               # setup de tests
```

## Fronteras de arquitectura

Verificadas con `eslint-plugin-boundaries` (`pnpm lint`):

- `core` → solo `core`
- `shared` → `core`, `shared`
- `features` → `core`, `shared`, `features`
- `app` → todo
