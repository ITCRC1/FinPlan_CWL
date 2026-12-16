# -*- coding: utf-8 -*-
"""EL % QUE NO CONSUME PUEDE SER PROPIO DE CADA LÍNEA.

Owner, 2026-12-15: Tours no crecía contra el forecast porque el 15 % que no consume
era uno solo para Food, Beverage, Tours y Transporte. «Déjalo en 3 %».

  1. Vacío = el general: no se mueve un centavo.
  2. El propio de Tours mueve solo Tours y solo en su mes.
  3. 0 % propio es 0 %, no «vacío».
  4. Con las perillas que recibe, la cuenta del libro de Excel sigue cuadrando.
"""
from decimal import Decimal as D

import pytest

from app.engine import recalculate as rc
from app.engine import supuestos_ingreso as SI
from app.engine.revenue_calculator import RevenueResult

LINEAS = tuple(SI.NO_CONSUME_LINEA.values())


def _anio():
    return {m: RevenueResult(month=m, year=2027, rooms=D("1000"), food=D("100800"), beverage=D("34272"),
                             activities=D("91200"), transport=D("40000"), sustainability=D("27873"))
            for m in range(1, 13)}


def _m(**por_mes):
    return {k: [v.get(m) for m in range(1, 13)] for k, v in por_mes.items()}


def _aplica(mensual):
    r = _anio()
    SI.aplicar(r, SI.validar({"no_consume_pct": 7, "mensual": mensual}))
    return r


def test_vacio_es_el_general():
    base = _aplica(_m(no_consume_pct={1: 15}))
    r = _aplica({**_m(no_consume_pct={1: 15}), **{k: [None] * 12 for k in SI.NO_CONSUME_LINEA}})
    assert {m: rc.revenue_line_dict(x) for m, x in r.items()} == {m: rc.revenue_line_dict(x) for m, x in base.items()}
    assert r[1].activities == D("77520.00") and r[2].activities == D("84816.00")


@pytest.mark.parametrize("clave,linea", SI.NO_CONSUME_LINEA.items())
def test_el_propio_mueve_solo_su_linea_y_su_mes(clave, linea):
    general = _m(no_consume_pct={1: 15, 2: 15})
    base, r = _aplica(general), _aplica({**general, **_m(**{clave: {1: 3}})})
    assert getattr(r[1], linea) == (getattr(_anio()[1], linea) * D("0.97")).quantize(D("0.01"))
    for m in range(1, 13):
        for otra in (*LINEAS, "rooms", "sustainability"):
            if (m, otra) != (1, linea):
                assert getattr(r[m], otra) == getattr(base[m], otra), (m, otra)


def test_cero_propio_es_cero_y_no_vacio():
    r = _aplica(_m(no_consume_pct={1: 15}, no_consume_tours_pct={1: 0}))
    assert r[1].activities == D("91200") and r[1].food == D("85680.00")


def test_tours_del_hotel_se_suma_al_paquete_y_solo_a_tours():
    general = _m(no_consume_pct={1: 15}, no_consume_tours_pct={1: 3})
    base, r = _aplica(general), _aplica({**general, **_m(tours_hotel_pct={1: 15})})
    assert base[1].activities == D("88464.00") and r[1].activities == D("101733.60")
    for m in range(1, 13):
        a, b = rc.revenue_line_dict(base[m]), rc.revenue_line_dict(r[m])
        assert {k for k in a if a[k] != b[k]} == ({"activities"} if m == 1 else set())


def test_fuera_de_rango_se_rechaza():
    with pytest.raises(SI.SupuestoInvalido):
        SI.validar({"mensual": {"no_consume_tours_pct": [100] + [None] * 11}})


def test_el_libro_de_excel_sigue_cuadrando():
    """El libro aplica UN % a las cuatro líneas; la diferencia le llega en la tarifa."""
    sup = SI.validar({"mensual": _m(no_consume_pct={1: 15}, no_consume_tours_pct={1: 3}, tours_hotel_pct={1: 15},
                                    no_consume_food_pct={2: 5}, no_consume_bev_pct={2: 8})})
    r = _anio()
    SI.aplicar(r, sup)
    motor = {"food": 126.0, "tours": 114.0, "transport": 50.0, "sust_rate": 27.873, "bev": 34.0}
    p = SI.perillas_por_mes(sup, motor, {"np_anual": 10, "racks": {}}, 3)
    assert p["no_consume_tours_pct"][:2] == [3.0, 0.0] and "no_consume_transport_pct" not in p
    assert p["tours"][1] == 342.0                      # sin % propio, la tarifa va intacta
    for m in (1, 2, 3):
        i, k = m - 1, 1 - p["no_consume_pct"][m - 1] / 100
        food = 1000 * p["food"][i] * 0.8 * k
        for linea, v in {"food": food, "beverage": food * p["bev_ratio"][i] / 100,
                         "activities": 1000 / 3 * p["tours"][i] * 0.8 * k,
                         "transport": 1000 / 3 * p["transport"][i] * 0.8 * k}.items():
            assert abs(float(getattr(r[m], linea)) - v) < 0.011, (m, linea)
