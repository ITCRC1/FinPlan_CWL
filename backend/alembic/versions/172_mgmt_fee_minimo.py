"""Management fee: mínimo por mes en USD.

Owner, 2026-12-10, pantalla de Management Fees del Budget 2027: «no tengo espacio
para poner algo de management fee manual, ya que si no hay revenue en el mes se
cobra al menos 5K». El fee del mes pasa a ser max(ingreso × %, mínimo).

Revision ID: 172
Revises: 171
"""
import sqlalchemy as sa
from alembic import op

revision = "172"
down_revision = "171"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("pl_manual_inputs",
                  sa.Column("mgmt_fee_min", sa.Numeric(14, 4), nullable=False, server_default="0"))


def downgrade():
    op.drop_column("pl_manual_inputs", "mgmt_fee_min")
