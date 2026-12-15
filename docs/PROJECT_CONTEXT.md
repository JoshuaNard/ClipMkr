# Project context and handoff

## Motivation

ClipMkr is a personal, self-hosted production workspace for turning real, authorized video and audio into short-form edits. The goal is to reduce repetitive discovery, trimming, formatting, and organization work while keeping the operator in control of source selection and any future publishing decisions.

AI is intended to help research and analyze media and propose structured editing choices. It must never create source footage, images, fictional stories, or narration. The application should remain useful without an external AI API key. Local editing and media processing are deterministic.

## Current state

Phase 1 is complete. A single operator can upload multiple real video/audio files, review metadata and thumbnails, arrange and trim clips in an ordered project timeline, add a soundtrack, choose an output layout, render through a background worker, follow job progress, preview the export, and download MP4. Projects retain immutable timeline versions. The default short-form preset is 1080×1920 H.264/AAC.

The implementation is a modular monolith: React/Vite frontend, FastAPI API, SQLAlchemy/Alembic persistence, Redis/Celery worker, FFmpeg/FFprobe processing, and a local filesystem media provider. Docker Compose runs PostgreSQL with pgvector, Redis, API, worker, and an integrated static frontend. SQLite is supported for local development. No account integrations, AI provider calls, or publication code exist yet.

## Handoff rules

- Start with [AGENTS.md](../AGENTS.md), [SKILLS.md](../SKILLS.md), and the current roadmap.
- Continue from the phase 2 scope below; do not re-implement phase 1.
- Keep each worker's ownership small and avoid concurrent edits to the same modules.
- Preserve human review and source-permission requirements as later automation is added.
- Update this file with completed work, verified checks, and the next concrete gate after each milestone.

## Next steps

### Phase 2: intelligent editing

1. Add speech transcription and word-level timestamps for uploaded assets, with correction support and source-grounded captions.
2. Add scene detection and audio/music analysis, retaining model confidence and user overrides.
3. Expand the structured timeline for beat markers, caption tracks, and editing presets; keep renderer decisions separate from FFmpeg arguments.
4. Add natural-language prompt interpretation through a provider interface with schema-validated outputs. Prompts may propose edits but cannot invoke arbitrary commands or external actions.
5. Add semantic media search only after transcript and visual feature storage have a migration and a documented model/provider strategy.
6. Add long-form candidate extraction with natural boundaries, context completeness, and reviewable reasons.

### Gates before later phases

- Phase 3: implement provenance and asset/music rights before brand routing, destination selection, and approval requests. Approval must bind to exact output version, metadata, and destination set.
- Phase 4: enable monitoring only for authorized sources and keep the rolling buffer, worker state, resource limits, and health reporting independent of frontend lifetime.
- Phase 5: start with official YouTube OAuth/API support, eligibility checks, idempotency, remote status reconciliation, and manual export fallback. No publishing worker may bypass approval.
- Phase 6: add reference presets, advanced analytics, and advisory performance comparisons only after source metadata and platform metrics have trustworthy provenance.

## Known operational notes

- CPU rendering is the supported baseline. GPU acceleration has not been configured or verified.
- Docker Compose is the documented self-hosted path. On the development workspace used for Phase 1, the Docker Snap runtime was unavailable, so integration checks used local SQLite, a temporary Redis-compatible broker, and bundled FFmpeg binaries. The actual output was verified with FFprobe and full decode.
- The small test fixture is a CC0 recording of crows; its source and transformation are documented in `apps/backend/tests/fixtures/README.md`.
- AVI/MP4/MOV/WebM/MKV and common audio formats are accepted subject to content probing. MPEG-TS is deliberately excluded because the static FFprobe test binary crashed on the reproduced fixture.
