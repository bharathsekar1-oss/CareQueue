
"""Add hospital data source and verification metadata.

Revision ID: 0003_hospital_metadata
Revises: 0002_active_booking_uq
Create Date: 2026-11-29
"""

from alembic import op
import sqlalchemy as sa

revision = "0003_hospital_metadata"
down_revision = "0002_active_booking_uq"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "hospitals",
        sa.Column(
            "data_source",
            sa.String(64),
            nullable=False,
            server_default="overpass",
        ),
    )

    op.add_column(
        "hospitals",
        sa.Column(
            "verification_status",
            sa.String(32),
            nullable=False,
            server_default="unverified",
        ),
    )

    op.add_column(
        "hospitals",
        sa.Column(
            "is_demo",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )


def downgrade() -> None:
    op.drop_column("hospitals", "is_demo")
    op.drop_column("hospitals", "verification_status")
    op.drop_column("hospitals", "data_source")
