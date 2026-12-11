# -*- coding: utf-8 -*-
"""Montos de planilla cargados por DEPARTAMENTO y mes, que el recálculo vuelve a poner.

Owner, 2026-12-11, con la cesantía del Budget 2027 Working (US$ 51,000 en marzo y
abril por las salidas de temporada baja): «esto es departamental, no es por
persona» y «asegúrate que no se borre cuando se recalcule por otra cosa… me pasó
que en el recálculo se pierde y queda en 0».

La planilla vive fila por fila (posición × mes). Un monto digitado en esas filas
se pierde por caminos que no son el recálculo en sí: la posición pasa a FTE 0 ese
mes, se reemplaza la planilla desde Excel y la posición no vuelve con la misma
llave, se sube el Excel de beneficios, o se pone una tasa automática.

Esta tabla es la FUENTE: dice «el departamento X, el mes M, lleva tanto en la
cuenta C». En cada recálculo el monto se reparte entre las posiciones activas del
departamento ese mes, por FTE, y el total del departamento queda exacto. Lo que
le haya pasado a las filas antes del recálculo deja de importar.

Solo cuentas de beneficio que NO entran a la base de la CCSS y el aguinaldo (ver
`CUENTAS_DEPTO`): si entraran, poner el monto después del cálculo dejaría la
CCSS desfasada.
"""
import uuid
from decimal import Decimal

from sqlalchemy import String, Integer, Numeric, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

#: cuenta → columna de PayrollConceptEntry. Ninguna entra a la BASE de CCSS/aguinaldo,
#: y ninguna viene de un reparto (6022 INS y 6025 cafetería se reparten aparte).
CUENTAS_DEPTO = {
    "6004": "c6004_disabilities",
    "6023": "c6023_vacation_prov",
    "6026": "c6026_severance",
    "6028": "c6028_housing",
    "6029": "c6029_transport",
    "6030": "c6030_other",
}


class PayrollDeptManual(Base):
    __tablename__ = "payroll_dept_manual"
    __table_args__ = (
        UniqueConstraint("scenario_id", "dept_code", "account", "month",
                         name="uq_payroll_dept_manual"),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    scenario_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("scenarios.id", ondelete="CASCADE"), index=True)
    dept_code: Mapped[str] = mapped_column(String(10))
    account: Mapped[str] = mapped_column(String(8))
    month: Mapped[int] = mapped_column(Integer)
    amount_usd: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"))
    note: Mapped[str] = mapped_column(String(200), default="")

    @property
    def columna(self) -> str:
        return CUENTAS_DEPTO.get(self.account, "")

    def __repr__(self) -> str:
        return f"<PayrollDeptManual {self.dept_code} {self.account} m{self.month} {self.amount_usd}>"
