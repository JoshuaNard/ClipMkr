"""Resolve a parsed request to real media, then build an editable, beat-aligned cut."""

import math
import re
from collections.abc import Callable, Iterable
from pathlib import Path
from tempfile import TemporaryFile
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select

from . import media, sources, storage, vision
from .config import settings
from .db import Asset, sessions
from .intent import words
from .schemas import Caption, ClipSpec, EditSpec, Plan, Timeline


def permitted(asset: Asset) -> bool:
    if asset.provenance is None:
        return True
    try:
        return sources.authorized(sources.Candidate.model_validate(asset.provenance))
    except (ValidationError, sources.SourceError):
        return False


def _matches(spec: EditSpec, title: str, candidate: sources.Candidate | None = None) -> bool:
    tokens = set(words(title))
    if candidate:
        tokens.update(words(" ".join(candidate.tags)))
    if not set(words(spec.subject) + words(spec.opponent or "")) <= tokens:
        return False
    if not spec.event_date:
        return True
    if candidate and candidate.event_date:
        return candidate.event_date == spec.event_date
    expected = spec.event_date.isoformat().replace("-", "[-_. ]")
    return bool(re.search(rf"(?<!\d){expected}(?!\d)", title))


def _unique(videos: Iterable[Asset]) -> list[Asset]:
    seen, result = set(), []
    for video in videos:
        if video.sha256 not in seen and (video.duration or 0) >= 0.1:
            result.append(video)
            seen.add(video.sha256)
    return result


def _music(plan: Plan, library: list[Asset]) -> Asset | None:
    songs = [asset for asset in library if asset.kind == "audio"]
    if plan.request.soundtrack_id:
        track = next((song for song in songs if song.id == plan.request.soundtrack_id), None)
        if not track:
            raise media.MediaError("The selected soundtrack is unavailable. Choose a ready track.")
        plan.messages.append(f"Using your selected soundtrack, {track.name}.")
        return track
    if plan.spec.song:
        wanted = [w for w in words(plan.spec.song) if w != "by"]
        choices = [a for a in songs if wanted and set(wanted) <= set(words(Path(a.name).stem))]
        exact = [a for a in choices if words(Path(a.name).stem) == wanted]
        distinct = {a.sha256: a for a in exact or choices}
        if len(distinct) > 1:
            raise media.MediaError("Multiple soundtracks match. Choose the recording you want.")
        if not distinct:
            raise media.MediaError(
                f"Upload an authorized copy of “{plan.spec.song}” or select a soundtrack."
            )
        song = next(iter(distinct.values()))
        plan.messages.append(f"Matched soundtrack by filename, {song.name}.")
        return song
    return None


def _import(candidate: sources.Candidate, checkpoint: Callable[[], None]) -> Asset:
    """Keep approved, probed downloads as reusable library assets even after a cancelled edit."""
    if not sources.authorized(candidate):
        raise media.MediaError("This source is no longer permitted.")
    asset = Asset(
        id=uuid4(),
        name=candidate.title.removesuffix(candidate.suffix)[:220] + candidate.suffix,
        provenance=candidate.model_dump(mode="json"),
    )
    path = storage.original(asset)
    thumb = storage.poster(asset.id)
    try:
        with TemporaryFile(dir=storage.root()) as stream:
            limit = min(
                settings.max_upload, settings.storage_limit - storage.usage(), 128 * 1024**2
            )
            if limit < 1:
                raise media.MediaError("The media library is full.")
            size = sources.download(candidate, stream, limit)
            checkpoint()
            stream.seek(0)
            storage.store(asset, stream, size)
        info = media.probe(path)
        if info.kind != "video" or info.duration < 0.1 or not permitted(asset):
            raise media.MediaError("A source did not provide a usable, permitted video.")
        media.thumbnail(path, thumb)
        if storage.usage() > settings.storage_limit:
            raise media.MediaError("The media library is full.")
        asset.kind, asset.duration, asset.has_audio = info.kind, info.duration, info.has_audio
        asset.width, asset.height, asset.status = info.width, info.height, "ready"
        with sessions.begin() as db:
            db.add(asset)
        return asset
    except Exception:
        path.unlink(missing_ok=True)
        thumb.unlink(missing_ok=True)
        raise


