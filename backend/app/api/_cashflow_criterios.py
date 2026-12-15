"""Carga de los criterios del Cash Flow desde la base — el punto ÚNICO donde las
dos pantallas resuelven con qué números calculan.

Antes cada API armaba su propio diccionario: el indirecto mezclaba
`WC_MODEL_DEFAULTS` con lo guardado (en tres lugares distintos de `pl_api`), y el
directo heredaba a mano cinco claves bajo una condición frágil. Acá se resuelve
una sola vez y los dos motores reciben la misma resolución.

También vive acá la REGLA DE ESCENARIO VECINO. Los dos métodos cruzan el año
—los depósitos de estadías de enero entran en octubre del año anterior— y cada
uno elegía el escenario vecino con una regla distinta: el indirecto prefería el
FORECAST del año anterior y el BUDGET del siguiente; el directo prefería el
mismo tipo y la misma versión. Para un Budget 2027 eso podía significar que uno
mirara el Forecast 2026 y el otro el Budget 2026 — distinto revenue, distintos
depósitos, y ninguna pantalla lo decía.
"""
from __future__ import annotations

from sqlalchemy import select

from app.engine import cashflow_criterios as crit
from app.engine import unidades as U
from app.models.cashflow_directo_config import CashFlowDirectoConfig
from app.models.cashflow_params import CashFlowParams
from app.models.cashflow_wc_params import CashFlowWCParams
from app.models.payroll_concept_entry import PayrollConceptEntry
from app.models.pl_manual_input import PLManualInput
from app.models.scenario import Scenario

# Tipo de escenario preferido para cada lado del cruce de año. Para el año que
# pasó, el forecast es la mejor foto de lo que realmente ocurrió; para el que
# viene, el presupuesto es lo único que hay.
PREFERENCIA_VECINO = {-1: "FORECAST", 1: "BUDGET"}


async def working_del_anio(session, scenario):
    """Para una versión de BUDGET que no es «Working» (Draft1, Draft3, Final…):
    el Working del mismo hotel y año. Owner, 14-dic-2026: «el cash flow debe poder
    correr cualquier versión con los mismos criterios, solo cambian los montos;
    todas arrancan con la misma caja (el cierre del Forecast 2026)». Los criterios
    de capital de trabajo y la caja inicial salen del Working; el P&L, de la
    versión. None si la versión es el Working o no es un Budget."""
    if (getattr(scenario, "type", "") or "").upper() != "BUDGET":
        return None
    if (getattr(scenario, "version", "") or "").strip().lower() == "working":
        return None
    cands = (await session.execute(select(Scenario).where(
        Scenario.hotel_id == scenario.hotel_id, Scenario.year == scenario.year,
        Scenario.type == scenario.type))).scalars().all()
    for c in sorted(cands, key=lambda x: str(x.id)):
        if c.id != scenario.id and (c.version or "").strip().lower() == "working":
            return c
    return None


async def _budget_working(session, hotel_id, anio):
    cands = (await session.execute(select(Scenario).where(
        Scenario.hotel_id == hotel_id, Scenario.year == anio,
        Scenario.type == "BUDGET"))).scalars().all()
    for c in sorted(cands, key=lambda x: str(x.id)):
        if (c.version or "").strip().lower() == "working":
            return c
    return None


async def fuente_criterios(session, scenario):
    """De qué escenario salen los CRITERIOS de capital de trabajo (no la caja inicial).

    · Budget que no es Working → el Working del año (owner, 14-dic-2026).
    · Forecast (cualquier versión: los CF mensuales de dic-2026 y ene…dic-2027) →
      el Budget Working del mismo año; si no hay, el del año siguiente. Owner,
      14-dic-2026: «cuando lleguemos a enero 2027 deben haber versiones de Forecast
      2027 CF, de enero a diciembre» con los mismos criterios. Antes cada foto
      mensual nacía con los criterios del forecast del que se copiaba y el
      Forecast December 2026 salió con la matriz genérica (caja dic 748k vs 287k).
    None = el escenario usa los suyos."""
    tipo = (getattr(scenario, "type", "") or "").upper()
    if tipo == "BUDGET":
        return await working_del_anio(session, scenario)
    if tipo == "FORECAST":
        for anio in (scenario.year, (scenario.year or 0) + 1):
            w = await _budget_working(session, scenario.hotel_id, anio)
            if w is not None and w.id != scenario.id:
                return w
    return None


