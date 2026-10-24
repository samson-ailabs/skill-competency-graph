.PHONY: help install fmt lint typecheck test check

help: ## List targets
	@grep -E '^[a-z0-9-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-12s %s\n", $$1, $$2}'

install: ## Install dependencies and git hooks
	uv sync --locked
	uv run pre-commit install

fmt: ## Autofix lint issues, then format
	uv run ruff check --fix .
	uv run ruff format .

lint: ## Lint and check formatting
	uv run ruff check .
	uv run ruff format --check .

typecheck: ## Type-check
	uv run mypy

test: ## Unit tests
	uv run pytest

check: lint typecheck test ## Everything a commit must pass
