# ClipMkr

ClipMkr is a private, self-hosted studio for editing real video footage into short-form videos. AI assists with analysis and workflow; it does not generate footage, images, stories, or narration. Phase 1 focuses on importing local media, arranging and trimming clips, adding an uploaded soundtrack, rendering a vertical MP4, and reviewing/downloading the result.

## Requirements

- Docker Engine with the Compose plugin, or Python 3.12+, `uv`, Node.js 20+, npm, FFmpeg/FFprobe, PostgreSQL 16 with pgvector, and Redis 7 for local development.
- No external AI provider credentials are needed for local editing.

## Start with Docker Compose

```sh
cp .env.example .env
# Edit .env and set unique random passwords. Keep the PostgreSQL password alphanumeric so its URL stays valid.
docker compose up --build -d
```

Open <http://localhost:8000>. The API is bound to localhost by default. The initial app credentials use username `studio` and the `STUDIO_PASSWORD` in `.env`. Inspect startup with `docker compose logs -f api worker`; stop with `docker compose down`. Media, PostgreSQL, and Redis are kept in named volumes. `docker compose down -v` deletes those volumes and all stored media/database state.

## Local development

Start PostgreSQL and Redis with `docker compose up -d postgres redis`, then follow [Deployment](docs/DEPLOYMENT.md) for frontend, API, and worker setup. FFmpeg must be installed on the host. The `Makefile` includes convenience targets.

## Current status

See [Roadmap](docs/ROADMAP.md) for implemented and planned work. The app is a single-user personal tool: it has no public registration, billing, or multi-tenant features. All externally published content must pass a human approval step; platform connections and automated publishing are later phases.

## Key docs

- [Agent guide](AGENTS.md)
- [Agent skills](SKILLS.md)
- [Project context and next steps](docs/PROJECT_CONTEXT.md)
- [Architecture](docs/ARCHITECTURE.md)
- [API](docs/API.md)
- [Database](docs/DATABASE.md)
- [Deployment](docs/DEPLOYMENT.md)
- [Security](docs/SECURITY.md)
- [Media processing](docs/MEDIA_PROCESSING.md)
- [Platform integrations](docs/PLATFORM_INTEGRATIONS.md)
- [Roadmap](docs/ROADMAP.md)
