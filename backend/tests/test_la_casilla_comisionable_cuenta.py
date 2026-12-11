# -*- coding: utf-8 -*-
"""LA CASILLA «COMISIONABLE» DEL PAQUETE MUEVE EL INGRESO.

Owner, 2026-12-10: «¿por qué no tiene check sustainability fee?». El
Sustainability no comisiona (lo paga el huésped en el hotel) y su casilla venía
bien sin marcar, pero el motor no la leía: Food, Tours y Transporte llevaban el
factor neto siempre y el Sustainability nunca, por regla fija. La casilla era
decorativa. Ahora manda ella; vacía, la regla de siempre.
"""
from decimal import Decimal
from types import SimpleNamespace

from app.engine.revenue_calculator import calculate_revenue


def _rc():
    # rack 100, neta 80 → factor neto efectivo 0.8; 10 noches × 2 pax.
    return SimpleNamespace(room_type_id="rt1", rack_rate=Decimal("100"), net_rate=Decimal("80"),
                           pax_per_room=Decimal("2"))


def _ob():
    return SimpleNamespace(room_type_id="rt1", rooms_occupied=Decimal("10"))


def _pkg(comp, tarifa, comisiona):
    return SimpleNamespace(component=comp, rate_per_pax_night=Decimal(tarifa),
                           is_commissionable=comisiona, bev_food_ratio=None)


def _mes(pkgs):
    return calculate_revenue(month=1, year=2027, rate_cards=[_rc()], occ_budgets=[_ob()], channels=[],
                             pkg_configs=pkgs, other_revenues=[], room_type_units={"rt1": 1})


def test_con_las_casillas_de_siempre_el_ingreso_no_cambia():
    r = _mes([_pkg("FOOD", "10", True), _pkg("ACTIVITIES", "5", True),
              _pkg("TRANSPORT", "4", True), _pkg("SUSTAINABILITY", "3", False)])
    # 20 pax-noche
    assert r.food == Decimal("160.00")            # 20 × 10 × 0.8
    assert r.activities == Decimal("80.00")       # 20 × 5 × 0.8
    assert r.transport == Decimal("64.00")        # 20 × 4 × 0.8
    assert r.sustainability == Decimal("60.00")   # 20 × 3, sin factor


def test_desmarcar_food_le_quita_la_comision():
    r = _mes([_pkg("FOOD", "10", False)])
    assert r.food == Decimal("200.00")


def test_marcar_sustainability_le_aplica_la_comision():
    r = _mes([_pkg("SUSTAINABILITY", "3", True)])
    assert r.sustainability == Decimal("48.00")


def test_casilla_vacia_usa_la_regla_de_siempre():
    r = _mes([_pkg("FOOD", "10", None), _pkg("SUSTAINABILITY", "3", None)])
    assert r.food == Decimal("160.00") and r.sustainability == Decimal("60.00")
