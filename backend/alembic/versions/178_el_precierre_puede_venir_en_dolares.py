"""El Pre-Cierre puede venir en dólares.

Owner, 2026-12-17: «seguramente vamos a subir en USD; por ahora creá las 2 opciones y
yo cuando suba decido si el archivo va en colones o en USD».

Lo ya subido estaba todo en colones: el default lo deja dicho.

Revision ID: 178
Revises: 177
"""
import sqlalchemy as sa
from alembic import op

revision = "178"
down_revision = "177"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("precierre", sa.Column("moneda", sa.String(3), nullable=False, server_default="CRC"))


def downgrade():
    op.drop_column("precierre", "moneda")
