"""Rooms Statistics: meses fijados para reporting.

Owner, 2026-12-18. Ver app/models/room_stat_fijo.py.

Revision ID: 180
Revises: 179
"""
import sqlalchemy as sa
from alembic import op

revision = "180"
down_revision = "179"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "room_stats_fijos",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("hotel_id", sa.String(10), nullable=False),
        sa.Column("year", sa.Integer, nullable=False),
        sa.Column("tipo", sa.String(10), nullable=False),
        sa.Column("month", sa.Integer, nullable=False),
        sa.Column("room_type_name", sa.String(120), nullable=False),
        sa.Column("units", sa.Integer, nullable=False, server_default="0"),
        sa.Column("nights_available", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("nights_occupied", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("revenue", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("pax", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("origen", sa.String(120), nullable=True),
        sa.Column("fijado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("fijado_por", sa.String(255), nullable=True),
        sa.UniqueConstraint("hotel_id", "year", "tipo", "month", "room_type_name", name="uq_room_stat_fijo"),
    )
    op.create_index("ix_room_stats_fijos_hotel_id", "room_stats_fijos", ["hotel_id"])


def downgrade():
    op.drop_index("ix_room_stats_fijos_hotel_id", table_name="room_stats_fijos")
    op.drop_table("room_stats_fijos")
