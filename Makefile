.PHONY: help install up down audit ingest fmt lint typecheck test test-neo4j test-llm eval check

help: ## List targets
	@grep -E '^[a-z0-9-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-12s %s\n", $$1, $$2}'

install: ## Install dependencies and git hooks
	uv sync --locked
	uv run pre-commit install

up: ## Start Neo4j and wait until it is healthy
	docker compose up -d --wait

down: ## Stop Neo4j (the data volume is kept)
	docker compose down

audit: ## Print the data audit of the provided dataset
	uv run python -m skillgraph.audit data/skillsfuture_dataset.json

ingest: ## Write the provided dataset into the running Neo4j (safe to run again)
	uv run python -m skillgraph.database.ingest data/skillsfuture_dataset.json

fmt: ## Autofix lint issues, then format
	uv run ruff check --fix .
	uv run ruff format .

lint: ## Lint and check formatting
	uv run ruff check .
	uv run ruff format --check .

typecheck: ## Type-check
	uv run mypy

test: ## Unit tests (no Neo4j, no API key)
	uv run pytest -m "not neo4j and not llm"

test-neo4j: ## Integration tests against the running Neo4j (clears it; run make ingest after)
	uv run pytest -m "neo4j and not llm"

test-llm: ## Tests that call the configured model APIs (needs keys, costs money)
	uv run pytest -m llm

SPLIT ?= dev
eval: ## Score the labelled questions of SPLIT (dev or test); needs Neo4j and keys, costs money
	uv run python -m skillgraph.evaluation.run $(SPLIT)

check: lint typecheck test ## Everything a commit must pass
