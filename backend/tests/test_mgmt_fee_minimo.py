# -*- coding: utf-8 -*-
"""Management fee: un mínimo en USD por mes, como piso del % del ingreso.

Owner, 2026-12-10, en la pantalla de Management Fees del Budget 2027: *«no tengo
espacio para poner algo de management fee manual, ya que si no hay revenue en el
mes se cobra al menos 5K»*.

La regla es un PISO: fee = max(ingreso × %, mínimo). Un mes con ingreso alto no
cambia; un mes cerrado (octubre) cobra el mínimo.
"""
import inspect
from decimal import Decimal
from pathlib import Path

from app.engine import pl_engine
from app.engine.pl_engine import ManualInputs, calculate_full_pl, get_line


def _pl(revenue: str, pct: str, minimo: str):
    return calculate_full_pl(
        revenue_by_line={"rooms": Decimal(revenue)},
        payroll_by_dept={}, cos_by_dept={}, opex_by_dept={},
        manual=ManualInputs(mgmt_fee_pct_3=Decimal(pct), mgmt_fee_min=Decimal(minimo)),
    )


def test_un_mes_sin_ingreso_cobra_el_minimo():
    assert get_line(_pl("0", "0.03", "5000"), "MGMT_FEE") == Decimal("5000")


def test_si_el_porcentaje_da_mas_manda_el_porcentaje():
    # 3% de 222.863,06 = 6.685,89 > 5.000
    assert get_line(_pl("222863.06", "0.03", "5000"), "MGMT_FEE") == Decimal("6685.8918")


def test_si_el_porcentaje_da_menos_sube_al_minimo():
    assert get_line(_pl("100000", "0.03", "5000"), "MGMT_FEE") == Decimal("5000")


def test_sin_minimo_no_cambia_nada():
    assert get_line(_pl("100000", "0.03", "0"), "MGMT_FEE") == Decimal("3000")


def test_el_camino_del_mapeo_aplica_el_mismo_piso():
    """El Budget con checkbooks se arma por `calculate_budget_pl_from_mapping`:
    si ahí no estuviera el piso, la pantalla diría 5.000 y el P&L cero."""
    src = inspect.getsource(pl_engine.calculate_budget_pl_from_mapping)
    assert 'seeds["MGMT_FEE_3"] = max(seeds["MGMT_FEE_3"], _d(manual.mgmt_fee_min))' in src


def test_el_motor_lee_el_minimo_guardado():
    from app.engine import recalculate
    assert "mgmt_fee_min=row.mgmt_fee_min" in inspect.getsource(recalculate.manual_for)


def test_guardar_un_campo_no_pisa_los_demas():
    """Los 12 meses del P&L guardan UN porcentaje por vez. Con `model_dump()` a
    secas eso ponía en cero el mínimo y el capital reserve de ese mes."""
    from app.api import pl_api
    assert "model_dump(exclude_unset=True)" in inspect.getsource(pl_api.upsert_manual_input)


def test_la_pantalla_tiene_la_fila_del_minimo():
    raiz = Path(__file__).resolve().parents[2] / "frontend"
    p = (raiz / "app" / "nonop" / "management-fees" / "page.tsx").read_text(encoding="utf-8")
    assert "mgmt_fee_min: String(minFee[m - 1] || 0)" in p
    assert "Math.max(revByMonth[i] * (pct3[i] || 0) / 100, minFee[i] || 0)" in p
