"""Corte fijo del forecast: el mes de reales que NO se mueve solo.

Owner, 2026-12-20: «nadie puede mover los meses en estos escenarios… cada cierto
tiempo, en el forecast diciembre lo dejo actual noviembre y aparece como actual
diciembre. Necesito que ambas versiones de diciembre queden esclavas como actual
noviembre para que no cambie solo».

`scenarios.corte_fijo` (nullable). Con valor, `actuals_through` queda clavado en
ese mes: el modelo lo repone en cualquier escritura (desplegable, cierre de mes,
auto-avance al subir el ACTUAL, copiar escenario) y el PATCH lo rechaza con aviso.

Se fijan en noviembre (11) las dos versiones de diciembre de CWL 2026.

Revision ID: 181
Revises: 180
"""
import sqlalchemy as sa
from alembic import op

revision = "181"
down_revision = "180"
branch_labels = None
depends_on = None

DICIEMBRE_CWL_2026 = ("226f2fe9-7246-4077-951c-caa5de96a123",   # December CF ★
                      "715edbc1-b790-4545-a933-4001b0079365")   # December


def upgrade():
    op.add_column("scenarios", sa.Column("corte_fijo", sa.Integer, nullable=True))
    op.execute(
        "UPDATE scenarios SET corte_fijo = 11, actuals_through = 11 "
        "WHERE id IN ('" + "','".join(DICIEMBRE_CWL_2026) + "')")


def downgrade():
    op.drop_column("scenarios", "corte_fijo")
