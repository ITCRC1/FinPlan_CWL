# -*- coding: utf-8 -*-
"""Estados financieros y reportes dentro de la Revisión del Mes.

Owner, 2026-12-16: *«meté los tabs financieros acá, para tener todo y revisar en
Pre-Cierre versus Forecast y Budget»* · *«acá ocupo máximo detalle, porque es
revisión»* · *«P&L desde full picture hasta llegar al GL account, e inclusive
transaction code»*.

Lo que se cuida es lo que saldría mal **sin dar error**: que el detalle no sume
lo que dice su cuenta, que el acumulado cuente dos veces el mes, o que una
versión que no está se lea como presupuesto cero.

Todos los datos son inventados.
"""
import pytest
import pytest_asyncio  # noqa: F401  — la fixture `base`

from app.revision_mes import Insumos, armar, movimientos
from app.revision_mes.mayor import transaccion
from tests.test_revision_del_mes import AM, L, _sembrar, base, hoja, mov  # noqa: F401

TOURS, SUELDO, OPEX = "4400-0150-999-999-001-01-00", "6000-0111-501-013-015-00-00", "7065-0110-800-000-000-00-00"


def c(dept, cuenta, seccion, linea, renglon, categoria, **meses):
    v = [0.0] * 12
    for m, x in meses.items():
        v[int(m[1:]) - 1] = float(x)
    return dict(dept=dept, cuenta=cuenta, nombre=renglon, seccion=seccion, linea=linea, renglon=renglon, categoria=categoria, meses=v)


def cuentas(tours, sueldo, opex, m="m11"):
    return [c("0150", "4400", "REVENUES", "REV_TOURS", "Tours", "REVENUE", **{m: -tours}),
            c("0110", "6000", "OPERATING EXPENSES", "OPEX_ROOMS", "Rooms", "PAYROLL", **{m: sueldo}),
            c("0110", "7065", "OPERATING EXPENSES", "OPEX_ROOMS", "Rooms", "OPERATING_EXPENSES", **{m: opex})]


MAYOR = [L(TOURS, -600, prov="3400 - Corcovado Hike Tour", desc="COWLCR - Ingresos 05/11/2026"),
         L(TOURS, -400, as_="2", prov="3407 - Night Walk Tour", desc="COWLCR - Ingresos 06/11/2026"),
         L(SUELDO, 300, as_="3", prov="ORDINARIO", o="PLA"), L(OPEX, 200, as_="4", prov="Proveedor SA", o="CXP")]


def correr(B=None, F=None, A=None, plazas=None, mayor=MAYOR, **pl):
    a = A or cuentas(1000, 300, 200)
    enero = cuentas(5000, 1000, 500, "m1")
    datos = dict(C=enero + a, B=B or [], F=F or [], P=a, Y1=[], Y2=[], **pl)
    return armar(Insumos(*AM, {AM: movimientos(mayor, AM, 450.0, {"0111": "0110"})}, gl=dict(A=a, P=a, B=B or [], F=F or []), pl=datos, plazas=plazas or {},
                         version=dict(A="Pre-Cierre", P="Pre-Cierre")))


def fila(h, nombre, i=0):
    col = {x["t"]: j for j, x in enumerate(h["cols"])}
    f = [f for f in h["filas"] if str(f["v"][0]).startswith(nombre)][i]
    return lambda t: (f["v"] + [None] * 40)[col[t]]


def test_el_acumulado_suma_lo_cerrado_y_el_pre_cierre_una_sola_vez():
    r = correr(B=cuentas(900, 250, 250))
    assert fila(hoja(r, "pl-mes"), "UTILIDAD NETA")("Pre-Cierre NOV") == pytest.approx(500)
    assert fila(hoja(r, "pl-ytd"), "UTILIDAD NETA")("YTD 2026") == pytest.approx(3500 + 500)


