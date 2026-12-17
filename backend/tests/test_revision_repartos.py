# -*- coding: utf-8 -*-
"""Cafetería y Lavandería tienen que cerrar en cero, y lo repartido tiene que llegar completo.

Owner, 2026-12-17: *«ingreso, costo, payroll y opex, esto debe dar cero»* · *«y abajo
cómo se repartió entre los departamentos, versus Forecast y Budget»*. Datos inventados.
"""
import io

import openpyxl

from app.export.revision_del_mes_xlsx import construir
from tests.test_revision_estados import c, correr

QUEDA, FALTA = "QUEDA: ingreso menos gasto (debe dar 0)", "DIFERENCIA: lo repartido menos lo cargado (debe dar 0)"


def cafe(reparte=-100, rooms=60, tours=40, m="m11"):
    ov = ("OVERHEAD EXPENSES", "OVERHEAD", "Cafeteria")
    x = [c("0220", "5420", "OVERHEAD COST OF SALES", "OVERHEAD", "Cafetería Cost", "COST_OF_SALES", **{m: 50}),
         c("0220", "6000", *ov, "PAYROLL", **{m: 30}), c("0220", "7380", *ov, "OPERATING_EXPENSES", **{m: 20}),
         c("0110", "6025", "OPERATING EXPENSES", "OPEXP", "Rooms", "PAYROLL", **{m: rooms}),
         c("0150", "6025", "OPERATING EXPENSES", "OPEXP", "Tours", "PAYROLL", **{m: tours})]
    return x + ([c("0220", "4999", *ov, "ALLOCATIONS", **{m: reparte})] if reparte else [])


def hoja(r, clave="cafeteria"):
    h = next(x for x in r["hojas"] if x["clave"] == clave)
    return h, {f["v"][0]: f["v"] for f in h["filas"]}


def test_un_reparto_bien_hecho_queda_en_cero_y_dice_cuanto_le_toco_a_cada_uno():
    r = correr(A=cafe(), B=cafe(-100, 70, 30))
    h, v = hoja(r)
    assert v[QUEDA][2] == v[FALTA][2] == 0 and v[QUEDA][12] == v[FALTA][12] == "OK"
    assert v["Costo de ventas"][2] == 50 and v["Payroll"][2] == 30 and v["Opex"][2] == 20
    rooms = v["Rooms"]
    assert (rooms[2], rooms[4], rooms[5]) == (60, 70, -10)         # mes, Budget, diferencia
    assert (rooms[9], rooms[11]) == (.6, .7)                       # qué parte le tocó
    assert rooms[3] is None                                        # sin Forecast no es cero: es vacío
    assert r["repartos"][0]["ok"]


def test_si_reparte_de_menos_la_hoja_no_dice_ok():
    r = correr(A=cafe(-90, 54, 36), B=cafe())
    _, v = hoja(r)
    assert v[QUEDA][2] == -10 and v[QUEDA][12] == "VER NOV"
    assert v[FALTA][12] == "OK" and not r["repartos"][0]["ok"]


def test_lo_que_no_llega_a_ningun_departamento_se_ve_aunque_el_neto_de_cero():
    r = correr(A=cafe(), B=cafe(-100, 60, 25))
    h, v = hoja(r)
    assert v[QUEDA][12] == "OK" and v[FALTA][4] == 15 and v[FALTA][12] == "VER Budget"
    assert any(f["t"] == "nota" and "Budget" in f["v"][0] for f in h["filas"])


def test_si_falta_el_gasto_del_departamento_se_dice_que_no_se_puede_validar():
    """Los Actual viejos se cargaron sin Cafetería ni Lavandería: no es que no hayan repartido."""
    r = correr(A=[x for x in cafe() if x["dept"] != "0220"], B=cafe())
    h, v = hoja(r)
    assert v[FALTA][12] == "OK" and not r["repartos"][0]["ok"]
    assert any("no se puede validar" in (f["v"][0] or "") for f in h["filas"])


def test_el_excel_trae_las_dos_hojas_con_el_cero_a_la_vista():
    wb = openpyxl.load_workbook(io.BytesIO(construir(correr(A=cafe(), B=cafe()))))
    assert {"Cafetería empleados", "Lavandería"} <= set(wb.sheetnames)
    ws = wb["Cafetería empleados"]
    i = next(i for i in range(5, ws.max_row + 1) if ws.cell(row=i, column=1).value == QUEDA)
    assert ws.cell(row=i, column=3).value == 0 and ws.cell(row=i, column=3).number_format.endswith(";0")
