# -*- coding: utf-8 -*-
"""El tablero de servicios compartidos: lo que sale de Hotel entra en Villas.

Owner, 2026-12-15. Lo que no puede pasar: que el reparto cambie el consolidado, que
una propuesta sin guardar mueva el P&L, o que el seguro baje el GOP.
"""
import asyncio
from decimal import Decimal
from types import SimpleNamespace as NS

import pytest

from app.engine import reparto_villas as RV
from app.engine.pl_engine import PLLineResult

D = Decimal
TODO = NS(rooms_occupied=D("100"), rooms_available=990)
SIN = NS(rooms_occupied=D("96"), rooms_available=900)
CERRADO = NS(rooms_occupied=D("0"), rooms_available=0)


def _regla(base, codigo="ADMIN", **k):
    return RV.Regla(RV.POR_CODIGO[codigo], base, **{"activo": True, **k})


def test_las_dos_bases_de_noches():
    assert RV.cargo(_regla("OCC"), D("1000"), TODO, SIN) == D("40")
    assert RV.cargo(_regla("AVAIL"), D("990"), TODO, SIN) == D("90")


def test_el_porcentaje_a_mano_manda_sobre_las_noches():
    assert RV.cargo(_regla("PCT", pct=D("0.06")), D("1000"), TODO, SIN) == D("60")
    # y vale también en el mes sin noches: 6% es el 6% del año
    assert RV.cargo(_regla("PCT", pct=D("0.06")), D("1000"), CERRADO, CERRADO) == D("60")


def test_el_monto_fijo_va_en_doceavos():
    r = _regla("MONTO", "DIRECTO", monto_anual=D("12000"))
    assert RV.cargo(r, D("0"), TODO, SIN) == D("1000")


def test_un_mes_sin_noches_o_un_concepto_apagado_no_reparten():
    assert RV.cargo(_regla("OCC"), D("1000"), CERRADO, CERRADO) == 0
    assert RV.cargo(_regla("OCC", activo=False), D("1000"), TODO, SIN) == 0


def test_todo_nace_apagado():
    """Owner: «primero deja todos los check desconectados»."""
    assert not any(r.activo for r in RV.reglas([]))
    assert {r.concepto.codigo: r.base for r in RV.reglas([])}["FB"] == "MARGEN"


def test_guardar_uno_no_prende_los_demas():
    reglas = RV.reglas([NS(concepto="ADMIN", base="PCT", pct=D("0.05"),
                           monto_anual=D("0"), active=True)])
    assert [r.concepto.codigo for r in reglas if r.activo] == ["ADMIN"]


def _pl(gop, seguro, ebt):
    L = lambda c, v: PLLineResult(c, c, "GOP", D(v))
    return [L("TOTAL_GOP", gop), L("PROPERTY_INSURANCE", seguro),
            L("TOTAL_NON_OP_EXPENSES", seguro), L("EBITDA_BEFORE_CAPITAL", ebt), L("EBT", ebt)]


def test_el_seguro_no_baja_el_gop():
    ls = _pl("500", "0", "500")
    RV.aplicar(ls, D("60"), D("40"), D("30"))
    v = {ln.line_code: ln.amount_usd for ln in ls}
    assert v["TOTAL_GOP"] == D("400")
    assert v["TOTAL_NON_OP_EXPENSES"] == D("30")
    assert v["EBT"] == D("370")


def test_antes_menos_reparto_da_el_gop_y_las_dos_unidades_se_cancelan():
    villas = RV.con_lineas(_pl("400", "0", "400"), D("30"), D("70"), D("0"))
    hotel = RV.con_lineas(_pl("900", "40", "860"), D("-30"), D("-70"), D("0"))
    V, H = ({ln.line_code: ln.amount_usd for ln in x} for x in (villas, hotel))
    for x in (V, H):
        assert x["GOP_BEFORE_SHARED"] - x["OPERATED_ALLOCATION"] - x["SHARED_SERVICES"] == x["TOTAL_GOP"]
    assert V["SHARED_SERVICES"] + H["SHARED_SERVICES"] == 0
    # en el orden en que se lee: antes, línea total, después
    assert [ln.line_code for ln in villas][:4] == [
        "GOP_BEFORE_SHARED", "OPERATED_ALLOCATION", "SHARED_SERVICES", "TOTAL_GOP"]


