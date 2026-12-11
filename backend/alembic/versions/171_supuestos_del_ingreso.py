"""Ingreso: los supuestos que el motor usa en modo drivers, por versión.

Owner, 2026-12-10: «¿dónde quedó el descuento por los que no pagan, el % de
Retail… todo lo que había en el modelo antiguo?» · «sí, mete todo». Ver
`app/engine/supuestos_ingreso.py`. La columna nace vacía, y vacía es el cálculo
de siempre: no se mueve ningún ingreso.

Revision ID: 171
Revises: 170
"""
import sqlalchemy as sa
from alembic import op

revision = "171"
down_revision = "170"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("scenario_master",
                  sa.Column("supuestos_json", sa.Text(), nullable=False, server_default=""))


def downgrade():
    op.drop_column("scenario_master", "supuestos_json")
