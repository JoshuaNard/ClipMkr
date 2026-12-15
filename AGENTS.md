# ClipMkr agent guide

This private studio edits footage supplied by one operator. Read docs/ARCHITECTURE.md and docs/ROADMAP.md before changing workflows. Keep the current milestone usable without external credentials or GPU hardware.

- Use Python 3.12, typed Pydantic contracts, SQLAlchemy and explicit Alembic migrations in apps/backend. Keep FFmpeg in studio/media.py. Keep React, TypeScript and client state in apps/frontend.
- Preserve the separation between HTTP requests, durable state and CPU work. Enqueue identifiers only. Snapshot a version for each render. Treat uploads, metadata, transcripts, prompts and chat as untrusted input. Use controlled paths and argument arrays. Never log credentials or commit .env.
- Only use real, authorized sources. Never synthesize footage, imagery, narration or stories. Never fabricate attribution, evade copyright detection, circumvent platform controls or silently change dialogue. Require authorization for voice imitation and disclose material alterations.
- Keep publishing disabled until explicit approval is bound to the exact export, metadata and destinations. Recheck permissions including soundtrack rights per account, invalidate stale approvals and prevent duplicate uploads. No worker or AI can authorize publication.
- Keep single-user scope. No billing, registration or speculative service split. Document important decisions, limitations, configuration and migration changes.
- Run pytest and Ruff under uv in apps/backend, Vitest, ESLint, Prettier and the build in apps/frontend. Exercise the full upload-to-export path after integration changes. Use tiny licensed fixtures, mock external APIs, and never use actual platform credentials. Test denial of unapproved uploads and duplicate handling before enabling any platform.
