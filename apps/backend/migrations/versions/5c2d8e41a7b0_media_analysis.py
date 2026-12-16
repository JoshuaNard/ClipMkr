"""Store scene/loudness analysis and transcripts, and add transcription jobs."""

import sqlalchemy as sa
from alembic import op

revision = "5c2d8e41a7b0"
down_revision = "39b8167c1af2"
branch_labels = None
depends_on = None

PLAN = (
    " OR (kind = 'render' AND project_id IS NOT NULL AND version IS NOT NULL AND asset_id IS NULL)"
    " OR (kind = 'plan' AND plan IS NOT NULL AND asset_id IS NULL AND "
    "((status = 'succeeded' AND project_id IS NOT NULL AND version IS NOT NULL) OR "
    "(status <> 'succeeded' AND project_id IS NULL AND version IS NULL)))"
)
ASSET_JOB = "(kind {} AND asset_id IS NOT NULL AND project_id IS NULL AND version IS NULL)"


def _replace_jobs(asset_kinds: str, keep: str) -> None:
    # The previous constraint is unnamed, so rebuild the table. Name it now for later revisions.
    columns = [
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("asset_id", sa.Uuid(), sa.ForeignKey("assets.id")),
        sa.Column("project_id", sa.Uuid()),
        sa.Column("version", sa.Integer()),
        sa.Column("progress", sa.Integer(), nullable=False),
        sa.Column("error", sa.String()),
        sa.Column("attempt", sa.Uuid()),
        sa.Column("dispatched_at", sa.DateTime(timezone=True)),
        sa.Column("output_size", sa.BigInteger()),
        sa.Column("plan", sa.JSON()),
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    ]
    fields = ", ".join(column.name for column in columns)
    op.create_table(
        "jobs_next",
        *columns,
        sa.CheckConstraint(ASSET_JOB.format(asset_kinds) + PLAN, name="ck_jobs_kind"),
        sa.CheckConstraint("status in ('queued','running','succeeded','failed','cancelled')"),
        sa.CheckConstraint("progress BETWEEN 0 AND 100"),
        sa.ForeignKeyConstraint(
            ["project_id", "version"], ["versions.project_id", "versions.version"]
        ),
    )
    op.execute(f"INSERT INTO jobs_next ({fields}) SELECT {fields} FROM jobs WHERE {keep}")
    op.drop_table("jobs")
    op.rename_table("jobs_next", "jobs")
    op.create_index("ix_jobs_status", "jobs", ["status"])


def upgrade() -> None:
    op.add_column("assets", sa.Column("analysis", sa.JSON()))
    op.add_column("assets", sa.Column("transcript", sa.JSON()))
    _replace_jobs("IN ('import', 'transcribe')", "1 = 1")


def downgrade() -> None:
    # Analysis and transcripts can be regenerated from the originals.
    _replace_jobs("= 'import'", "kind <> 'transcribe'")
    op.drop_column("assets", "transcript")
    op.drop_column("assets", "analysis")
