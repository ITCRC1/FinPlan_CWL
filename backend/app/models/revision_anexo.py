# -*- coding: utf-8 -*-
"""Los reportes de Opera que sólo usa la Revisión del Mes.

Owner, 2026-12-16: *«ver qué reversaron, y quién lo hizo»* · *«bajar los ledgers
para tener sus balances»* · *«dejá todo listo para hacerlo más adelante»*.

Son dos y son chicos, por eso comparten tabla:

* `ajustes`: una fila por MES (`clave` = `2026-11`) con las líneas de ajuste y
  quién las hizo.
* `saldos`: una fila por DÍA (`clave` = `2026-11-30`) con los saldos del Trial
  Balance.

Volver a subir el mismo mes o el mismo día reemplaza. ⚠️ El nombre del huésped
no se guarda: el lector lo descarta.
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class RevisionAnexo(Base):
    __tablename__ = "revision_anexos"
    __table_args__ = (UniqueConstraint("hotel_id", "tipo", "clave", name="uq_revision_anexo"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    hotel_id: Mapped[str] = mapped_column(String(10), index=True)
    tipo: Mapped[str] = mapped_column(String(12))
    clave: Mapped[str] = mapped_column(String(10))
    archivo: Mapped[str | None] = mapped_column(String(255), nullable=True)
    datos: Mapped[dict] = mapped_column(JSON, default=dict)
    subido_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    subido_por: Mapped[str | None] = mapped_column(String(255), nullable=True)
