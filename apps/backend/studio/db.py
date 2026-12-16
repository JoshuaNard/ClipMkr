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
    Index,
    UniqueConstraint,
    create_engine,
    event,
    text,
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
    rights: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))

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
    output_sha256: Mapped[str | None]


class Brand(Base):
    __tablename__ = "brands"
    name: Mapped[str] = mapped_column(unique=True)
    watermark: Mapped[str | None]
    caption_color: Mapped[str] = mapped_column(default="FFFFFF")


class Account(Base):
    """A publishing destination. Phase 3 stores no credentials and cannot upload."""

    __tablename__ = "accounts"
    __table_args__ = (
        UniqueConstraint("platform", "handle"),
        CheckConstraint("platform in ('youtube','tiktok','instagram')"),
    )
    platform: Mapped[str]
    handle: Mapped[str]
    brand_id: Mapped[UUID | None] = mapped_column(ForeignKey("brands.id"))


class Claim(Base):
    """A rights claim against a source. Open and upheld claims block approval."""

    __tablename__ = "claims"
    __table_args__ = (CheckConstraint("status in ('open','released','upheld')"),)
    asset_id: Mapped[UUID] = mapped_column(ForeignKey("assets.id"), index=True)
    account_id: Mapped[UUID | None] = mapped_column(ForeignKey("accounts.id"))
    claimant: Mapped[str]
    detail: Mapped[str] = mapped_column(default="")
    status: Mapped[str] = mapped_column(default="open")


class Approval(Base):
    """Operator sign-off bound to one export file, one destination and fixed metadata."""

    __tablename__ = "approvals"
    __table_args__ = (
        CheckConstraint("status in ('approved','revoked')"),
        # At most one live approval per export and destination prevents duplicate uploads.
        Index(
            "uq_approvals_live",
            "account_id",
            "export_sha256",
            unique=True,
            sqlite_where=text("status = 'approved'"),
            postgresql_where=text("status = 'approved'"),
        ),
    )
    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id"))
    export_sha256: Mapped[str]
    account_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.id"))
    title: Mapped[str]
    description: Mapped[str] = mapped_column(default="")
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(default="approved")
