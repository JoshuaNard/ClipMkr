# Architecture

Phase 1 uses a modular monolith. A React application sends same-origin requests to FastAPI. PostgreSQL stores media records, immutable project versions and jobs. Redis transports job identifiers to a separate Celery process. Both processes mount the same private filesystem. A server-sent event stream lets the UI observe durable job state across reloads.

1. Stream an upload to an application-owned path, cap bytes, hash it and enqueue inspection. FFprobe classifies streams and FFmpeg extracts a frame for video.
2. Edit an ordered JSON timeline. Validate references, time ranges, dimensions and gains before creating a version. An expected version protects concurrent edits.
3. Pin a render to one version. A worker claims the job, resolves trusted paths, encodes and checks an MP4, then exposes it through authenticated range requests. Failed work can be retried without modifying the source.
4. Exercise this workflow with real footage and inspect the resulting streams and duration.

## Decisions

The initial renderer uses FFmpeg directly because its filters cover trimming, compositing, cropping and audio mixing in a single encode. Revisit Remotion if caption animation or compositing becomes difficult to express. Local storage keeps source and export access private without a separate object server. Keep timeline JSON independent of FFmpeg so a later planner can generate the same validated data as the UI.

Transcription and reframing detection run locally on the worker CPU. Search matches words in names and transcripts; defer pgvector embeddings, workflow graphs and GPU workers until meaning-based search or volume requires them. There is still no publishing code or AI call. Phase 2 adds a `plan` job: an offline grammar parses the brief in the API, then the worker resolves permitted media and writes an ordinary timeline version for the operator to review ([Sources](SOURCES.md)). The worker can download from allow-listed sources only, and provenance travels with each asset so permission is rechecked from current settings at every use. Future AI providers may propose structured edits, never execute commands or approve publication.
