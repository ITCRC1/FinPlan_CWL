import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.hotel_actual import HOTEL_ID


class VillasAllocationConfig(Base):
    """Cómo carga Villas su parte de UN servicio compartido del hotel.

    Una fila por concepto (Administración, Mantenimiento, seguro…). La versión que
    no tiene filas no reparte nada: el tablero le muestra la propuesta, pero el P&L
    no se mueve hasta que alguien la guarde.

    `pct` es fracción (0.06 = 6%) y solo manda con base PCT; `monto_anual` solo con
    base MONTO. Se guardan aunque no manden, para que volver a probar una base no
    obligue a digitar otra vez.
    """
    __tablename__ = "villas_allocation_config"
    __table_args__ = (
        UniqueConstraint("scenario_id", "concepto", name="uq_villas_alloc_cfg"),)

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    scenario_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("scenarios.id", ondelete="CASCADE"), index=True)
    hotel_id: Mapped[str] = mapped_column(String(10), default=HOTEL_ID)
    concepto: Mapped[str] = mapped_column(String(20))
    base: Mapped[str] = mapped_column(String(10))      # OCC | AVAIL | PCT | MONTO
    pct: Mapped[Decimal] = mapped_column(Numeric(9, 6), default=Decimal("0"))
    monto_anual: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=Decimal("0"))
    #: Cuentas que el owner sacó del criterio, como "0186|6000" (subdepartamento y
    #: cuenta). Se guardan las que NO entran y no las que sí: una cuenta nueva del
    #: presupuesto entra sola, en vez de quedarse afuera sin que nadie lo note.
    excluidas: Mapped[list | None] = mapped_column(JSON, default=list, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=True)