async def escenario_vecino(session, scenario, delta: int):
    """Escenario del año ±1 del mismo hotel. REGLA ÚNICA para los dos métodos."""
    objetivo = (scenario.year or 0) + delta
    if not objetivo:
        return None
    # El año ANTERIOR es el escenario al que está anclada la caja inicial, si lo
    # hay. Owner, 2026-12-12: la caja de 2027 se ancló a «Forecast November CF»
    # pero la ventana leía el forecast «Current» (enllavado, nov–dic en cero):
    # enero pagaba proveedores de un diciembre sin gastos (+$227k de A/P que no
    # existe). La caja inicial y el cruce de año tienen que salir del MISMO lugar.
    if delta == -1:
        base = await working_del_anio(session, scenario) or scenario
        ancla = (await session.execute(select(CashFlowParams.anchor_scenario_id).where(
            CashFlowParams.scenario_id == base.id))).scalar_one_or_none()
        if ancla:
            fuente = await session.get(Scenario, ancla)
            if fuente is not None and fuente.year == objetivo and fuente.hotel_id == scenario.hotel_id:
                return fuente
    cands = (await session.execute(select(Scenario).where(
        Scenario.hotel_id == scenario.hotel_id,
        Scenario.year == objetivo))).scalars().all()
    if not cands:
        return None
    prefer = PREFERENCIA_VECINO.get(delta, scenario.type)
    # Orden de preferencia: el tipo que corresponde, después el forecast vigente,
    # después la versión «Working» —que es la viva, la que el owner edita— y por
    # último el id, para que el desempate sea DETERMINISTA. Sin ese último
    # criterio dos deploys podían elegir escenarios distintos, porque la consulta
    # no trae orden garantizado.
    def _rango(c):
        return (c.type == prefer,
                bool(getattr(c, "is_current_forecast", False)),
                (c.version or "").strip().lower() == "working")
    cands.sort(key=lambda c: (_rango(c), c.id), reverse=True)
    return cands[0]


# ── El cash flow SIN Villas (owner, 2026-12-15) ───────────────────────────────
# «No es que voy a hacer un cash flow para cada uno»: es el mismo flujo, corrido
# como si las Villas no estuvieran. Por eso se corre el modelo ENTERO con el P&L y
# la planilla del Hotel y no se resta una parte: el IVA y los depósitos dependen de
# lo que vende y compra quien queda. Todo lo que sigue recibe `sin_villas`.

async def lineas_del_ano(session, scn, sin_villas: bool = False) -> list[tuple[int, list]]:
    """[(mes, líneas del P&L)]. Sin Villas = la unidad Hotel del P&L, una vez por pedido."""
    from app.engine import recalculate as recalc
    if not sin_villas:
        return [(m, await recalc.compute_pl_month(session, scn, m)) for m in range(1, 13)]
    from app.api.unidades_api import pl_de_la_unidad
    cache = session.info.setdefault("pl_sin_villas", {})
    if scn.id not in cache:
        cache[scn.id] = await pl_de_la_unidad(session, scn, U.HOTEL)
    return [(m["month"], m["lines"]) for m in cache[scn.id]]


def es_de_villas(dept_code) -> bool:
    return (dept_code or "").strip() in U.DEPTOS_VILLAS


async def se_abre_por_unidad(session, scn) -> bool:
    """¿Se puede sacar Villas de este escenario? Un año sin Villas también: no hay qué sacar."""
    return U.separable(scn) or not await U.hay_villas(session, scn)


async def hay_que_sacar_villas(session, scn, pedido: bool) -> bool:
    """En un año sin Villas el botón no mueve nada, ni siquiera los depósitos que el
    modelo adelanta de las estadías del año siguiente: si no, 2026 cerraría con una
    caja y 2027 abriría con otra."""
    return bool(pedido) and await U.hay_villas(session, scn)


def con_la_proporcion(vecino, con, sin):
    """Un año que no se puede abrir (Budget 2028 importado) pierde la MISMA proporción
    que pierde este año en ese mes. `con`/`sin` = la serie de este año con y sin Villas."""
    if not vecino:
        return vecino
    return [float(v or 0) * (float(s or 0) / float(c) if c else 1.0)
            for v, c, s in zip(vecino, con or [0.0] * 12, sin or con or [0.0] * 12)]


# Cuentas que son honorarios cobrados al cierre y se pagan el MES SIGUIENTE al
# 100% (owner, 13-dic-2026): el fee del procesador de planilla (Administración).
CUENTAS_FEE_MES_SIGUIENTE = ("7465",)   # Payroll Processing