def test_el_full_year_es_el_ytd_mas_el_forecast_de_los_meses_que_faltan():
    """Owner, 2026-12-18: «Full year solo se le suma forecast al YTD»."""
    fc = cuentas(800, 300, 200) + cuentas(1000, 300, 200, "m12")    # nov proyectado 300, dic 500
    h = hoja(correr(F=fc), "pl-anio")
    neta = fila(h, "UTILIDAD NETA")
    assert neta("Current Forecast") == pytest.approx(3500 + 500 + 500)   # enero y nov reales + dic del Forecast
    assert neta("Forecast") == pytest.approx(300 + 500)                  # sin versión en la prueba: el rótulo es «Forecast»
    assert {c["t"]: c.get("v") for c in h["cols"]}["Current Forecast"] == "A"


def test_sin_forecast_del_resto_el_full_year_no_se_arma():
    h = hoja(correr(F=cuentas(800, 300, 200)), "pl-anio")
    assert h["vacia"] and not h["filas"]


def test_por_linea_y_por_naturaleza_dan_la_misma_utilidad():
    filas = [f["v"] for f in hoja(correr(), "pl-mes")["filas"] if f["v"] and f["v"][0] == "UTILIDAD NETA"]
    assert len(filas) == 2 and filas[0] == filas[1]


def test_sin_forecast_la_columna_sale_vacia_y_no_en_cero():
    """Contra un cero que nadie presupuestó, todo parece desviación."""
    f = fila(hoja(correr(B=cuentas(900, 250, 250)), "pl-mes"), "UTILIDAD NETA")
    assert f("Forecast") is None and f("Var vs Forecast") is None
    assert f("Budget") == pytest.approx(400) and f("Var vs Budget") == pytest.approx(100)


def test_el_ano_no_se_compara_si_faltan_los_meses_que_siguen():
    h = hoja(correr(B=cuentas(900, 250, 250)), "pl-meses")
    f = fila(h, "UTILIDAD NETA")
    assert f("DIC F") is None and f("Budget año") is None
    assert any("No hay Forecast" in str(x["v"][0]) for x in h["filas"])


@pytest.mark.parametrize("clave", ["pl-mes", "planilla", "opex", "costo", "puesto"])
def test_lo_que_se_abre_suma_lo_que_dice_su_cuenta(clave):
    """Cada fila, contra la suma de las que cuelgan de ella, en la columna del mes."""
    h = hoja(correr(B=cuentas(900, 250, 250)), clave)
    j = next(i for i, x in enumerate(h["cols"]) if x["t"] in ("Pre-Cierre NOV", "Total NOV"))
    F, revisadas = h["filas"], 0
    for i, f in enumerate(F):
        hijos = []
        for g in F[i + 1:]:
            if g["n"] <= f["n"]:
                break
            if g["n"] == f["n"] + 1:
                hijos.append((g["v"] + [None] * 40)[j] or 0)
        if hijos and f["t"] not in ("sec", "tot"):
            assert sum(hijos) == pytest.approx(f["v"][j]), f["v"][0]
            revisadas += 1
    assert revisadas or clave == "costo"


def test_el_ingreso_baja_al_transaction_code():
    nombres = [f["v"][0] for f in hoja(correr(), "pl-mes")["filas"] if f["t"] == "det"]
    assert "3400 · Corcovado Hike Tour" in nombres and "3407 · Night Walk Tour" in nombres


@pytest.mark.parametrize("linea, esperado", [
    (L(TOURS, -1, prov="3400 - Corcovado Hike Tour"), ("3400", "Corcovado Hike Tour")),
    (L(TOURS, -1, prov="1000 FVR - TAFIT - RETAIL"), ("1000", "FVR - TAFIT - RETAIL")),
    # Lo que registra contabilidad no tiene código, aunque empiece con un número.
    (L(TOURS, -1, prov="2026 ajuste", o="CXC"), ("", "2026 ajuste"))])
def test_transaccion(linea, esperado):
    assert transaccion(mov(linea)[0]) == esperado


def test_lo_que_no_esta_en_el_mayor_se_dice():
    """El Pre-Cierre dice 200 y el mayor subido 150: los 50 salen en su propia fila."""
    r = correr(mayor=[*MAYOR[:3], L(OPEX, 150, as_="4", prov="Proveedor SA", o="CXP")])
    for clave in ("opex", "pl-mes"):
        assert fila(hoja(r, clave), "Diferencia con el mayor")("Pre-Cierre NOV") == pytest.approx(50)


