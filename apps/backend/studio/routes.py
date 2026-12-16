import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from . import intent, planner, sources, storage, worker
from .config import settings
from .db import Asset, Job, Project, Version, get_session, now, sessions
from .schemas import (
    AssetView,
    Caption,
    ClipSpec,
    JobView,
    Plan,
    ProjectInput,
    ProjectView,
    PromptInput,
    RenderInput,
    SearchHit,
    ShortsInput,
    Timeline,
    UpdateProject,
)

api = APIRouter(prefix="/api")
Db = Annotated[Session, Depends(get_session)]


def checked_file(
    path: Path, content_type: str | None = None, name: str | None = None
) -> FileResponse:
    if not path.is_file():
        raise HTTPException(404, "Media file is unavailable.")
    return FileResponse(
        path, media_type=content_type, filename=name, headers={"Cache-Control": "private, no-store"}
    )


@api.get("/health")
def health(db: Db) -> dict[str, int | bool]:
    db.execute(select(1))
    return dict(
        worker_online=worker.online(),
        storage_used=storage.usage(),
        storage_limit=settings.storage_limit,
        max_upload=settings.max_upload,
    )


@api.post("/assets", status_code=202)
def upload(file: UploadFile, db: Db) -> AssetView:
    name = Path((file.filename or "").replace("\\", "/")).name.strip()
    if (
        len(name) > 255
        or not name.isprintable()
        or Path(name).suffix.lower() not in storage.SUFFIXES
    ):
        raise HTTPException(415, "Choose a supported video or audio file.")
    asset = Asset(id=uuid4(), name=name)
    try:
        storage.store(asset, file.file, file.size or 0)
        db.add(asset)
        db.flush()
        db.add(Job(kind="import", asset_id=asset.id))
        db.commit()
    except Exception:
        storage.original(asset).unlink(missing_ok=True)
        raise
    return AssetView.model_validate(asset)


@api.get("/assets")
def assets(db: Db) -> list[AssetView]:
    return [
        AssetView.model_validate(item)
        for item in db.scalars(select(Asset).order_by(Asset.created_at.desc()))
    ]


def ready(db: Session, key: UUID) -> Asset:
    asset = db.get(Asset, key)
    if not asset or asset.status != "ready":
        raise HTTPException(404, "Media is missing or has not finished processing.")
    return asset


@api.get("/sources")
def list_sources() -> list[str]:
    return ["local", *sources.available()]


@api.post("/prompts", status_code=202)
def prompt(data: PromptInput, db: Db) -> JobView:
    try:
        spec = intent.interpreter.parse(data, sources.available(), now())
    except ValueError as exc:
        raise HTTPException(
            422,
            "Check the date, subject, opponent and song length."
            if hasattr(exc, "errors")
            else str(exc),
        ) from exc
    if data.soundtrack_id and ready(db, data.soundtrack_id).kind != "audio":
        raise HTTPException(422, "Select a ready audio file.")
    if any(ready(db, key).kind != "video" for key in data.asset_ids):
        raise HTTPException(422, "Select ready video clips.")
    job = Job(kind="plan", plan=Plan(request=data, spec=spec).model_dump(mode="json"))
    db.add(job)
    db.commit()
    return JobView.model_validate(job)


@api.post("/assets/{key}/transcribe", status_code=202)
def start_transcribe(key: UUID, db: Db) -> JobView:
    asset = ready(db, key)
    if not asset.has_audio:
        raise HTTPException(422, "This file has no audio to transcribe.")
    busy = select(Job.id).where(
        Job.kind == "transcribe", Job.asset_id == key, Job.status.in_(["queued", "running"])
    )
    if db.scalars(busy).first():
        raise HTTPException(409, "This file is already being transcribed.")
    job = Job(kind="transcribe", asset_id=key)
    db.add(job)
    db.commit()
    return JobView.model_validate(job)


@api.post("/captions")
def make_captions(timeline: Timeline, db: Db) -> list[Caption]:
    ids = {clip.asset_id for clip in timeline.clips}
    found = db.scalars(select(Asset).where(Asset.id.in_(ids))).all()
    return planner.captions(timeline.clips, {a.id: a.transcript for a in found if a.transcript})


