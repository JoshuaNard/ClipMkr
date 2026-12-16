"""Run Alembic in a subprocess, because env.py binds its engine at import time."""

import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

BACKEND = Path(__file__).parents[1]


def alembic(url: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND,
        env={**os.environ, "DATABASE_URL": url},
        capture_output=True,
        text=True,
    )


def test_downgrade_keeps_provenance(tmp_path: Path) -> None:
    path = tmp_path / "migrate.sqlite"
    url = f"sqlite:///{path}"
    assert alembic(url, "upgrade", "head").returncode == 0
    with sqlite3.connect(path) as db:
        db.execute(
            "INSERT INTO assets (id, name, sha256, size, status, has_audio, provenance, "
            "created_at, updated_at) VALUES (?, 'a.mp4', 'x', 1, 'ready', 0, '{}', "
            "'2026-01-01', '2026-01-01')",
            (uuid4().hex,),
        )
    refused = alembic(url, "downgrade", "1cb83bee9610")
    assert refused.returncode != 0 and "provenance" in refused.stderr
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT provenance FROM assets").fetchone() == ("{}",)
        db.execute("DELETE FROM assets")
    assert alembic(url, "downgrade", "1cb83bee9610").returncode == 0
