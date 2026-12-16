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

## Por mes (owner, 2026-12-11)

«Necesito poder cambiar los supuestos en forma mensual… no todos los meses se
comportan igual» · «y que cuando se corra vaya a buscar su parámetro su respectivo
mes». Cada supuesto conserva su valor ANUAL y puede tener, además, un valor
distinto en cualquier mes: `mensual = {supuesto: [12 valores]}`, donde `None` es
«usa el anual». Al recalcular, cada mes toma SU valor. Entran también las tarifas
del paquete (Food por día, Tours y Transfer por estadía, Sustainability por noche)
y el Beverage % de Food, que hasta hoy eran un solo número para todo el año.

* Un mes vacío es exactamente el anual: **guardar sin escribir meses no mueve un
  centavo** (lo cuida `test_supuestos_mensuales.py`).
* El motor es lineal en cada tarifa (`noches × pax × tarifa × factor`), así que el
  valor del mes se aplica como el cociente contra el anual del paquete: el mes
  queda igual que si la tarifa de ese mes fuera la del año.
* El Sustainability junta dos cosas: su tarifa del mes y el % que no paga del mes
  (`cobrado = 1 − % que no paga`), las dos contra el anual con que se armó la
  tarifa del motor.
* Beverage del mes = Food del mes × su % (antes del % que no consume, que después
  baja las cuatro líneas igual que siempre).

## El % que no consume, por línea (owner, 2026-12-15)

«Necesito saber por qué Tours no está creciendo» · «déjalo en 3 %». El % que no
consume era uno solo para Food, Beverage, Tours y Transporte: no se podía bajar el
de Tours sin regalar ingreso en las otras tres. Ahora cada línea puede tener el
suyo, por mes (`no_consume_tours_pct`, …). **Vacío = el % general de ese mes**, así
que una versión que no los use da exactamente lo mismo que antes.

## Tours vendidos en el hotel (owner, 2026-12-15)

«¿Cómo meterías ese % de ventas en el hotel?» · «15 % me parece un incremento
razonable». El motor solo calcula los tours del PAQUETE; en enero–abril de 2026
Tours cobró 17 % más que eso. `tours_hotel_pct` suma ese % sobre lo que el paquete
deja en el mes (ya sin los que no consumen). Va aparte de la tarifa para que el
precio del paquete siga siendo el del paquete. Solo por mes; vacío = 0 %.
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
    "mensual": {},                 # {supuesto: [12 × valor | None]}; None = el anual
}

#: Los supuestos que se pueden abrir por mes: (tipo, mínimo, máximo).
#: Los % van en porcentaje (7 = 7 %); las tarifas, en USD de rack.
MENSUALES: dict[str, tuple[str, float, float]] = {
    "no_consume_pct":   ("pct", 0, 99.99),
    "no_consume_food_pct":      ("pct", 0, 99.99),
    "no_consume_bev_pct":       ("pct", 0, 99.99),
    "no_consume_tours_pct":     ("pct", 0, 99.99),
    "no_consume_transport_pct": ("pct", 0, 99.99),
    "sust_no_paga_pct": ("pct", 0, 99.99),
    "retail_pct":       ("pct", 0, 99.99),
    "innoceana_pct":    ("pct", 0, 99.99),
    "bev_pct":          ("pct", 0, 300),
    "tours_hotel_pct":  ("pct", 0, 300),
    "food_rate":        ("usd", 0, 100000),
    "tours_rate":       ("usd", 0, 100000),
    "transport_rate":   ("usd", 0, 100000),
    "sust_rate":        ("usd", 0, 100000),
}
#: El % que no consume propio de una línea → la línea del RevenueResult que baja.
#: Solo por mes; vacío = el general de ese mes.
NO_CONSUME_LINEA = {"no_consume_food_pct": "food", "no_consume_bev_pct": "beverage",
                    "no_consume_tours_pct": "activities", "no_consume_transport_pct": "transport"}
#: Las tarifas del paquete por mes: supuesto → (clave en las tarifas del paquete,
#: línea del RevenueResult que mueve).
TARIFAS_MES = {"food_rate": ("food", "food"), "tours_rate": ("tours", "activities"),
               "transport_rate": ("transport", "transport"), "sust_rate": ("sust_rate", "sustainability")}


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


def _mensual(crudo) -> dict:
    """Limpia `mensual`: doce valores por supuesto, `None` = el anual. Un supuesto
    sin ningún mes escrito no se guarda (así el JSON dice solo lo que se cambió)."""
    if not crudo:
        return {}
    if not isinstance(crudo, dict):
        raise SupuestoInvalido("mensual: va un objeto {supuesto: [12 valores]}")
    out: dict = {}
    for k, vals in crudo.items():
        if k not in MENSUALES:
            raise SupuestoInvalido(f"mensual: «{k}» no es un supuesto que se abra por mes")
        if not isinstance(vals, (list, tuple)) or len(vals) != 12:
            raise SupuestoInvalido(f"mensual: «{k}» lleva 12 meses")
        _tipo, lo, hi = MENSUALES[k]
        limpio: list = []
        for i, v in enumerate(vals):
            if v is None or v == "":
                limpio.append(None)
                continue
            try:
                x = float(v)
            except (TypeError, ValueError):
                raise SupuestoInvalido(f"{k} mes {i + 1}: «{v}» no es un número")
            if not (lo <= x <= hi):
                raise SupuestoInvalido(f"{k} mes {i + 1}: {x} fuera de rango ({lo} a {hi})")
            limpio.append(x)
        if any(v is not None for v in limpio):
            out[k] = limpio
    return out


