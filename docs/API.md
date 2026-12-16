# HTTP API

Open [interactive API docs](http://127.0.0.1:8000/api/docs) or fetch `/api/openapi.json`. The web UI and the API share the same credentials. Use HTTP Basic with username `studio` if STUDIO_PASSWORD is configured. Requests use JSON except for the multipart upload. All paths below start with `/api`.

| Method and path | Result |
| --- | --- |
| GET /health | Database check, worker heartbeat and storage usage and limits in bytes |
| POST /assets | One multipart field named file. Returns 202 with the processing asset. Repeat for multiple files. |
| GET /assets | Newest uploads first with metadata and import errors |
| GET /sources | `local` followed by configured online sources, see [Sources](SOURCES.md) |
| POST /prompts | Queue a prompt edit: `prompt`, optional `source`, `soundtrack_id`, `asset_ids` and IANA `timezone`. Returns 202 with a `plan` job. On success the job carries `project_id` and version 1. |
| POST /assets/{id}/transcribe | Queue a `transcribe` job for a ready file with audio. 409 while one is already queued or running. |
| POST /assets/{id}/shorts | Create projects from the loudest moments of an analyzed video. Optional `count` (1–10, default 3), `duration` (5–120 s, default 30), `style`, `width` and `height`. Returns the new projects. |
| GET /search?q= | Up to 100 hits where every query word appears in a file name, catalog tags or a transcript segment. Transcript hits include start and end seconds. |
| POST /captions | Send a timeline. Returns captions mapped from transcribed words inside its cuts, in output time. Nothing is saved. |
| GET /assets/{id}/file or /thumbnail | Original or JPEG poster for a ready asset |
| POST /projects | Create a project with a name and timeline. Returns version 1. |
| GET /projects | Most recently edited projects first with current timelines |
| PUT /projects/{id} | Save a new version. Include the current version alongside name and timeline. A stale write returns 409. |
| POST /projects/{id}/render | Send the current version as JSON, e.g. `{"version": 2}`. Returns 202 with the queued job. |
| GET /jobs | Import, plan and render jobs newest first. Plan jobs include the parsed brief and planner messages. |
| POST /jobs/{id}/cancel | Cancel queued or running work |
| POST /jobs/{id}/retry | Requeue failed or cancelled work |
| GET /events | Server-sent events. Each data message contains the current job array. Reconnect to receive a new snapshot. |
| GET, POST /brands · PUT, DELETE /brands/{id} | Brand name, optional watermark and caption colour (six hex digits) |
| GET, POST /accounts · PUT /accounts/{id} | Destination platform (youtube, tiktok or instagram), handle and routed brand. PUT only changes the brand. |
| PUT /assets/{id}/rights | Record `basis`, `holder`, optional `platforms`, `accounts`, `expires` and `note` |
| GET, POST /claims · PUT /claims/{id} | Claims against an asset, optionally for one account. Status is open, released or upheld. |
| GET /jobs/{id}/destinations | For a finished render, every account with whether its brand routes there and what blocks approval |
| GET, POST /approvals | Approve `job_id` for `account_id` with `title`, `description`, optional `scheduled_at` and `"confirm": true`. Returns 409 with reasons when rights, claims, versions or a duplicate block it. Each approval is returned with `problems` and `valid`, rechecked on every read. |
| POST /approvals/{id}/revoke | Withdraw an approval |
| GET /jobs/{id}/file | Range-capable MP4 after success. Add `?download=true` for attachment disposition. |

Example create request, replacing the sample UUID with a ready video asset from the library.

```json
{
  "name": "Field notes",
  "timeline": {
    "clips": [
      {"asset_id": "f251f6da-5da2-47ce-a0cc-b9aa49bd4644", "start": 0.2, "end": 1.6, "fit": "cover", "volume": 1}
    ],
    "style": "clean",
    "captions": [{"start": 0.3, "end": 1.1, "text": "Field notes"}],
    "soundtrack_id": null,
    "source_volume": 1,
    "music_volume": 0.35,
    "width": 1080,
    "height": 1920
  }
}
```

Trim times are fractional seconds. Use cover for a centered crop or contain for black padding. Gains are 0 to 1. Style is clean, cinematic or punchy. Clip volume is 0 to 1. Captions use output time, up to 1,000 entries of up to 200 characters. Assets report `analyzed` and `transcribed`. Set soundtrack_id to an uploaded audio UUID. Remote assets carry `provenance` and are refused with 403 when their source is no longer permitted. Up to 50 cuts, each at least 0.1 seconds, may total one hour. Empty projects are allowed until rendering. A job moves from queued to running and then succeeded or failed. Cancelled and failed work can return to queued. Import failures are also shown on the asset. Errors use the FastAPI detail field.
