"""Planilla por departamento: montos que el recálculo vuelve a poner.

Owner, 2026-12-11: la cesantía (6026) del Budget 2027 se carga por departamento
y mes, y no se puede perder cuando se recalcula por otra cosa. Ver
app/models/payroll_dept_manual.py.

Revision ID: 173
Revises: 172
"""
import sqlalchemy as sa
from alembic import op

revision = "173"
down_revision = "172"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "payroll_dept_manual",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("scenario_id", sa.String(36),
                  sa.ForeignKey("scenarios.id", ondelete="CASCADE"), nullable=False),
        sa.Column("dept_code", sa.String(10), nullable=False),
        sa.Column("account", sa.String(8), nullable=False),
        sa.Column("month", sa.Integer, nullable=False),
        sa.Column("amount_usd", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("note", sa.String(200), nullable=False, server_default=""),
        sa.UniqueConstraint("scenario_id", "dept_code", "account", "month",
                            name="uq_payroll_dept_manual"),
    )
    op.create_index("ix_payroll_dept_manual_scenario_id", "payroll_dept_manual", ["scenario_id"])


def downgrade():
    op.drop_index("ix_payroll_dept_manual_scenario_id", table_name="payroll_dept_manual")
    op.drop_table("payroll_dept_manual")
