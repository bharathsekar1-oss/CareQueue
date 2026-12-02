
"""Add google_place_id on hospitals and facility-level active booking unique index.

Revision ID: 0002_active_booking_uq
Revises: 0001_initial_schema
Create Date: 2026-11-29
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0002_active_booking_uq"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "hospitals",
        sa.Column("google_place_id", sa.String(255), nullable=True)
    )

    op.create_index(
        "ix_hospitals_google_place_id",
        "hospitals",
        ["google_place_id"],
        unique=True
    )

    op.create_index(
        "uq_active_booking_per_facility",
        "queue_tokens",
        ["hospital_id", "patient_id", "token_date"],
        unique=True,
        postgresql_where=sa.text(
            "status IN ('BOOKED','CHECKED_IN','WAITING','CALLED','IN_CONSULTATION')"
        ),
        sqlite_where=sa.text(
            "status IN ('BOOKED','CHECKED_IN','WAITING','CALLED','IN_CONSULTATION')"
        ),
    )


def downgrade() -> None:
    op.drop_index("uq_active_booking_per_facility", table_name="queue_tokens")
    op.drop_index("ix_hospitals_google_place_id", table_name="hospitals")
    op.drop_column("hospitals", "google_place_id")