def test_budget_sin_costo_por_puesto_muestra_plazas_y_no_un_cero():
    plaza = dict(dept="0111", depto="0110", codigo="501", puesto="Agente", fte=[1.0] * 12, costo=[0.0] * 12)
    h = hoja(correr(B=cuentas(900, 250, 250), plazas={"B": [plaza, plaza]}), "puesto")
    depto, sub, puesto = fila(h, "Rooms (0110)"), fila(h, "Front Desk"), next(f for f in h["filas"] if f["n"] == 3)
    assert depto("Budget") == pytest.approx(250) and depto("Plazas Budget") == 2
    assert sub("Budget") is None and sub("Plazas Budget") == 2
    col = [x["t"] for x in h["cols"]]
    assert puesto["v"][col.index("Budget")] is None and puesto["v"][col.index("Plazas Budget")] == 2


def test_budget_con_costo_por_puesto_lo_compara():
    plaza = dict(dept="0111", depto="0110", codigo="501", puesto="Agente", fte=[1.0] * 12, costo=[125.0] * 12)
    h = hoja(correr(B=cuentas(900, 250, 250), plazas={"B": [plaza, plaza]}), "puesto")
    puesto = next(f for f in h["filas"] if f["n"] == 3)
    assert puesto["v"][[x["t"] for x in h["cols"]].index("Budget")] == pytest.approx(250)
    assert fila(h, "Front Desk")("Budget") == pytest.approx(250)


@pytest.mark.asyncio
async def test_el_acumulado_sale_de_los_meses_cerrados_y_avisa_los_que_faltan(base):  # noqa: F811
    """Octubre está en el ACTUAL; enero a setiembre no están en ningún lado."""
    from app.api import revision_mes_api as api
    from app.hotel_actual import HOTEL_ID
    from app.models.actual_entry import ActualEntry
    from app.models.scenario import Scenario

    await _sembrar(base)
    # El espejo también trae octubre, con otra cifra: lo cerrado manda.
    for id_, pc, oct_, nov in (("esc-a", False, 100, 0), ("esc-pc", True, 70, 40)):
        base.add(Scenario(id=id_, hotel_id=HOTEL_ID, year=2026, type="ACTUAL", version=id_, status="draft",
                          source_mode="imported", es_precierre=pc))
        base.add(ActualEntry(scenario_id=id_, hotel_id=HOTEL_ID, dept_code="0110", account_code="7065",
                             account_name="Cleaning", outlet="", oct=oct_, nov=nov))
    await base.commit()
    i = await api._insumos(base, 2026, 11, None, None, 500, .1)
    assert sum(sum(x["meses"]) for x in i.pl["C"]) == pytest.approx(140)
    assert i.meses_sin_cierre == list(range(1, 10))
    assert any("P&L YTD" in a for a in i.avisos)


@pytest.mark.asyncio
async def test_si_el_mes_ya_esta_en_el_actual_manda_el_actual(base):  # noqa: F811
    """Owner, 2026-12-18: «si tuviera actual para noviembre entonces se toma el actual y no el precierre»."""
    from app.api import revision_mes_api as api
    from app.hotel_actual import HOTEL_ID
    from app.models.actual_entry import ActualEntry
    from app.models.scenario import Scenario

    await _sembrar(base)
    for id_, pc, oct_, nov in (("esc-a", False, 100, 55), ("esc-pc", True, 70, 40)):
        base.add(Scenario(id=id_, hotel_id=HOTEL_ID, year=2026, type="ACTUAL", version=id_, status="draft",
                          source_mode="imported", es_precierre=pc))
        base.add(ActualEntry(scenario_id=id_, hotel_id=HOTEL_ID, dept_code="0110", account_code="7065",
                             account_name="Cleaning", outlet="", oct=oct_, nov=nov))
    await base.commit()
    i = await api._insumos(base, 2026, 11, None, None, 500, .1)
    assert sum(sum(x["meses"]) for x in i.pl["C"]) == pytest.approx(155)
    assert i.fuente_estados.get("C", "").startswith("Actual")
    assert sum(x["meses"][9] for x in i.pl["P"]) == pytest.approx(100)


