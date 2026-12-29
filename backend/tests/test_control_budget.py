# -*- coding: utf-8 -*-
"""Control del Budget por departamento (owner, 2026-12-11) — la parte pura."""
import inspect

import pytest

from app.engine import control_budget as cb

CFG = cb.config_del_hotel("CWL")


def test_lo_fijo_queda_y_lo_variable_sigue_la_ocupacion():
    # $1,000 de Budget, 40% variable, ocupación 20% por debajo.
    f = cb.factor_ocupacion(80, 100)
    assert f == 0.8
    assert round(cb.permitido(1000, 0.4, f), 2) == 600 + 400 * 0.8


def test_el_factor_tiene_tope_y_sin_dato_es_el_budget():
    assert cb.factor_ocupacion(10, 1) == cb.FACTOR_MAX          # no es un permiso, es dividir por casi cero
    assert cb.factor_ocupacion(None, 100) == 1.0
    assert cb.factor_ocupacion(50, 0) == 1.0


def test_la_planilla_no_se_ajusta_por_ocupacion():
    ln = cb.Linea(dept="0120", cuenta="6000", pct_variable=0.9, presupuesto=[100.0] * 12)
    cb.calcular_permitidos([ln], [0.5] * 12)
    assert ln.permitido == [100.0] * 12


def test_semaforo():
    assert cb.nivel(0, 100) == "ok"
    assert cb.nivel(80, 100) == "ok"
    assert cb.nivel(90, 100) == "amarillo"
    assert cb.nivel(100, 100) == "amarillo"
    assert cb.nivel(101, 100) == "rojo"
    # Sin presupuesto: sólo si es plata. $43 con el hotel cerrado no es una alerta.
    assert cb.nivel(43, 0) == "ok"
    assert cb.nivel(500, 0) == "rojo"


def test_un_mes_futuro_queda_en_el_budget_ni_mas_ni_menos():
    """Owner 2026-12-11: no se gasta por adelantado una ocupación que no se logró,
    y tampoco se recorta un mes entero por reservas que todavía no entraron."""
    for otb in (223, 600):   # por debajo y por encima del Budget (509)
        ref, fuente = cb.ocupacion_de_referencia(4, real=[None] * 12, proyectada=[0, 0, 0, otb] + [0] * 8,
                                                 otb=[0, 0, 0, otb] + [0] * 8, meses_reales=set(),
                                                 presupuesto=[0, 0, 0, 509] + [0] * 8)
        assert (ref, fuente) == (None, "budget")
    assert cb.factor_ocupacion(None, 509) == 1.0
    # Un mes con real sí mueve el permiso, para arriba o para abajo.
    for real in (400, 600):
        ref, fuente = cb.ocupacion_de_referencia(1, real=[real] + [None] * 11, proyectada=[None] * 12,
                                                 otb=[None] * 12, meses_reales={1}, presupuesto=[500] * 12)
        assert (ref, fuente) == (float(real), "real")


def test_las_unidades_son_los_departamentos_padres():
    """Owner 2026-12-11: «organizar todo por departamentos padres, agrupar así los
    gastos y la planilla». Rooms junta Housekeeping y Villas; A&B junta Cocina y
    Restaurante; lo demás cae en su raíz."""
    reglas = cb.config_del_hotel("CWL")["reglas"]
    cad = {"0122": ["0122", "0120"], "0123": ["0123", "0120"], "0120": ["0120"],
           "0113": ["0113", "0110"], "0110": ["0110"], "0115": ["0115", "0110"],
           "0111": ["0111", "0110"], "0200": ["0200"]}
    u = lambda d, c: cb.unidad_de(cad[d], c, reglas)[0]
    assert u("0120", "5101") == "0120" and u("0122", "6000") == "0120" and u("0123", "7065") == "0120"
    for d in ("0110", "0111", "0113", "0115"):
        for c in ("6000", "7065", "7080", "7250"):
            assert u(d, c) == "0110", (d, c)
    assert u("0200", "7030") == "0200"