def validar(d: dict) -> dict:
    """Mezcla con los valores por defecto y valida. Porcentajes en % (7 = 7 %)."""
    out = dict(DEFECTO)
    out["mensual"] = {}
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
    out["mensual"] = _mensual((d or {}).get("mensual"))
    return out


def sust_no_paga_efectivo(sup: dict) -> float:
    """El % que no paga del año: el de la versión o, vacío, la semilla del hotel."""
    if sup.get("sust_no_paga_pct") is not None:
        return float(sup["sust_no_paga_pct"])
    from app.seed_data import semilla
    from app.engine.tarifas_del_paquete import SUST_NO_PAGA_DEFECTO
    v = ((semilla("driver_rates") or {}).get("tarifas") or {}).get("sust_non_pay")
    return float(SUST_NO_PAGA_DEFECTO if v is None else v)


def usa_tarifas_mensuales(sup: dict) -> bool:
    return any(k in (sup.get("mensual") or {}) for k in TARIFAS_MES)


def leer(sm) -> dict:
    """Los supuestos guardados de la versión, o los de siempre si no hay."""
    crudo = (getattr(sm, "supuestos_json", "") or "").strip() if sm is not None else ""
    if not crudo:
        return {**DEFECTO, "mensual": {}}
    try:
        return validar(json.loads(crudo))
    except (ValueError, SupuestoInvalido):
        # Un JSON roto no puede tirar el P&L: se cae a lo de siempre.
        return {**DEFECTO, "mensual": {}}


