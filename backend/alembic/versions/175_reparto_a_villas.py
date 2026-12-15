"""Tablero de servicios compartidos: qué parte de cada departamento carga Villas.

Owner, 2026-12-15: «que exista un tablero por departamento para aplicar el
allocation basado en room nights ocupadas, o noches disponibles, pero que pase en
una línea total… con la opción de yo cambiar el % si me parece bajo o alto».
Ver app/models/villas_allocation_config.py.

Revision ID: 175
Revises: 174
"""
import sqlalchemy as sa
from alembic import op

revision = "175"
down_revision = "174"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "villas_allocation_config",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("scenario_id", sa.String(36),
                  sa.ForeignKey("scenarios.id", ondelete="CASCADE"), nullable=False),
        sa.Column("hotel_id", sa.String(10), nullable=False),
        sa.Column("concepto", sa.String(20), nullable=False),
        sa.Column("base", sa.String(10), nullable=False),
        sa.Column("pct", sa.Numeric(9, 6), nullable=False, server_default="0"),
        sa.Column("monto_anual", sa.Numeric(15, 2), nullable=False, server_default="0"),
        # Cuentas que NO entran, "subdepartamento|cuenta". Ver el modelo.
        sa.Column("excluidas", sa.JSON, nullable=True),
        sa.Column("active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("updated_at", sa.DateTime, nullable=True),
        sa.UniqueConstraint("scenario_id", "concepto", name="uq_villas_alloc_cfg"),
    )
    op.create_index("ix_villas_allocation_config_scenario_id",
                    "villas_allocation_config", ["scenario_id"])


def downgrade():
    op.drop_index("ix_villas_allocation_config_scenario_id",
                  table_name="villas_allocation_config")
    op.drop_table("villas_allocation_config")