def test_la_gente_de_SDG_se_ubica_por_nombre_y_sale_la_mas_nueva():
    posiciones = {"0120": [
        {"nombre": "PALACIOS GARCIA SIMON", "fte": [1.0] * 4 + [0.0] * 8},
        {"nombre": "ARCE CALVO DAYNA ELENA", "fte": [1.0] * 12},
    ]}
    personas = [
        {"nombre": "SIMON", "apellidos": "PALACIOS GARCIA", "departamento": "COCINA", "puesto": "COCINERO B", "fecha_ingreso": "2020-01-10"},
        {"nombre": "DAYNA ELENA", "apellidos": "ARCE CALVO", "departamento": "COCINA", "puesto": "COCINERO B", "fecha_ingreso": "2019-05-01"},
        {"nombre": "KEVIN", "apellidos": "MORA HERRERA", "departamento": "COCINA", "puesto": "COCINERO B", "fecha_ingreso": "2026-11-29"},
    ]
    out = cb.ubicar_personas(personas, posiciones, lambda d: "0120", CFG["sdg_departamento"], CFG["sdg_puesto"])
    assert [p["apellidos"] for p in out["0120"]] == ["MORA HERRERA", "PALACIOS GARCIA", "ARCE CALVO"]
    assert [p["en_budget"] for p in out["0120"]] == [False, True, True]
    ex = cb.exceso_por_mes(out["0120"], posiciones["0120"])
    assert ex[0]["sobran"] == 1 and ex[0]["candidatos"][0]["apellidos"] == "MORA HERRERA"
    assert ex[4]["plazas_budget"] == 1 and ex[4]["sobran"] == 2


def test_apoyo_de_propiedades_va_a_mantenimiento_aunque_SDG_diga_actividades():
    out = cb.ubicar_personas(
        [{"nombre": "X", "apellidos": "Y Z", "departamento": "ACTIVIDADES", "puesto": "APOYO DE PROPIEDADES", "fecha_ingreso": None}],
        {}, lambda d: d, CFG["sdg_departamento"], CFG["sdg_puesto"])
    assert list(out) == ["0200"]


def test_quien_sale_y_quien_entra():
    pos = [{"nombre": "A", "puesto": "COOK", "fte": [1.0] * 4 + [0.0] * 8},
           {"nombre": "B", "puesto": "COOK", "fte": [0.0] * 10 + [1.0] * 2}]
    assert [p["nombre"] for p in cb.cambios_de_planilla(pos, 5)["salen"]] == ["A"]
    assert [p["nombre"] for p in cb.cambios_de_planilla(pos, 11)["entran"]] == ["B"]
    assert cb.cambios_de_planilla(pos, 1) == {"mes": 1, "salen": [], "entran": []}


def test_ningun_camino_del_modulo_lleva_salarios():
    """La app de Operaciones no tiene login: este módulo no puede sacar salarios."""
    from app.api import control_budget_api as api
    fuente = inspect.getsource(api)
    assert "salary_amount" not in fuente
    assert "salary_currency" not in fuente


def test_el_gerente_controla_solo_opex():
    """Owner 2026-12-11: «ellos deben preocuparse solo por OPEX, y en la nómina solo
    deben ver el headcount». El total del depto y los avisos de exceso cuentan solo 7xxx."""
    import inspect
    from app.api import control_budget_api as api
    ls = [cb.Linea(dept="0120", cuenta=c) for c in ("5101", "6000", "7065")]
    assert [x.cuenta for x in ls if cb.es_opex(x)] == ["7065"]
    fuente = inspect.getsource(api._armar_resumen) + inspect.getsource(api._armar_avisos)
    assert fuente.count("cb.es_opex(") >= 2, "resumen y anticipo filtran por OPEX"
    assert "cb.es_controlable(x)" in fuente, "el exceso mira OPEX y costo de ventas, nunca planilla"
    # Los correos llegan a gerentes: sin nombres de personas.
    texto = inspect.getsource(api._texto_exceso) + inspect.getsource(api._texto_anticipo)
    assert "p['nombre']" not in texto and "p['apellidos']" not in texto


def test_un_numero_de_factura_en_notacion_cientifica_no_se_muestra():
    """Owner 2026-12-12: «hasta por vendor, factura y costo». Un número de factura
    que Excel guardó como 1.00015010000023e+17 perdió dígitos: mejor el asiento."""
    from app.api.control_budget_api import _documento
    assert _documento("1.00015010000023e+17") == ""
    assert _documento("FE-00012345") == "FE-00012345"
    assert _documento(None) == ""


