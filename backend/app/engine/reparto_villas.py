# -*- coding: utf-8 -*-
"""Lo que Villas le paga al Hotel: departamentos operados y servicios compartidos.

Owner, 2026-12-15: «un tablero por departamento para aplicar el allocation… que pase
en una línea total: sale de Hotel línea total y entra en una línea total».

## La regla

Lo que sale de Hotel entra en Villas, el mismo mes y por el mismo monto. El
Consolidado NO cambia nunca: no es gasto nuevo, es de quién es.

Va en UNA línea (`SHARED_SERVICES`), con el GOP de antes arriba y el de después
abajo. Los dos hacen falta y contestan cosas distintas: si las Villas no existieran,
esto lo seguiría pagando el Hotel — así que el «P&L sin Villas» es el de ANTES, y el
de DESPUÉS dice cuánto gana cada una pagando su parte.

El seguro lleva línea propia (`SHARED_INSURANCE`) porque va debajo del GOP: meterlo
en la otra bajaría el GOP de Villas por algo que en el Hotel no lo baja.

## Las bases

  OCC    noches ocupadas de Villas / todas, de ese mes. Lo que sigue al huésped.
  AVAIL  noches disponibles. Lo que existe aunque la villa esté vacía.
  PCT    el % que escribió el owner, parejo los doce meses: 6% es el 6% del año.
  MONTO  un monto del año en doceavos (p. ej. un carrito que ya paga el Hotel).

## Nada se aplica solo

Owner, 2026-12-15: «primero deja todos los check desconectados. Solo muestra los
ingresos por los huéspedes que vienen por Villas pero no apliques costos de nada».
Todo concepto nace apagado: hasta que alguien lo tilda y guarda, Villas muestra su
ingreso entero y solo los costos de su departamento. El resto lo paga el Hotel,
incluido el producto de lo que consumen los huéspedes de Villas.

## Comida, tours y transporte

Owner, el mismo día: «aplicar ese costo basado en el % de margen departamental… cada
mes siempre proporcional».

    costo de Villas en el mes = su ingreso × (1 − margen del departamento ESE mes)

que es lo mismo que cargarle su parte del costo ENTERO (producto, planilla y OPEX)
según su ingreso (base MARGEN). Con PCT el margen es el que se escribió, igual los
doce meses. Un mes malo del departamento (setiembre) también es malo para Villas. Va
en su propia línea (`OPERATED_ALLOCATION`): es operación, no administración.

Con OCC y AVAIL, un mes sin noches no reparte: su gasto se queda en el Hotel.

## Qué cuentas entran

Todas, menos las que el owner destildó (`excluidas`, "subdepartamento|cuenta"). El
pote es la línea del P&L MENOS esas cuentas, y no la suma de las que quedan: así, si
algo no se pudo abrir por cuenta, sigue adentro en vez de desaparecer.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from app.engine.pl_engine import PLLineResult

ZERO = Decimal("0")
CENT4 = Decimal("0.0001")
OCC, AVAIL, PCT, MONTO = BASES = ("OCC", "AVAIL", "PCT", "MONTO")
MARGEN = "MARGEN"

LINEA_GOP_ANTES = "GOP_BEFORE_SHARED"
LINEA_OPERADOS = "OPERATED_ALLOCATION"
LINEA_SERVICIOS = "SHARED_SERVICES"
LINEA_SEGURO = "SHARED_INSURANCE"


@dataclass(frozen=True)
class Concepto:
    codigo: str
    #: Las líneas del P&L que forman el pote. `COH_` es el costo de ventas de ese
    #: mismo departamento: el P&L los muestra sumados.
    lineas: tuple[str, ...]
    base: str                  # la que se propone
    bajo_gop: bool = False
    #: Solo los departamentos operados: sus líneas de ingreso y la de su utilidad.
    ingreso: tuple[str, ...] = ()
    utilidad: str = ""

    @property
    def por_margen(self) -> bool:
        return bool(self.utilidad)

    @property
    def bases(self) -> tuple[str, ...]:
        if self.por_margen:
            return (MARGEN, PCT)
        return BASES if self.lineas else (MONTO,)


CONCEPTOS = (
    Concepto("FB", (), MARGEN, ingreso=("REV_FB", "REV_FB_BEV", "REV_FB_MISC"),
             utilidad="PROFIT_FB"),
    Concepto("TOURS", (), MARGEN, ingreso=("REV_TOURS",), utilidad="PROFIT_TOURS"),
    Concepto("TRANSPORT", (), MARGEN, ingreso=("REV_TRANSPORTATION",),
             utilidad="PROFIT_TRANSPORTATION"),
    # La comision de tarjeta va dentro de Administracion (owner, 2026-12-17); su
    # concepto propio ("CC") quedo sin plata. Misma base: ocupacion.
    Concepto("ADMIN", ("OH_ADMIN", "COH_ADMIN", "OH_CC_COMMISSIONS"), OCC),
    Concepto("SALES", ("OH_SALES_MARKETING", "COH_SALES_MARKETING"), OCC),
    Concepto("MAINTENANCE", ("OH_MAINTENANCE", "COH_MAINTENANCE"), AVAIL),
    Concepto("UTILITIES", ("OH_UTILITIES", "COH_UTILITIES"), OCC),
    Concepto("IT", ("OH_INFORMATION_SYSTEM", "COH_INFORMATION_SYSTEM"), OCC),
    Concepto("INSURANCE", ("PROPERTY_INSURANCE",), AVAIL, bajo_gop=True),
    Concepto("DIRECTO", (), MONTO),
)
POR_CODIGO = {c.codigo: c for c in CONCEPTOS}


@dataclass
class Regla:
    concepto: Concepto
    base: str
    pct: Decimal = ZERO
    monto_anual: Decimal = ZERO
    activo: bool = False
    excluidas: frozenset[str] = frozenset()


def reglas(filas) -> list[Regla]:
    """Una por concepto. La que nadie guardó está apagada: nada mueve plata sin que
    alguien lo haya tildado."""
    cfg = {f.concepto: f for f in filas}
    out = []
    for c in CONCEPTOS:
        f = cfg.get(c.codigo)
        out.append(Regla(c, c.base) if f is None else
                   Regla(c, f.base, f.pct or ZERO, f.monto_anual or ZERO, bool(f.active),
                         frozenset(getattr(f, "excluidas", None) or ())))
    return out


def porcentaje(base: str, todo, sin) -> Decimal:
    """La parte de Villas en las noches del mes, como fracción."""
    campo = {OCC: "rooms_occupied", AVAIL: "rooms_available"}[base]
    t = Decimal(str(getattr(todo, campo) or 0))
    s = Decimal(str(getattr(sin, campo) or 0))
    return (t - s) / t if t else ZERO


def cargo(r: Regla, bruto: Decimal, todo, sin) -> Decimal:
    """Lo que este concepto le cobra a Villas en el mes."""
    if not r.activo:
        return ZERO
    if r.base == MONTO:
        v = r.monto_anual / 12
    elif r.base == PCT:
        v = bruto * r.pct
    else:
        v = bruto * porcentaje(r.base, todo, sin)
    return v.quantize(CENT4, ROUND_HALF_UP)


def margen(r: Regla, ingreso: Decimal, utilidad: Decimal) -> Decimal:
    """El margen que se le aplica a Villas en el mes, como fracción."""
    if r.base == PCT:
        return r.pct
    return utilidad / ingreso if ingreso else ZERO


def cargo_por_margen(r: Regla, ingreso: Decimal, utilidad: Decimal,
                     ingreso_villas: Decimal) -> Decimal:
    """El costo del departamento que le toca a Villas: todo, producto incluido."""
    if not r.activo or not ingreso_villas:
        return ZERO
    return (ingreso_villas * (1 - margen(r, ingreso, utilidad))).quantize(CENT4, ROUND_HALF_UP)


def aplicar(lineas: list[PLLineResult], operados: Decimal, servicios: Decimal,
            seguro: Decimal) -> None:
    """Le resta a Villas lo repartido, ANTES de calcular su impuesto. Hotel no se
    toca: es la resta y le queda el crédito solo."""
    sobre_gop = operados + servicios
    total = sobre_gop + seguro
    ajuste = {"GOP": -sobre_gop, "TOTAL_GOP": -sobre_gop,
              "TOTAL_NON_OP": seguro, "TOTAL_NON_OP_EXPENSES": seguro,
              "EBITDA_BEFORE": -total, "EBITDA_BEFORE_CAPITAL": -total,
              "EBITDA_AFTER": -total, "EBITDA_AFTER_CAPITAL": -total, "EBT": -total}
    for ln in lineas:
        if ln.line_code in ajuste:
            ln.amount_usd = (ln.amount_usd or ZERO) + ajuste[ln.line_code]


def con_lineas(lineas: list[PLLineResult], operados: Decimal = ZERO,
               servicios: Decimal = ZERO, seguro: Decimal = ZERO) -> list[PLLineResult]:
    """Agrega las cuatro líneas a la vista de una unidad. En Villas el monto es gasto
    (+) y en Hotel crédito (−). Van siempre, aunque den cero: la pantalla arma su
    plantilla con la primera columna, que suele ser un año sin Villas."""
    out: list[PLLineResult] = []
    for ln in lineas:
        if ln.line_code == "TOTAL_GOP":
            out.append(PLLineResult(LINEA_GOP_ANTES, "GOP before allocations", ln.section,
                                    (ln.amount_usd or ZERO) + operados + servicios))
            out.append(PLLineResult(LINEA_OPERADOS, "Operated departments allocation",
                                    ln.section, operados))
            out.append(PLLineResult(LINEA_SERVICIOS, "Shared services allocation",
                                    ln.section, servicios))
        out.append(ln)
        if ln.line_code == "PROPERTY_INSURANCE":
            out.append(PLLineResult(LINEA_SEGURO, "Property insurance allocation",
                                    ln.section, seguro))
    return out
