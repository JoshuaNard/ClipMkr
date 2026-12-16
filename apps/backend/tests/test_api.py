"""Exercise the HTTP contract against isolated storage and actual Celery task bodies."""

import subprocess
import time
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID

import pytest
from conftest import VIDEO, upload_ready
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select

from studio import db, media, worker
from studio.config import settings
from studio.main import app
from studio.worker import dispatch


def test_access_and_publication_boundary(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert client.get("/api/health", headers={"Host": "untrusted.example"}).status_code == 400
    assert (
        client.post("/api/assets", headers={"Origin": "https://untrusted.example"}).status_code
        == 403
    )
    assert client.post("/api/publish", json={"approved": True}).status_code == 404
    assert client.get("/api/health").json()["worker_online"] is True
    monkeypatch.setattr(settings, "studio_password", SecretStr("ephemeral-test-pass"))
    assert client.get("/api/health").status_code == 401
    assert client.get("/api/docs").status_code == 401
    assert client.get("/api/health", auth=("studio", "ephemeral-test-pass")).status_code == 200


def test_network_access_requires_credentials(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    with TestClient(
        app, client=("192.0.2.10", 4444), backend_options={"use_uvloop": True}
    ) as remote:
        assert remote.get("/api/assets").status_code == 403
        monkeypatch.setattr(settings, "studio_password", SecretStr("temporary-test-secret"))
        assert remote.get("/api/assets").status_code == 401
        assert (
            remote.get("/api/assets", auth=("studio", "temporary-test-secret")).status_code == 200
        )


def test_dispatch_recovers_after_broker_and_worker_failures(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    with VIDEO.open("rb") as file:
        assert client.post("/api/assets", files={"file": ("video.mp4", file)}).status_code == 202
    key = client.get("/api/jobs").json()[0]["id"]
    enqueue = Mock(side_effect=ConnectionError)
    monkeypatch.setattr(worker.execute, "apply_async", enqueue)
    with pytest.raises(ConnectionError):
        dispatch()
    enqueue.reset_mock(side_effect=True)
    dispatch()
    dispatch()
    enqueue.assert_called_once_with(args=[key], retry=False)
    with db.sessions.begin() as session:
        job = session.get_one(db.Job, UUID(key))
        job.status = "running"
        job.updated_at = db.now() - timedelta(minutes=6)
    dispatch()
    assert client.get("/api/assets").json()[0]["status"] == "failed"
    assert client.post(f"/api/jobs/{key}/retry").status_code == 202
    worker.execute(key)
    assert client.get("/api/assets").json()[0]["status"] == "ready"


def test_invalid_upload_quota_cancel_retry(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert client.post("/api/assets", files={"file": ("list.m3u8", b"bad")}).status_code == 415
    monkeypatch.setattr(settings, "max_storage_mb", 1)
    assert (
        client.post("/api/assets", files={"file": ("big.mp4", b"x" * 1100000)}).status_code == 507
    )
    response = client.post("/api/assets", files={"file": ("../../unsafe.mp4", b"not a video")})
    assert response.status_code == 202
    assert response.json()["name"] == "unsafe.mp4"
    key = client.get("/api/jobs").json()[0]["id"]
    url = f"/api/jobs/{key}"
    assert client.post(url + "/cancel").json()["status"] == "cancelled"
    worker.execute(key)
    assert client.get("/api/jobs").json()[0]["status"] == "cancelled"
    assert client.post(url + "/retry").json()["status"] == "queued"
    assert client.post(url + "/retry").status_code == 409
    worker.execute(key)
    assert client.get("/api/jobs").json()[0]["status"] == "failed"
    assert client.get(f"/api/assets/{response.json()['id']}/file").status_code == 404


def test_versioned_render(client: TestClient, tmp_path: Path) -> None:
    audio = tmp_path / "audio.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-i", str(VIDEO), "-vn", str(audio)], check=True)

    def upload(name: str, path: Path) -> str:
        with path.open("rb") as file:
            response = client.post("/api/assets", files={"file": (name, file)})
        assert response.status_code == 202
        key = response.json()["id"]
        worker.execute(client.get("/api/jobs").json()[0]["id"])
        assert client.get(f"/api/assets/{key}/file").status_code == 200
        return key

    a, b, music = upload("one.mp4", VIDEO), upload("two.mp4", VIDEO), upload("audio.wav", audio)
    assert client.get(f"/api/assets/{a}/thumbnail").content[:2] == b"\xff\xd8"
    clips = [
        dict(asset_id=a, start=0.25, end=1.25, fit="cover"),
        dict(asset_id=b, start=0.5, end=1.25, fit="contain"),
    ]
    timeline = dict(
        clips=clips,
        soundtrack_id=music,
        width=720,
        height=1280,
        source_volume=0.4,
        music_volume=0.8,
    )
    data = dict(name="Morning birds", timeline=timeline)
    project = client.post("/api/projects", json=data).json()
    url = "/api/projects/" + project["id"]
    clips.reverse()
    assert client.put(url, json=dict(**data, version=1)).json()["version"] == 2
    assert client.put(url, json=dict(**data, version=1)).status_code == 409
    assert client.post(url + "/render", json={"version": 1}).status_code == 409
    assert client.get("/api/projects").json()[0]["timeline"]["clips"][0]["asset_id"] == b
    job = client.post(url + "/render", json={"version": 2}).json()
    file_url = f"/api/jobs/{job['id']}/file"
    assert client.get(file_url).status_code == 404
    clips.pop()
    assert client.put(url, json=dict(**data, version=2)).json()["version"] == 3
    clips[0]["end"] = 400
    assert client.put(url, json=dict(**data, version=3)).status_code == 422
    worker.execute(job["id"])
    done = client.get("/api/jobs").json()[0]
    assert done["status"] == "succeeded", done
    assert done["progress"] == 100 and done["version"] == 2
    worker.execute(job["id"])
    assert client.get("/api/jobs").json()[0] == done
    assert client.get(file_url, headers={"Range": "bytes=0-9"}).status_code == 206
    response = client.get(file_url + "?download=true")
    assert response.headers["content-disposition"].startswith("attachment")
    export = tmp_path / "export.mp4"
    export.write_bytes(response.content)
    info = media.probe(export)
    assert (info.width, info.height) == (720, 1280)
    assert info.has_audio and abs(info.duration - 1.75) < 0.1


def test_prompt_plan_to_export(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    audio = tmp_path / "audio.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-i", str(VIDEO), "-vn", str(audio)], check=True)
    clip = upload_ready(client, "Jayson Tatum Wizards 2026-01-04.mp4", VIDEO)
    upload_ready(client, "Other player 2026-01-04.mp4", VIDEO)
    song = upload_ready(client, "Virginia Beach.wav", audio)
    monkeypatch.setattr(worker.planner.sources, "search", Mock(side_effect=AssertionError))

    bad = client.post("/api/prompts", json={"prompt": "Edit of Tatum from https://x.example"})
    assert bad.status_code == 422
    assert client.post("/api/prompts", json={"prompt": "x", "asset_ids": [song]}).status_code == 422
    assert client.get("/api/jobs").json()[0]["kind"] == "import"

    brief = (
        "Make a 2-second clean edit of Jayson Tatum against the Wizards on 2026-01-04 "
        "from my library, use the song Virginia Beach."
    )
    job = client.post("/api/prompts", json={"prompt": brief})
    assert job.status_code == 202
    assert job.json()["project_id"] is None
    worker.execute(job.json()["id"])
    done = client.get("/api/jobs").json()[0]
    assert done["status"] == "succeeded", done
    assert done["plan"]["matched"] == 1 and done["version"] == 1
    (project,) = client.get("/api/projects").json()
    assert project["id"] == done["project_id"]
    assert project["name"] == "Jayson Tatum vs Wizards · 2026-01-04"
    timeline = project["timeline"]
    assert timeline["style"] == "clean" and timeline["soundtrack_id"] == song
    assert {c["asset_id"] for c in timeline["clips"]} == {clip}

    url = "/api/projects/" + project["id"]
    render = client.post(url + "/render", json={"version": 1}).json()
    worker.execute(render["id"])
    response = client.get(f"/api/jobs/{render['id']}/file")
    assert response.status_code == 200
    export = tmp_path / "prompt.mp4"
    export.write_bytes(response.content)
    info = media.probe(export)
    assert info.has_audio and abs(info.duration - 2) < 0.1


def test_prompt_cancel_and_missing_media(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    upload_ready(client, "Payton Pritchard.mp4", VIDEO)
    brief = {"prompt": "Edit of Payton Pritchard from my library", "source": "local"}
    key = client.post("/api/prompts", json=brief).json()["id"]

    def cancel_midway(*args: object) -> list:
        assert client.post(f"/api/jobs/{key}/cancel").status_code == 200
        return []

    monkeypatch.setattr(worker.planner, "assemble", Mock(side_effect=cancel_midway))
    worker.execute(key)
    assert client.get("/api/jobs").json()[0]["status"] == "cancelled"
    assert client.get("/api/projects").json() == []

    missing = {"prompt": "Edit of Payton Pritchard using the song Unknown Tune", "source": "local"}
    key = client.post("/api/prompts", json=missing).json()["id"]
    worker.execute(key)
    failed = client.get("/api/jobs").json()[0]
    assert failed["status"] == "failed" and "Unknown Tune" in failed["error"]
    assert failed["project_id"] is None
    assert client.get("/api/projects").json() == []


def test_catalog_import_records_provenance_and_rechecks_rights(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    sources = worker.planner.sources
    monkeypatch.setenv("MEDIA_CATALOGS", '{"team": "https://media.example.org/clips/index.json"}')
    row = {
        "title": "Carrion crows",
        "creator": "Elfix",
        "license": "CC0",
        "permission": "public_domain",
        "url": "https://media.example.org/clips/crows.mp4",
    }
    monkeypatch.setattr(sources, "_index", Mock(return_value=[row]))

    def fetch(url: str, stream: object, limit: int, *, video: bool) -> int:
        assert url == row["url"] and video
        data = VIDEO.read_bytes()
        stream.write(data)  # type: ignore[attr-defined]
        return len(data)

    monkeypatch.setattr(sources, "_fetch", fetch)
    assert client.get("/api/sources").json() == ["local", "commons", "team"]
    key = client.post("/api/prompts", json={"prompt": "2 second edit of crows from team"})
    worker.execute(key.json()["id"])
    done = client.get("/api/jobs").json()[0]
    assert done["status"] == "succeeded", done
    (asset,) = client.get("/api/assets").json()
    assert asset["provenance"]["creator"] == "Elfix"
    assert asset["provenance"]["source"] == "team"
    assert asset["name"] == "Carrion crows.mp4"

    # Removing the catalog revokes permission for drafts and pending renders alike.
    url = f"/api/projects/{done['project_id']}/render"
    render = client.post(url, json={"version": 1}).json()
    monkeypatch.setenv("MEDIA_CATALOGS", "{}")
    assert client.post(url, json={"version": 1}).status_code == 403
    worker.execute(render["id"])
    failed = next(j for j in client.get("/api/jobs").json() if j["id"] == render["id"])
    assert failed["status"] == "failed" and "permission" in failed["error"]


def test_transcribe_job(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    key = upload_ready(client, "Interview.mp4", VIDEO)
    assert client.get("/api/assets").json()[0]["analyzed"] is True
    word = SimpleNamespace(start=0.2, end=0.6, word=" Hello")
    part = SimpleNamespace(start=0.2, end=0.6, text=" Hello", words=[word])
    model = Mock()
    model.transcribe.return_value = ([part], SimpleNamespace(language="en"))
    monkeypatch.setattr(worker.transcribe, "_model", lambda: model)

    job = client.post(f"/api/assets/{key}/transcribe").json()
    assert client.post(f"/api/assets/{key}/transcribe").status_code == 409
    worker.execute(job["id"])
    asset = client.get("/api/assets").json()[0]
    assert asset["transcribed"] and asset["status"] == "ready"
    with db.sessions() as session:
        transcript = session.get_one(db.Asset, UUID(key)).transcript
    assert transcript == {
        "language": "en",
        "segments": [{"start": 0.2, "end": 0.6, "text": "Hello", "words": [[0.2, 0.6, "Hello"]]}],
    }

    # A failed transcription must not take the source video out of the library.
    model.transcribe.side_effect = media.MediaError("decoder")
    job = client.post(f"/api/assets/{key}/transcribe").json()
    worker.execute(job["id"])
    assert client.get("/api/jobs").json()[0]["status"] == "failed"
    assert client.get("/api/assets").json()[0]["status"] == "ready"


def test_shorts_and_transcript_search(client: TestClient) -> None:
    key = upload_ready(client, "Full game.mp4", VIDEO)
    with db.sessions.begin() as session:
        asset = session.get_one(db.Asset, UUID(key))
        asset.transcript = {
            "language": "en",
            "segments": [
                {
                    "start": 0.5,
                    "end": 1.5,
                    "text": "What a block",
                    "words": [[0.5, 0.8, "What"], [0.8, 0.9, "a"], [0.9, 1.5, "block"]],
                },
            ],
        }
    hits = client.get("/api/search", params={"q": "BLOCK"}).json()
    assert [(h["asset_id"], h["start"], h["text"]) for h in hits] == [(key, 0.5, "What a block")]
    assert len(client.get("/api/search", params={"q": "full game"}).json()) == 1
    assert client.get("/api/search", params={"q": "x"}).status_code == 422

    made = client.post(f"/api/assets/{key}/shorts", json={"count": 3, "duration": 5}).json()
    assert len(made) == 1 and made[0]["name"] == "Full game · moment 1 (0:00)"
    timeline = made[0]["timeline"]
    assert timeline["clips"][0]["end"] == pytest.approx(2.5, abs=0.05)
    assert [c["text"] for c in timeline["captions"]] == ["What a block"]
    assert client.post(f"/api/assets/{key}/shorts", json={"count": 11}).status_code == 422


def test_long_analysis_keeps_import_alive(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A 2-hour video takes minutes to analyze; the stall check must not fail it meanwhile."""
    monkeypatch.setattr(worker, "KEEP_ALIVE", 0.05)
    real = media.analyze

    def slow(path: Path, info: media.MediaInfo) -> dict:
        with db.sessions.begin() as session:
            job = session.scalars(select(db.Job)).one()
            job.updated_at = db.now() - timedelta(minutes=6)
        time.sleep(0.3)
        dispatch()  # the stall check runs here, mid-analysis
        return real(path, info)

    monkeypatch.setattr(media, "analyze", slow)
    monkeypatch.setattr(worker.execute, "apply_async", Mock())
    upload_ready(client, "Two hours.mp4", VIDEO)
    assert client.get("/api/jobs").json()[0]["status"] == "succeeded"
    assert client.get("/api/assets").json()[0]["analyzed"] is True


def test_auto_edit_plans_and_renders_without_review(client: TestClient, tmp_path: Path) -> None:
    clip = upload_ready(client, "Full game.mp4", VIDEO)
    request = {"prompt": "2-second highlight edit", "asset_ids": [clip], "render": True}
    plan = client.post("/api/prompts", json=request).json()
    worker.execute(plan["id"])
    jobs = {j["kind"]: j for j in client.get("/api/jobs").json()}
    assert jobs["plan"]["status"] == "succeeded"
    assert jobs["render"]["status"] == "queued"
    assert jobs["render"]["project_id"] == jobs["plan"]["project_id"]
    worker.execute(jobs["render"]["id"])
    export = tmp_path / "auto.mp4"
    export.write_bytes(client.get(f"/api/jobs/{jobs['render']['id']}/file").content)
    assert abs(media.probe(export).duration - 2) < 0.1


def test_auto_edit_reframes_landscape_and_survives_detector_failure(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    wide = tmp_path / "wide.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=s=320x180:d=3",
            "-f",
            "lavfi",
            "-i",
            "sine=d=3",
            "-shortest",
            "-pix_fmt",
            "yuv420p",
            str(wide),
        ],
        check=True,
    )
    clip = upload_ready(client, "Game.mp4", wide)
    calls = []

    def follow(path: Path, start: float, end: float, width: int, height: int) -> list:
        calls.append((width, height))
        return [(start, 0.2), (end, 0.8)]

    monkeypatch.setattr(worker.planner.vision, "focus", follow)
    request = {"prompt": "2-second highlight edit", "asset_ids": [clip], "render": True}
    worker.execute(client.post("/api/prompts", json=request).json()["id"])
    plan = next(j for j in client.get("/api/jobs").json() if j["kind"] == "plan")
    assert calls == [(320, 180)] and "Reframed 1" in plan["plan"]["messages"][-1]
    project = client.get("/api/projects").json()[0]
    assert project["timeline"]["clips"][0]["focus"][0] == [0.0, 0.2]
    assert project["timeline"]["transition"] == "flash"
    render = next(j for j in client.get("/api/jobs").json() if j["kind"] == "render")
    worker.execute(render["id"])
    assert client.get(f"/api/jobs/{render['id']}/file").status_code == 200

    def broken(*args: object) -> list:
        raise media.MediaError("Could not decode frames for reframing.")

    monkeypatch.setattr(worker.planner.vision, "focus", broken)
    job = client.post("/api/prompts", json={**request, "render": False}).json()
    worker.execute(job["id"])
    done = next(j for j in client.get("/api/jobs").json() if j["id"] == job["id"])
    assert done["status"] == "succeeded"
    assert "centre crops" in done["plan"]["messages"][-1]
