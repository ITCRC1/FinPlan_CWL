# -*- coding: utf-8 -*-
"""El libro de la Revisión del Mes, por el lado de quien lo revisa.

Owner, 2026-12-17: *«me gusta más revisarlo en Excel… que la experiencia sea fácil,
placentera y que no sea complicado»*.

Lo que se cuida: que un enlace no lleve a una fila escondida, que el «+» abra de a
un nivel, que la lista de movimientos sume lo mismo que el P&L y que los hallazgos
se puedan filtrar. Todos los datos son inventados.
"""
import io

import openpyxl
import pytest

from app.export.revision_del_mes_xlsx import construir
from tests.test_revision_estados import MAYOR, cuentas, correr
from tests.test_revision_del_mes import L


@pytest.fixture(scope="module")
def libro():
    r = correr(B=cuentas(1000, 250, 20), A=cuentas(1000, 300, 5200),
               mayor=[*MAYOR, L("7065-0110-801-000-000-00-00", 5000, as_="1731", prov="Otro SA", o="CXP", ref="Jabón"),
                      L("4999-0220-999-000-000-00-00", -70, as_="8", prov="Distribución cafetería")])
    return r, openpyxl.load_workbook(io.BytesIO(construir(r)))


def test_abre_en_inicio_y_desde_ahi_se_llega_a_todas_las_hojas(libro):
    _, wb = libro
    assert wb.active.title == "Inicio"
    van = {x.hyperlink.location.rsplit("!", 1)[0].strip("'") for f in wb["Inicio"].iter_rows() for x in f if x.hyperlink}
    assert van == set(wb.sheetnames) - {"Inicio"}


def test_ningun_enlace_lleva_a_una_fila_escondida_ni_a_una_hoja_que_no_esta(libro):
    _, wb = libro
    for ws in wb:
        for f in ws.iter_rows():
            for x in f:
                if x.hyperlink:
                    h, c = x.hyperlink.location.rsplit("!", 1)
                    destino = wb[h.strip("'").replace("''", "'")][c]
                    assert not destino.parent.row_dimensions[destino.row].hidden, (ws.title, x.coordinate)


def test_los_hallazgos_son_una_lista_que_se_filtra_y_se_marca(libro):
    r, wb = libro
    ws = wb["Hallazgos"]
    filas = list(ws.iter_rows(min_row=5, values_only=True))
    assert len(filas) == r["hallazgos"]["total"] > 0 and all(f[1] for f in filas)
    assert ws.auto_filter.ref and ws.data_validations.dataValidation[0].formula1 == '"Sí,Preguntar,Pendiente"'
    x = next(ws.cell(row=i, column=6) for i in range(5, ws.max_row + 1) if ws.cell(row=i, column=6).value == 7065)
    h, c = x.hyperlink.location.rsplit("!", 1)
    assert str(wb[h.strip("'")][c].value).startswith("7065")


def test_los_movimientos_suman_lo_que_dice_el_pl(libro):
    _, wb = libro
    suma = {}
    for f in wb["Movimientos"].iter_rows(min_row=5, values_only=True):
        suma[f[1][0]] = suma.get(f[1][0], 0) + f[8]
    assert suma == {"4": 1000, "6": 300, "7": 5200, "R": -70}      # el reparto no es ingreso


def test_por_puesto_abre_en_los_puestos_y_de_ahi_a_la_cuenta_y_al_detalle(libro):
    """Owner, 2026-12-17: «debería ser puesto, más abajo detalle por GL y más abajo detalle»."""
    _, wb = libro
    ws = wb["Payroll por puesto"]
    filas = [(ws.cell(row=i, column=1), ws.row_dimensions[i]) for i in range(5, ws.max_row + 1)]
    _, sub, puesto, cuenta, detalle = filas[:5]
    assert sub[0].value == "Front Desk"
    assert [d.outlineLevel or 0 for _, d in filas[:5]] == [0, 1, 2, 3, 4]
    assert [bool(d.hidden) for _, d in filas[:5]] == [False, False, False, True, True]
    assert puesto[0].font.b and not cuenta[0].font.b
    assert cuenta[0].value.startswith("6000")
    cols = [c.value for c in ws[4]]
    assert ws.cell(row=8, column=cols.index("Salario bruto") + 1).value == ws.cell(row=8, column=cols.index("Total NOV") + 1).value == 300
    assert cols[:4] == ["Puesto", "Código", "Subdepartamento", "Plazas Budget"] and ws.cell(row=7, column=2).value == "0111-501"
    assert detalle[0].value == "ORDINARIO · 05/11/26"


def test_cada_mas_abre_un_solo_nivel(libro):
    """Un renglón con hijos escondidos va marcado como cerrado; si no, al abrirlo Excel despliega hasta el fondo."""
    _, wb = libro
    ws, vistos = wb["P&L del mes"], 0
    for i in range(5, ws.max_row):
        a, b = ws.row_dimensions[i], ws.row_dimensions[i + 1]
        if (b.outlineLevel or 0) > (a.outlineLevel or 0) and b.hidden:
            vistos += 1
            assert a.collapsed and (b.outlineLevel or 0) == (a.outlineLevel or 0) + 1, i
    assert vistos