def test_el_mes_el_forecast_y_el_budget_van_siempre_marcados():
    """Owner, 2026-12-17: «siempre coloreá noviembre Pre-Cierre, Forecast y Budget»."""
    import io

    from openpyxl import load_workbook

    from app.export.revision_del_mes_xlsx import _VERSION, construir
    r = correr()
    for h in r["hojas"]:
        t = [c["t"] for c in h["cols"]]
        if any(x in t for x in ("Var vs Budget", "Var vs Forecast")):
            # Actual vs Forecast compara sólo contra el Forecast: no lleva Budget.
            assert {c.get("v") for c in h["cols"]} >= ({"F"} if h["clave"] == "pl-vs-forecast" else {"F", "B"}), h["clave"]
        assert not any(c.get("v") for c in h["cols"] if c["t"] != "% Budget" and (c["t"].startswith(("Var", "%")) or "−" in c["t"])), h["clave"]
    mes = hoja(r, "pl-mes")
    assert [c["v"] for c in mes["cols"] if c.get("v")] == ["A", "F", "B"]
    ws = load_workbook(io.BytesIO(construir(r)))["P&L del mes"]
    for j, c in enumerate(mes["cols"], 1):
        if c.get("v"):
            assert ws.cell(4, j).fill.fgColor.rgb[-6:] == _VERSION[c["v"]][0]
            assert ws.cell(6, j).fill.fgColor.rgb[-6:] in _VERSION[c["v"]][1:]


def test_el_resumen_por_naturaleza_tambien_baja_a_la_factura():
    """Owner, 2026-12-17: «¿por qué no seguir bajando hasta el último detalle?»."""
    otra = c("0120", "7065", "OPERATING EXPENSES", "OPEX_FB", "F&B", "OPERATING_EXPENSES", m11=50)
    r = correr(A=cuentas(1000, 300, 200) + [otra],
               mayor=[*MAYOR, L("7065-0120-801-000-000-00-00", 50, as_="5", prov="Otro SA", o="CXP")])
    F = hoja(r, "pl-mes")["filas"]
    F = F[:next(i for i, f in enumerate(F) if f["v"] and f["v"][0] == "INGRESOS")]
    # Un departamento: cuenta → detalle → factura. Dos: con el departamento en el medio.
    i = next(i for i, f in enumerate(F) if str(f["v"][0]).startswith("4400"))
    assert [f["n"] for f in F[i:i + 3]] == [2, 3, 4] and F[i + 1]["v"][0].startswith("3400")
    i = next(i for i, f in enumerate(F) if str(f["v"][0]).startswith("7065"))
    assert [f["n"] for f in F[i:i + 7]] == [2, 3, 4, 5, 3, 4, 5]
    assert F[i + 3]["v"][0] == "Proveedor SA" and F[i + 6]["v"][0] == "Otro SA"


@pytest.mark.parametrize("clave", ["pl-mes", "opex"])
def test_una_factura_con_varias_lineas_se_abre_en_sus_articulos(clave):
    """Owner, 2026-12-17: ver los movimientos «para no ir a otra pantalla»."""
    lineas = [L(OPEX, m, as_="4", prov="Proveedor SA", o="CXP", ref=a) for a, m in (("Jabón", 120), ("Cloro", 80))]
    F = hoja(correr(mayor=MAYOR[:3] + lineas), clave)["filas"]
    i = next(i for i, f in enumerate(F) if f["v"] and f["v"][0] == "Proveedor SA")
    cab, *arts = F[i:i + 3]
    assert "2 líneas: Jabón…" in cab["v"]
    assert [(a["v"][0], a["n"] - cab["n"]) for a in arts] == [("Jabón", 1), ("Cloro", 1)]
    j = next(j for j, x in enumerate(cab["v"]) if x == 200)
    assert [a["v"][j] for a in arts] == [120, 80]


