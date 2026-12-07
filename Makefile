.DEFAULT_GOAL := help
BACKEND := backend

help:  ## Show targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-12s %s\n", $$1, $$2}'

install:  ## Create venv and install backend + frontend deps
	cd $(BACKEND) && python3.12 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
	cd frontend && npm ci

check: lint typecheck test eval  ## Everything CI runs

lint:  ## Ruff lint + format check
	cd $(BACKEND) && .venv/bin/ruff check . && .venv/bin/ruff format --check .

typecheck:  ## mypy --strict
	cd $(BACKEND) && .venv/bin/mypy app

test:  ## Tests with coverage gate
	cd $(BACKEND) && .venv/bin/pytest --cov=app --cov-report=term-missing

eval:  ## Offline agent evals (set LLM_PROVIDER=openai for the real gate)
	cd $(BACKEND) && .venv/bin/python -m evals.run_evals --max-unsafe 0

migrate:  ## Apply migrations to DATABASE_URL
	cd $(BACKEND) && .venv/bin/alembic upgrade head

seed:  ## Load and process demo tickets
	cd $(BACKEND) && .venv/bin/python -m scripts.seed

dev:  ## API with embedded worker on :8000
	cd $(BACKEND) && WORKER_EMBEDDED=true .venv/bin/uvicorn app.main:app --reload

up:  ## Full stack in Docker (Postgres, migrations, API, 2 workers)
	docker compose up --build

.PHONY: help install check lint typecheck test eval migrate seed dev up
