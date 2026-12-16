"""Brands, accounts, asset rights, claims, export hashes and approvals."""

import sqlalchemy as sa
from alembic import op

revision = "8e3f19c0d5a2"
down_revision = "5c2d8e41a7b0"
branch_labels = None
depends_on = None


def _record() -> list[sa.Column]:
    return [
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    ]


def upgrade() -> None:
    op.add_column("assets", sa.Column("rights", sa.JSON()))
    op.add_column("jobs", sa.Column("output_sha256", sa.String()))
    op.create_table(
        "brands",
        sa.Column("name", sa.String(), nullable=False, unique=True),
        sa.Column("watermark", sa.String()),
        sa.Column("caption_color", sa.String(), nullable=False),
        *_record(),
    )
    op.create_table(
        "accounts",
        sa.Column("platform", sa.String(), nullable=False),
        sa.Column("handle", sa.String(), nullable=False),
        sa.Column("brand_id", sa.Uuid(), sa.ForeignKey("brands.id")),
        *_record(),
        sa.UniqueConstraint("platform", "handle"),
        sa.CheckConstraint("platform in ('youtube','tiktok','instagram')"),
    )
    op.create_table(
        "claims",
        sa.Column("asset_id", sa.Uuid(), sa.ForeignKey("assets.id"), nullable=False),
        sa.Column("account_id", sa.Uuid(), sa.ForeignKey("accounts.id")),
        sa.Column("claimant", sa.String(), nullable=False),
        sa.Column("detail", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        *_record(),
        sa.CheckConstraint("status in ('open','released','upheld')"),
    )
    op.create_index("ix_claims_asset_id", "claims", ["asset_id"])
    op.create_table(
        "approvals",
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id"), nullable=False),
        sa.Column("export_sha256", sa.String(), nullable=False),
        sa.Column("account_id", sa.Uuid(), sa.ForeignKey("accounts.id"), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("description", sa.String(), nullable=False),
        sa.Column("scheduled_at", sa.DateTime(timezone=True)),
        sa.Column("status", sa.String(), nullable=False),
        *_record(),
        sa.CheckConstraint("status in ('approved','revoked')"),
    )
    op.create_index(
        "uq_approvals_live",
        "approvals",
        ["account_id", "export_sha256"],
        unique=True,
        sqlite_where=sa.text("status = 'approved'"),
        postgresql_where=sa.text("status = 'approved'"),
    )


def downgrade() -> None:
    # Approvals, claims and rights are audit records. Refuse to discard them silently.
    bind = op.get_bind()
    for table, column in (("approvals", "id"), ("claims", "id"), ("assets", "rights")):
        if bind.scalar(sa.text(f"SELECT count({column}) FROM {table}")):
            raise RuntimeError(f"Export {table} before downgrading; it contains records.")
    op.drop_table("approvals")
    op.drop_table("claims")
    op.drop_table("accounts")
    op.drop_table("brands")
    op.drop_column("jobs", "output_sha256")
    op.drop_column("assets", "rights")
