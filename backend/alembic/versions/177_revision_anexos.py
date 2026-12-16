"""Revisión del mes: ajustes de Opera con usuario y saldos del Trial Balance.

Owner, 2026-12-16. Ver app/models/revision_anexo.py.

Revision ID: 177
Revises: 176
"""
import sqlalchemy as sa
from alembic import op

revision = "177"
down_revision = "176"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "revision_anexos",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("hotel_id", sa.String(10), nullable=False),
        sa.Column("tipo", sa.String(12), nullable=False),
        sa.Column("clave", sa.String(10), nullable=False),
        sa.Column("archivo", sa.String(255), nullable=True),
        sa.Column("datos", sa.JSON, nullable=False),
        sa.Column("subido_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("subido_por", sa.String(255), nullable=True),
        sa.UniqueConstraint("hotel_id", "tipo", "clave", name="uq_revision_anexo"),
    )
    op.create_index("ix_revision_anexos_hotel_id", "revision_anexos", ["hotel_id"])


def downgrade():
    op.drop_index("ix_revision_anexos_hotel_id", table_name="revision_anexos")
    op.drop_table("revision_anexos")
