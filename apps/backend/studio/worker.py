"""Durable job dispatch and processing. Broker messages contain UUIDs only."""

import hashlib
import logging
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from time import monotonic
from typing import Any
from uuid import UUID, uuid4

from celery import Celery
from celery.signals import heartbeat_sent, worker_ready
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import or_, select, update

from . import media, planner, storage, transcribe
from .config import settings
from .db import Asset, Job, Project, Version, now, sessions
from .schemas import Plan, Timeline

celery = Celery("studio", broker=settings.redis_url)
celery.conf.update(
    worker_prefetch_multiplier=1,
    task_acks_late=True,
    task_ignore_result=True,
    broker_connection_retry_on_startup=True,
    task_publish_retry=False,
    broker_transport_options={"socket_connect_timeout": 2, "socket_timeout": 2, "max_retries": 0},
    task_serializer="json",
    accept_content=["json"],
)
log = logging.getLogger("studio.jobs")
heartbeat = Redis.from_url(
    settings.redis_url, socket_connect_timeout=0.5, socket_timeout=0.5, retry_on_timeout=False
)
HEARTBEAT = "clipmkr:worker"


@heartbeat_sent.connect
@worker_ready.connect
def mark_online(**kwargs: Any) -> None:
    try:
        heartbeat.set(HEARTBEAT, "online", ex=15)
    except RedisError:
        pass


def online() -> bool:
    try:
        return bool(heartbeat.exists(HEARTBEAT))
    except RedisError:
        return False


class Interrupted(Exception):
    pass


def dispatch() -> None:
    """Republish stranded work. A conditional update fences duplicate deliveries."""
    with sessions.begin() as db:
        overdue = db.scalars(
            select(Job)
            .where(Job.status == "running", Job.updated_at < now() - timedelta(minutes=5))
            .with_for_update()
        )
        for job in overdue:
            job.status = "failed"
            job.error = "The worker stopped responding. Retry the job."
            if job.kind == "import" and (asset := db.get(Asset, job.asset_id)):
                asset.status = "failed"
                asset.error = job.error
        pending = list(
            db.scalars(
                select(Job.id)
                .where(
                    Job.status == "queued",
                    or_(
                        Job.dispatched_at.is_(None),
                        Job.dispatched_at < now() - timedelta(minutes=5),
                    ),
                )
                .order_by(Job.created_at)
                .limit(50)
            )
        )
    for key in pending:
        execute.apply_async(args=[str(key)], retry=False)
        with sessions.begin() as db:
            db.execute(
                update(Job).where(Job.id == key, Job.status == "queued").values(dispatched_at=now())
            )


def run_render(job: Job, attempt: UUID) -> None:
    with sessions() as db:
        version = db.scalars(
            select(Version).where(
                Version.project_id == job.project_id, Version.version == job.version
            )
        ).one()
        timeline = Timeline.model_validate(version.timeline)
        clips = []
        for spec in timeline.clips:
            asset = db.get_one(Asset, spec.asset_id)
            if not planner.permitted(asset):
                raise media.MediaError("Source permission is unavailable. Replace this clip.")
            clips.append(
                media.Clip(
                    storage.original(asset),
                    spec.start,
                    spec.end,
                    asset.has_audio,
                    spec.fit,
                    spec.volume,
                    tuple(spec.focus),
                )
            )
        soundtrack = None
        if timeline.soundtrack_id:
            music = db.get_one(Asset, timeline.soundtrack_id)
            if not planner.permitted(music):
                raise media.MediaError("Soundtrack permission is unavailable. Replace this track.")
            soundtrack = storage.original(music)
    last_check = 0.0

    def progress(value: int) -> None:
        nonlocal last_check
        if value < 100 and monotonic() - last_check < 0.4:
            return
        last_check = monotonic()
        with sessions.begin() as db:
            if not db.execute(
                update(Job)
                .where(Job.id == job.id, Job.attempt == attempt, Job.status == "running")
                .values(progress=min(99, max(1, value)))
            ).rowcount:
                raise Interrupted()
        if storage.usage() > settings.storage_limit:
            raise media.MediaError("Storage limit reached. Free space and retry.")

    progress(1)
    media.render(
        clips,
        soundtrack,
        timeline.source_volume,
        timeline.music_volume,
        timeline.width,
        timeline.height,
        storage.output(attempt),
        progress,
        style=timeline.style,
        captions=[(c.start, c.end, c.text) for c in timeline.captions],
        watermark=timeline.brand.watermark if timeline.brand else None,
        caption_color=timeline.brand.caption_color if timeline.brand else "FFFFFF",
        transition=timeline.transition,
    )


