# -*- coding: utf-8 -*-
"""Profit por departamento: revenue menos cost, payroll y opex, y su % contra el ingreso.

Owner, 2026-12-17: *«profit por departamento poniendo revenue, cost, payroll y opex y
total, y % entre total cost e ingreso, incremento versus Forecast y Budget»*. Datos inventados.
"""
import io

import openpyxl

from app.export.revision_del_mes_xlsx import _MARCA, construir
from tests.test_revision_estados import c, correr


def mes(tours=1000, costo=200, planilla=300, opex=100, admin=250, m="m11"):
    return [c("0150", "4400", "REVENUES", "REV_TOURS", "Tours", "REVENUE", **{m: -tours}),
            c("0150", "5351", "COST OF SALES", "COS_TOURS", "Tours Cost", "COST_OF_SALES", **{m: costo}),
            c("0150", "6000", "OPERATING EXPENSES", "OPEX_TOURS", "Tours", "PAYROLL", **{m: planilla}),
            c("0150", "7065", "OPERATING EXPENSES", "OPEX_TOURS", "Tours", "OPERATING_EXPENSES", **{m: opex}),
            c("0180", "7105", "OVERHEAD EXPENSES", "OH_ADMIN", "Administrations", "OPERATING_EXPENSES", **{m: admin})]


def hoja(r):
    h = next(x for x in r["hojas"] if x["clave"] == "pl-profit")
    cols = [x["t"] for x in h["cols"]]
    filas, donde = {}, ""
    for f in h["filas"]:
        if f["t"] == "sec":
            donde = f["v"][0]
        else:
            filas[(donde, f["v"][0])] = dict(zip(cols, f["v"])) | dict(zip(("vb", "pb", "vf", "pf"), f["v"][5:9]), m=f.get("m") or {})
    return h, filas


def test_cada_departamento_con_su_cuenta_completa_y_su_porcentaje():
    r = correr(A=mes(), B=mes(1200, 200, 250, 100, 250))
    h, v = hoja(r)
    nov = "Pre-Cierre NOV"
    t = {k: v[("TOURS (0150)", k)] for k in ("Revenue", "Cost", "Payroll", "Opex", "Total cost", "PROFIT")}
    assert [x[nov] for x in t.values()] == [1000, 200, 300, 100, 600, 400]
    assert t["Total cost"]["% ingreso NOV"] == .6 and t["PROFIT"]["% ingreso NOV"] == .4
    assert (t["Payroll"]["vb"], t["Payroll"]["pb"]) == (50, .2)          # incremento contra Budget
    assert t["Payroll"]["vf"] is None                                    # sin Forecast no se inventa un cero
    assert t["Payroll"]["m"] and t["Revenue"]["m"] and not t["Cost"]["m"]


def test_el_que_no_vende_se_mide_contra_el_ingreso_del_hotel_y_todo_llega_al_gop():
    r = correr(A=mes(), B=mes())
    h, v = hoja(r)
    arriba = "PROFIT DE CADA DEPARTAMENTO"
    assert v[(arriba, "Administration (0180)")]["% ingreso NOV"] == .25
    assert v[(arriba, "Tours (0150)")]["Pre-Cierre NOV"] == 400 and v[(arriba, "GOP")]["Pre-Cierre NOV"] == 150
    assert ("ADMINISTRATION (0180)", "PROFIT") not in v                         # sin ingreso no hay profit que medir
    c_ = next(x for x in r["hojas"] if x["clave"] == "controles")
    assert all(f["v"][4] == "OK" for f in c_["filas"] if str(f["v"][0]).startswith("Profit por departamento"))


def test_va_al_lado_del_pl_del_mes_y_sale_en_el_excel():
    r = correr(A=mes(), B=mes(1200, 150, 250, 100, 250))
    claves = [h["clave"] for h in r["hojas"]]
    assert claves.index("pl-profit") == claves.index("pl-mes") + 1
    ws = openpyxl.load_workbook(io.BytesIO(construir(r)))["Profit por departamento"]
    fila = next(i for i in range(5, ws.max_row + 1) if ws.cell(row=i, column=1).value == "Cost")
    assert ws.cell(row=fila, column=3).fill.fgColor.rgb[-6:] == _MARCA["x"]
