# -*- coding: utf-8 -*-
"""LOS SUPUESTOS DEL INGRESO (MODO DRIVERS) ESTÁN A LA VISTA Y EL MOTOR LOS USA.

Owner, 2026-12-10: «¿dónde quedó el descuento por los que no pagan, el % de
Retail… todo lo que había en el modelo antiguo?» · «sí, mete todo». Las perillas
del modelo viejo eran la calculadora del modo checkbook; el cálculo por drivers no
las leía (el 3-dic eso fueron $208.052 de diferencia entre los dos modos).

Lo que cuidan estas pruebas:
  1. Sin supuestos guardados el ingreso es EXACTAMENTE el de antes.
  2. % que no consume baja Food, Beverage, Tours y Transporte, y nada más.
  3. Retail/Innoceana como % de Rooms reemplazan el monto manual.
  4. Valores inválidos se rechazan; un JSON roto cae a lo de siempre.
  5. En el checkbook, una línea calculada por supuesto deja de ser «manual».
  6. Guardar mueve el P&L: solo admin y con registro.
"""
import inspect
import json
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.api import revenue_api as ra
from app.engine import recalculate as rc
from app.engine import supuestos_ingreso as SI
from app.engine.revenue_calculator import RevenueResult


def _mes():
    return RevenueResult(month=1, year=2027, rooms=Decimal("1000"), food=Decimal("300"),
                         beverage=Decimal("102"), activities=Decimal("200"), transport=Decimal("100"),
                         sustainability=Decimal("50"), retail=Decimal("13"), innoceana=Decimal("0"),
                         spa=Decimal("40"))


def test_sin_supuestos_el_ingreso_no_cambia():
    r = {1: _mes()}
    antes = rc.revenue_line_dict(r[1])
    SI.aplicar(r, SI.leer(None))
    assert rc.revenue_line_dict(r[1]) == antes


def test_no_consume_baja_las_cuatro_lineas_del_paquete():
    r = {1: _mes()}
    SI.aplicar(r, SI.validar({"no_consume_pct": 7}))
    m = r[1]
    assert (m.food, m.beverage, m.activities, m.transport) == (
        Decimal("279.00"), Decimal("94.86"), Decimal("186.00"), Decimal("93.00"))
    # Lo demás, intacto.
    assert (m.rooms, m.sustainability, m.retail, m.spa) == (
        Decimal("1000"), Decimal("50"), Decimal("13"), Decimal("40"))


def test_retail_como_pct_de_rooms_reemplaza_el_manual():
    r = {1: _mes()}
    SI.aplicar(r, SI.validar({"retail_modo": "pct_rooms", "retail_pct": 1.16}))
    assert r[1].retail == Decimal("11.60")
    assert SI.lineas_calculadas(SI.validar({"retail_modo": "pct_rooms"})) == {"RETAIL"}


def test_la_simulacion_reescala_el_sustainability():
    r = {1: _mes()}
    SI.aplicar(r, SI.leer(None), factor_sust=Decimal("0.9") / Decimal("0.91"))
    assert r[1].sustainability == Decimal("49.45")


@pytest.mark.parametrize("malo", [{"no_consume_pct": 100}, {"no_consume_pct": -1},
                                  {"retail_modo": "otro"}, {"sust_no_paga_pct": "abc"}])
def test_valores_invalidos_se_rechazan(malo):
    with pytest.raises(SI.SupuestoInvalido):
        SI.validar(malo)


def test_un_json_roto_cae_a_lo_de_siempre():
    assert SI.leer(SimpleNamespace(supuestos_json="{no es json")) == SI.DEFECTO
    guardado = SimpleNamespace(supuestos_json=json.dumps({"no_consume_pct": 7}))
    assert SI.leer(guardado)["no_consume_pct"] == 7


def test_el_checkbook_trata_retail_calculado_como_de_drivers():
    assert ra.dueno_de_linea("RETAIL") == "manual"
    assert ra.dueno_de_linea("RETAIL", {"RETAIL"}) == "drivers"
    assert ra.dueno_de_linea("LAUNDRY", {"RETAIL"}) == "manual"


def test_el_motor_aplica_los_supuestos_en_un_solo_lugar():
    src = inspect.getsource(rc.load_revenue_results)
    assert "SI.aplicar" in src and "SI.leer(sm)" in src


def test_guardar_supuestos_es_de_admin_y_queda_registrado():
    src = inspect.getsource(ra.put_supuestos_ingreso)
    assert '!= "admin"' in src and "status_code=403" in src
    assert "registrar_cambio_ingreso" in src and '"supuestos"' in src
    assert "assert_editable" in src


def test_simular_no_escribe():
    src = inspect.getsource(ra.simular_supuestos_ingreso)
    assert "rollback" in src and "commit" not in src


def test_la_migracion_agrega_la_columna():
    import pathlib
    m = (pathlib.Path(__file__).resolve().parents[1] / "alembic" / "versions" / "171_supuestos_del_ingreso.py").read_text(encoding="utf-8")
    assert "supuestos_json" in m and 'down_revision = "170"' in m
