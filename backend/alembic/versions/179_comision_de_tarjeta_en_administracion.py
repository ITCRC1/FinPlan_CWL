"""La comisión de tarjeta es OPEX de Administración; solo SCP la separa.

Owner, 2026-12-17: «las comisiones de tarjetas deben aparecer como opex en
administracion. nunca solo en overhead» y «solo deja igual en el reporte para scp».

La cuenta 7120 (depto 0180) va a `OH_ADMIN` en todo FinPlan, todos los meses. La
regla que la manda a `OH_CC_COMMISSIONS` queda con `active_status = 'SCP'`: solo la
lee el reporte a SCP, que la sigue pidiendo en su fila aparte (D9). La línea
`OH_CC_COMMISSIONS` se apaga para el resto.

El seed (`app/seed_data/mapping_pl.json`) dice lo mismo: esto solo lo aplica ya,
sin esperar al seed del próximo arranque.

Revision ID: 179
Revises: 178
"""
from alembic import op

revision = "179"
down_revision = "178"
branch_labels = None
depends_on = None

_R = "report_id = 'P&L_DETAIL_OWNERS' AND account_code = '7120'"


def upgrade():
    op.execute(f"UPDATE account_mapping SET vigente_hasta = NULL "
               f"WHERE {_R} AND report_line_code = 'OH_ADMIN'")
    op.execute(f"UPDATE account_mapping SET active_status = 'SCP' "
               f"WHERE {_R} AND report_line_code = 'OH_CC_COMMISSIONS'")
    op.execute("UPDATE report_line_config SET active = false "
               "WHERE report_id = 'P&L_DETAIL_OWNERS' AND line_code = 'OH_CC_COMMISSIONS'")


def downgrade():
    op.execute(f"UPDATE account_mapping SET vigente_hasta = '2026-06' "
               f"WHERE {_R} AND report_line_code = 'OH_ADMIN'")
    op.execute(f"UPDATE account_mapping SET active_status = 'YES' "
               f"WHERE {_R} AND report_line_code = 'OH_CC_COMMISSIONS'")
    op.execute("UPDATE report_line_config SET active = true "
               "WHERE report_id = 'P&L_DETAIL_OWNERS' AND line_code = 'OH_CC_COMMISSIONS'")