def test_el_costo_de_ventas_va_aparte_del_opex():
    """Owner 2026-12-12: Tours, Transporte y Cafetería ven su costo (tickets, tours
    tercerizados, comida); la planilla no es plata que el gerente maneja."""
    from app.engine import control_budget as cb
    def ln(cuenta):
        return cb.Linea(dept="0150", cuenta=cuenta, nombre="", pct_variable=1.0)
    assert cb.es_costo(ln("5350")) and cb.es_controlable(ln("5350")) and not cb.es_opex(ln("5350"))
    assert cb.es_opex(ln("7065")) and cb.es_controlable(ln("7065"))
    assert not cb.es_controlable(ln("6000"))


def test_las_horas_del_turno_entienden_el_reloj_de_12_horas():
    """Owner 2026-12-12: labour schedule desde SDG. Los turnos de CWL están escritos
    en 12 horas sin AM/PM y en 24 horas: todos son de 8 horas."""
    from app.engine.control_budget import horas_de_tramo, horas_de_turno
    for a, b in (("05:00", "01:00"), ("02:00", "10:00"), ("18:00", "02:00"), ("21:00", "05:00"),
                 ("00:00", "20:00"), ("08:00", "16:00"), ("12:30", "08:30")):
        assert horas_de_tramo(a, b) == 8.0, (a, b)
    assert horas_de_turno([["10:00", "14:00"], ["18:00", "22:00"]]) == 8.0   # turno quebrado
    assert horas_de_turno([]) == 0


def test_cada_persona_queda_con_su_subdepartamento():
    """El horario se agrupa como el headcount: Housekeeping (0113) dentro de Rooms."""
    from app.engine import control_budget as cb
    pos = {"0110": [{"nombre": "PEREZ MORA ANA", "subdepto": "0113", "fte": [1.0] * 12}]}
    gente = [{"nombre": "Ana", "apellidos": "Pérez Mora", "puesto": "Camarera", "departamento": ""},
             {"nombre": "Luis", "apellidos": "Soto", "puesto": "", "departamento": "RECEPCION"}]
    out = cb.ubicar_personas(gente, pos, lambda d: "0110", {"RECEPCION": "0111"}, {})
    sub = {p["nombre"]: p["subdepto"] for p in out["0110"]}
    assert sub == {"Ana": "0113", "Luis": "0111"}


def test_cada_mes_abierto_usa_su_precierre_y_si_no_el_forecast():
    # Owner, 2026-12-15: ACTUAL hasta octubre, Pre-Cierre de noviembre y de diciembre:
    # noviembre ya no cae al Forecast por haber uno de diciembre.
    assert cb.origen_de_meses(set(range(1, 11)), {11, 12}) == ({11, 12}, set())
    # Solo diciembre al día (noviembre sin Pre-Cierre o con el espejo descuadrado).
    assert cb.origen_de_meses(set(range(1, 11)), {12}) == ({12}, {11})
    # Un Pre-Cierre de un mes ya cerrado no pisa al ACTUAL.
    assert cb.origen_de_meses(set(range(1, 11)), {9, 10}) == (set(), set())
    # Sin Pre-Cierre: nada abierto que llenar.
    assert cb.origen_de_meses(set(range(1, 11)), set()) == (set(), set())


def test_cada_mes_se_mide_contra_el_forecast_que_lo_proyectaba():
    from types import SimpleNamespace as E
    working = E(version="Working", actuals_through=10, is_current_forecast=False, created_at=1)
    nov_cf = E(version="November CF", actuals_through=10, is_current_forecast=False, created_at=3)
    estrella = E(version="November", actuals_through=12, is_current_forecast=True, created_at=2)
    octubre = E(version="October", actuals_through=9, is_current_forecast=False, created_at=0)
    todos = [working, nov_cf, estrella, octubre]
    # El ★ ya trae el real de noviembre: medir contra él daría variación cero.
    assert cb.forecast_del_mes(todos, 11) is nov_cf
    assert cb.forecast_del_mes(todos, 10) is octubre
    assert cb.forecast_del_mes(todos, 1) is None


