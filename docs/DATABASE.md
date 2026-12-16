# Database

Compose uses PostgreSQL via psycopg. Local development defaults to SQLite in apps/backend/studio.sqlite3 when DATABASE_URL is absent. Use the same database and media root for the API, worker and migrations. SQLite is intended for a single development worker. The pgvector image is ready for a future search migration. No embeddings are stored in Phase 1.

Run `uv run alembic upgrade head` from apps/backend before starting the application. Set DATABASE_URL in the environment or use `uv run --env-file ../../.env alembic upgrade head` to read the root configuration. Compose includes a migration service. Run `uv run alembic check` to compare models to the migrated database. Review generated revisions before committing. Back up media and the database together before upgrades.

| Table | Meaning |
| --- | --- |
| assets | UUID, original display name, size, SHA-256, processing state, duration, dimensions and stream metadata. Downloaded media stores source, creator, licence, permission and URL in `provenance`. Repeated uploads retain separate identities. |
| projects | Current project name and integer version. A conditional update rejects stale writes. |
| versions | Immutable project name and ordered timeline JSON. The project UUID and version together are unique. Asset references in JSON are validated by the application. |
| jobs | Import references an asset. Render references a project and version by composite foreign key. Plan stores the request and parsed brief in `plan` and references the project and version it created only after success. Includes progress, attempt, dispatch time, error and export size. The job UUID identifies its output. |

All records use UUIDs and creation and update times in UTC. Originals, thumbnails and exports live in MEDIA_ROOT. Redis carries task identifiers and a short worker heartbeat. Database rows are authoritative. The API dispatcher checks for queued jobs every second, redelivers after five minutes if still queued and marks stalled running jobs failed after five minutes without progress checks. Conditional claims and attempt identifiers prevent duplicate workers from committing the same result. Retry restarts the same job. Cancellation invalidates a running attempt. The worker only exposes a successful file.

The initial migration creates these four tables. Downgrading past it drops their contents. Revision `39b8167c1af2` adds asset provenance and plan jobs. It rebuilds `jobs` to replace the unnamed check constraint, preserving import and render rows. Its downgrade deletes plan jobs and refuses to run while any asset has provenance, so rights records are never discarded. Restore a backup instead. Revision `5c2d8e41a7b0` adds `assets.analysis` (scene cut times and per-second loudness), `assets.transcript` (language and segments with word timings) and `transcribe` jobs. It rebuilds `jobs` once more and names the kind constraint `ck_jobs_kind` so later revisions can replace it in place. Its downgrade drops transcription jobs, analysis and transcripts, which can be regenerated from the originals. No approval or publishing tables exist yet.
