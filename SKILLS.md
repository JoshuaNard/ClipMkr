# Agent skills and working procedures

This file describes the reusable skills expected of coding agents in this repository. Read it together with [AGENTS.md](AGENTS.md), [Project context](docs/PROJECT_CONTEXT.md), and the relevant architecture/API documentation before implementation.

## Core skills

### Repository reconnaissance

- Inspect the current tree, `git status`, relevant modules, migrations, and docs before editing.
- Follow existing naming and module boundaries. Add a dependency only when the feature needs it and document the reason.
- Check how the change affects the vertical slice and all configured local/Docker workflows.

### Scoped implementation

- Keep changes small, typed, and reviewable.
- Use structured Pydantic input/output contracts at API boundaries and validate state transitions explicitly.
- Persist editing choices as versioned timeline data. Generate FFmpeg argument arrays only from validated data and trusted application-owned paths.
- Keep long-running work out of request handlers; use durable job state and background workers.
- Keep media ownership, source provenance, usage permissions, and soundtrack rights explicit as those features are added.

### Media engineering

- Work only with user-provided or documented authorized media. Never generate or fabricate footage, still images, narration, transcripts, or source attribution.
- Prefer one FFmpeg encode, CPU-compatible behavior, bounded resource use, and temporary outputs that are atomically promoted on success.
- Probe outputs with FFprobe and test full decoding. Keep a short, documented fixture under `apps/backend/tests/fixtures/`.
- Check whether source audio includes music or other licensed components before reusing it outside tests.

### Frontend engineering

- Preserve the desktop-first production dashboard style and accessible control names.
- Provide loading, empty, failure, cancellation, and completed states for background jobs.
- Keep API requests same-origin and verify the upload, editor, progress, preview, and download path after UI changes.

### Agent coordination and handoff

- Use a coordinator to inspect the task, assign workers clear file boundaries and output expectations, and integrate/review results.
- Avoid overlapping edits. Workers report changed files, commands run, results, limitations, and unresolved questions.
- Keep the issue scope centered on the next roadmap milestone; do not quietly expand into later phases.
- Update `docs/PROJECT_CONTEXT.md`, `docs/ROADMAP.md`, and the applicable reference docs when the milestone or architecture changes.

## Verification skills

For a relevant implementation change, run the narrowest useful checks and report exact results:

- Backend: `cd apps/backend && uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .`, and `uv run --env-file ../../.env alembic check`.
- Frontend: `cd apps/frontend && npm test -- --run`, `npm run lint`, and `npm run build`.
- Integration: use the documented NASA/CC0 or user-authorized fixture, test upload/import, project versioning, render progress, MP4 download, and FFprobe/full decode.
- Never use real platform credentials or publish real content for a test.

If a required service or tool is unavailable, state that limitation and use a clearly labeled fallback. Do not claim a check passed if it did not run.

## Hard boundaries

- No artificial video, images, stories, or AI-written narration.
- No publication without explicit human approval bound to the exact output, metadata, and destinations.
- No platform restriction bypass, DRM circumvention, content-detection evasion, fabricated provenance, plaintext social passwords, or secrets committed to the repository.
- No public registration, billing, SaaS tenancy, or service split without a demonstrated need.