def test_el_forecast_por_defecto_es_el_del_mes_y_no_el_current_mas_nuevo():
    """Owner, 2026-12-18: el ★ pasa a ser el de diciembre y noviembre se compara contra «November»."""
    from types import SimpleNamespace as N
    from app.api.revision_mes_api import _por_defecto
    dic = N(id="d", version="December", is_current_forecast=True, actuals_through=11)
    cf = N(id="cf", version="November CF", is_current_forecast=False, actuals_through=12)
    nov = N(id="n", version="November", is_current_forecast=False, actuals_through=10)
    assert _por_defecto([dic, cf, nov], "FORECAST", 11).id == "n"       # el que todavía proyecta noviembre
    assert _por_defecto([dic, cf, nov], "FORECAST", 12).id == "d"
    assert _por_defecto([dic, cf], "FORECAST", 11).id == "cf"           # si solo hay ese, ese
    assert _por_defecto([dic, cf], "FORECAST", 7).id == "d"             # nadie lleva el nombre: el ★


def test_actual_vs_forecast_por_departamento_llega_al_gop_y_dice_ahorro_o_exceso():
    """Owner, 2026-12-18: por departamento, ingreso/costo/planilla/opex contra el Forecast, y cada cuenta al GL."""
    r = correr(F=cuentas(800, 350, 150))
    h = hoja(r, "pl-vs-forecast")
    gop = fila(h, "GOP")
    assert gop("Var vs Forecast") == pytest.approx((1000 - 300 - 200) - (800 - 350 - 150))
    opex = next(f for f in h["filas"] if f["n"] == 2 and f.get("p") and f["p"]["c"][:1] == "7")
    col = {c["t"]: j for j, c in enumerate(h["cols"])}
    assert opex["v"][col["Resultado"]] == "SE PASÓ · exceso"          # 200 contra 150
    assert opex["p"]["sug"] == pytest.approx(-50)                     # lo que se gastó de más
    assert any(c["que"].startswith("Actual vs Forecast") and c["est"] == "OK" for c in r["controles_detalle"]) \
        if "controles_detalle" in r else True


def test_sin_forecast_la_pestana_lo_dice():
    assert hoja(correr(), "pl-vs-forecast")["vacia"]


@pytest.mark.asyncio
async def test_el_pase_mueve_la_cuenta_y_el_resumen_juntos(base):  # noqa: F811
    """El monto cae en la cuenta del mes del Forecast y el resumen se mueve igual: el P&L lo refleja."""
    from decimal import Decimal
    from app.api import revision_mes_api as api
    from app.engine.recalculate import compute_pl_month
    from app.errores import ErrorApi
    from app.hotel_actual import HOTEL_ID
    from app.models.actual_entry import ActualEntry
    from app.models.scenario import Scenario

    await _sembrar(base)
    base.add(Scenario(id="fc", hotel_id=HOTEL_ID, year=2026, type="FORECAST", version="December", status="draft",
                      source_mode="imported", actuals_through=11))
    base.add(ActualEntry(scenario_id="fc", hotel_id=HOTEL_ID, dept_code="0110", account_code="7065",
                         account_name="Cleaning", outlet="", dec=Decimal("100")))
    await base.commit()
    sc = await base.get(Scenario, "fc")
    antes = {L.line_code: float(L.amount_usd) for L in await compute_pl_month(base, sc, 12)}
    r = await api.pasar_al_forecast(base, api.PaseIn(scenario_id="fc", mes=12, depto="0110", cuenta="7065", monto=40))
    await base.commit()
    assert r["cuenta_despues"] == pytest.approx(140) and r["gop_cambio"] == pytest.approx(-40)
    despues = {L.line_code: float(L.amount_usd) for L in await compute_pl_month(base, sc, 12)}
    assert despues["TOTAL_GOP"] - antes["TOTAL_GOP"] == pytest.approx(-40)
    with pytest.raises(ErrorApi):          # noviembre ya es Actual en ese Forecast
        await api.pasar_al_forecast(base, api.PaseIn(scenario_id="fc", mes=11, depto="0110", cuenta="7065", monto=1))
