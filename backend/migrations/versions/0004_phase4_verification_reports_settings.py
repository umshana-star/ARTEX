"""Phase 4: verification/retests, stored reports, settings, usage counters

Revision ID: 0004_phase4
Revises: 0003_phase3_asset_discovered_at
Create Date: 2026-12-10

Additive. Existing findings are backfilled as unverified, and existing assets
get their discovered_at from the discovery job that produced them, or from the
assessment creation time when no job is linked. No asset is left NULL.
"""
from alembic import op
import sqlalchemy as sa

revision = "0004_phase4"
down_revision = "0003_phase3_asset_discovered_at"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("findings") as b:
        b.add_column(sa.Column("verification_status", sa.String(16),
                               server_default="unverified", nullable=False))
        b.add_column(sa.Column("verified_by", sa.String(200), server_default=""))
        b.add_column(sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True))

    op.create_table(
        "retest_attempts",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("finding_id", sa.String(32), sa.ForeignKey("findings.id")),
        sa.Column("requested_at", sa.DateTime(timezone=True)),
        sa.Column("requested_by", sa.String(200), server_default=""),
        sa.Column("result", sa.String(16), server_default="pending"),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("note", sa.Text(), server_default=""),
    )
    op.create_table(
        "reports",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("assessment_id", sa.String(32), sa.ForeignKey("assessments.id")),
        sa.Column("type", sa.String(32), server_default="access_control"),
        sa.Column("target", sa.String(300), server_default=""),
        sa.Column("generated_at", sa.DateTime(timezone=True)),
        sa.Column("generated_by", sa.String(200), server_default=""),
        sa.Column("format", sa.String(32), server_default="html+json"),
        sa.Column("content_html", sa.Text(), server_default=""),
        sa.Column("content_json", sa.Text(), server_default=""),
        sa.Column("summary", sa.JSON(), nullable=True),
    )
    op.create_table(
        "app_settings",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("value", sa.JSON(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True)),
        sa.Column("updated_by", sa.String(200), server_default=""),
    )
    op.create_table(
        "secret_settings",
        sa.Column("name", sa.String(64), primary_key=True),
        sa.Column("ciphertext", sa.Text(), server_default=""),
        sa.Column("hint", sa.String(16), server_default=""),
        sa.Column("updated_at", sa.DateTime(timezone=True)),
        sa.Column("updated_by", sa.String(200), server_default=""),
    )
    op.create_table(
        "budget_state",
        sa.Column("month", sa.String(7), primary_key=True),
        sa.Column("spent_usd", sa.Float(), server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True)),
    )

    # Backfill asset discovery time: the job that produced the asset, else the
    # assessment creation time. Never leave the column NULL.
    op.execute("""
        UPDATE assets
           SET discovered_at = COALESCE(
               (SELECT dj.started_at FROM discovery_jobs dj WHERE dj.id = assets.job_id),
               (SELECT a.created_at FROM assessments a WHERE a.id = assets.assessment_id),
               CURRENT_TIMESTAMP
           )
         WHERE discovered_at IS NULL
    """)


def downgrade() -> None:
    op.drop_table("budget_state")
    op.drop_table("secret_settings")
    op.drop_table("app_settings")
    op.drop_table("reports")
    op.drop_table("retest_attempts")
    with op.batch_alter_table("findings") as b:
        b.drop_column("verified_at")
        b.drop_column("verified_by")
        b.drop_column("verification_status")
