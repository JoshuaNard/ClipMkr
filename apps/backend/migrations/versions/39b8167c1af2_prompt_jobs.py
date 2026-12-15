"""Persist remote provenance and prompt plans, including the resulting project."""

import sqlalchemy as sa
from alembic import op

revision = "39b8167c1af2"
down_revision = "1cb83bee9610"
branch_labels = None
depends_on = None

ORIGINAL = (
    "(kind = 'import' AND asset_id IS NOT NULL AND project_id IS NULL AND version IS NULL) "
    "OR (kind = 'render' AND project_id IS NOT NULL AND version IS NOT NULL AND asset_id IS NULL)"
)
PLAN = (
    " OR (kind = 'plan' AND plan IS NOT NULL AND asset_id IS NULL AND "
    "((status = 'succeeded' AND project_id IS NOT NULL AND version IS NOT NULL) OR "
    "(status <> 'succeeded' AND project_id IS NULL AND version IS NULL)))"
)


def _replace_jobs(planning: bool) -> None:
    # Revision 1's anonymous CHECK constraint has different names across engines.
    # No other table references jobs. Preserve all import/render rows, including attempts.
    table = "jobs_v2" if planning else "jobs_v1"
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
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    ]
    fields = ", ".join(column.name for column in columns)
    if planning:
        columns.append(sa.Column("plan", sa.JSON()))
    op.create_table(
        table,
        *columns,
        sa.CheckConstraint(ORIGINAL + (PLAN if planning else "")),
        sa.CheckConstraint("status in ('queued','running','succeeded','failed','cancelled')"),
        sa.CheckConstraint("progress BETWEEN 0 AND 100"),
        sa.ForeignKeyConstraint(
            ["project_id", "version"], ["versions.project_id", "versions.version"]
        ),
    )
    op.execute(f"INSERT INTO {table} ({fields}) SELECT {fields} FROM jobs WHERE kind <> 'plan'")
    op.drop_table("jobs")
    op.rename_table(table, "jobs")
    op.create_index("ix_jobs_status", "jobs", ["status"])


def upgrade() -> None:
    op.add_column("assets", sa.Column("provenance", sa.JSON()))
    _replace_jobs(True)


def downgrade() -> None:
    # An older app treats assets without provenance as local uploads. Refuse to
    # erase rights records and silently convert downloaded media into uploads.
    if op.get_context().as_sql:
        raise RuntimeError("Downgrade requires a live check for remote media.")
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM assets WHERE provenance IS NOT NULL")):
        raise RuntimeError("Restore a pre-upgrade backup to retain remote asset provenance.")
    _replace_jobs(False)
    op.drop_column("assets", "provenance")