def _videos(plan: Plan, library: list[Asset], checkpoint: Callable[[], None]) -> list[Asset]:
    spec = plan.spec
    videos = [a for a in library if a.kind == "video"]
    if plan.request.asset_ids:
        by_id = {a.id: a for a in videos}
        if any(key not in by_id for key in plan.request.asset_ids):
            raise media.MediaError(
                "A selected clip is unavailable. Choose ready, permitted videos."
            )
        plan.messages.append("Using your supplied clips in place of a metadata search.")
        return _unique(by_id[key] for key in plan.request.asset_ids)
    matches = []
    for asset in videos:
        candidate = sources.Candidate.model_validate(asset.provenance) if asset.provenance else None
        if spec.source == "online" and not candidate:
            continue
        if spec.source not in {"auto", "online", "local"} and (
            not candidate or candidate.source != spec.source
        ):
            continue
        if _matches(spec, candidate.title if candidate else Path(asset.name).stem, candidate):
            matches.append(asset)
    matches = _unique(sorted(matches, key=lambda a: (a.width or 0) * (a.height or 0), reverse=True))
    if matches:
        plan.messages.append(
            f"Matched {len(matches)} library videos by filename or catalog metadata."
        )
    if spec.source == "local":
        return matches
    available = sources.available()
    if spec.source not in {"auto", "online"}:
        available = [spec.source] if spec.source in available else []
    cached = {a.provenance["url"] for a in videos if a.provenance}
    attempts = 0
    for source in available:
        if attempts >= 6 or (
            len(matches) >= 3 and sum(a.duration or 0 for a in matches) >= spec.duration
        ):
            break
        checkpoint()
        try:
            results = sources.search(source, spec.subject)
        except sources.SourceError as exc:
            plan.messages.append(f"{source} search failed. {exc}")
            continue
        eligible = [
            c
            for c in results
            if c.source == source and sources.authorized(c) and _matches(spec, c.title, c)
        ]
        plan.messages.append(f"{source} returned {len(eligible)} permitted metadata matches.")
        for candidate in eligible:
            if candidate.url in cached:
                continue
            checkpoint()
            attempts += 1
            cached.add(candidate.url)
            try:
                asset = _import(candidate, checkpoint)
                matches = _unique([*matches, asset])
            except (sources.SourceError, media.MediaError, HTTPException):
                plan.messages.append(
                    f"Skipped a {source} download that failed permission, size or media checks."
                )
            if attempts >= 6 or (
                len(matches) >= 3 and sum(a.duration or 0 for a in matches) >= spec.duration
            ):
                break
    return matches


def _spans(asset: Asset, spec: EditSpec, pace: float) -> list[tuple[float, float]]:
    """A long analyzed recording yields its loudest moments; anything else plays in order."""
    duration = asset.duration or 0.0
    analysis = getattr(asset, "analysis", None)
    if analysis and duration > 3 * spec.duration:
        count = math.ceil(spec.duration / pace) + 2
        found = reactions(duration, analysis, count)
        # Quiet games have few surges; fill the rest with the loudest stretches.
        for start, end in moments(duration, analysis, 6.5, count):
            if len(found) < count and all(end <= s or start >= e for s, e in found):
                found.append((start, end))
        return sorted(found)
    return [(0.0, duration)]


def reactions(duration: float, analysis: dict, count: int) -> list[tuple[float, float]]:
    """Windows around sudden crowd or commentary surges: the play before, the reaction after.

    A made shot is followed within a second by a jump in loudness, so each window runs
    from five seconds before the surge to 1.5 seconds after it. Broadcast audio is heavily
    compressed, so surges are ranked against each other rather than a fixed level.
    """
    loud = analysis.get("loudness", [])
    surges = []
    for i in range(6, len(loud)):
        before = sum(loud[i - 6 : i - 1]) / 5
        rise = loud[i] - before
        # Ignore audio fading in from silence at the start or after a cut to black.
        if rise >= 1.5 and min(loud[i - 6 : i - 1]) > -60:
            surges.append((rise + 0.2 * (loud[i] + 60), i))
    picked: list[int] = []
    # Strongest first; on a tie the earliest second is the onset.
    for _, second in sorted(surges, key=lambda s: (-s[0], s[1])):
        if all(abs(second - other) >= 8 for other in picked):
            picked.append(second)
            if len(picked) == count:
                break
    return [(max(0.0, s - 5.0), min(duration, s + 1.5)) for s in sorted(picked) if s - 5.0 >= 0]


def assemble(videos: list[Asset], spec: EditSpec, beats: list[float]) -> list[ClipSpec]:
    """Cycle through different recordings, using each frame at most once."""
    clips = []
    elapsed = 0.0
    pace = {"clean": 3.5, "cinematic": 4.5, "punchy": 2.0}[spec.style]
    # Give short briefs a chance to include several different angles.
    pace = min(pace, max(0.25, spec.duration / min(3, len(videos))))
    long_form = {
        v.id
        for v in videos
        if getattr(v, "analysis", None) and (v.duration or 0) > 3 * spec.duration
    }
    if long_form:
        # A cut from a full game needs a few seconds to show the play.
        pace = max(pace, 5.0)
    spans = {v.id: _spans(v, spec, pace) for v in videos}
    while len(clips) < 50 and spec.duration - elapsed >= 0.0999999:
        before = len(clips)
        for asset in videos:
            if len(clips) >= 50 or not spans[asset.id]:
                continue
            start, stop = spans[asset.id][0]
            remaining = min(stop - start, spec.duration - elapsed)
            if remaining < 0.0999999:
                spans[asset.id].pop(0)
                continue
            if asset.id in long_form:
                # Keep the whole play: trim from the front so the make and reaction stay.
                clips.append(ClipSpec(asset_id=asset.id, start=stop - remaining, end=stop))
                elapsed += remaining
                spans[asset.id].pop(0)
                continue
            length = min(pace, remaining)
            if remaining > pace + 0.2:
                options = [
                    beat - elapsed
                    for beat in beats
                    if pace * 0.70 <= beat - elapsed <= min(remaining, pace * 1.3)
                ]
                if options:
                    length = min(options, key=lambda n: abs(n - pace))
            if remaining - length < 0.1:
                length = remaining
            end = min(start + length, stop)
            clips.append(ClipSpec(asset_id=asset.id, start=start, end=end))
            elapsed += end - start
            spans[asset.id][0] = (end, stop)
        if before == len(clips):
            break
    return clips


