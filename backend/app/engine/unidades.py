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
  · **Costo de ventas, planilla y OPEX**: los de su departamento (0115), con lo que
    ese departamento recibió por reparto (comida de su personal, lavandería).
  · **Management fee y reserva de capital**: el mismo % sobre su ingreso. El mínimo
    del fee es del Hotel.
  · **Renta, intereses, depreciación y overhead**: del Hotel.
  · **Lo demás que usa del Hotel** —comida, tours, transporte, servicios compartidos,
    seguro—: lo que diga el tablero (`engine/reparto_villas.py`), que nace apagado.
    Pasa en líneas totales después de un GOP «antes» y no toca lo de arriba. Apagado,
    Villas es una CONTRIBUCIÓN: su ingreso entero menos lo suyo.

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
from app.engine import reparto_villas as RV
from app.models.cost_entry import CostEntry
from app.models.department_catalog import DepartmentCatalog
from app.models.room_type_config import RoomTypeConfig, aplica_en
from app.models.villas_allocation_config import VillasAllocationConfig

ZERO = Decimal("0")
HOTEL = "hotel"
VILLAS = "villas"
UNIDADES = (HOTEL, VILLAS)

#: Los sets de producto que forman la unidad Villas. Residencias (0116) todavía no
#: opera; el día que abra se decide si es parte de esta o una tercera.
DEPTOS_VILLAS = frozenset({"0115"})

LINEAS = ("rooms", "food", "beverage", "activities", "transport", "sustainability",
          "spa", "wellness", "retail", "fnb_misc", "innoceana", "laundry",
          "club", "club_actividad", "club_visitantes", "misc_other")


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


async def reglas_de_reparto(session, scenario_id: str):
    return RV.reglas((await session.execute(select(VillasAllocationConfig).where(
        VillasAllocationConfig.scenario_id == scenario_id))).scalars().all())


def bruto(lineas, concepto: RV.Concepto) -> Decimal:
    """El pote del mes: lo que el consolidado muestra en esas líneas."""
    return sum((pl_engine.get_line(lineas, c) for c in concepto.lineas), ZERO)


def ingreso_y_utilidad(lineas, concepto: RV.Concepto) -> tuple[Decimal, Decimal]:
    """Lo que el departamento vendió y lo que le quedó en el mes."""
    return (sum((pl_engine.get_line(lineas, c) or ZERO for c in concepto.ingreso), ZERO),
            pl_engine.get_line(lineas, concepto.utilidad) or ZERO)


def clave_de_cuenta(dept: str, cuenta: str) -> str:
    return f"{dept}|{cuenta}"


async def cuentas_por_concepto(session, scenario) -> dict[str, dict[str, list[Decimal]]]:
    """{concepto: {"0182|6000": [doce montos]}} — de qué está hecha cada línea.

    Son las MISMAS filas y el mismo mapeo que arman el P&L, pero con el departamento
    de origen y no el padre: Seguridad y Contabilidad caen las dos en Administración,
    y lo que se quiere es poder sacar una y dejar la otra."""
    from app.engine import recalculate as R
    de_linea = {ln: c.codigo for c in RV.CONCEPTOS for ln in c.lineas}
    deptos = frozenset((await session.execute(
        select(DepartmentCatalog.dept_code))).scalars().all())
    resolver = pl_engine.construir_resolvedor(await R.load_active_account_mappings(session))
    out: dict[str, dict[str, list[Decimal]]] = {}
    for m in range(1, 13):
        for f in await R.checkbook_account_rows_for_month(
                session, scenario.id, m, respetar=deptos):
            regla, _ = resolver(pl_engine.consolidate_dept(f["dept_code"]), f["account_code"])
            concepto = de_linea.get((regla or {}).get("report_line_code") or "")
            if not concepto:
                continue
            serie = out.setdefault(concepto, {}).setdefault(
                clave_de_cuenta(f["dept_code"], f["account_code"]), [ZERO] * 12)
            signo = -1 if regla.get("rollup_operator") == "SUBTRACT" else 1
            serie[m - 1] += signo * (f["amount"] or ZERO)
    return out


