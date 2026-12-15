# Database

Compose uses PostgreSQL via psycopg. Local development defaults to SQLite in apps/backend/studio.sqlite3 when DATABASE_URL is absent. Use the same database and media root for the API, worker and migrations. SQLite is intended for a single development worker. The pgvector image is ready for a future search migration. No embeddings are stored in Phase 1.

Run `uv run alembic upgrade head` from apps/backend before starting the application. Set DATABASE_URL in the environment or use `uv run --env-file ../../.env alembic upgrade head` to read the root configuration. Compose includes a migration service. Run `uv run alembic check` to compare models to the migrated database. Review generated revisions before committing. Back up media and the database together before upgrades.

| Table | Meaning |
| --- | --- |
| assets | UUID, original display name, size, SHA-256, processing state, duration, dimensions and stream metadata. Repeated uploads retain separate identities. |
| projects | Current project name and integer version. A conditional update rejects stale writes. |
| versions | Immutable project name and ordered timeline JSON. The project UUID and version together are unique. Asset references in JSON are validated by the application. |
| jobs | Import references an asset. Render references a project and version by composite foreign key. Includes progress, attempt, dispatch time, error and export size. The job UUID identifies its output. |

All records use UUIDs and creation and update times in UTC. Originals, thumbnails and exports live in MEDIA_ROOT. Redis carries task identifiers and a short worker heartbeat. Database rows are authoritative. The API dispatcher checks for queued jobs every second, redelivers after five minutes if still queued and marks stalled running jobs failed after five minutes without progress checks. Conditional claims and attempt identifiers prevent duplicate workers from committing the same result. Retry restarts the same job. Cancellation invalidates a running attempt. The worker only exposes a successful file.

The initial migration creates these four tables. Downgrading past it drops their contents. No approval or publishing tables exist yet.