def test_el_servicio_no_manda_departamentos_apagados_para_el_hotel():
    """El Club Madresal y el Área Recreativa salían en CWL OPS como de Corcovado."""
    from app.api.control_budget_api import _sin_apagados
    cero = [0.0] * 12
    deps = [{"dept": "0120", "gastado": [5.0] + cero[1:], "costo": None},
            {"dept": "260", "gastado": cero, "costo": None},
            {"dept": "270", "gastado": cero, "costo": {"gastado": cero}},
            {"dept": "0180", "gastado": cero, "costo": None}]
    assert [d["dept"] for d in _sin_apagados(deps, {"260", "270"})] == ["0120", "0180"]
    assert [d["dept"] for d in _sin_apagados(deps, set())] == ["0120", "260", "270", "0180"]
    # Apagado pero con plata gastada: sale igual, el apagado no esconde un gasto.
    deps[1]["gastado"] = [0.0] * 11 + [120.0]
    deps[2]["costo"] = {"gastado": [3.0] + cero[1:]}
    assert [d["dept"] for d in _sin_apagados(deps, {"260", "270"})] == ["0120", "260", "270", "0180"]


@pytest.mark.asyncio
async def test_apagado_es_apagado_en_opex_costo_y_planilla_a_la_vez():
    pytest.importorskip("aiosqlite")
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.api.control_budget_api import _apagados_del_hotel
    from app.hotel_actual import HOTEL_ID
    from app.models.dept_enablement import DeptEnablement

    eng = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with eng.begin() as c:
        await c.run_sync(lambda s: DeptEnablement.__table__.create(s))
    async with async_sessionmaker(eng, expire_on_commit=False)() as db:
        assert await _apagados_del_hotel(db) == set()
        for dept, dims in (("260", ("OPEX", "COST", "PAYROLL", "REVENUE")),
                           ("0180", ("PAYROLL",)), ("270", ("OPEX", "COST", "PAYROLL"))):
            for dim in dims:
                db.add(DeptEnablement(hotel_id=HOTEL_ID, scope_kind="DEPT", scope_key=dept,
                                      dimension=dim, enabled=False))
        db.add(DeptEnablement(hotel_id="OTRO", scope_kind="DEPT", scope_key="0120",
                              dimension="OPEX", enabled=False))
        await db.commit()
        assert await _apagados_del_hotel(db) == {"260", "270"}
    await eng.dispose()


def test_la_auditoria_mas_nueva_manda_en_el_mes_abierto():
    """Owner, 2026-12-29: subió solo la Auditoría y los totales seguían en el Pre-Cierre."""
    from datetime import datetime as T
    cerrados = set(range(1, 12))
    pc, aud = {12: T(2026, 12, 16, 22, 7)}, {11: T(2026, 12, 18, 6, 11), 12: T(2026, 12, 29, 6, 33)}
    assert cb.meses_de_la_auditoria(cerrados, aud, pc) == {12}          # noviembre está cerrado
    # Un Pre-Cierre posterior vuelve a mandar.
    assert cb.meses_de_la_auditoria(cerrados, aud, {12: T(2026, 12, 30, 8, 0)}) == set()
    # Los dos subidos juntos, en cualquier orden, son el mismo corte: queda el Pre-Cierre.
    assert cb.meses_de_la_auditoria(cerrados, aud, {12: T(2026, 12, 29, 6, 32)}) == set()
    # Sin Pre-Cierre del mes, alcanza con la Auditoría.
    assert cb.meses_de_la_auditoria(cerrados, aud, {}) == {12}
    assert cb.meses_de_la_auditoria(cerrados, {}, pc) == set()


