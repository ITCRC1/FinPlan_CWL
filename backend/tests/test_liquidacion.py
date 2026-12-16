# -*- coding: utf-8 -*-
"""La liquidación laboral, contra el «Reporte de obligaciones laborales» del grupo
(corte 16/11/2026). Las filas van sin nombres: solo antigüedad y días."""
from datetime import date
from decimal import Decimal as D

import pytest

from app.engine.liquidacion import (MOTIVOS, Persona, antiguedad, calcular, dias_cesantia,
                                    dias_preaviso)

# (años, meses, días) -> (días de cesantía, días de preaviso) tal como salieron del reporte
REPORTE = [
    ((0, 0, 15), "0", 0), ((0, 2, 15), "0", 0), ((0, 3, 15), "7", 7), ((0, 4, 27), "7", 7),
    ((0, 5, 15), "7", 7), ((0, 6, 2), "14", 15), ((0, 8, 0), "14", 15), ((0, 11, 22), "14", 15),
    ((1, 0, 10), "19.5", 30), ((1, 1, 9), "19.5", 30), ((1, 6, 15), "39.5", 30),
    ((1, 8, 0), "39.5", 30), ((2, 0, 2), "39.5", 30), ((2, 4, 30), "39.5", 30),
    ((2, 8, 13), "60", 30), ((3, 4, 13), "60", 30), ((3, 7, 6), "81", 30), ((4, 0, 15), "81", 30),
    ((4, 9, 5), "102.24", 30), ((5, 1, 2), "102.24", 30), ((5, 8, 0), "123.74", 30),
    ((6, 0, 15), "123.74", 30),
]


@pytest.mark.parametrize("amd,ces,pre", REPORTE)
def test_dias_como_el_reporte_del_grupo(amd, ces, pre):
    assert dias_cesantia(*amd) == D(ces)
    assert dias_preaviso(*amd) == pre


def test_fraccion_de_exactamente_seis_meses_no_cuenta_como_anio():
    """La ley dice «superior a seis meses»."""
    assert dias_cesantia(1, 6, 0) == D("19.5")
    assert dias_cesantia(1, 6, 1) == D("39.5")


def test_el_otro_metodo_y_el_tope_de_ocho_anios():
    assert dias_cesantia(3, 0, 0, "FILA_POR_ANIOS") == D("61.5")
    assert dias_cesantia(20, 0, 0, "FILA_POR_ANIOS") == D("160")
    assert dias_cesantia(20, 0, 0) == D("160")          # ocho filas de 20
    assert dias_cesantia(8, 0, 0) == sum(map(D, "19.5 20 20.5 21 21.24 21.5 22 22".split()))


def test_antiguedad():
    assert antiguedad(date(2025, 3, 16), date(2026, 11, 16)) == (1, 8, 0)
    assert antiguedad(date(2026, 1, 31), date(2026, 2, 28)) == (0, 1, 0)
    assert antiguedad(date(2026, 5, 2), date(2026, 5, 1)) == (0, 0, 0)


def _anio(monto, desde=(2025, 12), hasta=(2026, 11)):
    out, (a, m) = {}, desde
    while (a, m) <= hasta:
        out[(a, m)] = (D(monto), "D")
        a, m = (a + 1, 1) if m == 12 else (a, m + 1)
    return out


def test_un_cierre_de_noviembre_completo():
    c = calcular(Persona(date(2023, 3, 1), D(500000), _anio(600000)), date(2026, 11, 30),
                 vacaciones_dias=D(10))
    assert (c["anios"], c["meses"]) == (3, 8) and c["salario_diario"] == D(20000)
    assert c["aguinaldo"] == D(600000) and c["vacaciones"] == D(200000)
    assert c["cesantia"] == 81 * D(20000) and c["preaviso"] == D(600000)
    assert c["total"] == D(600000 + 200000 + 1620000 + 600000) and c["avisos"] == []


def test_aguinaldo_y_promedio_con_el_mes_cortado_a_la_mitad():
    """Fila de Oxygen: diciembre a setiembre reales, octubre completo y medio noviembre."""
    s = dict(zip([(2025, 12)] + [(2026, m) for m in range(1, 10)],
                 [(D(x), "D") for x in ("3200", "3617", "3500", "3501.6", "3850", "3618.32",
                                        "3501.6", "3618.32", "3735.04", "3618.32")]))
    c = calcular(Persona(date(2020, 11, 1), D("3501.6"), s), date(2026, 11, 15))
    assert abs(c["aguinaldo"] - D("3417.72")) < D("0.05")


def test_en_diciembre_se_debe_tambien_el_aguinaldo_que_cerro_en_noviembre():
    p = Persona(date(2023, 3, 1), D(600000), _anio(600000))
    c = calcular(p, date(2026, 12, 15))
    assert c["aguinaldo_anterior"] == D(600000) and c["aguinaldo"] == D(25000)
    assert calcular(p, date(2026, 12, 15), aguinaldos_pagados=(2026,))["aguinaldo_anterior"] == 0


@pytest.mark.parametrize("motivo", MOTIVOS)
def test_aguinaldo_y_vacaciones_van_siempre(motivo):
    c = calcular(Persona(date(2023, 3, 1), D(600000), _anio(600000)), date(2026, 11, 30),
                 motivo=motivo, vacaciones_dias=D(5))
    assert c["aguinaldo"] > 0 and c["vacaciones"] > 0
    assert (c["preaviso"] > 0, c["cesantia"] > 0) == MOTIVOS[motivo]


def test_preaviso_trabajado_no_se_paga():
    p = Persona(date(2023, 3, 1), D(600000), _anio(600000))
    assert calcular(p, date(2026, 11, 30), preaviso_trabajado=True)["preaviso"] == 0


def test_el_mes_de_ingreso_contractual_se_prorratea_y_no_ensucia_el_promedio():
    s = {(2026, 9): (D(300000), "C"), (2026, 10): (D(300000), "C"), (2026, 11): (D(300000), "C")}
    c = calcular(Persona(date(2026, 9, 16), D(300000), s), date(2026, 11, 30))
    assert c["aguinaldo_acumulado"] == D(750000) and c["promedio"] == D(300000)
    assert c["avisos"] == ["SALARIO_CONTRACTUAL"]


def test_lo_que_falta_se_estima_y_se_avisa():
    c = calcular(Persona(date(2023, 3, 1), D(600000)), date(2026, 11, 30))
    assert c["aguinaldo"] == D(600000) and c["meses_estimados"] == 12
    assert "SALARIO_ESTIMADO" in c["avisos"]


def test_un_reingreso_no_arrastra_lo_ya_liquidado_salvo_que_se_le_reconozca():
    s = _anio(600000, (2026, 1), (2026, 3)) | _anio(600000, (2026, 10), (2026, 11))
    p = Persona(date(2026, 10, 1), D(600000), s)
    c = calcular(p, date(2026, 11, 30))
    assert c["aguinaldo_acumulado"] == D(1200000) and c["cesantia"] == 0
    assert "SALARIOS_ANTES_DEL_INGRESO" in c["avisos"]
    p.antiguedad_desde = date(2024, 1, 1)
    c = calcular(p, date(2026, 11, 30))
    assert c["anios"] == 2 and c["cesantia"] > 0
