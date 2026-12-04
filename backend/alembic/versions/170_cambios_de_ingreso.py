"""Ingreso: registro de cada cambio de fuente y de cada guardado del checkbook.

Owner, 2026-12-03: el Budget 2027 Working pasó de leer drivers a leer el checkbook
y el ingreso del año bajó $208.052 sin rastro de quién ni cuándo. Cada cambio de
fuente y cada guardado del checkbook de ingresos deja una fila con quién, cuándo,
la fuente antes y después, y el total del año antes y después.

Revision ID: 170
Revises: 169
"""
import sqlalchemy as sa
from alembic import op

revision = "170"
down_revision = "169"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "cambios_de_ingreso",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("scenario_id", sa.String(36), nullable=False, index=True),
        sa.Column("hotel_id", sa.String(10), nullable=False, server_default="", index=True),
        sa.Column("cuando", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("quien", sa.String(160), nullable=False, server_default=""),
        sa.Column("accion", sa.String(20), nullable=False),
        sa.Column("antes", sa.String(20), nullable=False, server_default=""),
        sa.Column("despues", sa.String(20), nullable=False, server_default=""),
        sa.Column("total_antes", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("total_despues", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("detalle", sa.String(600), nullable=False, server_default=""),
    )


def downgrade():
    op.drop_table("cambios_de_ingreso")
