# Prompt edits and footage sources

The Create page turns a short brief into an editable timeline. It never renders or publishes on its own. The operator reviews the draft in the editor and starts a render as usual.

## Interpreting a brief

`studio/intent.py` contains a small offline grammar. No language model, tool or network call is involved. It extracts:

| Field | Examples |
| --- | --- |
| Subject | "an edit of **Payton Pritchard**" |
| Opponent | "against the Wizards", "vs Knicks" |
| Game date | "last night", "yesterday", "today", "2026-01-04". Relative dates use the browser's time zone. |
| Song | "use the song Virginia Beach", "set to …", "soundtrack: …" |
| Source | "from my library", "from commons", "from <catalog>" |
| Look | "clean" or "no effects", "cinematic", otherwise "punchy" |
| Length | "20-second", "2 min". 1 to 120 seconds, default 30. |

URLs in the prompt, unknown sources, more than one date and a prompt source that conflicts with the selected source are rejected with a 422. The parser sits behind the `Interpreter` protocol so a future model-backed interpreter can return the same validated `EditSpec`. It must not gain tools, network targets or the ability to approve anything.

## Planning

A `plan` job runs in the worker:

1. **Soundtrack.** A selected audio asset wins. Otherwise the song name must match exactly one library audio file by filename words. Songs are never downloaded. Upload an authorized copy.
2. **Footage.** Clips selected in the form are used as-is, and the operator confirms they have permission. Otherwise library videos are matched by filename or stored catalog metadata. Every subject and opponent word must appear. A date must appear as `YYYY-MM-DD` in the filename or match the catalog `event_date`. Duplicate files, matched by SHA-256, are used once.
3. **Online sources.** These are used for `auto` or `online` when library matches are too short, or when a source is named. Only subject words are sent to Wikimedia Commons. Catalog indexes are downloaded and filtered locally. A plan downloads at most six files, each at most 128 MiB and within storage limits, and keeps them as library assets with provenance.
4. **Cuts.** Matched recordings are cycled without reusing frames. The base cut length follows the look: 2 s punchy, 3.5 s clean, 4.5 s cinematic. Cuts snap to detected beats within ±30 %. Weak or irregular rhythm falls back to the base length.
5. **Result.** The plan creates a project at version 1 in the same transaction that marks the job succeeded. A cancelled or interrupted attempt leaves no project behind.

Plan messages show what matched, what was skipped and why. Retry repeats the original request.

## Sources

| Name | Requirements |
| --- | --- |
| `local` | Uploaded library files. Assets without provenance are treated as operator uploads. |
| `commons` | Wikimedia Commons videos whose licence is CC0 or public domain, with no restrictions, no attribution requirement and no synthetic-media markers. Only `upload.wikimedia.org` originals are fetched. |
| Catalogs | Configured in `MEDIA_CATALOGS` as a JSON object such as `{"team": "https://media.example.org/clips/index.json"}`. The index is a JSON array of at most 2,000 objects with `title`, `url`, `creator`, `license` and `permission`, plus optional `tags`, `event_date` and `generated`. |

`permission` must be one of `owned`, `licensed`, `explicitly_authorized` or `public_domain`. Entries with unknown creators or licences, `generated: true` or synthetic-media words in the title or tags are skipped. Media URLs must be plain HTTPS on the standard port, under the index's directory. They may not contain queries, fragments, credentials or path traversal. Downloads refuse redirects and non-public IP addresses. They resolve DNS once, enforce size and time limits, and must be probed as video before they reach the library.

Permissions are rechecked from current settings whenever a remote asset is used for planning, saving, rendering or rendering a queued job. Removing a catalog from `MEDIA_CATALOGS` revokes its downloaded assets everywhere without deleting them. The library shows each asset's source, creator, licence and permission.

## Limitations

- Matching uses only filenames and metadata. Nothing analyzes what happens in the footage, so check the draft before rendering.
- The English grammar covers common highlight phrasing only. Rephrase or choose clips directly when it misreads a brief.
- Beat detection estimates a single steady tempo from the part of the song the edit uses. It does not find downbeats, sections or drops.
- The three looks are fixed FFmpeg colour filters. They are disclosed in the editor and do not change dialogue or audio.