@api.get("/assets/{key}/thumbnail")
def thumbnail(key: UUID, db: Db) -> FileResponse:
    ready(db, key)
    return checked_file(storage.poster(key), "image/jpeg")


@api.get("/assets/{key}/file")
def source_file(key: UUID, db: Db) -> FileResponse:
    asset = ready(db, key)
    return checked_file(storage.original(asset))


def validate_sources(db: Session, timeline: Timeline) -> None:
    for clip in timeline.clips:
        asset = ready(db, clip.asset_id)
        if not planner.permitted(asset):
            raise HTTPException(403, "Source permissions have changed. Replace the affected clip.")
        if asset.kind != "video" or not asset.duration or clip.end > asset.duration + 0.001:
            raise HTTPException(422, "Each trim must fit inside its source video.")
    if timeline.soundtrack_id:
        song = ready(db, timeline.soundtrack_id)
        if song.kind != "audio" or not planner.permitted(song):
            raise HTTPException(422, "Choose a permitted audio file as the soundtrack.")


def snapshot(db: Session, project: Project, timeline: Timeline) -> ProjectView:
    db.add(
        Version(
            project_id=project.id,
            version=project.version,
            name=project.name,
            timeline=timeline.model_dump(mode="json"),
        )
    )
    db.commit()
    return ProjectView(
        id=project.id,
        name=project.name,
        timeline=timeline,
        version=project.version,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


@api.post("/projects", status_code=201)
def create_project(data: ProjectInput, db: Db) -> ProjectView:
    validate_sources(db, data.timeline)
    project = Project(name=data.name)
    db.add(project)
    db.flush()
    return snapshot(db, project, data.timeline)


@api.post("/assets/{key}/shorts", status_code=201)
def make_shorts(key: UUID, data: ShortsInput, db: Db) -> list[ProjectView]:
    asset = ready(db, key)
    if asset.kind != "video" or not asset.duration:
        raise HTTPException(422, "Choose a video to convert.")
    if asset.analysis is None:
        raise HTTPException(409, "This video was imported before scene analysis. Upload it again.")
    transcripts = {key: asset.transcript} if asset.transcript else {}
    made = []
    for i, (start, end) in enumerate(
        planner.moments(asset.duration, asset.analysis, data.duration, data.count)
    ):
        clips = [ClipSpec(asset_id=key, start=start, end=end)]
        timeline = Timeline(
            clips=clips,
            style=data.style,
            width=data.width,
            height=data.height,
            captions=planner.captions(clips, transcripts),
        )
        stamp = f"{int(start) // 60}:{int(start) % 60:02}"
        name = f"{Path(asset.name).stem[:90]} · moment {i + 1} ({stamp})"
        made.append(create_project(ProjectInput(name=name, timeline=timeline), db))
    return made


@api.get("/search")
def search(db: Db, q: Annotated[str, Query(min_length=2, max_length=200)]) -> list[SearchHit]:
    """Match every query word in file names, catalog tags and transcript segments."""
    # shortcut: word matching over every transcript per query; add pgvector embeddings when
    # meaning-based search or a large library needs it.
    terms = set(intent.words(q))
    hits: list[SearchHit] = []
    for asset in db.scalars(select(Asset).where(Asset.status == "ready")):
        label = asset.name + " " + " ".join((asset.provenance or {}).get("tags", []))
        if terms <= set(intent.words(label)):
            hits.append(SearchHit(asset_id=asset.id, name=asset.name, start=0, end=0, text=""))
        for segment in (asset.transcript or {}).get("segments", []):
            if terms <= set(intent.words(segment["text"])):
                hits.append(
                    SearchHit(
                        asset_id=asset.id,
                        name=asset.name,
                        start=segment["start"],
                        end=segment["end"],
                        text=segment["text"],
                    )
                )
    return hits[:100]


@api.put("/projects/{key}")
def update_project(key: UUID, data: UpdateProject, db: Db) -> ProjectView:
    validate_sources(db, data.timeline)
    updated = db.execute(
        update(Project)
        .where(Project.id == key, Project.version == data.version)
        .values(name=data.name, version=data.version + 1)
    )
    if not updated.rowcount:
        raise HTTPException(409, "Project changed. Reload the latest version before saving.")
    return snapshot(db, db.get_one(Project, key), data.timeline)


@api.get("/projects")
def projects(db: Db) -> list[ProjectView]:
    rows = db.execute(
        select(Project, Version.timeline)
        .join(Version, (Project.id == Version.project_id) & (Project.version == Version.version))
        .order_by(Project.updated_at.desc())
    )
    return [
        ProjectView(
            id=p.id,
            name=p.name,
            timeline=t,
            version=p.version,
            created_at=p.created_at,
            updated_at=p.updated_at,
        )
        for p, t in rows
    ]


@api.post("/projects/{key}/render", status_code=202)
def start_render(key: UUID, data: RenderInput, db: Db) -> JobView:
    project = db.get(Project, key)
    if not project or project.version != data.version:
        raise HTTPException(409, "Save the current project before rendering.")
    version = db.scalars(
        select(Version).where(Version.project_id == key, Version.version == data.version)
    ).one()
    timeline = Timeline.model_validate(version.timeline)
    if not timeline.clips:
        raise HTTPException(422, "Add at least one video clip.")
    validate_sources(db, timeline)
    job = Job(kind="render", project_id=key, version=data.version)
    db.add(job)
    db.commit()
    return JobView.model_validate(job)


@api.get("/jobs")
def jobs(db: Db) -> list[JobView]:
    return [
        JobView.model_validate(j) for j in db.scalars(select(Job).order_by(Job.created_at.desc()))
    ]


@api.post("/jobs/{key}/cancel")
def cancel(key: UUID, db: Db) -> JobView:
    result = db.execute(
        update(Job)
        .where(Job.id == key, Job.status.in_(["queued", "running"]))
        .values(status="cancelled")
    )
    if not result.rowcount:
        raise HTTPException(409, "Only queued or running jobs can be cancelled.")
    job = db.get_one(Job, key)
    if job.kind == "import":
        asset = db.get_one(Asset, job.asset_id)
        asset.status = "failed"
        asset.error = "Import cancelled."
    db.commit()
    return JobView.model_validate(job)


@api.post("/jobs/{key}/retry", status_code=202)
def retry(key: UUID, db: Db) -> JobView:
    result = db.execute(
        update(Job)
        .where(Job.id == key, Job.status.in_(["failed", "cancelled"]))
        .values(status="queued", progress=0, attempt=None, dispatched_at=None, error=None)
    )
    if not result.rowcount:
        raise HTTPException(409, "Only failed or cancelled jobs can be retried.")
    job = db.get_one(Job, key)
    if job.kind == "import":
        asset = db.get_one(Asset, job.asset_id)
        asset.status = "processing"
        asset.error = None
    db.commit()
    return JobView.model_validate(job)


@api.get("/jobs/{key}/file")
def export_file(key: UUID, db: Db, download: bool = False) -> FileResponse:
    job = db.get(Job, key)
    if not job or job.kind != "render" or job.status != "succeeded":
        raise HTTPException(404, "Export is not ready.")
    name = f"clipmkr-v{job.version}-{str(job.id)[:8]}.mp4" if download else None
    return checked_file(storage.output(key), "video/mp4", name)


def job_snapshot() -> str:
    with sessions() as db:
        return json.dumps(
            [item.model_dump(mode="json") for item in jobs(db)], separators=(",", ":")
        )


@api.get("/events")
async def events() -> StreamingResponse:
    async def stream() -> AsyncIterator[str]:
        last = None
        idle = 0
        while True:
            current = await run_in_threadpool(job_snapshot)
            if current != last:
                yield f"data: {current}\n\n"
                last = current
                idle = 0
            elif idle >= 15:
                yield ": keep-alive\n\n"
                idle = 0
            await asyncio.sleep(1)
            idle += 1

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
