# -*- coding: utf-8 -*-
"""Control del Budget por departamento (owner, 2026-12-11) — la parte pura."""
import inspect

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


def test_las_unidades_del_owner():
    reglas = cb.config_del_hotel("CWL")["reglas"]
    cad = {"0122": ["0122", "0120"], "0123": ["0123", "0120"], "0120": ["0120"],
           "0113": ["0113", "0110"], "0110": ["0110"], "0115": ["0115", "0110"], "0200": ["0200"]}
    u = lambda d, c: cb.unidad_de(cad[d], c, reglas)[0]
    # Cocina y Restaurante comparten la unidad de gasto de A&B.
    assert u("0120", "5101") == "0120" and u("0120", "5150") == "0120"
    assert u("0122", "6000") == "0120" and u("0123", "6000") == "0120"
    # Housekeeping: los gastos generales de Rooms y su gente; las comisiones quedan en Rooms.
    assert u("0110", "7065") == "0113"
    assert u("0113", "6000") == "0113"
    assert u("0110", "7080") == "0110"
    assert u("0110", "6000") == "0110"
    # Villas aparte; lo demás cae en su raíz.
    assert u("0115", "7250") == "0115"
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
    assert fuente.count("cb.es_opex(") >= 3, "resumen, exceso y anticipo filtran por OPEX"
    # Los correos llegan a gerentes: sin nombres de personas.
    texto = inspect.getsource(api._texto_exceso) + inspect.getsource(api._texto_anticipo)
    assert "p['nombre']" not in texto and "p['apellidos']" not in texto
