"""Registro de cada cambio que mueve el ingreso de una versión: quién, cuándo, cuánto.

Owner, 2026-12-03: el Budget 2027 Working «perdió» $208.052 de ingreso en una
tarde y nadie supo quién ni cómo. Lo que pasó: la versión dejó de leer el ingreso
calculado por drivers (ocupación × tarifa × paquete) y pasó a leer el checkbook,
que tenía el colchón del 7 % que no consume. Las dos acciones que lo hacen —el
selector de fuente y el guardado del checkbook (que es como se persiste «Llenar
desde drivers»)— no dejaban rastro. Desde ahora cada una deja una fila aquí.

- `accion`: «fuente» (cambio de drivers ↔ checkbook) · «checkbook» (guardado del
  checkbook de ingresos) · «fuente_conector» (cambio hecho desde Claude).
- `total_antes` / `total_despues`: el ingreso del AÑO que lee el P&L antes y
  después. Para «checkbook», el total del checkbook guardado.
- `scenario_id` sin llave foránea a propósito, como en
  `payroll_conceptos_borrados`: si la versión se borra, su historia se queda.
"""
import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import DateTime, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class CambioIngreso(Base):
    __tablename__ = "cambios_de_ingreso"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    scenario_id: Mapped[str] = mapped_column(String(36), index=True)
    hotel_id: Mapped[str] = mapped_column(String(10), index=True, default="")
    cuando: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    quien: Mapped[str] = mapped_column(String(160), default="")
    accion: Mapped[str] = mapped_column(String(20))
    antes: Mapped[str] = mapped_column(String(20), default="")
    despues: Mapped[str] = mapped_column(String(20), default="")
    total_antes: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"))
    total_despues: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"))
    detalle: Mapped[str] = mapped_column(String(600), default="")