async def cuentas_por_mes(session, scn, cuentas=CUENTAS_FEE_MES_SIGUIENTE) -> list[float]:
    """Suma por mes de las cuentas dadas (todos los deptos), por el MISMO camino
    que el P&L: lo importado del mayor o, si el escenario se construye en la
    app, el checkbook."""
    from app.engine import recalculate as recalc
    out = [0.0] * 12
    for m in range(1, 13):
        filas = []
        if (getattr(scn, "source_mode", "imported") or "imported") != "checkbook":
            filas = [f for f in await recalc.actual_rows_for_month(session, scn.id, m) if f.get("amount")]
        if not filas:
            filas = await recalc.checkbook_account_rows_for_month(session, scn.id, m)
        for f in filas:
            if str(f.get("account_code") or "") in cuentas:
                out[m - 1] += float(f.get("amount") or 0)
    return out


async def fee_series(session, scn, sin_villas: bool = False) -> list[float] | None:
    """Honorarios que se pagan el mes siguiente: management fee + royalties (del
    P&L) + payroll processing (cuenta 7465)."""
    out = await cuentas_por_mes(session, scn)
    for m, lineas in await lineas_del_ano(session, scn, sin_villas):
        for ln in lineas:
            if ln.line_code in ("MGMT_FEE_3", "MGMT_FEE_5_ROYALTIES"):
                out[m - 1] += float(ln.amount_usd or 0)
    return out if any(abs(v) > 0.005 for v in out) else None


async def vacaciones_series(session, scn, sin_villas: bool = False) -> list[float] | None:
    """Valor de 1 día de vacaciones por mes: salario cotizable (BASE de la
    planilla) ÷ 30, sumado de todas las personas. No toca la planilla ni el P&L."""
    if scn is None:
        return None
    from app.engine.payroll_calculator import calc_base
    filas = (await session.execute(select(PayrollConceptEntry).where(
        PayrollConceptEntry.scenario_id == scn.id))).scalars().all()
    out = [0.0] * 12
    for f in filas:
        if 1 <= (f.month or 0) <= 12 and not (sin_villas and es_de_villas(f.dept_code)):
            out[f.month - 1] += float(calc_base(f)) / 30.0
    out = [round(v, 2) for v in out]
    return out if any(abs(v) > 0.005 for v in out) else None


async def vacaciones_extras(session, scenario, sin_villas: bool = False) -> dict:
    """Claves de vacaciones para el motor: serie del año y de los vecinos."""
    out: dict = {}
    vs = await vacaciones_series(session, scenario, sin_villas)
    if vs is None:
        return out
    out["vac_series"] = vs
    for k, d in (("vac_prior", -1), ("vac_next", +1)):
        vec = await escenario_vecino(session, scenario, d)
        if vec is not None:
            out[k] = await vacaciones_series(session, vec, sin_villas) or [0.0] * 12
    return out


async def honorarios_por_mes(session, scenario_id: str, ml: dict, scn_obj=None) -> dict:
    """Management fee y royalties por mes: % del revenue, piso mensual y el monto
    que trae el P&L (la verdad). Para la pestaña de Management Fees."""
    filas = {f.month: f for f in (await session.execute(select(PLManualInput).where(
        PLManualInput.scenario_id == scenario_id))).scalars().all()}
    g = lambda m, k: float(getattr(filas.get(m), k, 0) or 0) if filas.get(m) else 0.0
    L = lambda m, k: float((ml.get(m) or {}).get(k, 0) or 0)
    return {
        "pct_fee": [g(m, "mgmt_fee_pct_3") for m in range(1, 13)],
        "pct_roy": [g(m, "mgmt_fee_pct_5") for m in range(1, 13)],
        "minimo": [g(m, "mgmt_fee_min") for m in range(1, 13)],
        "fee": [round(L(m, "MGMT_FEE_3"), 2) for m in range(1, 13)],
        "roy": [round(L(m, "MGMT_FEE_5_ROYALTIES"), 2) for m in range(1, 13)],
        "revenue": [round(L(m, "TOTAL_REVENUES"), 2) for m in range(1, 13)],
        "proc": [round(v, 2) for v in await cuentas_por_mes(session, scn_obj)] if scn_obj is not None else [0.0] * 12,
    }


