# Deployment

## Docker Compose (recommended)

1. Install Docker Engine and the Compose plugin.
2. Copy `.env.example` to `.env`. Set unique random values for `POSTGRES_PASSWORD` and `STUDIO_PASSWORD`; keep the database password alphanumeric for the URL in `.env`, and do not commit the file.
3. Run `docker compose up --build -d` from the repository root.
4. Open `http://localhost:8000` and sign in as `studio` using `STUDIO_PASSWORD`.
5. Check health and logs with `docker compose ps` and `docker compose logs -f api worker`.

The API port is published on `127.0.0.1` only. To make it reachable on a trusted private network, change the host portion of the `ports` mapping in `docker-compose.yml` to a private interface address and set `STUDIO_HOSTS` to the exact hostnames/IPs used by clients. Do not expose PostgreSQL or Redis ports. Put remote access behind a private network such as Tailscale and retain authentication.

Persistent state lives in the `postgres-data`, `redis-data`, and `media-data` named volumes. `docker compose down` preserves them. `docker compose down -v` removes them permanently. Back up the database with `docker compose exec -T postgres pg_dump -U clipmkr clipmkr > clipmkr.sql`; back up uploaded and rendered media by archiving the `media-data` volume. Store backups and `.env` separately and securely.

## Local development

Install Python 3.12+, `uv`, Node.js 20+, npm, FFmpeg (including FFprobe), PostgreSQL 16 with pgvector, and Redis 7. Copy `.env.example` to `.env` and use the same alphanumeric random value for `POSTGRES_PASSWORD` and the password segment of `DATABASE_URL` for local development. Then:

```sh
docker compose up -d postgres redis
cd apps/backend
uv sync
uv run --env-file ../../.env alembic upgrade head
```

In separate terminals from the repository root:

```sh
cd apps/backend && uv run --env-file ../../.env uvicorn studio.main:app --reload --host 127.0.0.1 --port 8000 --no-proxy-headers
```

```sh
cd apps/backend && uv run --env-file ../../.env celery -A studio.worker:celery worker --loglevel=INFO --concurrency=1
```

```sh
cd apps/frontend && npm ci && npm run dev
```

The local frontend dev server proxies API requests to port 8000. Use the address printed by Vite. Development environment variables and default database connection details are documented in `.env.example` and backend configuration.

## Configuration

At minimum, configure `POSTGRES_PASSWORD`, `STUDIO_PASSWORD`, `MAX_UPLOAD_MB`, `MAX_STORAGE_MB`, and `STUDIO_HOSTS`. `MEDIA_ROOT` points to the controlled media directory. Never place secrets in source control or logs. The initial editing workflow requires no provider API keys.

## GPU support

CPU rendering is the baseline. GPU acceleration requires a compatible host driver and a separately validated FFmpeg image/runtime configuration; it is not enabled by this initial Compose file.
