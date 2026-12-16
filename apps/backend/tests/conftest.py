"""Shared HTTP client on isolated storage, with Celery task bodies run inline by tests."""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from studio import db, worker
from studio.config import settings
from studio.main import app

VIDEO = Path(__file__).parent / "fixtures" / "crows.mp4"


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    # Set TEST_DATABASE_URL to a disposable PostgreSQL database to check engine parity.
    engine = create_engine(os.getenv("TEST_DATABASE_URL") or f"sqlite:///{tmp_path}/test.sqlite")
    db.Base.metadata.drop_all(engine)
    db.Base.metadata.create_all(engine)
    monkeypatch.setitem(db.sessions.kw, "bind", engine)
    monkeypatch.setattr(settings, "media_root", tmp_path / "media")
    monkeypatch.setattr(settings, "studio_password", None)
    monkeypatch.setattr(worker, "dispatch", lambda: None)
    monkeypatch.setattr(worker, "online", lambda: True)
    with TestClient(app, backend_options={"use_uvloop": True}) as http:
        yield http
    engine.dispose()


def upload_ready(client: TestClient, name: str, path: Path) -> str:
    with path.open("rb") as file:
        response = client.post("/api/assets", files={"file": (name, file)})
    assert response.status_code == 202
    worker.execute(client.get("/api/jobs").json()[0]["id"])
    return response.json()["id"]
