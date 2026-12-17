# -*- coding: utf-8 -*-
"""El Pre-Cierre se puede subir en colones o en dólares.

Owner, 2026-12-17: «estamos en un proceso de cambio y seguramente vamos a subir en USD;
por ahora creá las 2 opciones y yo cuando suba decido».
"""
from decimal import Decimal as D

import pytest

from app.importers import integrity_final as I

TC = D("454.75")


def test_en_dolares_el_dolar_entra_tal_cual_y_el_colon_se_calcula():
    assert I.en_las_dos(D("327997.80"), TC, "USD") == (D("327997.80") * TC, D("327997.80"))
    assert I.en_las_dos(D("149157000"), TC) == (D("149157000"), D("149157000") / TC)
    with pytest.raises(ValueError):
        I.en_las_dos(D("1"), None, "USD")      # el TC sigue siendo obligatorio


def test_el_signo_en_dolares_admite_la_diferencia_de_cambio():
    """Integrity convierte cada asiento con el TC de su día: el mismo monto no da exacto,
    y comparando al centavo la reversa quedaba sumando (noviembre 2026: $13.000)."""
    fila = {"cuenta": "6023-0111", "mes_usd": D("5000.00"), "mes_crc": D("5000.00") * TC}
    cuenta = "6023-0111-500-011-015-00-00"
    q = dict(moneda="USD", holgura=I.HOLGURA_CAMBIARIA)
    assert I.corregir_signos([dict(fila)], {cuenta: D("-4910")}, TC, moneda="USD") == []
    f = dict(fila)
    assert len(I.corregir_signos([f], {cuenta: D("-4910")}, TC, **q)) == 1
    assert (f["mes_usd"], f["mes_crc"]) == (D("-5000.00"), D("-5000.00") * TC)
    # Otro monto, o el mismo signo: no se toca.
    assert I.corregir_signos([dict(fila)], {cuenta: D("-4700")}, TC, **q) == []
    assert I.corregir_signos([dict(fila)], {cuenta: D("4910")}, TC, **q) == []