async def _partes(session, scenario):
    """(todo, sin, consolidado, villas, repartido) de los doce meses.

    `repartido[m]` = (operados, servicios, seguro) que Villas le paga al Hotel."""
    from app.engine import recalculate as R

    todo, sin = await ingresos(session, scenario)
    consolidado = {m: await R.compute_pl_month(session, scenario, m, todo)
                   for m in range(1, 13)}
    mapeos = await R.load_active_account_mappings(session)
    reporte = await R.load_report_line_config(session)

    reglas = await reglas_de_reparto(session, scenario.id)
    repartido: dict[int, tuple[Decimal, Decimal, Decimal]] = {}
    # Abrir por cuenta cuesta otra vuelta a la base: solo si alguien sacó alguna.
    cuentas = (await cuentas_por_concepto(session, scenario)
               if any(r.activo and r.excluidas for r in reglas) else {})

    def pote(r: RV.Regla, m: int) -> Decimal:
        abiertas = cuentas.get(r.concepto.codigo, {})
        return bruto(consolidado[m], r.concepto) - sum(
            (abiertas[k][m - 1] for k in r.excluidas if k in abiertas), ZERO)

    villas: dict[int, list] = {}
    for m in range(1, 13):
        filas = await R.checkbook_account_rows_for_month(
            session, scenario.id, m, solo=DEPTOS_VILLAS)
        man = await R.manual_for(session, scenario.id, m)
        propio = pl_engine.ManualInputs(
            mgmt_fee_pct_3=man.mgmt_fee_pct_3, mgmt_fee_pct_5=man.mgmt_fee_pct_5,
            capital_reserve_pct=man.capital_reserve_pct)
        lineas = pl_engine.calculate_budget_pl_from_mapping(
            filas, mapeos, reporte, revenue_by_line=ingreso_de_villas(todo[m], sin[m]),
            manual=propio, income_tax=ZERO)
        cargos = [ZERO, ZERO, ZERO]
        for r in reglas:
            c = r.concepto
            if c.por_margen:
                cargos[0] += RV.cargo_por_margen(
                    r, *ingreso_y_utilidad(consolidado[m], c), ingreso_y_utilidad(lineas, c)[0])
            else:
                cargos[2 if c.bajo_gop else 1] += RV.cargo(r, pote(r, m), todo[m], sin[m])
        repartido[m] = tuple(cargos)
        RV.aplicar(lineas, *repartido[m])
        renta = pl_engine.get_line(consolidado[m], "INCOME_TAXES")
        ebt = pl_engine.get_line(consolidado[m], "EBT")
        if renta and ebt:
            # La tasa efectiva del mes, no la nominal: así «si el año no paga,
            # ninguna paga» sale solo.
            R._poner_renta(lineas, (pl_engine.get_line(lineas, "EBT") * renta / ebt)
                           .quantize(Decimal("0.0001"), ROUND_HALF_UP))
        villas[m] = pl_engine.canonicalize_pl_lines(pl_engine.add_pl_aliases(lineas))

    return todo, sin, consolidado, villas, repartido


async def pl_del_ano(session, scenario, unidad: str) -> list[dict]:
    """Los doce meses de una unidad: [{month, lines, kpis}], misma forma que el P&L."""
    from app.engine import kpis as kpis_engine

    todo, sin, consolidado, villas, repartido = await _partes(session, scenario)
    signo = 1 if unidad == VILLAS else -1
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
        lineas = RV.con_lineas(lineas, *(signo * x for x in repartido[m]))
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
        if propio == hotel:
            continue
        meses = [float(e.get_month(m) or ZERO) for m in range(1, 13)]
        if any(abs(x) > 0.004 for x in meses):
            costos.append({"dept_code": e.dept_code, "dept_name": nombres.get(e.dept_code, ""),
                           "account_code": e.account_code, "account_name": e.account_name,
                           "modo": e.calc_mode, "meses": meses})
    return {"noches": [{k: float(x) for k, x in noches(todo[m], sin[m], unidad).items()}
                       for m in range(1, 13)],
            "ingreso": lineas, "costos": costos}


async def tablero(session, scenario) -> dict:
    """Todo lo que el tablero necesita para recalcular en pantalla mientras se edita:
    el pote de cada concepto y los dos % de noches, mes a mes."""
    todo, sin, consolidado, villas, repartido = await _partes(session, scenario)
    reglas = await reglas_de_reparto(session, scenario.id)
    cuentas = await cuentas_por_concepto(session, scenario)
    MM = range(1, 13)
    gop = lambda d, m: pl_engine.get_line(d[m], "TOTAL_GOP")
    return {
        "pct_noches": {b: [float(RV.porcentaje(b, todo[m], sin[m])) for m in MM]
                       for b in (RV.OCC, RV.AVAIL)},
        "gop_consolidado": float(sum((gop(consolidado, m) for m in MM), ZERO)),
        #: El de ANTES del reparto: el guardado ya está restado en las líneas.
        "gop_villas_antes": float(sum((gop(villas, m) + repartido[m][0] + repartido[m][1]
                                        for m in MM), ZERO)),
        "filas": [{
            "concepto": r.concepto.codigo, "bajo_gop": r.concepto.bajo_gop,
            "tiene_pote": bool(r.concepto.lineas),
            "base": r.base, "base_propuesta": r.concepto.base,
            "pct": float(r.pct), "monto_anual": float(r.monto_anual), "active": r.activo,
            "bruto": [float(bruto(consolidado[m], r.concepto)) for m in MM],
            # Los operados: [ingreso, utilidad] del hotel entero y el ingreso de Villas.
            "margen": {
                "todo": [[float(x) for x in ingreso_y_utilidad(consolidado[m], r.concepto)] for m in MM],
                "villas": [float(ingreso_y_utilidad(villas[m], r.concepto)[0]) for m in MM],
            } if r.concepto.por_margen else None,
            "cuentas": [{
                "clave": k, "dept_code": k.split("|")[0], "account_code": k.split("|")[1],
                "aplica": k not in r.excluidas, "meses": [float(x) for x in meses],
            } for k, meses in sorted(cuentas.get(r.concepto.codigo, {}).items())
                if any(abs(x) > Decimal("0.004") for x in meses)],
        } for r in reglas],
    }
