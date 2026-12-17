# -*- coding: utf-8 -*-
"""La celda del mes que se pasó sale pintada, y al abrir sigue pintado lo que lo causó.

Owner, 2026-12-17: *«si salario Rooms es más alto que Forecast y Budget, la celda de
noviembre sale pintada; si bajo, el puesto con desvío; si bajo al GL, la cuenta; y si es
una línea del detalle, esa línea. Que así sea en todos los tabs. Todos los negativos en
rojo»*. Datos inventados.
"""
import io

import openpyxl
import pytest

from app.export.revision_del_mes_xlsx import _MARCA, _NEGATIVO, construir
from app.revision_mes.desvios import marcar
from tests.test_revision_del_mes import AM, L, movimientos
from tests.test_revision_estados import OPEX, SUELDO, cuentas
from app.revision_mes.base import Insumos
from app.revision_mes.hallazgos import armar

DOS = dict(F=True, B=True)


def hoja(*filas, clave="opex", var="var"):
    cols = [dict(t="", f="t", w=20), dict(t="OCT", f="usd", w=9), dict(t="NOV", f="usd", w=9, v="A"), dict(t="Forecast", f="usd", w=9, v="F"),
            dict(t="Budget", f="usd", w=9, v="B"), dict(t="Var vs Budget", f=var, w=9)]
    return dict(clave=clave, cols=cols, filas=[dict(t="n", n=n, v=list(v)) for n, *v in filas])


def marcas(h, hay=DOS):
    return [(f.get("m") or {}).get(2, "") for f in marcar(h, "OCT", hay)["filas"]]


@pytest.mark.parametrize("nov, marca", [(101, "x"), (100, ""), (95, ""), (85, "")])
def test_se_pinta_solo_si_pasa_a_los_dos_aunque_sea_por_poco(nov, marca):
    assert marcas(hoja((0, "Salario", 80, nov, 90, 100))) == [marca]


def test_en_ingreso_lo_malo_es_quedar_por_debajo_de_los_dos():
    assert marcas(hoja((0, "a", 0, 80, 90, 100), (0, "b", 0, 95, 90, 100), (0, "c", 0, 120, 90, 100), var="fav")) == ["x", "", ""]


def test_una_version_sin_datos_no_cuenta_como_presupuesto_de_cero():
    assert marcas(hoja((0, "a", 0, 95, 0, 100)), dict(F=False, B=True)) == [""]
    assert marcas(hoja((0, "a", 0, 95, 0, 0)), dict(F=False, B=False)) == [""]


def test_al_abrir_se_pinta_lo_que_explica_el_desvio_hasta_la_ultima_linea():
    h = hoja((0, "Rooms", 300, 420, 400, 390), (1, "6000", 300, 420, 400, 390),
             (2, "Puesto que subió", 100, 200), (3, "quincena vieja", 100, None), (3, "quincena 1", None, 90), (3, "quincena 2", None, 110),
             (2, "Puesto igual", 200, 220), (3, "quincena", None, 220))
    assert marcas(h) == ["x", "x", "x", "", "", "x", "", ""]       # la quincena 2 sola ya explica los 20


def test_si_una_linea_no_alcanza_se_pintan_las_que_hagan_falta():
    h = hoja((0, "7065", 0, 300, 100, 100), (1, "a", None, 150), (1, "b", None, 120), (1, "c", None, 30))
    assert marcas(h) == ["x", "x", "x", ""]


def test_una_factura_que_no_llego_se_pinta_de_otro_color():
    h = hoja((0, "7160 Luz", 900, 0, 1000, 1000), (1, "ICE", 900, None), (1, "otra", None, 10))
    assert marcas(h) == ["f", "f", ""]


def test_si_la_cuenta_no_se_paso_su_detalle_no_se_pinta():
    assert marcas(hoja((0, "7065", 0, 90, 100, 100), (1, "factura", None, 90))) == ["", ""]


@pytest.fixture(scope="module")
def libro():
    a, p = cuentas(900, 320, 200), cuentas(1000, 250, 200)
    mayor = {AM: movimientos([L(SUELDO, 320, as_="3", prov="ORDINARIO", o="PLA"), L(OPEX, 260, as_="4", prov="Proveedor SA", o="CXP"),
                              L(OPEX, -60, as_="5", prov="Nota de crédito", o="CXP")], AM, 450.0, {"0111": "0110"})}
    datos = dict(C=a, B=cuentas(1000, 300, 300), F=cuentas(1000, 310, 300), P=a, Y1=[], Y2=[])
    r = armar(Insumos(*AM, mayor, gl=dict(A=a, P=p, B=datos["B"], F=datos["F"]), pl=datos, version=dict(A="Pre-Cierre", P="Pre-Cierre")))
    return r, openpyxl.load_workbook(io.BytesIO(construir(r)))


def color(x):
    return x.fill.fgColor.rgb[-6:] if x.fill.fill_type else ""


def test_en_el_excel_va_pintado_en_todas_las_hojas_con_presupuesto(libro):
    """Salario 320 contra 310 y 300: se pinta aunque el Estado lo tolere."""
    _, wb = libro
    for hoja_ in ("Payroll por departamento", "Payroll por puesto", "P&L del mes", "Departamento por cuenta", "Planilla por cuenta"):
        ws = next((w for w in wb if w.title.startswith(hoja_[:18])), None)
        assert ws is not None, (hoja_, wb.sheetnames)
        col = next(x.column for x in ws[4] if str(x.value).endswith("NOV"))
        assert _MARCA["x"] in {color(ws.cell(row=i, column=col)) for i in range(5, ws.max_row + 1)}, hoja_
    ws = wb["Payroll por departamento"]
    pintadas = [ws.cell(row=i, column=1).value for i in range(5, ws.max_row + 1) if color(ws.cell(row=i, column=3)) == _MARCA["x"]]
    assert any(x.startswith("Rooms") for x in pintadas) and any(x.startswith("6000") for x in pintadas) and any("ORDINARIO" in x for x in pintadas)


def test_todo_negativo_va_en_rojo_y_ningun_positivo(libro):
    _, wb = libro
    vistos = 0
    for ws in wb:
        for f in ws.iter_rows(min_row=5):
            for x in f:
                if isinstance(x.value, (int, float)) and x.number_format != "General" and x.font.color.rgb[-6:] != "FFFFFF":
                    rojo = x.font.color.rgb[-6:] == _NEGATIVO
                    if x.number_format.endswith(";0"):
                        continue                      # los renglones que tienen que dar cero
                    assert rojo == (x.value < 0), (ws.title, x.coordinate, x.value)
                    vistos += rojo
    assert vistos