@pytest.mark.asyncio
async def test_la_auditoria_se_lee_como_gasto_e_ingreso(monkeypatch):
    from decimal import Decimal as D
    from app.api import auditoria_gl_api, control_budget_api as api, precierre_api

    async def mayor(db, anio, mes, moneda):
        assert moneda == "USD"
        return {"5101-0120-000": D("100.25"), "5101-0120-001": D("50"), "7060-9999-000": D("7"),
                "4110-0123-000": D("-900"), "8040-0240-000": D("5"), "1000-0001-001": D("3")}, False
    monkeypatch.setattr(precierre_api, "_mayor_del_mes", mayor)
    monkeypatch.setattr(auditoria_gl_api, "_puente_de_departamentos", lambda: {"9999": "0220"})
    gasto, ingreso = await api._filas_de_la_auditoria(None, 2026, {12})
    assert {(f["dept_code"], f["account_code"]): f["meses"][11] for f in gasto} == {
        ("0120", "5101"): 150.25, ("0220", "7060"): 7.0}               # ni activos ni 8xxx
    assert [(f["account_code"], f["meses"][11]) for f in ingreso] == [("4110", -900.0)]


@pytest.mark.asyncio
async def test_la_hora_de_la_carga_es_la_de_la_auditoria(monkeypatch):
    """CWL OPS suma los pedidos recibidos DESPUÉS de la carga: con la vieja contaría doble."""
    from datetime import datetime as T
    from app.api import control_budget_api as api

    async def tc(db, anio, mes):
        return 450.0
    monkeypatch.setattr(api, "_tipo_de_cambio_del_mayor", tc)
    viejo = {"mes": 12, "estado": "borrador", "subido": "2026-12-16"}
    aud = {12: {"subido": T(2026, 12, 29, 6, 33), "archivo": "a.xlsx"}}
    ultimo, por_mes = await api._con_la_auditoria(None, 2026, aud, viejo, {12: {"subido": "2026-12-16", "tipo_cambio": 454.75}})
    assert ultimo["fuente"] == "auditoria" and ultimo["subido"].startswith("2026-12-29")
    assert por_mes[12]["tipo_cambio"] == 454.75 and por_mes[12]["subido"].startswith("2026-12-29")
    _, sin_pc = await api._con_la_auditoria(None, 2026, aud, None, {})
    assert sin_pc[12]["tipo_cambio"] == 450.0
    assert await api._con_la_auditoria(None, 2026, {}, viejo, {}) == (viejo, {})


def test_cafeteria_y_lavanderia_no_quedan_en_cero_al_cerrar_el_mes():
    """Owner, 2026-12-29: noviembre cerrado en $0, con $13.534 en la Auditoría."""
    from app.importers.gl_detail_importer import ALLOCATION_EXCLUDE
    def fila(dept, cuenta, **meses):
        return {"dept_code": dept, "account_code": cuenta, "clase": cuenta[0],
                "meses": [meses.get(f"m{i}", 0) for i in range(1, 13)]}
    actual = [fila("0220", "5420", m10=14136), fila("0161", "5501", m11=50), fila("0110", "7060", m10=9, m11=9)]
    falta = cb.reparto_que_falta(actual, set(range(1, 12)), {10, 11, 12}, ALLOCATION_EXCLUDE)
    # Octubre de Cafetería ya está en el cierre: no se suma dos veces. Diciembre no cerró.
    # Lavandería: su 5xxx (lo que vende afuera) sí viene en el cierre; falta su 6 y 7.
    assert falta == {"0220": {11}, "0161": {10, 11}}
    assert cb.reparto_que_falta(actual, set(range(1, 12)), set(), ALLOCATION_EXCLUDE) == {}


def test_una_cuenta_sin_departamento_no_deja_el_mes_en_cero():
    """Owner, 2026-12-29: $126 en 4110-0126 dejaban diciembre ($1,155,475) en $0."""
    assert cb.precierre_sirve(-126.01, 126.0)
    assert cb.precierre_sirve(0.4, 0.0)
    assert not cb.precierre_sirve(-126.01, 0.0)          # diferencia sin explicación
    assert not cb.precierre_sirve(-5000.0, 126.0)        # explica solo una parte
    assert not cb.precierre_sirve(126.0, 126.0)          # de más, no de menos


def test_si_el_precierre_no_sirve_manda_la_auditoria():
    assert cb.auditoria_de_respaldo({10, 11}, {11, 12}, set()) == {12}     # noviembre está cerrado
    assert cb.auditoria_de_respaldo({10, 11}, {11, 12}, {12}) == set()
    assert cb.auditoria_de_respaldo({10, 11}, set(), set()) == set()
