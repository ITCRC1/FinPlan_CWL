# -*- coding: utf-8 -*-
"""Las dos unidades de negocio de una versión: HOTEL y VILLAS.

Owner, 2026-12-15: «unidades de negocio, hotel con todo por un lado y Villas por
otro lado, sacando lo que corresponde… cuando yo me meta al checkbook de cada uno
solo veo los datos de esa unidad».

## La regla

    Consolidado = Hotel + Villas, línea por línea y al centavo.

El Consolidado es el P&L de siempre y no se toca. Villas se calcula con lo suyo, y
**Hotel es la resta**. Sacar las dos por su lado obligaría a cuadrarlas después;
siendo una el residuo de la otra no hay nada que cuadrar ni plata que se pierda.

## Qué es de Villas

  · **Ingreso**: lo que el hotel deja de vender si sus categorías tienen 0 noches.
    Sale del MISMO motor corrido con y sin ellas, así que trae también lo que
    consumen sus huéspedes: comida, bebida, tours, traslado, sustainability.
  · **Costo de ventas con driver**: la parte que sigue a ese ingreso, a esos
    huéspedes o a esas noches. Un costo MANUAL no dice de quién es: es del Hotel.
  · **Planilla y OPEX**: los de su departamento (0115), con lo que ese departamento
    recibió por reparto (comida de su personal, lavandería).
  · **Management fee y reserva de capital**: el mismo % sobre su ingreso. El mínimo
    del fee es del Hotel.
  · **Renta, seguro, intereses, depreciación y overhead**: del Hotel.

⚠️ O sea que Villas es una CONTRIBUCIÓN: no carga cocina, administración,
mantenimiento ni energía. La pantalla lo dice.

## El impuesto

El ejercicio se liquida entero (una sola empresa), así que cada unidad lleva la
tasa sobre SU EBT. Una unidad en pérdida muestra el impuesto negativo: es lo que le
ahorra a la otra. Si el consolidado no paga, ninguna paga.
"""
from __future__ import annotations

from dataclasses import replace
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import select

from app.engine import pl_engine
from app.engine.cost_calculator import calculate_cost_amount
from app.models.cost_entry import CostEntry
from app.models.department_catalog import DepartmentCatalog
from app.models.room_type_config import RoomTypeConfig, aplica_en

ZERO = Decimal("0")
HOTEL = "hotel"
VILLAS = "villas"
UNIDADES = (HOTEL, VILLAS)

#: Los sets de producto que forman la unidad Villas. Residencias (0116) todavía no
#: opera; el día que abra se decide si es parte de esta o una tercera.
DEPTOS_VILLAS = frozenset({"0115"})

#: Drivers que siguen al huésped o a su ingreso. KILOS y FTE no: lo que se mueve con
#: la gente del hotel le llega a Villas por reparto, no por acá.
_DRIVERS_DEL_HUESPED = {"REVENUE_LINE", "OCC_ROOMS", "GUESTS", "AVAIL_ROOMS"}

LINEAS = ("rooms", "food", "beverage", "activities", "transport", "sustainability",
          "spa", "wellness", "retail", "fnb_misc", "innoceana", "laundry",
          "club", "club_actividad", "club_visitantes")


def separable(scenario) -> bool:
    """¿Se puede saber qué es de cada unidad?

    Solo si el P&L sale de los checkbooks Y el ingreso de los drivers. Un histórico
    trae un monto por cuenta, y un ingreso digitado un monto por línea: ahí la parte
    de Villas habría que inventarla.
    """
    return (scenario.type != "ACTUAL"
            and getattr(scenario, "source_mode", "imported") == "checkbook"
            and getattr(scenario, "revenue_source", "drivers") != "checkbook"
            # Los meses cerrados de un forecast rodante salen del ACTUAL.
            and not (scenario.type == "FORECAST" and (scenario.actuals_through or 0) >= 1))


async def hay_villas(session, scenario) -> bool:
    """¿Existían las Villas ese año? Antes de abrir, el hotel entero ES la unidad
    Hotel — por eso el 2026 se puede comparar contra el Hotel 2027 sin separar nada."""
    return (await session.execute(select(RoomTypeConfig.id).where(
        RoomTypeConfig.hotel_id == scenario.hotel_id,
        RoomTypeConfig.dept_code.in_(DEPTOS_VILLAS),
        aplica_en(scenario.year)).limit(1))).first() is not None


async def tipos_de_villas(session, hotel_id: str) -> set[str]:
    return {i for (i,) in (await session.execute(select(RoomTypeConfig.id).where(
        RoomTypeConfig.hotel_id == hotel_id,
        RoomTypeConfig.dept_code.in_(DEPTOS_VILLAS)))).all()}


async def ingresos(session, scenario):
    """(todo, hotel): los doce `RevenueResult` con y sin las categorías de Villas."""
    from app.engine.recalculate import load_revenue_results
    todo = await load_revenue_results(session, scenario)
    tipos = await tipos_de_villas(session, scenario.hotel_id)
    sin = await load_revenue_results(session, scenario, sin_tipos=tipos) if tipos else todo
    return todo, sin


def ingreso_de_villas(todo, sin) -> dict[str, Decimal]:
    return {c: (getattr(todo, c, ZERO) or ZERO) - (getattr(sin, c, ZERO) or ZERO)
            for c in LINEAS}


