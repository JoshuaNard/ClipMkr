from datetime import UTC, date, datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


Style = Literal["clean", "cinematic", "punchy"]
Platform = Literal["youtube", "tiktok", "instagram"]
Color = Annotated[str, StringConstraints(pattern=r"^[0-9A-Fa-f]{6}$")]


class BrandStyle(Input):
    """A brand's look, copied into the timeline so later brand edits never alter a version."""

    id: UUID
    name: str = Field(min_length=1, max_length=60)
    watermark: str | None = Field(default=None, max_length=60)
    caption_color: Color = "FFFFFF"


class PromptInput(Input):
    prompt: str = Field(min_length=2, max_length=1000)
    source: str | None = Field(default=None, min_length=1, max_length=64)
    soundtrack_id: UUID | None = None
    asset_ids: list[UUID] = Field(default_factory=list, max_length=50)
    timezone: str = Field(default="UTC", min_length=1, max_length=100)
    render: bool = False


class EditSpec(Input):
    subject: str = Field(min_length=1, max_length=120)
    opponent: str | None = Field(default=None, max_length=80)
    event_date: date | None = None
    song: str | None = Field(default=None, max_length=200)
    source: str = "auto"
    style: Style = "punchy"
    duration: int = Field(default=30, ge=1, le=120)


class ShortsInput(Input):
    count: int = Field(default=3, ge=1, le=10)
    duration: int = Field(default=30, ge=5, le=120)
    style: Style = "punchy"
    width: int = 1080
    height: int = 1920


class SearchHit(BaseModel):
    asset_id: UUID
    name: str
    start: float
    end: float
    text: str


class Plan(Input):
    request: PromptInput
    spec: EditSpec
    messages: list[str] = Field(default_factory=list)
    matched: int = 0
    beats: int = 0


class ClipSpec(Input):
    asset_id: UUID
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    fit: Literal["cover", "contain"] = "cover"
    volume: float = Field(default=1, ge=0, le=1)
    # Source-time keyframes of the action's horizontal centre (0 to 1) for cover crops.
    focus: list[tuple[float, Annotated[float, Field(ge=0, le=1)]]] = Field(
        default_factory=list, max_length=400
    )

    @model_validator(mode="after")
    def valid_trim(self) -> Self:
        if self.end - self.start < 0.0999999:
            raise ValueError("Keep at least 0.1 seconds of each clip.")
        return self


class Caption(Input):
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    text: str = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def valid_time(self) -> Self:
        if self.end <= self.start:
            raise ValueError("Each caption must end after it starts.")
        return self


class Timeline(Input):
    clips: list[ClipSpec] = Field(max_length=50)
    style: Style = "clean"
    captions: list[Caption] = Field(default_factory=list, max_length=1000)
    brand: BrandStyle | None = None
    transition: Literal["cut", "flash", "dip"] = "cut"
    soundtrack_id: UUID | None = None
    source_volume: float = Field(default=1, ge=0, le=1)
    music_volume: float = Field(default=0.35, ge=0, le=1)
    width: int = 1080
    height: int = 1920

    @model_validator(mode="after")
    def valid_export(self) -> Self:
        if (self.width, self.height) not in {
            (1080, 1920),
            (720, 1280),
            (1920, 1080),
            (1080, 1080),
            (1080, 1350),
        }:
            raise ValueError("Choose a supported output resolution.")
        if sum(clip.end - clip.start for clip in self.clips) > 3600:
            raise ValueError("Keep the edit under one hour.")
        return self


class ProjectInput(Input):
    name: str = Field(min_length=1, max_length=120)
    timeline: Timeline


class UpdateProject(ProjectInput):
    version: int = Field(ge=1)


class RenderInput(Input):
    version: int = Field(ge=1)


class Record(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    created_at: datetime
    updated_at: datetime

    @field_validator("created_at", "updated_at")
    @classmethod
    def as_utc(cls, value: datetime) -> datetime:
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class ProjectView(Record):
    name: str
    timeline: Timeline
    version: int


class Attribution(BaseModel):
    source: str
    creator: str
    license: str
    permission: str
    title: str
    url: str


class AssetView(Record):
    provenance: Attribution | None = None
    rights: "Rights | None" = None
    name: str
    size: int
    sha256: str
    kind: Literal["audio", "video"] | None
    status: Literal["processing", "ready", "failed"]
    duration: float | None
    width: int | None
    height: int | None
    has_audio: bool
    error: str | None
    analyzed: bool = False
    transcribed: bool = False


class JobView(Record):
    kind: Literal["render", "import", "plan", "transcribe"]
    plan: Plan | None = None
    status: Literal["queued", "running", "succeeded", "cancelled", "failed"]
    project_id: UUID | None
    version: int | None
    asset_id: UUID | None
    progress: int
    error: str | None


class BrandInput(Input):
    name: str = Field(min_length=1, max_length=60)
    watermark: str | None = Field(default=None, max_length=60)
    caption_color: Color = "FFFFFF"


class BrandView(Record, BrandInput):
    pass


class AccountInput(Input):
    platform: Platform
    handle: str = Field(pattern=r"^@?[\w.\-]{1,100}$")
    brand_id: UUID | None = None


class AccountView(Record, AccountInput):
    pass


class Rights(Input):
    """What the operator holds for a source. Empty platform or account lists mean any."""

    basis: Literal["owned", "licensed", "explicitly_authorized", "public_domain"]
    holder: str = Field(min_length=1, max_length=120)
    platforms: list[Platform] = Field(default_factory=list)
    accounts: list[UUID] = Field(default_factory=list, max_length=50)
    expires: date | None = None
    note: str = Field(default="", max_length=500)


class ClaimInput(Input):
    asset_id: UUID
    account_id: UUID | None = None
    claimant: str = Field(min_length=1, max_length=120)
    detail: str = Field(default="", max_length=1000)


class ClaimView(Record, ClaimInput):
    status: Literal["open", "released", "upheld"]


class ClaimUpdate(Input):
    status: Literal["open", "released", "upheld"]


class ApprovalInput(Input):
    job_id: UUID
    account_id: UUID
    title: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=5000)
    scheduled_at: datetime | None = None
    confirm: Literal[True]


class ApprovalView(Record):
    job_id: UUID
    account_id: UUID
    export_sha256: str
    title: str
    description: str
    scheduled_at: datetime | None
    status: Literal["approved", "revoked"]
    problems: list[str] = Field(default_factory=list)
    valid: bool = False


class Destination(BaseModel):
    account: AccountView
    routed: bool
    problems: list[str]


AssetView.model_rebuild()
