# -*- coding: utf-8 -*-
"""EL COSTO DE VENTAS CON DRIVER SIGUE AL INGRESO EN CADA RECÁLCULO.

Owner, 2026-12-03: subió la ocupación de mayo a agosto y el P&L mostró los meses
en positivo — pero el costo de ventas no se había movido: $765.961 con $416.000
más de ingreso. Food (5101, 30 % de la comida) seguía en $17.992 en mayo cuando
correspondían $22.131. La función que lo calcula existía; solo la llamaba el
botón de la pantalla de costos, no el «Recalcular» del escenario.
"""
import inspect
from decimal import Decimal

import pytest

from app.engine import recalculate as rc
from app.models.cost_entry import CostEntry


class _Escenario:
    def __init__(self):
        self.id = "esc-1"
        self.hotel_id = "CWL"
        self.revenue_source = "drivers"


class _Resultado:
    def __init__(self, food="0", guests="0", rooms_occupied="0", rooms_available=0):
        for campo in ("rooms", "beverage", "activities", "transport", "sustainability", "spa",
                      "retail", "fnb_misc", "innoceana", "laundry", "club", "club_actividad",
                      "club_visitantes"):
            setattr(self, campo, Decimal("0"))
        self.food = Decimal(food)
        self.guests = Decimal(guests)
        self.rooms_occupied = Decimal(rooms_occupied)
        self.rooms_available = rooms_available


class _Sesion:
    """Devuelve las filas que se le dan, filtrando por calc_mode como la consulta real."""
    def __init__(self, filas):
        self.filas = filas

    async def execute(self, _q):
        filas = [f for f in self.filas if f.calc_mode == "DRIVER"]

        class _R:
            def scalars(self_inner):
                class _S:
                    def all(self_s):
                        return filas
                return _S()
        return _R()


def _linea(cuenta, modo, driver="", tasa="0", ref="", monto="0"):
    e = CostEntry(id=cuenta, scenario_id="esc-1", hotel_id="CWL", dept_code="0120", account_code=cuenta,
                  account_name=cuenta, calc_mode=modo, driver_type=driver, driver_pct_or_rate=Decimal(tasa),
                  revenue_line_ref=ref)
    for m in range(1, 13):
        e.set_month(m, Decimal(monto))
        setattr(e, f"rate_{['jan','feb','mar','apr','may','jun','jul','aug','sep','oct','nov','dec'][m - 1]}", None)
    return e


@pytest.mark.asyncio
async def test_el_costo_porcentual_sigue_al_ingreso_del_recalculo():
    food = _linea("5101", "DRIVER", "REVENUE_LINE", "0.30", "FOOD", monto="17992")
    res = {5: _Resultado(food="73769")}
    movidas = await rc.recalcular_costos_con_driver(_Sesion([food]), _Escenario(), res)
    assert movidas == 1
    assert food.get_month(5) == Decimal("22130.70")


@pytest.mark.asyncio
async def test_el_costo_por_huesped_sigue_a_los_huespedes():
    tours = _linea("5350", "DRIVER", "GUESTS", "16", monto="10386")
    res = {5: _Resultado(guests="790")}
    await rc.recalcular_costos_con_driver(_Sesion([tours]), _Escenario(), res)
    assert tours.get_month(5) == Decimal("12640.00")


@pytest.mark.asyncio
async def test_las_lineas_manuales_no_se_tocan():
    manual = _linea("5351", "MANUAL", monto="3900")
    res = {m: _Resultado(food="99999", guests="999") for m in range(1, 13)}
    movidas = await rc.recalcular_costos_con_driver(_Sesion([manual]), _Escenario(), res)
    assert movidas == 0
    assert all(manual.get_month(m) == Decimal("3900") for m in range(1, 13))


@pytest.mark.asyncio
async def test_los_meses_cerrados_no_se_tocan():
    food = _linea("5101", "DRIVER", "REVENUE_LINE", "0.30", "FOOD", monto="100")
    res = {m: _Resultado(food="1000") for m in range(1, 13)}
    await rc.recalcular_costos_con_driver(_Sesion([food]), _Escenario(), res, cerrados={1, 2})
    assert food.get_month(1) == Decimal("100") and food.get_month(2) == Decimal("100")
    assert food.get_month(3) == Decimal("300.00")


def test_el_recalculo_lo_llama_y_antes_de_los_repartos():
    """El centinela: que el paso siga colgado del RECÁLCULO, y antes de los
    repartos (el costo de comida del personal entra al pote de la cafetería).
    Si vuelve a quedar solo detrás del botón de la pantalla de costos, el
    agujero regresa sin que nada falle."""
    fuente = inspect.getsource(rc.recalculate_scenario)
    assert "recalcular_costos_con_driver(" in fuente
    assert fuente.index("recalcular_costos_con_driver(") < fuente.index("_recalc_allocations(")
    assert fuente.index("load_revenue_results(") < fuente.index("recalcular_costos_con_driver(")
