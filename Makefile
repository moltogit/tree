# ============================================================================
# Tree — Makefile raíz (desarrollo local, Docker y quality gates).
# Variables sobreescribibles: make backend-test PYTHON=python3.12
# ============================================================================

SHELL := /bin/bash

COMPOSE ?= docker compose
PYTHON ?= python3
SCOPE ?= W0-M1
BACKEND_DIR ?= backend
FRONTEND_DIR ?= frontend
E2E_DIR ?= e2e
UV ?= uv
PNPM ?= pnpm

.DEFAULT_GOAL := help

.PHONY: help up init-bucket down logs ps \
	backend-install backend-lint backend-test backend-dev backend-format \
	frontend-install frontend-build frontend-test frontend-dev \
	e2e-install e2e-test codegen verify-scope verify test

help: ## Muestra esta ayuda
	@echo "Tree — comandos disponibles:"
	@echo ""
	@grep -E '^[a-zA-Z0-9_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| sort \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}'
	@echo ""
	@echo "Variables sobreescribibles: COMPOSE=$(COMPOSE), SCOPE=$(SCOPE), PYTHON=$(PYTHON)"
	@echo "                           BACKEND_DIR=$(BACKEND_DIR), FRONTEND_DIR=$(FRONTEND_DIR), E2E_DIR=$(E2E_DIR)"

# --- Docker Compose ---------------------------------------------------------

up: ## Levanta el stack (build + wait healthy) y crea el bucket S3
	$(COMPOSE) up -d --wait --build
	$(COMPOSE) --profile init run --rm minio-init

init-bucket: ## Crea el bucket S3 `tree-media` (one-off, profile init)
	$(COMPOSE) --profile init run --rm minio-init

down: ## Detiene y elimina contenedores/red del stack
	$(COMPOSE) down

logs: ## Sigue los logs del stack
	$(COMPOSE) logs -f --tail=100

ps: ## Muestra el estado de los servicios
	$(COMPOSE) ps

# --- Backend ----------------------------------------------------------------

backend-install: ## Instala dependencias del backend con uv (incluye extras/dev)
	cd $(BACKEND_DIR) && $(UV) sync --all-extras

backend-lint: ## Ruff + mypy --strict + import-linter
	cd $(BACKEND_DIR) && $(UV) run ruff check . && $(UV) run mypy --strict src && $(UV) run lint-imports

backend-test: ## Ejecuta pytest del backend
	cd $(BACKEND_DIR) && $(UV) run pytest

backend-dev: ## Corre la API en local con reload (uvicorn :8000)
	cd $(BACKEND_DIR) && $(UV) run uvicorn tree_app.infrastructure.http.main:app --reload --host 0.0.0.0 --port 8000

backend-format: ## Formatea el backend con ruff
	cd $(BACKEND_DIR) && $(UV) run ruff format . && $(UV) run ruff check --fix .

# --- Frontend ---------------------------------------------------------------

frontend-install: ## Instala dependencias del frontend con pnpm
	cd $(FRONTEND_DIR) && $(PNPM) install --frozen-lockfile

frontend-build: ## Build de producción del frontend (frontend/dist)
	cd $(FRONTEND_DIR) && $(PNPM) build

frontend-test: ## Ejecuta los tests del frontend
	cd $(FRONTEND_DIR) && $(PNPM) test

frontend-dev: ## Corre Vite en local (:5173)
	cd $(FRONTEND_DIR) && $(PNPM) dev

codegen: ## Genera tipos TS desde contracts/openapi.yaml
	cd $(FRONTEND_DIR) && $(PNPM) codegen

# --- E2E --------------------------------------------------------------------

e2e-install: ## Instala dependencias de Playwright E2E
	cd $(E2E_DIR) && $(PNPM) install --frozen-lockfile

e2e-test: ## Ejecuta la suite E2E de Playwright
	cd $(E2E_DIR) && $(PNPM) exec playwright test

# --- Verificación -----------------------------------------------------------

verify-scope: ## Valida el diff actual contra el scope (SCOPE=W0-M1)
	$(PYTHON) infra/scripts/check_scope.py --scope $(SCOPE)

verify: backend-lint backend-test frontend-build frontend-test ## Quality gates completos

test: backend-test frontend-test ## Atajo: tests backend + frontend
