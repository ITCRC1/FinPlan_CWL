"""Personal y liquidaciones (confidencial) y el permiso para verlo.

Owner, 2026-12-16: «pon un tab en administración para que esté protegido y no lo
vea nadie… esta información es confidencial». El permiso es por PERSONA y nace
apagado para todos, admin incluido. Ver app/models/rh.py.

Revision ID: 176
Revises: 175
"""
import sqlalchemy as sa
from alembic import op

revision = "176"
down_revision = "175"
branch_labels = None
depends_on = None

AHORA = sa.func.now()


def _emp():
    return sa.Column("empleado_id", sa.String(36),
                     sa.ForeignKey("rh_empleados.id", ondelete="CASCADE"), nullable=False)


def upgrade():
    op.add_column("users", sa.Column("acceso_rh", sa.Boolean, nullable=False,
                                     server_default=sa.false()))
    op.create_table(
        "rh_empleados",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("hotel_id", sa.String(10), nullable=False),
        sa.Column("codigo", sa.String(20), nullable=False),
        sa.Column("nombre", sa.String(160), nullable=False),
        sa.Column("cedula", sa.String(40)),
        sa.Column("sexo", sa.String(20)),
        sa.Column("nacimiento", sa.Date),
        sa.Column("ingreso", sa.Date),
        sa.Column("antiguedad_desde", sa.Date),
        sa.Column("departamento", sa.String(80)),
        sa.Column("puesto", sa.String(120)),
        sa.Column("cuenta_bancaria", sa.String(60)),
        sa.Column("direccion", sa.String(400)),
        sa.Column("salario_base", sa.Numeric(15, 2), nullable=False, server_default="0"),
        sa.Column("activo", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("salida", sa.Date),
        sa.Column("salida_confirmada", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("motivo_salida", sa.String(30)),
        sa.Column("nota", sa.String(500)),
        sa.Column("actualizado", sa.DateTime(timezone=True), server_default=AHORA, nullable=False),
        sa.UniqueConstraint("hotel_id", "codigo", name="uq_rh_empleado_codigo"),
    )
    op.create_table(
        "rh_salarios",
        sa.Column("id", sa.String(36), primary_key=True),
        _emp(),
        sa.Column("anio", sa.Integer, nullable=False),
        sa.Column("mes", sa.Integer, nullable=False),
        sa.Column("contractual", sa.Numeric(15, 2)),
        sa.Column("devengado", sa.Numeric(15, 2)),
        sa.UniqueConstraint("empleado_id", "anio", "mes", name="uq_rh_salario_mes"),
    )
    op.create_index("ix_rh_salarios_empleado_id", "rh_salarios", ["empleado_id"])
    op.create_table(
        "rh_fotos",
        sa.Column("id", sa.String(36), primary_key=True),
        _emp(),
        sa.Column("fecha", sa.Date, nullable=False),
        sa.Column("departamento", sa.String(80)),
        sa.Column("puesto", sa.String(120)),
        sa.Column("salario_base", sa.Numeric(15, 2)),
        sa.Column("en_lista", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("vacaciones_dias", sa.Numeric(8, 2)),
        sa.UniqueConstraint("empleado_id", "fecha", name="uq_rh_foto_fecha"),
    )
    op.create_index("ix_rh_fotos_empleado_id", "rh_fotos", ["empleado_id"])
    op.create_index("ix_rh_fotos_fecha", "rh_fotos", ["fecha"])
    op.create_table(
        "rh_liquidaciones",
        sa.Column("id", sa.String(36), primary_key=True),
        _emp(),
        sa.Column("fecha_salida", sa.Date, nullable=False),
        sa.Column("motivo", sa.String(30), nullable=False),
        sa.Column("total", sa.Numeric(15, 2), nullable=False),
        sa.Column("calculo", sa.JSON, nullable=False),
        sa.Column("creado", sa.DateTime(timezone=True), server_default=AHORA, nullable=False),
    )
    op.create_index("ix_rh_liquidaciones_empleado_id", "rh_liquidaciones", ["empleado_id"])
    op.create_table(
        "rh_parametros",
        sa.Column("hotel_id", sa.String(10), primary_key=True),
        sa.Column("valores", sa.JSON, nullable=False),
    )
    op.create_table(
        "rh_bitacora",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("hotel_id", sa.String(10), nullable=False),
        sa.Column("cuando", sa.DateTime(timezone=True), server_default=AHORA, nullable=False),
        sa.Column("usuario", sa.String(160), nullable=False),
        sa.Column("accion", sa.String(40), nullable=False),
        sa.Column("detalle", sa.JSON),
    )


def downgrade():
    for t in ("rh_bitacora", "rh_parametros", "rh_liquidaciones", "rh_fotos",
              "rh_salarios", "rh_empleados"):
        op.drop_table(t)
    op.drop_column("users", "acceso_rh")