async def planilla_por_concepto(session, scenario_id: str,
                                sin_villas: bool = False) -> dict[str, list[float]]:
    """Factura del proveedor de planilla desglosada: cada concepto (6000 salario,
    6001 horas extra, 6010 comisiones, 6020 CCSS…) por mes, sumado de todos los
    departamentos. Es la misma planilla que el modelo usa como factura (su suma)."""
    from app.engine.recalculate import PAYROLL_ALL_COLS
    filas = (await session.execute(select(PayrollConceptEntry).where(
        PayrollConceptEntry.scenario_id == scenario_id))).scalars().all()
    out = {c: [0.0] * 12 for c in PAYROLL_ALL_COLS}
    for f in filas:
        if 1 <= (f.month or 0) <= 12 and not (sin_villas and es_de_villas(f.dept_code)):
            for c in PAYROLL_ALL_COLS:
                out[c][f.month - 1] += float(getattr(f, c, 0) or 0)
    return {c: [round(v, 2) for v in vals] for c, vals in out.items() if any(abs(v) > 0.005 for v in vals)}


async def _aguinaldo_de_planilla(session, scenario, sin_villas: bool = False) -> list[float] | None:
    """Aguinaldo provisionado por mes según la planilla REAL del escenario.
    None si el escenario no tiene detalle de planilla (p.ej. actuals por
    snapshot) → se usa el monto fijo de los Criterios como respaldo."""
    filas = (await session.execute(select(PayrollConceptEntry).where(
        PayrollConceptEntry.scenario_id == scenario.id))).scalars().all()
    out = [0.0] * 12
    for f in filas:
        if 1 <= (f.month or 0) <= 12 and not (sin_villas and es_de_villas(f.dept_code)):
            out[f.month - 1] += float(f.c6021_aguinaldo or 0)
    return out if any(abs(v) > 0.005 for v in out) else None


async def _honorarios_del_pl(session, scenario_id) -> float | None:
    """% de honorarios de administración configurado en el P&L (mgmt fee 3% +
    royalties). El directo lo tenía en un 5% fijo propio mientras el P&L usaba
    3%: el mismo concepto daba $299,867 en una pantalla y $179,920 en la otra."""
    filas = (await session.execute(select(PLManualInput).where(
        PLManualInput.scenario_id == scenario_id))).scalars().all()
    if not filas:
        return None
    return sum(float(f.mgmt_fee_pct_3 or 0) + float(f.mgmt_fee_pct_5 or 0)
               for f in filas) / len(filas)


async def cargar_criterios(session, scenario, sin_villas: bool = False) -> tuple[dict, list[dict]]:
    """Devuelve (criterios efectivos, avisos).

    Los avisos son problemas de configuración que hay que ver en pantalla, no
    tapar en el motor: criterios compartidos que quedaron distintos entre las dos
    pantallas, y filas de la matriz de timing que no reparten el 100%.
    """
    fuente = await fuente_criterios(session, scenario) or scenario   # drafts y forecasts → criterios del Working
    wc = (await session.execute(select(CashFlowWCParams).where(
        CashFlowWCParams.scenario_id == fuente.id))).scalar_one_or_none()
    wc_params = {k: v for k, v in ((wc.params or {}) if wc else {}).items()
                 if k != "_overrides"}
    wc_enabled = bool(wc.enabled) if wc else False

    # Los criterios del directo (renta de la empresa, tramos, CCSS…) también son
    # del Working: Draft1/3/5… pagaban 10,000 de renta en marzo 2027 y el Working 0
    # (owner, 13-dic-2026: «por ahora no se paga renta»). Las filas MANUALES del
    # directo siguen siendo de cada versión (se leen aparte).
    cfg = await session.get(CashFlowDirectoConfig, fuente.id)
    directo_params = (cfg.params if cfg else None) or {}

    extras: dict = {}
    ser = await _aguinaldo_de_planilla(session, scenario, sin_villas)
    if ser is not None:
        extras["aguinaldo_series"] = ser
    fs = await fee_series(session, scenario, sin_villas)
    if fs is not None:
        extras["fee_series"] = fs
        for k, d in (("fee_prior", -1), ("fee_next", +1)):
            vec = await escenario_vecino(session, scenario, d)
            if vec is not None:
                if sin_villas and not await se_abre_por_unidad(session, vec):
                    extras[k] = con_la_proporcion(await fee_series(session, vec),
                                                  await fee_series(session, scenario), fs) or [0.0] * 12
                else:
                    extras[k] = await fee_series(session, vec, sin_villas) or [0.0] * 12
    extras.update(await vacaciones_extras(session, scenario, sin_villas))
    hon = await _honorarios_del_pl(session, scenario.id)
    if hon is not None:
        extras["honorarios_pct"] = hon

    c = crit.resolver(wc_enabled=wc_enabled, wc_params=wc_params,
                      directo_params=directo_params, extras=extras)

    avisos = [{"tipo": "criterio_divergente", **d}
              for d in crit.divergencias(c, wc_params, directo_params)]
    return c, avisos