def test_el_tablero_viaja_al_copiar_la_version():
    from app.api import scenarios_api as S
    from app.models.villas_allocation_config import VillasAllocationConfig
    listas = [v for v in vars(S).values() if isinstance(v, dict) and "allocations" in v]
    assert any(VillasAllocationConfig in v["allocations"] for v in listas)


# ─── Las cuentas destildadas (owner, 2026-12-15) ─────────────────────────────

def test_se_guardan_las_que_no_entran_para_que_una_cuenta_nueva_entre_sola():
    reglas = RV.reglas([NS(concepto="ADMIN", base="OCC", pct=D("0"), monto_anual=D("0"),
                              active=True, excluidas=["0186|6000"])])
    admin = next(r for r in reglas if r.concepto.codigo == "ADMIN")
    assert admin.excluidas == {"0186|6000"}
    # una fila vieja, o sin la lista, no excluye nada
    reglas = RV.reglas([NS(concepto="ADMIN", base="OCC", pct=D("0"), monto_anual=D("0"),
                              active=True, excluidas=None)])
    assert not next(r for r in reglas if r.concepto.codigo == "ADMIN").excluidas


# ─── Comida, tours y transporte, por margen departamental (owner, 2026-12-15) ─

def test_villas_gana_el_mismo_margen_que_el_departamento_ese_mes():
    """El departamento vende 1000 y le quedan 300; Villas vendió 100: paga 70."""
    c = RV.cargo_por_margen(_regla("MARGEN", "FB"), D("1000"), D("300"), D("100"))
    assert c == D("70")
    assert (D("100") - c) / D("100") == D("300") / D("1000")


def test_es_la_parte_proporcional_del_costo_entero():
    ing, uti, ing_v = D("1000"), D("-150"), D("200")        # setiembre: pierde
    c = RV.cargo_por_margen(_regla("MARGEN", "FB"), ing, uti, ing_v)
    assert c == (ing - uti) * ing_v / ing


def test_el_margen_a_mano_manda_y_un_mes_sin_ingreso_no_cobra():
    r = _regla("PCT", "TOURS", pct=D("0.40"))
    assert RV.cargo_por_margen(r, D("1000"), D("300"), D("100")) == D("60")
    assert RV.cargo_por_margen(r, D("1000"), D("300"), D("0")) == 0
    assert RV.cargo_por_margen(_regla("MARGEN", "FB"), D("0"), D("-900"), D("0")) == 0
    assert RV.cargo_por_margen(_regla("MARGEN", "FB", activo=False), D("9"), D("3"), D("3")) == 0


def test_cada_concepto_acepta_solo_sus_bases():
    assert RV.POR_CODIGO["FB"].bases == ("MARGEN", "PCT")
    assert "MARGEN" not in RV.POR_CODIGO["ADMIN"].bases
    assert RV.POR_CODIGO["DIRECTO"].bases == ("MONTO",)


@pytest.mark.parametrize("unidad", ["hotel", "villas"])
def test_un_ano_sin_villas_se_puede_comparar(monkeypatch, unidad):
    """El P&L compara el 2027 contra el Actual y el Forecast 2026, que no tienen
    Villas: ahí van los mismos renglones en cero. Se rompió al agregar una línea."""
    from app.api import pl_api, unidades_api

    async def no_hay(*_a):
        return False

    async def meses(*_a):
        return [{"month": 1, "lines": _pl("500", "40", "460"), "kpis": {}}]
    monkeypatch.setattr(unidades_api.U, "hay_villas", no_hay)
    monkeypatch.setattr(pl_api, "_monthly_results", meses)
    r = asyncio.run(unidades_api.pl_de_la_unidad(None, NS(), unidad))
    v = {ln.line_code: ln.amount_usd for ln in r[0]["lines"]}
    assert v["OPERATED_ALLOCATION"] == v["SHARED_SERVICES"] == v["SHARED_INSURANCE"] == 0
    assert v["GOP_BEFORE_SHARED"] == v["TOTAL_GOP"] == (D("500") if unidad == "hotel" else 0)
