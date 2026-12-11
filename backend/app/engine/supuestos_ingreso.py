# -*- coding: utf-8 -*-
"""Los supuestos del ingreso de una versión por drivers, a la vista y usados por el motor.

Owner, 2026-12-10, en el Revenue Checkbook del Budget 2027 Working: «¿dónde quedó
el descuento por los que no pagan, el % de Retail… todo lo que había en el modelo
antiguo?» y después «sí, mete todo».

## Lo que pasaba

El modelo viejo eran las perillas del botón «Llenar desde drivers» del checkbook:
% que no consume, % de Sustainability que no paga, Retail % de Room net,
Innoceana %. Pero eran la CALCULADORA del modo checkbook: el cálculo por drivers
—el que usa el Budget 2027 Working— no las leía. Por eso el 3-dic, al pasar de
drivers a checkbook, el ingreso del año bajó $208.052: era el 7 % que no consume,
que un modelo aplicaba y el otro no. Y el % que no paga del Sustainability sí se
aplicaba, pero escondido dentro de la tarifa del paquete y tomado de una semilla
fija del hotel, no de la versión.

## La regla

Cada versión por drivers tiene sus supuestos acá (`scenario_master.supuestos_json`)
y el motor los aplica en UN lugar, `load_revenue_results`, así llegan iguales al
P&L, a los costos, al GL y al checkbook:

* `no_consume_pct`: % de Food, Beverage, Tours y Transporte que el huésped no
  consume. Baja esas cuatro líneas.
* `sust_no_paga_pct`: % de huéspedes que no paga el Sustainability Fee. Vacío =
  la semilla del hotel, que es lo que se usaba. Llega al motor por la tarifa del
  paquete (`sincronizar_tarifas_del_motor`), como antes, pero ahora desde la versión.
* `retail_modo` / `innoceana_modo`: «manual» (monto mensual en el checkbook) o
  «pct_rooms» (% del ingreso de Rooms del mes, con `retail_pct` / `innoceana_pct`).

**Los valores por defecto reproducen exactamente el cálculo de antes** (0 %, la
semilla, manual): crear este módulo no movió ningún ingreso. Cambiar un supuesto
sí lo mueve, y queda en `cambios_de_ingreso`.
"""
from __future__ import annotations

import json
from decimal import Decimal, ROUND_HALF_UP

CENT = Decimal("0.01")
MODOS = ("manual", "pct_rooms")

DEFECTO: dict = {
    "no_consume_pct": 0.0,
    "sust_no_paga_pct": None,      # None = la semilla del hotel (lo de siempre)
    "retail_modo": "manual",
    "retail_pct": 0.0,
    "innoceana_modo": "manual",
    "innoceana_pct": 0.0,
}


class SupuestoInvalido(ValueError):
    pass


def _pct(nombre: str, v, permitir_none: bool = False):
    if v is None or v == "":
        if permitir_none:
            return None
        return 0.0
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise SupuestoInvalido(f"{nombre}: «{v}» no es un número")
    if not (0 <= x < 100):
        raise SupuestoInvalido(f"{nombre}: {x} fuera de rango (0 a 99,99 %)")
    return x


def validar(d: dict) -> dict:
    """Mezcla con los valores por defecto y valida. Porcentajes en % (7 = 7 %)."""
    out = dict(DEFECTO)
    for k in DEFECTO:
        if k in (d or {}):
            out[k] = d[k]
    out["no_consume_pct"] = _pct("% que no consume", out["no_consume_pct"])
    out["sust_no_paga_pct"] = _pct("Sustainability % que no paga", out["sust_no_paga_pct"], True)
    for linea in ("retail", "innoceana"):
        modo = (out[f"{linea}_modo"] or "manual").strip().lower()
        if modo not in MODOS:
            raise SupuestoInvalido(f"{linea}: modo «{modo}» (va «manual» o «pct_rooms»)")
        out[f"{linea}_modo"] = modo
        out[f"{linea}_pct"] = _pct(f"{linea.title()} % de Rooms", out[f"{linea}_pct"])
    return out


def leer(sm) -> dict:
    """Los supuestos guardados de la versión, o los de siempre si no hay."""
    crudo = (getattr(sm, "supuestos_json", "") or "").strip() if sm is not None else ""
    if not crudo:
        return dict(DEFECTO)
    try:
        return validar(json.loads(crudo))
    except (ValueError, SupuestoInvalido):
        # Un JSON roto no puede tirar el P&L: se cae a lo de siempre.
        return dict(DEFECTO)


def _q(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def aplicar(resultados: dict, sup: dict, factor_sust: Decimal | None = None) -> None:
    """Aplica los supuestos a los RevenueResult de los doce meses (los modifica).

    `factor_sust` solo lo usa la SIMULACIÓN: el % que no paga del Sustainability
    llega al motor por la tarifa del paquete, que se reescribe al recalcular; para
    mostrar el efecto antes de guardar se reescala la línea.
    """
    nc = Decimal(str(sup.get("no_consume_pct") or 0))
    consume = Decimal("1") - nc / Decimal("100")
    for r in resultados.values():
        if nc:
            r.food = _q(r.food * consume)
            r.beverage = _q(r.beverage * consume)
            r.activities = _q(r.activities * consume)
            r.transport = _q(r.transport * consume)
        if factor_sust is not None and factor_sust != 1:
            r.sustainability = _q(r.sustainability * factor_sust)
        for linea in ("retail", "innoceana"):
            if sup.get(f"{linea}_modo") == "pct_rooms":
                pct = Decimal(str(sup.get(f"{linea}_pct") or 0))
                setattr(r, linea, _q(r.rooms * pct / Decimal("100")))


def lineas_calculadas(sup: dict) -> set[str]:
    """Las líneas «manuales» que con estos supuestos pasan a calcularse."""
    return {ln.upper() for ln in ("retail", "innoceana") if sup.get(f"{ln}_modo") == "pct_rooms"}
