"""Phase 6: HTTP exchanges, and evidence stored as ciphertext.

`evidence.data` moves from plain JSON to a text column that holds an AES-GCM
envelope. SQLite stores JSON as TEXT, so no rows are rewritten here; readers
accept both a plain row (written before this revision) and an envelope.
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0006_phase6_traffic"
down_revision = "0005_phase5_runs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("evidence") as batch:
        batch.alter_column("data", existing_type=sa.JSON(), type_=sa.Text(),
                           existing_nullable=True)

    op.create_table(
        "http_exchanges",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("assessment_id", sa.String(32), sa.ForeignKey("assessments.id"), nullable=True),
        sa.Column("run_id", sa.String(32), nullable=False, server_default=""),
        sa.Column("discovery_job_id", sa.String(32), nullable=False, server_default=""),
        sa.Column("finding_id", sa.String(32), nullable=True),
        sa.Column("target", sa.String(300), nullable=False, server_default=""),
        sa.Column("host", sa.String(300), nullable=False, server_default=""),
        sa.Column("method", sa.String(12), nullable=False, server_default="GET"),
        sa.Column("url", sa.String(2000), nullable=False, server_default=""),
        sa.Column("request_headers", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("request_body", sa.Text(), nullable=True),
        sa.Column("request_body_size", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("request_body_capped", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("request_body_omitted", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("response_status", sa.Integer(), nullable=True),
        sa.Column("response_headers", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("response_body", sa.Text(), nullable=True),
        sa.Column("response_body_size", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("response_body_capped", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("response_body_omitted", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_http_exchanges_target", "http_exchanges", ["target"])
    op.create_index("ix_http_exchanges_run_id", "http_exchanges", ["run_id"])
    op.create_index("ix_http_exchanges_discovery_job_id", "http_exchanges", ["discovery_job_id"])
    op.create_index("ix_http_exchanges_created_at", "http_exchanges", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_http_exchanges_created_at", table_name="http_exchanges")
    op.drop_index("ix_http_exchanges_discovery_job_id", table_name="http_exchanges")
    op.drop_index("ix_http_exchanges_run_id", table_name="http_exchanges")
    op.drop_index("ix_http_exchanges_target", table_name="http_exchanges")
    op.drop_table("http_exchanges")
    with op.batch_alter_table("evidence") as batch:
        batch.alter_column("data", existing_type=sa.Text(), type_=sa.JSON(),
                           existing_nullable=True)
