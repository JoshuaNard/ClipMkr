from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    UniqueConstraint,
    create_engine,
    event,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from sqlalchemy.pool import NullPool

from .config import settings


def now() -> datetime:
    return datetime.now(UTC)


engine = create_engine(settings.database_url, poolclass=NullPool, hide_parameters=True)

if engine.dialect.name == "sqlite":

    @event.listens_for(engine, "connect")
    def sqlite_settings(conn: Any, _: Any) -> None:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=10000")


sessions = sessionmaker(engine, expire_on_commit=False)


def get_session() -> Iterator[Session]:
    with sessions() as session:
        yield session


class Base(DeclarativeBase):
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class Asset(Base):
    __tablename__ = "assets"
    __table_args__ = (CheckConstraint("status in ('processing','ready','failed')"),)
    name: Mapped[str]
    sha256: Mapped[str] = mapped_column(index=True)
    size: Mapped[int] = mapped_column(BigInteger)
    kind: Mapped[str | None]
    status: Mapped[str] = mapped_column(default="processing")
    duration: Mapped[float | None]
    width: Mapped[int | None]
    height: Mapped[int | None]
    has_audio: Mapped[bool] = mapped_column(default=False)
    error: Mapped[str | None]
    provenance: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))
    analysis: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))
    transcript: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))

    @property
    def analyzed(self) -> bool:
        return self.analysis is not None

    @property
    def transcribed(self) -> bool:
        return self.transcript is not None


class Project(Base):
    __tablename__ = "projects"
    name: Mapped[str]
    version: Mapped[int] = mapped_column(default=1)


class Version(Base):
    __tablename__ = "versions"
    __table_args__ = (UniqueConstraint("project_id", "version"),)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"))
    version: Mapped[int]
    name: Mapped[str]
    timeline: Mapped[dict[str, Any]] = mapped_column(JSON)


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["project_id", "version"], ["versions.project_id", "versions.version"]
        ),
        CheckConstraint(
            name="ck_jobs_kind",
            sqltext="(kind IN ('import', 'transcribe') AND asset_id IS NOT NULL "
            "AND project_id IS NULL AND version IS NULL) "
            "OR (kind = 'render' AND project_id IS NOT NULL AND version IS NOT NULL AND asset_id IS NULL) "
            "OR (kind = 'plan' AND plan IS NOT NULL AND asset_id IS NULL AND "
            "((status = 'succeeded' AND project_id IS NOT NULL AND version IS NOT NULL) OR "
            "(status <> 'succeeded' AND project_id IS NULL AND version IS NULL)))",
        ),
        CheckConstraint("status in ('queued','running','succeeded','failed','cancelled')"),
        CheckConstraint("progress BETWEEN 0 AND 100"),
    )
    kind: Mapped[str]
    status: Mapped[str] = mapped_column(default="queued", index=True)
    asset_id: Mapped[UUID | None] = mapped_column(ForeignKey("assets.id"))
    project_id: Mapped[UUID | None]
    version: Mapped[int | None]
    progress: Mapped[int] = mapped_column(default=0)
    error: Mapped[str | None]
    attempt: Mapped[UUID | None]
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    output_size: Mapped[int | None] = mapped_column(BigInteger)
    plan: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))
