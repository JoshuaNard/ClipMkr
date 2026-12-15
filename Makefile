.PHONY: setup env infra up down logs migrate frontend backend worker

env:
	cp -n .env.example .env

infra:
	docker compose up -d postgres redis

up:
	docker compose up --build -d

down:
	docker compose down

logs:
	docker compose logs -f api worker

migrate:
	cd apps/backend && uv run --env-file ../../.env alembic upgrade head

frontend:
	cd apps/frontend && npm ci && npm run dev

backend:
	cd apps/backend && uv sync && uv run --env-file ../../.env uvicorn studio.main:app --reload --host 127.0.0.1 --port 8000 --no-proxy-headers

worker:
	cd apps/backend && uv run --env-file ../../.env celery -A studio.worker:celery worker --loglevel=INFO --concurrency=1
