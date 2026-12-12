.PHONY: install backend frontend demo test lint typecheck migrate sandbox docker-up docker-down

install:
	cd backend && uv sync
	cd frontend && npm ci

backend:
	cd backend && uv run python -m devpilot.main

frontend:
	cd frontend && npm run dev

demo:
	cd backend && uv run python ../scripts/demo.py

test:
	cd backend && uv run python -m pytest
	cd frontend && npm test

lint:
	cd backend && uv run python -m ruff check src tests migrations

typecheck:
	cd backend && uv run python -m mypy
	cd frontend && npm run typecheck

migrate:
	cd backend && uv run python -m alembic upgrade head

sandbox:
	docker build -t devpilot-sandbox:latest -f docker/sandbox.Dockerfile docker

docker-up:
	docker compose up --build

docker-down:
	docker compose down