def _q(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def aplicar(resultados: dict, sup: dict, factor_sust: Decimal | None = None,
            ctx: dict | None = None) -> None:
    """Aplica los supuestos a los RevenueResult de los doce meses (los modifica).

    Cada mes toma SU valor de `sup["mensual"]`; si ese mes está vacío, el anual.

    `factor_sust` solo lo usa la SIMULACIÓN: el % que no paga ANUAL del
    Sustainability llega al motor por la tarifa del paquete, que se reescribe al
    recalcular; para mostrar el efecto antes de guardar se reescala la línea.

    `ctx` trae lo que hace falta para los meses distintos del anual:
    `np_anual` (% que no paga del año) y `racks` (tarifas anuales del paquete:
    food, tours, transport, sust_rate). Sin la tarifa anual, esa tarifa mensual no
    se aplica: la pantalla la muestra como no disponible en vez de inventar base.
    """
    ctx = ctx or {}
    mens = sup.get("mensual") or {}
    racks = ctx.get("racks") or {}
    np_a = Decimal(str(ctx.get("np_anual") if ctx.get("np_anual") is not None else 0))

    def mes(k: str, m: int):
        vals = mens.get(k)
        if not vals or not (1 <= m <= 12):
            return None
        v = vals[m - 1]
        return None if v is None else Decimal(str(v))

    for m, r in resultados.items():
        # 1 · Tarifas del paquete del mes (contra la anual del paquete).
        f_food = Decimal("1")
        for k, (clave, linea) in TARIFAS_MES.items():
            if linea == "sustainability":
                continue                      # va junto con el % que no paga
            v = mes(k, m)
            base = racks.get(clave)
            if v is None or not base:
                continue
            f = v / Decimal(str(base))
            if linea == "food":
                f_food = f
            setattr(r, linea, _q(getattr(r, linea) * f))
        # 2 · Beverage: % de Food del mes; si no hay, sigue al Food del mes.
        bm = mes("bev_pct", m)
        if bm is not None:
            r.beverage = _q(r.food * bm / Decimal("100"))
        elif f_food != 1:
            r.beverage = _q(r.beverage * f_food)
        # 3 · Sustainability: tarifa del mes y % que no paga del mes.
        fs = Decimal(str(factor_sust)) if factor_sust is not None else Decimal("1")
        sv, sb = mes("sust_rate", m), racks.get("sust_rate")
        if sv is not None and sb:
            fs *= sv / Decimal(str(sb))
        npm = mes("sust_no_paga_pct", m)
        if npm is not None and np_a < 100:
            fs *= (Decimal("1") - npm / Decimal("100")) / (Decimal("1") - np_a / Decimal("100"))
        if fs != 1:
            r.sustainability = _q(r.sustainability * fs)
        # 4 · % que no consume: el de la línea; si no hay, el del mes; si no, el anual.
        nc = mes("no_consume_pct", m)
        if nc is None:
            nc = Decimal(str(sup.get("no_consume_pct") or 0))
        for k, linea in NO_CONSUME_LINEA.items():
            propio = mes(k, m)
            p = nc if propio is None else propio
            if p:
                setattr(r, linea, _q(getattr(r, linea) * (Decimal("1") - p / Decimal("100"))))
        # 4b · Tours vendidos en el hotel: % sobre lo que deja el paquete ese mes.
        th = mes("tours_hotel_pct", m)
        if th:
            r.activities = _q(r.activities * (Decimal("1") + th / Decimal("100")))
        # 5 · Retail / Innoceana como % de Rooms (del mes o el anual).
        for linea in ("retail", "innoceana"):
            if sup.get(f"{linea}_modo") == "pct_rooms":
                pct = mes(f"{linea}_pct", m)
                if pct is None:
                    pct = Decimal(str(sup.get(f"{linea}_pct") or 0))
                setattr(r, linea, _q(r.rooms * pct / Decimal("100")))


def perillas_por_mes(sup: dict, motor: dict, ctx: dict, noches: float) -> dict[str, list[float]]:
    """Lo que el motor usa en CADA mes, con los nombres de las perillas del checkbook.

    Owner, 2026-12-15, sobre el Master File: el libro reconstruye el ingreso con
    fórmulas y solo recibía las perillas anuales de la calculadora del checkbook. En una
    versión por drivers esas no son las que corren: desde que los supuestos van por mes,
    las hojas R1–R8 dejaron de cuadrar. Esto entrega los de verdad, mes a mes.

    `motor`: {"food", "tours", "transport", "sust_rate"} por pax-noche y "bev" (% de
    Food), tal como están en `package_configs`. `noches`: noches por estadía, para
    devolver Tours y Transporte por estadía, que es como los muestra el libro.

    ⚠️ El libro tiene UN solo «% que no consume» para las cuatro líneas. Si una línea
    tiene el suyo, la diferencia va en su tarifa: `tarifa × (1 − propio) ÷ (1 − general)`.
    Así el libro sigue cuadrando al centavo, y el % propio va aparte, con su nombre.
    Lo mismo con los tours vendidos en el hotel: van dentro de la tarifa de Tours.
    """
    mens, racks = sup.get("mensual") or {}, (ctx or {}).get("racks") or {}
    np_a = float((ctx or {}).get("np_anual") or 0)

    def mes(k: str, i: int):
        vals = mens.get(k)
        return None if not vals or vals[i] is None else float(vals[i])

    def tarifa(k: str, i: int) -> float:
        clave = TARIFAS_MES[k][0]
        v, base = mes(k, i), racks.get(clave)
        return float(motor.get(clave) or 0) * (v / float(base) if v is not None and base else 1)

    def pct(k: str, i: int, anual) -> float:
        v = mes(k, i)
        return float(anual or 0) if v is None else v

    # La tarifa del fee en el motor ya trae descontado el % que no paga del año.
    cobrado = 1 - np_a / 100
    out: dict[str, list[float]] = {k: [] for k in (
        "food", "tours", "transport", "bev_ratio", "no_consume_pct", "sust_rate",
        "sust_non_pay", "retail_pct", "innoceana_pct", *(k for k in (*NO_CONSUME_LINEA, "tours_hotel_pct") if k in mens))}
    for i in range(12):
        nc = pct("no_consume_pct", i, sup.get("no_consume_pct"))
        propio = {k: pct(k, i, nc) for k in NO_CONSUME_LINEA}
        # 1 exacto cuando la línea usa el general: no se mete ni un decimal de ruido.
        f = {k: 1 if v == nc else (1 - v / 100) / (1 - nc / 100) for k, v in propio.items()}
        out["food"].append(tarifa("food_rate", i) * f["no_consume_food_pct"])
        hotel = pct("tours_hotel_pct", i, 0)
        out["tours"].append(tarifa("tours_rate", i) * noches * f["no_consume_tours_pct"] * (1 + hotel / 100))
        if "tours_hotel_pct" in mens:
            out["tours_hotel_pct"].append(hotel)
        out["transport"].append(tarifa("transport_rate", i) * noches * f["no_consume_transport_pct"])
        # El libro saca Beverage del Food ya ajustado: se le quita ese ajuste.
        out["bev_ratio"].append(pct("bev_pct", i, motor.get("bev"))
                                * f["no_consume_bev_pct"] / f["no_consume_food_pct"])
        out["no_consume_pct"].append(nc)
        for k in NO_CONSUME_LINEA:
            if k in mens:
                out[k].append(propio[k])
        out["sust_rate"].append(tarifa("sust_rate", i) / cobrado if cobrado else 0.0)
        out["sust_non_pay"].append(pct("sust_no_paga_pct", i, np_a))
        out["retail_pct"].append(pct("retail_pct", i, sup.get("retail_pct")))
        out["innoceana_pct"].append(pct("innoceana_pct", i, sup.get("innoceana_pct")))
    return out


def lineas_calculadas(sup: dict) -> set[str]:
    """Las líneas «manuales» que con estos supuestos pasan a calcularse."""
    return {ln.upper() for ln in ("retail", "innoceana") if sup.get(f"{ln}_modo") == "pct_rooms"}