def costo_de_villas(e: CostEntry, month: int, todo, sin) -> Decimal:
    """La parte de Villas en un costo de ventas.

    Se prorratea lo GUARDADO, no se recalcula: si el costo quedó de un recálculo
    anterior, las dos unidades tienen que seguir sumando lo que muestra el P&L.
    """
    monto = e.get_month(month) or ZERO
    if not monto or e.calc_mode != "DRIVER" or (e.driver_type or "").upper() not in _DRIVERS_DEL_HUESPED:
        return ZERO

    def calc(r):
        return calculate_cost_amount(e, month, r, rooms_occupied=r.rooms_occupied,
                                     guests=r.guests, rooms_available=r.rooms_available)
    con = calc(todo)
    if not con:
        return ZERO
    return (monto * (con - calc(sin)) / con).quantize(Decimal("0.0001"), ROUND_HALF_UP)


async def pl_del_ano(session, scenario, unidad: str) -> list[dict]:
    """Los doce meses de una unidad: [{month, lines, kpis}], misma forma que el P&L."""
    from app.engine import recalculate as R
    from app.engine import kpis as kpis_engine

    todo, sin = await ingresos(session, scenario)
    consolidado = {m: await R.compute_pl_month(session, scenario, m, todo)
                   for m in range(1, 13)}
    mapeos = await R.load_active_account_mappings(session)
    reporte = await R.load_report_line_config(session)
    costos = (await session.execute(select(CostEntry).where(
        CostEntry.scenario_id == scenario.id))).scalars().all()

    villas: dict[int, list] = {}
    for m in range(1, 13):
        filas = await R.checkbook_account_rows_for_month(
            session, scenario.id, m, solo=DEPTOS_VILLAS)
        for e in costos:
            if (e.dept_code or "").strip() in DEPTOS_VILLAS:
                continue                       # ya vino entero arriba
            monto = costo_de_villas(e, m, todo[m], sin[m])
            if monto:
                filas.append({"account_code": e.account_code, "amount": monto,
                              "dept_code": pl_engine.consolidate_dept(e.dept_code)})
        man = await R.manual_for(session, scenario.id, m)
        propio = pl_engine.ManualInputs(
            mgmt_fee_pct_3=man.mgmt_fee_pct_3, mgmt_fee_pct_5=man.mgmt_fee_pct_5,
            capital_reserve_pct=man.capital_reserve_pct)
        lineas = pl_engine.calculate_budget_pl_from_mapping(
            filas, mapeos, reporte, revenue_by_line=ingreso_de_villas(todo[m], sin[m]),
            manual=propio, income_tax=ZERO)
        renta = pl_engine.get_line(consolidado[m], "INCOME_TAXES")
        ebt = pl_engine.get_line(consolidado[m], "EBT")
        if renta and ebt:
            # La tasa efectiva del mes, no la nominal: así «si el año no paga,
            # ninguna paga» sale solo.
            R._poner_renta(lineas, (pl_engine.get_line(lineas, "EBT") * renta / ebt)
                           .quantize(Decimal("0.0001"), ROUND_HALF_UP))
        villas[m] = pl_engine.canonicalize_pl_lines(pl_engine.add_pl_aliases(lineas))

    meses = []
    for m in range(1, 13):
        de_villas = {ln.line_code: ln.amount_usd for ln in villas[m]}
        if unidad == VILLAS:
            lineas = [replace(ln, amount_usd=de_villas.get(ln.line_code, ZERO))
                      for ln in consolidado[m]]
        else:
            lineas = [replace(ln, amount_usd=(ln.amount_usd or ZERO)
                              - de_villas.get(ln.line_code, ZERO))
                      for ln in consolidado[m]]
        meses.append({"month": m, "lines": lineas, "kpis": kpis_engine.kpis_de_habitaciones(
            **noches(todo[m], sin[m], unidad),
            ingreso_total=float(pl_engine.get_line(lineas, "TOTAL_REVENUES")),
            adr_guardado=0, occupancy_guardada=0)})
    return meses


def noches(todo, sin, unidad: str) -> dict:
    """Noches, huéspedes e ingreso de habitaciones de la unidad en el mes."""
    def v(c):
        t, s = getattr(todo, c) or 0, getattr(sin, c) or 0
        return s if unidad == HOTEL else t - s
    return {"rooms_available": v("rooms_available"), "rooms_occupied": v("rooms_occupied"),
            "guests": v("guests"), "ingreso_habitaciones": v("rooms")}


async def detalle(session, scenario, unidad: str) -> dict:
    """Ingreso y costo de ventas de la unidad, mes a mes: lo que esos dos checkbooks
    muestran cuando se mira una sola unidad."""
    todo, sin = await ingresos(session, scenario)
    hotel = unidad == HOTEL
    lineas = []
    for c in LINEAS:
        meses = []
        for m in range(1, 13):
            t = getattr(todo[m], c, ZERO) or ZERO
            s = getattr(sin[m], c, ZERO) or ZERO
            meses.append(float(s if hotel else t - s))
        if any(meses):
            lineas.append({"linea": c, "meses": meses})

    nombres = {d.dept_code: (d.name_en or d.dept_name) for d in (await session.execute(
        select(DepartmentCatalog))).scalars().all()}
    costos = []
    for e in (await session.execute(select(CostEntry).where(
            CostEntry.scenario_id == scenario.id)
            .order_by(CostEntry.dept_code, CostEntry.account_code))).scalars():
        propio = (e.dept_code or "").strip() in DEPTOS_VILLAS
        meses = []
        for m in range(1, 13):
            monto = e.get_month(m) or ZERO
            v = monto if propio else costo_de_villas(e, m, todo[m], sin[m])
            meses.append(float(monto - v if hotel else v))
        if any(abs(x) > 0.004 for x in meses):
            costos.append({"dept_code": e.dept_code, "dept_name": nombres.get(e.dept_code, ""),
                           "account_code": e.account_code, "account_name": e.account_name,
                           "modo": e.calc_mode, "meses": meses})
    return {"noches": [{k: float(x) for k, x in noches(todo[m], sin[m], unidad).items()}
                       for m in range(1, 13)],
            "ingreso": lineas, "costos": costos}
