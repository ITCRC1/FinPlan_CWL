# -*- coding: utf-8 -*-
"""LOS SUPUESTOS DEL INGRESO SE PUEDEN ABRIR POR MES.

Owner, 2026-12-11: «necesito poder cambiar los supuestos en forma mensual…
no todos los meses se comportan igual» · «y que cuando se corra vaya a buscar su
parámetro su respectivo mes».

Lo que cuidan estas pruebas:
  1. Sin meses escritos el ingreso es EXACTAMENTE el de antes (cero centavos).
  2. Cada mes toma SU valor; los meses vacíos, el anual.
  3. Las tarifas del paquete del mes se aplican contra la anual del paquete.
  4. Beverage % de Food por mes; si solo cambia el Food, el Beverage lo sigue.
  5. Sustainability: tarifa del mes y % que no paga del mes.
  6. Retail % de Rooms por mes.
  7. Datos inválidos se rechazan; un JSON viejo (sin `mensual`) sigue valiendo.
  8. El motor busca el contexto del mes en el recálculo.
"""
import inspect
import json
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.engine import recalculate as rc
from app.engine import supuestos_ingreso as SI
from app.engine.revenue_calculator import RevenueResult

RACKS = {"food": 126, "tours": 342, "transport": 150, "sust_rate": 30.97}


def _anio():
    return {m: RevenueResult(month=m, year=2027, rooms=Decimal("1000"), food=Decimal("300"),
                             beverage=Decimal("102"), activities=Decimal("200"),
                             transport=Decimal("100"), sustainability=Decimal("50"),
                             retail=Decimal("13"), innoceana=Decimal("0"), spa=Decimal("40"))
            for m in range(1, 13)}


def _vals(r):
    return {m: rc.revenue_line_dict(x) for m, x in r.items()}


def _meses(**por_mes):
    """{supuesto: {mes: valor}} → la forma guardada de 12 valores."""
    return {k: [v.get(m) for m in range(1, 13)] for k, v in por_mes.items()}


def test_guardar_sin_meses_no_mueve_un_centavo():
    base, r = _anio(), _anio()
    sup = SI.validar({"no_consume_pct": 7, "mensual": {"food_rate": [None] * 12}})
    assert sup["mensual"] == {}                       # un supuesto sin meses no se guarda
    SI.aplicar(base, SI.validar({"no_consume_pct": 7}))
    SI.aplicar(r, sup, ctx={"np_anual": 10, "racks": RACKS})
    assert _vals(r) == _vals(base)


def test_cada_mes_toma_su_no_consume():
    r = _anio()
    SI.aplicar(r, SI.validar({"no_consume_pct": 7, "mensual": _meses(no_consume_pct={3: 0, 7: 15})}))
    assert r[1].food == Decimal("279.00")             # anual 7 %
    assert r[3].food == Decimal("300")                # marzo 0 %
    assert r[7].food == Decimal("255.00")             # julio 15 %
    assert r[7].transport == Decimal("85.00")


def test_la_tarifa_del_mes_se_aplica_contra_la_anual():
    r = _anio()
    sup = SI.validar({"mensual": _meses(food_rate={1: 138.6}, tours_rate={1: 376.2})})
    SI.aplicar(r, sup, ctx={"racks": RACKS})
    assert r[1].food == Decimal("330.00")             # +10 %
    assert r[1].beverage == Decimal("112.20")         # sigue al Food
    assert r[1].activities == Decimal("220.00")       # +10 %
    assert r[2].food == Decimal("300")                # febrero intacto


def test_sin_tarifa_anual_no_se_inventa_base():
    r = _anio()
    SI.aplicar(r, SI.validar({"mensual": _meses(food_rate={1: 200})}), ctx={})
    assert r[1].food == Decimal("300")


def test_beverage_pct_del_mes():
    r = _anio()
    SI.aplicar(r, SI.validar({"mensual": _meses(bev_pct={12: 40})}))
    assert r[12].beverage == Decimal("120.00")
    assert r[11].beverage == Decimal("102")


def test_sustainability_tarifa_y_no_paga_del_mes():
    r = _anio()
    sup = SI.validar({"mensual": _meses(sust_no_paga_pct={2: 20}, sust_rate={3: 33.0})})
    SI.aplicar(r, sup, ctx={"np_anual": 10, "racks": RACKS})
    assert r[2].sustainability == Decimal("44.44")    # 50 × 0,80 / 0,90
    assert r[3].sustainability == Decimal(str(round(50 * 33 / 30.97, 2)))
    assert r[4].sustainability == Decimal("50")


def test_retail_pct_por_mes():
    r = _anio()
    sup = SI.validar({"retail_modo": "pct_rooms", "retail_pct": 1.16,
                      "mensual": _meses(retail_pct={6: 2})})
    SI.aplicar(r, sup)
    assert r[1].retail == Decimal("11.60")
    assert r[6].retail == Decimal("20.00")


@pytest.mark.parametrize("malo", [
    {"mensual": {"no_consume_pct": [1] * 11}},
    {"mensual": {"no_existe": [None] * 12}},
    {"mensual": {"no_consume_pct": [100] + [None] * 11}},
    {"mensual": {"food_rate": ["abc"] + [None] * 11}},
    {"mensual": [1, 2]},
])
def test_mensual_invalido_se_rechaza(malo):
    with pytest.raises(SI.SupuestoInvalido):
        SI.validar(malo)


def test_un_json_viejo_sin_mensual_sigue_valiendo():
    viejo = SimpleNamespace(supuestos_json=json.dumps({"no_consume_pct": 7}))
    sup = SI.leer(viejo)
    assert sup["no_consume_pct"] == 7 and sup["mensual"] == {}


def test_leer_no_comparte_el_diccionario_por_defecto():
    a = SI.leer(None)
    a["mensual"]["x"] = 1
    assert SI.DEFECTO["mensual"] == {}


def test_el_recalculo_busca_el_parametro_de_cada_mes():
    src = inspect.getsource(rc.load_revenue_results)
    assert "ctx=await contexto_supuestos" in src
    assert "SI.leer(sm)" in src
