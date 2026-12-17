.DEFAULT_GOAL := help
COMPOSE := docker compose

help: ## Show targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

up: ## Build and start the whole stack
	$(COMPOSE) up -d --build --wait

demo: up ## Start the stack, submit sample applications and run them end to end
	$(COMPOSE) exec -e ERP_BASE_URL=http://mock-erp:8100 api python -m scripts.demo

down: ## Stop the stack and delete its data
	$(COMPOSE) down -v

logs: ## Follow robot and API logs
	$(COMPOSE) logs -f robots api

db: ## Start only PostgreSQL (for local tests)
	$(COMPOSE) up -d --wait postgres

install: ## Install Python and web dependencies and the Chromium headless shell
	uv sync
	uv run playwright install chromium
	cd web && npm ci

lint: ## Lint Python and TypeScript
	uv run ruff check .
	uv run ruff format --check .
	cd web && npm run lint && npm run typecheck

test: db ## Run all tests (needs PostgreSQL, Tesseract and Chromium)
	uv run pytest
	cd web && npm test

samples: ## Regenerate the synthetic passport images
	uv run python -m docai.samples.generate

.PHONY: help up demo down logs db install lint test samples
