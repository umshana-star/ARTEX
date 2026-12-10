"""Phase 3: asset discovered_at timestamp

Revision ID: 0003_phase3_asset_discovered_at
Revises: 0002_phase5
Create Date: 2026-12-10

Additive: the product API sorts and displays assets by discovery time, so the
column must exist. Existing rows get NULL; the API returns null for them rather
than a made-up date.
"""
from alembic import op
import sqlalchemy as sa

revision = "0003_phase3_asset_discovered_at"
down_revision = "0002_phase5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("assets") as b:
        b.add_column(sa.Column("discovered_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("assets") as b:
        b.drop_column("discovered_at")
