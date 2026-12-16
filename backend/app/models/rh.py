"""Personal y liquidaciones — información CONFIDENCIAL.

Owner, 2026-12-16: «necesito un tab para poder calcular rápido las terminaciones
de los empleados… en administración para que esté protegido y no lo vea nadie»,
«todos los meses yo te subo los salarios del mes y la lista de los empleados» y
«que vaya acumulando los salarios para llevar siempre actualizado el actuarial».

⚠️ Estas tablas NO se leen desde ningún otro módulo: ni reportes, ni consolidado,
ni la consulta libre, ni el conector de Claude. Solo `app/api/rh_api.py`, que pide
`User.acceso_rh` en cada ruta. `tests/test_rh_confidencial.py` lo vigila.
"""
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (JSON, Boolean, Date, DateTime, ForeignKey, Integer, Numeric,
                        String, UniqueConstraint, func)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.hotel_actual import HOTEL_ID


def _id() -> str:
    return str(uuid.uuid4())


class RhEmpleado(Base):
    __tablename__ = "rh_empleados"
    __table_args__ = (UniqueConstraint("hotel_id", "codigo", name="uq_rh_empleado_codigo"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_id)
    hotel_id: Mapped[str] = mapped_column(String(10), default=lambda: HOTEL_ID)
    #: El código de Integrity, sin ceros a la izquierda: es la llave entre archivos.
    codigo: Mapped[str] = mapped_column(String(20))
    nombre: Mapped[str] = mapped_column(String(160))
    cedula: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    sexo: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    nacimiento: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    ingreso: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    #: Desde cuándo se reconoce la antigüedad, si no es la fecha de ingreso
    #: (un reingreso al que se le respeta el tiempo anterior). La pone el owner.
    antiguedad_desde: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    departamento: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    puesto: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    cuenta_bancaria: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    direccion: Mapped[Optional[str]] = mapped_column(String(400), nullable=True)
    salario_base: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=0)
    activo: Mapped[bool] = mapped_column(Boolean, default=True)
    salida: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    #: False = la puso el sistema (dejó de venir en la lista); True = la confirmó el owner.
    salida_confirmada: Mapped[bool] = mapped_column(Boolean, default=False)
    motivo_salida: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    nota: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    actualizado: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RhSalario(Base):
    """El salario de un mes. Se acumula: cada carga agrega meses, no los borra.

    Dos series, porque no dicen lo mismo: el reporte «Salario por mes» de
    Integrity repite el salario fijo; lo que la ley usa para aguinaldo, preaviso
    y cesantía es lo DEVENGADO (con extras, feriados y comisiones).
    """
    __tablename__ = "rh_salarios"
    __table_args__ = (UniqueConstraint("empleado_id", "anio", "mes", name="uq_rh_salario_mes"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_id)
    empleado_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("rh_empleados.id", ondelete="CASCADE"), index=True)
    anio: Mapped[int] = mapped_column(Integer)
    mes: Mapped[int] = mapped_column(Integer)
    contractual: Mapped[Optional[Decimal]] = mapped_column(Numeric(15, 2), nullable=True)
    devengado: Mapped[Optional[Decimal]] = mapped_column(Numeric(15, 2), nullable=True)


class RhFoto(Base):
    """Cómo estaba la persona en una fecha de corte (vacaciones, puesto, depto)."""
    __tablename__ = "rh_fotos"
    __table_args__ = (UniqueConstraint("empleado_id", "fecha", name="uq_rh_foto_fecha"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_id)
    empleado_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("rh_empleados.id", ondelete="CASCADE"), index=True)
    fecha: Mapped[date] = mapped_column(Date, index=True)
    departamento: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    puesto: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    salario_base: Mapped[Optional[Decimal]] = mapped_column(Numeric(15, 2), nullable=True)
    #: True = vino en una LISTA de activos (no solo en el reporte de salarios).
    en_lista: Mapped[bool] = mapped_column(Boolean, default=False)
    #: None = el archivo no trajo saldo (no es lo mismo que cero).
    vacaciones_dias: Mapped[Optional[Decimal]] = mapped_column(Numeric(8, 2), nullable=True)


class RhLiquidacion(Base):
    """Una terminación guardada, con el cálculo congelado tal como se vio."""
    __tablename__ = "rh_liquidaciones"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_id)
    empleado_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("rh_empleados.id", ondelete="CASCADE"), index=True)
    fecha_salida: Mapped[date] = mapped_column(Date)
    motivo: Mapped[str] = mapped_column(String(30))
    total: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    calculo: Mapped[dict] = mapped_column(JSON)
    creado: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RhParametros(Base):
    __tablename__ = "rh_parametros"

    hotel_id: Mapped[str] = mapped_column(String(10), primary_key=True)
    #: {"metodo_cesantia": "ACUMULADO"|"FILA_POR_ANIOS", "aguinaldos_pagados": [2026], "tc": 460}
    valores: Mapped[dict] = mapped_column(JSON, default=dict)


class RhBitacora(Base):
    """Quién hizo qué. Sin montos ni nombres: solo la acción y cuántas filas tocó."""
    __tablename__ = "rh_bitacora"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_id)
    hotel_id: Mapped[str] = mapped_column(String(10), default=lambda: HOTEL_ID)
    cuando: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    usuario: Mapped[str] = mapped_column(String(160))
    accion: Mapped[str] = mapped_column(String(40))
    detalle: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