def build(plan: Plan, progress: Callable[[int], None]) -> Timeline:
    with sessions() as db:
        library = [
            asset
            for asset in db.scalars(
                select(Asset).where(Asset.status == "ready").order_by(Asset.created_at.desc())
            )
            if permitted(asset)
        ]
    track = _music(plan, library)
    progress(10)
    videos = _videos(plan, library, lambda: progress(30))
    if not videos:
        raise media.MediaError(
            "No permitted matching footage. Upload your own clips and select them, or check the source and game details."
        )
    plan.matched = len(videos)
    progress(65)
    markers = media.beats(storage.original(track), plan.spec.duration) if track else []
    plan.beats = len(markers)
    if track and not markers:
        plan.messages.append("No clear beats detected. Used the style's default cut length.")
    clips = assemble(videos, plan.spec, markers)
    duration = sum(c.end - c.start for c in clips)
    if duration + 0.1 < plan.spec.duration:
        plan.messages.append(
            f"Built {duration:.1f}s from the available footage within the 50-cut limit. Add more clips for a longer edit."
        )
    by_id = {v.id: v for v in videos}
    landscape = [
        c for c in clips if (by_id[c.asset_id].width or 0) > (by_id[c.asset_id].height or 0)
    ]
    try:
        for i, clip in enumerate(landscape):
            progress(70 + 25 * i // len(landscape))
            asset = by_id[clip.asset_id]
            clip.focus = vision.focus(
                storage.original(asset), clip.start, clip.end, asset.width, asset.height
            )
        if landscape:
            plan.messages.append(f"Reframed {len(landscape)} landscape cuts to follow the action.")
    except (media.MediaError, OSError, ImportError, RuntimeError) as exc:
        # Reframing improves the cut but must never block it; centre crops still work.
        for clip in landscape:
            clip.focus = []
        reason = str(exc) if isinstance(exc, media.MediaError) else "the detector is unavailable"
        plan.messages.append(f"Used centre crops because {reason.rstrip('.')}.")
    progress(95)
    return Timeline(
        clips=clips,
        style=plan.spec.style,
        transition={"clean": "cut", "cinematic": "dip", "punchy": "flash"}[plan.spec.style],
        captions=captions(clips, {v.id: v.transcript for v in videos if v.transcript}),
        soundtrack_id=track.id if track else None,
        source_volume=0.2 if track else 1,
        music_volume=0.85,
    )


def captions(clips: list[ClipSpec], transcripts: dict[UUID, dict]) -> list[Caption]:
    """Map transcript words inside each cut to output time, three words per caption at most."""
    result: list[Caption] = []
    offset = 0.0
    for clip in clips:
        transcript = transcripts.get(clip.asset_id) or {}
        group: list[list] = []
        for segment in transcript.get("segments", []):
            words = [w for w in segment["words"] if w[0] >= clip.start and w[1] <= clip.end]
            # Flush at each segment end as well as every third word.
            for i, word in enumerate(words):
                group.append(word)
                if len(group) == 3 or i == len(words) - 1:
                    text = " ".join(w[2] for w in group)
                    start, end = group[0][0] - clip.start, group[-1][1] - clip.start
                    if end > start and text:
                        result.append(
                            Caption(start=offset + start, end=offset + end, text=text[:200])
                        )
                    group = []
        offset += clip.end - clip.start
    return result[:1000]


def moments(
    duration: float, analysis: dict, length: float, count: int
) -> list[tuple[float, float]]:
    """Pick the loudest non-overlapping windows, starting on scene cuts or every 5 seconds."""
    if duration <= length:
        return [(0.0, duration)]
    loudness, scenes = analysis.get("loudness", []), analysis.get("scenes", [])
    starts = sorted({*scenes, *range(0, int(duration - length) + 1, 5)})
    scored = []
    for start in starts:
        if start + length > duration:
            continue
        window = loudness[int(start) : int(start + length)]
        cuts = sum(start < s < start + length for s in scenes)
        # Loud crowd or commentary dominates; scene changes break ties toward action.
        scored.append(((sum(window) / len(window) if window else 0) + 0.5 * cuts, start))
    picked: list[float] = []
    for _, start in sorted(scored, reverse=True):
        if all(abs(start - other) >= length for other in picked):
            picked.append(start)
            if len(picked) == count:
                break
    return [(float(s), float(s) + length) for s in sorted(picked)]
