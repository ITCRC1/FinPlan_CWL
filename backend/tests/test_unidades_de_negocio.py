# -*- coding: utf-8 -*-
"""Hotel y Villas: consolidado = Hotel + Villas, y cada peso en una sola.

Lo que se rompe callado acá es el reparto: las tres columnas cuadran consigo mismas
aunque una parte esté contada dos veces o en la unidad equivocada.
"""
import inspect
from decimal import Decimal
from types import SimpleNamespace

from app.engine import recalculate as R
from app.engine import unidades as U
from app.engine.revenue_calculator import RevenueResult

D = Decimal


def _mes(noches, huespedes, comida, disponibles=990):
    r = RevenueResult(month=1, year=2027)
    r.rooms_available, r.rooms_occupied, r.guests = disponibles, D(noches), D(huespedes)
    r.food = D(comida)
    return r


TODO = _mes(100, 200, "10000")
SIN = _mes(90, 180, "9000", disponibles=900)      # el hotel sin Villas


def test_el_ingreso_de_villas_es_la_diferencia():
    v = U.ingreso_de_villas(TODO, SIN)
    assert v["food"] == D("1000")
    assert v["spa"] == 0, "un monto fijo no depende del huésped: es del Hotel"


def test_las_noches_de_las_dos_suman_el_total():
    h, v = U.noches(TODO, SIN, U.HOTEL), U.noches(TODO, SIN, U.VILLAS)
    for k in ("rooms_available", "rooms_occupied", "guests"):
        assert h[k] + v[k] == getattr(TODO, k)


def test_las_lineas_de_ingreso_son_las_del_motor():
    """Una línea nueva en el motor que no esté acá le quedaría al Hotel sin avisar."""
    assert set(U.LINEAS) == set(R.revenue_line_dict(TODO))


def _version(**k):
    base = dict(type="BUDGET", source_mode="checkbook", revenue_source="drivers", actuals_through=0)
    return SimpleNamespace(**{**base, **k})


def test_solo_se_separa_lo_que_se_puede_separar():
    assert U.separable(_version())
    assert not U.separable(_version(type="ACTUAL"))
    assert not U.separable(_version(source_mode="imported"))
    assert not U.separable(_version(revenue_source="checkbook"))
    assert not U.separable(_version(type="FORECAST", actuals_through=3))


def test_quitar_villas_no_le_cambia_la_tarifa_al_resto():
    """El factor neto sale de las tarifas. Si `sin_tipos` las filtrara, el paquete de
    los demás huéspedes cambiaría de precio y la diferencia se la llevaría Villas."""
    src = inspect.getsource(R.load_revenue_results)
    assert "o.room_type_id not in sin_tipos" in src
    assert "rc.room_type_id not in sin_tipos" not in src


def test_el_impuesto_de_la_unidad_no_lleva_piso_de_cero():
    """Con piso por unidad, Hotel (en pérdida) + Villas pagaría más que la empresa."""
    from app.api import pl_api
    assert "subido or bool(unidad)" in inspect.getsource(pl_api.get_pl_monthly)