def run_plan(job: Job, attempt: UUID) -> None:
    saved = Plan.model_validate(job.plan)
    plan = Plan(spec=saved.spec, request=saved.request)
    active = update(Job).where(Job.id == job.id, Job.attempt == attempt, Job.status == "running")

    def progress(value: int) -> None:
        with sessions.begin() as db:
            if not db.execute(
                active.values(progress=value, plan=plan.model_dump(mode="json"))
            ).rowcount:
                raise Interrupted()

    try:
        timeline = planner.build(plan, progress)
    except media.MediaError:
        # Keep useful diagnostics from each source for the failed request.
        progress(95)
        raise
    name = plan.spec.subject
    if plan.spec.opponent:
        name += f" vs {plan.spec.opponent}"
    if plan.spec.event_date:
        name += f" · {plan.spec.event_date}"
    # Create one version only if the attempt still owns the job. Roll back
    # both inserts if cancellation or recovery won the race.
    with sessions.begin() as db:
        project = Project(name=name[:120])
        db.add(project)
        db.flush()
        db.add(
            Version(
                project_id=project.id,
                name=project.name,
                version=1,
                timeline=timeline.model_dump(mode="json"),
            )
        )
        db.flush()
        if plan.request.render:
            # Rendering is local and reversible; publishing still needs an operator approval.
            db.add(Job(kind="render", project_id=project.id, version=1))
        if not db.execute(
            active.values(
                status="succeeded",
                progress=100,
                project_id=project.id,
                version=1,
                plan=plan.model_dump(mode="json"),
            )
        ).rowcount:
            raise Interrupted()


KEEP_ALIVE = 60.0


@contextmanager
def keep_alive(job_id: UUID, attempt: UUID) -> Iterator[None]:
    """Touch a running job during long silent steps so the stall check doesn't fail it."""
    stop = threading.Event()

    def beat() -> None:
        while not stop.wait(KEEP_ALIVE):
            with sessions.begin() as db:
                db.execute(
                    update(Job)
                    .where(Job.id == job_id, Job.attempt == attempt, Job.status == "running")
                    .values(updated_at=now())
                )

    thread = threading.Thread(target=beat, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join()


def run_transcribe(job: Job, attempt: UUID) -> None:
    with sessions() as db:
        asset = db.get_one(Asset, job.asset_id)
        path, duration = storage.original(asset), asset.duration or 0.0
    active = update(Job).where(Job.id == job.id, Job.attempt == attempt, Job.status == "running")

    def progress(value: int) -> None:
        with sessions.begin() as db:
            if not db.execute(active.values(progress=max(1, value))).rowcount:
                raise Interrupted()

    with keep_alive(job.id, attempt):
        result = transcribe.transcribe(path, duration, progress)
    with sessions.begin() as db:
        if not db.execute(active.values(status="succeeded", progress=100)).rowcount:
            raise Interrupted()
        db.get_one(Asset, job.asset_id).transcript = result


@celery.task(name="studio.execute")
def execute(key: str) -> None:
    job_id = UUID(key)
    attempt = uuid4()
    with sessions.begin() as db:
        claim = db.execute(
            update(Job)
            .where(Job.id == job_id, Job.status == "queued")
            .values(status="running", progress=1, attempt=attempt)
        )
        if not claim.rowcount:
            return
        job = db.get_one(Job, job_id)
    log.info('{"event":"job_start","job":"%s","kind":"%s"}', job_id, job.kind)
    info = None
    analysis = None
    scratch = None
    try:
        if job.kind in ("plan", "transcribe"):
            (run_plan if job.kind == "plan" else run_transcribe)(job, attempt)
            log.info('{"event":"job_complete","job":"%s"}', job_id)
            return
        scratch = storage.output(attempt) if job.kind == "render" else storage.poster(attempt)
        if job.asset_id:
            with sessions() as db:
                path = storage.original(db.get_one(Asset, job.asset_id))
            info = media.probe(path)
            if info.kind == "video":
                media.thumbnail(path, scratch)
            try:
                with keep_alive(job.id, attempt):
                    analysis = media.analyze(path, info)
            except media.MediaError:
                # Scenes and loudness only improve long-form picks; keep the import usable.
                log.warning('{"event":"analysis_failed","job":"%s"}', job_id)
            if storage.usage() > settings.storage_limit:
                raise media.MediaError("Storage limit reached. Free space and retry.")
        else:
            run_render(job, attempt)
        with sessions.begin() as db:
            done = db.execute(
                update(Job)
                .where(Job.id == job_id, Job.attempt == attempt, Job.status == "running")
                .values(status="succeeded", progress=100)
            )
            if not done.rowcount:
                return
            if info and job.asset_id:
                asset = db.get_one(Asset, job.asset_id)
                asset.kind, asset.duration, asset.has_audio = (
                    info.kind,
                    info.duration,
                    info.has_audio,
                )
                asset.width, asset.height = info.width, info.height
                asset.analysis = analysis
                asset.status = "ready"
                if info.kind == "video":
                    scratch.replace(storage.poster(job.asset_id))
            else:
                finished = db.get_one(Job, job_id)
                finished.output_size = scratch.stat().st_size
                with scratch.open("rb") as export:
                    finished.output_sha256 = hashlib.file_digest(export, "sha256").hexdigest()
                scratch.replace(storage.output(job_id))
        log.info('{"event":"job_complete","job":"%s"}', job_id)
    except Interrupted:
        return
    except Exception as exc:
        message = (
            str(exc)
            if isinstance(exc, media.MediaError)
            else "Processing failed. Check worker configuration and storage."
        )
        log.error('{"event":"job_failed","job":"%s","error_type":"%s"}', job_id, type(exc).__name__)
        with sessions.begin() as db:
            failed = db.execute(
                update(Job)
                .where(Job.id == job_id, Job.attempt == attempt, Job.status == "running")
                .values(status="failed", error=message)
            )
            if failed.rowcount and job.kind == "import":
                asset = db.get_one(Asset, job.asset_id)
                asset.status = "failed"
                asset.error = message
    finally:
        if scratch is not None:
            scratch.unlink(missing_ok=True)