async def series_pl(session, scn, sin_villas: bool = False) -> tuple[list[float], list[float], list[float], list[float]]:
    """(revenue, costos operativos, A&B, capex) por mes de un escenario.

    Es la MISMA lectura para los dos métodos: `costos` es la base devengada
    completa —`TOTAL_OPEXP + TOTAL_OVERHEAD + TOTAL_NON_OP`— o sea que incluye la
    planilla, el alquiler, el honorario de administración, el seguro y los otros
    gastos below-GOP. Antes el flujo directo armaba su propia base sumando líneas
    sueltas y dejaba afuera todo el bloque non-op.
    """
    rev, cost, fb, capex = [0.0] * 12, [0.0] * 12, [0.0] * 12, [0.0] * 12
    for m, lineas in await lineas_del_ano(session, scn, sin_villas):
        i = m - 1
        for ln in lineas:
            code, amt = (ln.line_code or ""), float(ln.amount_usd or 0)
            if code == "TOTAL_REVENUES":
                rev[i] = amt
            elif code in ("TOTAL_OPEXP", "TOTAL_OVERHEAD", "TOTAL_NON_OP"):
                cost[i] += amt
            elif code in ("REV_FB", "REV_FB_BEV", "REV_FB_MISC"):
                fb[i] += amt                   # servicio 10% sobre todo A&B
            elif code == "CAPITAL_EXPENSE":
                capex[i] = amt
    return rev, cost, fb, capex


async def payroll_series(session, scenario, sin_villas: bool = False) -> list[float]:
    """Planilla total (USD) por mes. Solo se usa para SACARLA de la base de A/P e
    IVA cuando la planilla NO es tercerizada (`payroll_outsourced=False`)."""
    from app.engine import recalculate as recalc
    out = []
    for m in range(1, 13):
        d = await recalc.payroll_by_dept(session, scenario.id, m)
        out.append(float(sum(v for k, v in d.items() if not (sin_villas and es_de_villas(k)))))
    return out


async def ventana_wc(session, scenario, sin_villas: bool = False) -> tuple[dict, dict]:
    """Ventana de años vecinos para el modelo de timing — LA MISMA para los dos.

    Devuelve (ventana, integrado). La matriz de cobro alcanza 4 meses antes y 1
    después, así que sin los años vecinos los depósitos de las estadías de enero
    (que entraron en octubre del año anterior) y el 40% de la factura de
    diciembre se pierden o se inventan.
    """
    prev = await escenario_vecino(session, scenario, -1)
    nxt = await escenario_vecino(session, scenario, +1)
    if prev is None and nxt is None:
        return {}, {"prior": None, "next": None}
    async def serie(vec):
        if vec is None:
            return (None, None, None, None)
        if sin_villas and not await se_abre_por_unidad(session, vec):
            return tuple(con_la_proporcion(*x) for x in zip(
                await series_pl(session, vec), await series_pl(session, scenario),
                await series_pl(session, scenario, True)))
        return await series_pl(session, vec, sin_villas)
    pr, nx = await serie(prev), await serie(nxt)
    ventana = {"prior_rev": pr[0], "prior_costs": pr[1], "prior_fb": pr[2],
               "next_rev": nx[0], "next_costs": nx[1], "next_fb": nx[2],
               "prior_payroll": await payroll_series(session, prev, sin_villas) if prev is not None else None,
               "next_payroll": await payroll_series(session, nxt, sin_villas) if nxt is not None else None,
               # aguinaldo de cada vecino, de SU planilla (pago dic = dic ant. → nov)
               "prior_agu": await _aguinaldo_de_planilla(session, prev, sin_villas) if prev is not None else None,
               "next_agu": await _aguinaldo_de_planilla(session, nxt, sin_villas) if nxt is not None else None}
    integrado = {
        "prior": {"id": prev.id, "year": prev.year, "type": prev.type,
                  "version": prev.version} if prev else None,
        "next": {"id": nxt.id, "year": nxt.year, "type": nxt.type,
                 "version": nxt.version} if nxt else None,
    }
    return ventana, integrado


async def cargar_overrides_wc(session, scenario_id) -> dict:
    """Los `_overrides` (copia editable de los reales de meses cerrados) viven
    dentro del mismo blob que los criterios, pero NO son un criterio."""
    wc = (await session.execute(select(CashFlowWCParams).where(
        CashFlowWCParams.scenario_id == scenario_id))).scalar_one_or_none()
    return ((wc.params or {}) if wc else {}).get("_overrides") or {}
