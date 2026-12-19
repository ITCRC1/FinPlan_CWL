import uuid
from datetime import datetime
from decimal import Decimal
from sqlalchemy import String, Integer, Numeric, DateTime, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column
from app.db import Base


class RoomStatFijo(Base):
    """Las noches y el ingreso por tipo de cuarto de un mes, fijados para reporting.

    Owner, 2026-12-18: «necesito que los adr se fijen para reporting» y «los YTD
    para cada vez, que venga siempre el que ya recalculamos y que nunca se
    recalcule otra vez».

    Un mes fijado es una foto: Rooms Statistics la lee **en vez de** las filas del
    escenario, con sus noches disponibles tal como quedaron guardadas. El ADR del
    mes y el YTD salen de estas cifras, así que no se mueven si alguien vuelve a
    subir el mes, cambia los meses cerrados del hotel o edita el escenario.

    `tipo` dice de dónde salió la foto, y a quién le aplica:

    - `ACTUAL`: un mes real. Lo toman el ACTUAL y todos los FORECAST del año.
    - `FORECAST`: un mes proyectado (p. ej. diciembre estimado). Solo lo toman los
      FORECAST: el ACTUAL espera el cierre de ese mes.

    Se suelta borrando las filas del mes (`DELETE /room-stats-fijos/...`).
    """
    __tablename__ = "room_stats_fijos"
    __table_args__ = (
        UniqueConstraint("hotel_id", "year", "tipo", "month", "room_type_name",
                         name="uq_room_stat_fijo"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    hotel_id: Mapped[str] = mapped_column(String(10), index=True)
    year: Mapped[int] = mapped_column(Integer)
    tipo: Mapped[str] = mapped_column(String(10))          # ACTUAL | FORECAST
    month: Mapped[int] = mapped_column(Integer)            # 1..12
    room_type_name: Mapped[str] = mapped_column(String(120))
    units: Mapped[int] = mapped_column(Integer, default=0)
    nights_available: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0"))
    nights_occupied: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0"))
    revenue: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"))
    pax: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0"))
    origen: Mapped[str | None] = mapped_column(String(120), nullable=True)   # «ACTUAL actual», «FORECAST December CF»
    fijado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    fijado_por: Mapped[str | None] = mapped_column(String(255), nullable=True)
