# -*- coding: utf-8 -*-
"""Control del Budget por departamento: quién responde por qué, y qué se avisó.

Owner, 2026-12-11: *«de las cosas más importantes en este año 2027 es poder
llevarle el ritmo al budget… un super dashboard por departamento donde los
gerentes puedan ir controlando los gastos… nombrar encargados, o vigilantes de
cuentas y departamentos»*.

Tres tablas, todas por hotel:

* `control_responsables` — un **encargado** responde por un departamento entero
  (`account_code` vacío); un **vigilante** responde por una cuenta de un
  departamento. El departamento es siempre el RAÍZ (`consolidate_dept_raiz`):
  el gerente de Rooms ve Front Desk, Housekeeping y Villas juntos.
* `control_avisos` — lo que ya se mandó. La llave única es lo que impide mandar
  el mismo aviso dos veces: un correo que llega todos los días se aprende a
  saltear, y con él se saltea el que sí era distinto.
* `control_config` — clave/valor: qué escenario es el presupuesto contra el que
  se controla cada año, el umbral amarillo y a quién va copia.
"""
import uuid
from datetime import datetime

from sqlalchemy import String, Integer, DateTime, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

ROLES_CONTROL = ("encargado", "vigilante")


class ControlResponsable(Base):
    __tablename__ = "control_responsables"
    __table_args__ = (
        UniqueConstraint("hotel_id", "dept_code", "account_code", "email",
                         name="uq_control_responsable"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    hotel_id: Mapped[str] = mapped_column(String(10), index=True)
    #: Por CORREO y no por usuario de FinPlan: los gerentes trabajan en la app de
    #: Operaciones y no tienen por qué tener usuario acá (owner, 2026-12-11).
    #: Si además tienen usuario de FinPlan con ese correo, ven su departamento acá.
    email: Mapped[str] = mapped_column(String(160), index=True)
    nombre: Mapped[str] = mapped_column(String(120), default="", server_default="")
    dept_code: Mapped[str] = mapped_column(String(10))
    #: "" = el departamento entero (encargado). Una cuenta = vigilante de esa cuenta.
    account_code: Mapped[str] = mapped_column(String(10), default="", server_default="")
    rol: Mapped[str] = mapped_column(String(12), default="encargado")


class ControlAviso(Base):
    __tablename__ = "control_avisos"
    __table_args__ = (
        UniqueConstraint("hotel_id", "anio", "mes", "tipo", "dept_code", "account_code", "nivel",
                         name="uq_control_aviso"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    hotel_id: Mapped[str] = mapped_column(String(10), index=True)
    anio: Mapped[int] = mapped_column(Integer)
    mes: Mapped[int] = mapped_column(Integer)
    #: "exceso" (se pasó o está por pasarse) | "anticipo" (lo que puede gastar el mes que viene)
    tipo: Mapped[str] = mapped_column(String(12))
    dept_code: Mapped[str] = mapped_column(String(10))
    account_code: Mapped[str] = mapped_column(String(10), default="", server_default="")
    #: "amarillo" | "rojo" | "info"
    nivel: Mapped[str] = mapped_column(String(10))
    detalle: Mapped[str] = mapped_column(String(400), default="", server_default="")
    enviado_a: Mapped[str] = mapped_column(String(400), default="", server_default="")
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ControlConfig(Base):
    __tablename__ = "control_config"
    __table_args__ = (UniqueConstraint("hotel_id", "clave", name="uq_control_config"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    hotel_id: Mapped[str] = mapped_column(String(10), index=True)
    clave: Mapped[str] = mapped_column(String(40))
    valor: Mapped[str] = mapped_column(String(400), default="", server_default="")
