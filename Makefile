.PHONY: up down db migrate seed test lint e2e eval

.env:
	cp .env.example .env

up: .env
	docker compose up -d --build --wait

down:
	docker compose down

db: .env
	docker compose up -d --wait db

migrate: db
	cd backend && uv run alembic upgrade head

seed: .env
	docker compose exec api python -m app.seed

test: db
	cd backend && uv run pytest
	cd frontend && pnpm install --frozen-lockfile && pnpm test && pnpm typecheck

lint:
	cd backend && uv run ruff check . ../evaluation ../data

e2e: db
	cd frontend && pnpm install --frozen-lockfile && pnpm e2e

# Calls Claude and costs money; asks before it starts.
eval: .env
	cd backend && uv run python ../evaluation/run_eval.py
