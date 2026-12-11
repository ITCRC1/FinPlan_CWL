# -*- coding: utf-8 -*-
"""Wellness: un ingreso del Spa que se digita a mano, en su propia cuenta.

Owner, 2026-12-10, en la pantalla del Spa: *«necesito crear una cuenta adicional
de ingreso en Spa llamado Wellness … voy a poner un monto manual»*.

La línea WELLNESS va en la cuenta 4213 del departamento 0140 y cae en la línea
Spa del P&L (REV_SPA), igual que Food/Beverage/Misc caen en F&B. Tiene que
llegar al P&L en los DOS modos del escenario: por eso se guarda con
`persistir_ingreso_de_driver`, como el Spa y el Club.
"""
import inspect
import json
from decimal import Decimal
from pathlib import Path

from app.engine import pl_engine, revenue_calculator
from app.engine.recalculate import revenue_line_dict
from app.models.revenue_entry import REVENUE_LINES, REVENUE_LINE_ACCOUNT, REVENUE_LINE_LABELS
from app.models.revenue_other import OTHER_REVENUE_LINES


def test_es_una_linea_de_ingreso_con_su_cuenta():
    assert "WELLNESS" in REVENUE_LINES
    assert REVENUE_LINE_ACCOUNT["WELLNESS"] == ("0140", "4213")
    assert "Wellness" in REVENUE_LINE_LABELS["WELLNESS"]


def test_es_un_monto_manual_en_modo_drivers():
    """Si no estuviera entre las líneas planas, en modo drivers el motor no la
    leería de `RevenueOther` y el P&L seguiría en cero sin avisar."""
    assert "WELLNESS" in OTHER_REVENUE_LINES


def test_cae_en_la_linea_spa_del_pl():
    assert pl_engine.REVENUE_LINE_TO_REPORT_LINE["wellness"] == "REV_SPA"


def test_el_motor_la_suma_al_ingreso_total():
    r = revenue_calculator.RevenueResult(month=1, year=2027)
    r.spa = Decimal("1000"); r.wellness = Decimal("250")
    assert r.total_revenue == Decimal("1250")
    assert revenue_line_dict(r)["wellness"] == Decimal("250")


def test_el_mapeo_del_seed_la_manda_al_spa():
    """El seed manda sobre `account_mapping` en cada deploy: si la cuenta no está
    en el JSON, el Actual de Integrity con 4213 quedaría sin línea."""
    p = Path(__file__).resolve().parents[1] / "app" / "seed_data" / "mapping_pl.json"
    filas = [r for r in json.loads(p.read_text(encoding="utf-8"))["account_mapping"]
             if r["account_code"] == "4213"]
    assert len(filas) == 1
    f = filas[0]
    assert (f["dept_code"], f["report_line_code"], f["report_id"]) == ("0140", "REV_SPA", "P&L_DETAIL_OWNERS")


def test_el_guardar_del_spa_la_deposita_por_el_camino_de_los_drivers():
    from app.api import revenue_api
    src = inspect.getsource(revenue_api.bulk_spa_budget)
    assert 'montos["WELLNESS"]' in src and "persistir_ingreso_de_driver(db, scenario, montos)" in src
    # Un cliente viejo que no manda wellness no puede borrarla.
    assert "payload.wellness is not None" in src


def test_la_pantalla_del_spa_la_edita():
    raiz = Path(__file__).resolve().parents[2] / "frontend"
    pantalla = (raiz / "app" / "revenue" / "spa" / "Panel.tsx").read_text(encoding="utf-8")
    assert "setWellCell" in pantalla and "saveSpaBudget(scenarioId, price, months, wellnessN)" in pantalla
