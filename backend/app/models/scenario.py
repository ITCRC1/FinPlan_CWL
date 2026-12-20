import uuid
from datetime import datetime
from sqlalchemy import String, Integer, DateTime, ForeignKey, Boolean, or_
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates
from app.db import Base

SCENARIO_TYPES = ("ACTUAL", "BUDGET", "FORECAST")
SCENARIO_STATUSES = ("draft", "approved", "locked")


class ScenarioLockedError(Exception):
    """Se lanza cuando se intenta modificar un escenario bloqueado."""
    pass


class Scenario(Base):
    __tablename__ = "scenarios"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    hotel_id: Mapped[str] = mapped_column(String(10), ForeignKey("hotels.id"), index=True)
    year: Mapped[int] = mapped_column(Integer)
    type: Mapped[str] = mapped_column(String(10))     # 'ACTUAL' | 'BUDGET' | 'FORECAST'
    version: Mapped[str] = mapped_column(String(30))  # 'v1', 'FINAL', 'MAY_REFORECAST'
    status: Mapped[str] = mapped_column(String(10), default="draft")
    # Rolling forecast cut: months 1..actuals_through are "closed" and read from
    # the linked ACTUAL scenario (same hotel+year); months after use this
    # scenario's own checkbooks. 0 = no actuals yet (pure forecast/budget).
    actuals_through: Mapped[int] = mapped_column(Integer, default=0)
    # Corte FIJO (owner 2026-12-20: «que queden esclavas como actual noviembre para
    # que no cambie solo»). Con valor, `actuals_through` no se mueve: el validador
    # de abajo repone este mes en cualquier escritura (desplegable, cierre de mes,
    # auto-avance al subir el ACTUAL, copiar escenario). Se cambia solo por script.
    corte_fijo: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    # Forecast "Current": el forecast vivo al que apuntan los uploads del bloque
    # Forecast (sin ambigüedad cuando hay varias versiones) y que auto-avanza el cut.
    # Solo uno por (hotel, año). Snapshots mensuales / reforecasts archivados = False.
    is_current_forecast: Mapped[bool] = mapped_column(Boolean, default=False)
    # P&L source: 'imported' = read the loaded snapshot (ActualEntry / ActualPLLine);
    # 'checkbook' = roll up the in-app checkbooks (build budget/forecast from scratch,
    # so "edit checkbook → account total → P&L" takes effect).
    source_mode: Mapped[str] = mapped_column(String(12), default="imported")
    # Fuerza que el P&L de un ACTUAL importado lea el DETALLE del mayor
    # (`actual_entries`) y no el RESUMEN (`actual_pl_lines`).
    #
    # Normalmente el motor decide solo: usa el resumen salvo que el detalle dé
    # los mismos siete totales clave. Eso protege al Actual 2024, donde el
    # detalle traía $40.613 de más. Pero cuando el que está incompleto es el
    # RESUMEN —Actual 2026: depreciación 0 en el resumen y 273.139,70 en el
    # detalle, que es lo que SCP espera— el guardián descarta el número bueno
    # por no coincidir con el malo.
    #
    # Se prende a propósito, por escenario, y se puede apagar.
    usar_detalle: Mapped[bool] = mapped_column(Boolean, default=False)
    # Revenue source: 'drivers' = derive from rate cards × occupancy × packages
    # (the revenue engine); 'checkbook' = read direct USD amounts from RevenueEntry
    # (KPIs come from ScenarioStat). Default keeps existing scenarios on drivers.
    revenue_source: Mapped[str] = mapped_column(String(12), default="drivers")
    #: Espejo del borrador de Pre-Cierre — ver migración 140.
    #:
    #: ⚠️ **No aparece en ningún selector de escenario.** `/api/scenarios/` lo
    #: excluye salvo que se pida `incluir_precierre=true`, y sólo Pre-Closing lo
    #: pide. Existe para que los ocho cargadores del P&L puedan leer el mes que
    #: se está revisando sin que ninguno sepa que es un pre-cierre.
    #:
    #: Uno por hotel y año, sobreescrito en cada subida. Nunca se promueve a
    #: ACTUAL: «Pasar a Final» escribe el de siempre.
    es_precierre: Mapped[bool] = mapped_column(Boolean, default=False)
    #: Claude (el conector de claude.ai) puede MODIFICAR esta versión. Nace en
    #: False: solo versiones de trabajo marcadas a propósito —la primera,
    #: BUDGET 2027 «Draft1-PAN», para armar un modelo de negocio nuevo (owner,
    #: 2026-11-16)—. Nunca un ACTUAL ni el Pre-Cierre (ver claude_herramientas). Mig 164.
    claude_puede_editar: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    source_file: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    created_by: Mapped[str] = mapped_column(String(100), default="")

    # Cuándo corrió el último recálculo. Se compara contra el updated_at de
    # planilla / tipos de cambio / configs de reparto para avisar que el P&L
    # quedó atrás respecto de lo que el usuario ya editó.
    last_recalc_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    hotel: Mapped["Hotel"] = relationship("Hotel", back_populates="scenarios")
    exchange_rates: Mapped[list["ExchangeRate"]] = relationship(
        "ExchangeRate", back_populates="scenario", cascade="all, delete-orphan"
    )

    @property
    def is_locked(self) -> bool:
        return self.status == "locked"

    @validates("actuals_through")
    def _respeta_corte_fijo(self, _key, valor):
        fijo = self.__dict__.get("corte_fijo")
        return fijo if fijo is not None else valor

    def assert_editable(self) -> None:
        """Lanza ScenarioLockedError si el escenario está bloqueado."""
        if self.is_locked:
            raise ScenarioLockedError(
                f"El escenario '{self.type} {self.version} {self.year}' está bloqueado "
                f"(status=locked). Crea una nueva versión para editar."
            )

    def __repr__(self) -> str:
        return f"<Scenario {self.type} {self.version} {self.year} [{self.status}]>"


def actual_de_verdad():
    """Condición SQL: un ACTUAL real, NO el espejo del Pre-Cierre.

    ⚠️ **El espejo del Pre-Cierre también es `type="ACTUAL"`.** Se crea así a
    propósito (`precierre_api._espejo`) para que el P&L lo calcule con el mismo
    motor que un cierre de verdad, y se distingue por `es_precierre=True`.

    Pero contiene UN SOLO MES: el que se está pre-cerrando. Cualquier consulta
    que pida «el ACTUAL del hotel y el año» y no lo excluya se lo puede llevar
    —y si además ordena por `created_at desc`, se lo lleva SIEMPRE, porque el
    espejo es lo último que se creó.

    Lo que eso rompe: `recalculate.linked_actual_scenario` alimenta los meses
    CERRADOS de todo forecast. Apuntando al espejo, once de los doce meses no
    tienen dato y el P&L los reporta en CERO — sin error. Owner, 2026-09-16:
    *«por qué las versiones de forecast ninguna tiene revenue de actuales»*. No
    era el forecast: era de dónde estaba leyendo los actuales.

    Es la MISMA trampa que ya se había arreglado en
    `scenarios_api._match_block_target` (el Pase a Final escribía sobre el
    espejo). Aquélla era el lado de escritura; ésta, el de lectura.

    Un `es_precierre` NULL —filas viejas, anteriores a la columna— cuenta como
    real: el espejo siempre se guarda con el flag puesto.
    """
    return (Scenario.type == "ACTUAL") & or_(
        Scenario.es_precierre.is_(False), Scenario.es_precierre.is_(None))
