"""Control del Budget por departamento: responsables, avisos enviados y configuración.

Owner, 2026-12-11: un tablero por departamento para que los gerentes lleven el
ritmo al Budget 2027, con encargados por departamento, vigilantes por cuenta y
avisos por correo. Ver app/models/control_budget.py.

Revision ID: 174
Revises: 173
"""
import sqlalchemy as sa
from alembic import op

revision = "174"
down_revision = "173"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "control_responsables",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("hotel_id", sa.String(10), nullable=False),
        sa.Column("email", sa.String(160), nullable=False),
        sa.Column("nombre", sa.String(120), nullable=False, server_default=""),
        sa.Column("dept_code", sa.String(10), nullable=False),
        sa.Column("account_code", sa.String(10), nullable=False, server_default=""),
        sa.Column("rol", sa.String(12), nullable=False, server_default="encargado"),
        sa.UniqueConstraint("hotel_id", "dept_code", "account_code", "email", name="uq_control_responsable"),
    )
    op.create_index("ix_control_responsables_hotel_id", "control_responsables", ["hotel_id"])
    op.create_index("ix_control_responsables_email", "control_responsables", ["email"])

    op.create_table(
        "control_avisos",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("hotel_id", sa.String(10), nullable=False),
        sa.Column("anio", sa.Integer, nullable=False),
        sa.Column("mes", sa.Integer, nullable=False),
        sa.Column("tipo", sa.String(12), nullable=False),
        sa.Column("dept_code", sa.String(10), nullable=False),
        sa.Column("account_code", sa.String(10), nullable=False, server_default=""),
        sa.Column("nivel", sa.String(10), nullable=False),
        sa.Column("detalle", sa.String(400), nullable=False, server_default=""),
        sa.Column("enviado_a", sa.String(400), nullable=False, server_default=""),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("hotel_id", "anio", "mes", "tipo", "dept_code", "account_code", "nivel",
                            name="uq_control_aviso"),
    )
    op.create_index("ix_control_avisos_hotel_id", "control_avisos", ["hotel_id"])

    op.create_table(
        "control_config",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("hotel_id", sa.String(10), nullable=False),
        sa.Column("clave", sa.String(40), nullable=False),
        sa.Column("valor", sa.String(400), nullable=False, server_default=""),
        sa.UniqueConstraint("hotel_id", "clave", name="uq_control_config"),
    )
    op.create_index("ix_control_config_hotel_id", "control_config", ["hotel_id"])


def downgrade():
    op.drop_index("ix_control_config_hotel_id", table_name="control_config")
    op.drop_table("control_config")
    op.drop_index("ix_control_avisos_hotel_id", table_name="control_avisos")
    op.drop_table("control_avisos")
    op.drop_index("ix_control_responsables_email", table_name="control_responsables")
    op.drop_index("ix_control_responsables_hotel_id", table_name="control_responsables")
    op.drop_table("control_responsables")
