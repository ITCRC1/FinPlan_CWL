# -*- coding: utf-8 -*-
"""Checkbook de Gastos de la Propiedad para Hotel Consolidation (owner, 2026-12-05).

Lo que se cuida: los montos son los guardados (los que siembran el P&L debajo del GOP),
cada fila dice su línea y su detalle, y la puerta es la llave de solo lectura del consolidado.
"""
import pathlib
from decimal import Decimal
from types import SimpleNamespace

from app.api import consolidado_planilla_api as cp

FUENTE = (pathlib.Path(__file__).resolve().parents[1] / "app" / "api" / "consolidado_planilla_api.py").read_text(encoding="utf-8")


def _linea(**kw):
    meses = kw.pop("meses", [Decimal("100")] * 12)
    base = dict(report_line_code="PROPERTY_INSURANCE", account_code="8015", account_name="PROPERTY INSURANCE",
                detail_code="01", detail_desc="Total Risk")
    base.update(kw)
    return SimpleNamespace(**base, get_month=lambda m: meses[m - 1])


def test_la_fila_trae_linea_detalle_y_meses():
    f = cp.filas_nonop([_linea()])[0]
    assert (f["linea"], f["cuenta"], f["detalle_desc"]) == ("PROPERTY_INSURANCE", "8015", "Total Risk")
    assert f["meses"] == [100.0] * 12 and f["anual"] == 1200.0


def test_ordena_por_linea_y_detalle():
    fs = cp.filas_nonop([_linea(report_line_code="RENT", account_code="8000", detail_code="02"),
                         _linea(report_line_code="RENT", account_code="8000", detail_code="01"),
                         _linea()])
    assert [(f["linea"], f["detalle"]) for f in fs] == [("PROPERTY_INSURANCE", "01"), ("RENT", "01"), ("RENT", "02")]


def test_un_mes_vacio_es_cero():
    f = cp.filas_nonop([_linea(meses=[None] * 12, detail_desc=None)])[0]
    assert f["meses"] == [0.0] * 12 and f["detalle_desc"] == ""


def test_va_con_la_llave_del_consolidado_y_solo_lee():
    i = FUENTE.index("async def consolidado_nonop(")
    cuerpo = FUENTE[i:FUENTE.index("@router", i)]
    assert "Depends(lector_del_consolidado)" in cuerpo
    assert "await _escenario(session, year, tipo, version)" in cuerpo
    assert "NonOpEntry.scenario_id == escenario.id" in cuerpo
    assert "commit" not in cuerpo and "add(" not in cuerpo and "delete" not in cuerpo
