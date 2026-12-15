# -*- coding: utf-8 -*-
"""El consolidado por unidad: lo mismo que la pantalla, y sin `unidad` nada cambia."""
import asyncio
from contextlib import asynccontextmanager
from decimal import Decimal
from types import SimpleNamespace

from app.api import consolidado_api as C
from app.api import pl_api, unidades_api
from app.engine.pl_engine import PLLineResult


def _meses(ebt):
    k = dict(pl_api._EMPTY_KPIS)
    return [{"month": m, "kpis": dict(k), "lines": [
        PLLineResult("EBT", "EBT", "", Decimal(ebt)),
        PLLineResult("INCOME_TAXES", "TAX", "", Decimal(ebt) * Decimal("0.3")),
        PLLineResult("NET_PROFIT", "NET", "", Decimal(ebt) * Decimal("0.7"))]}
        for m in range(1, 13)]


def _pedir(monkeypatch, unidad):
    e = SimpleNamespace(id="x", version="Working", status="draft", actuals_through=0)

    class S:
        async def execute(self, _q):
            return SimpleNamespace(scalars=lambda: SimpleNamespace(first=lambda: e))

    @asynccontextmanager
    async def sesion():
        yield S()

    async def entero(_s, _e):
        return _meses("100")

    async def de_unidad(_s, _e, u):
        return _meses("-10" if u == "villas" else "110")

    monkeypatch.setattr(C, "get_session", sesion)
    monkeypatch.setattr(pl_api, "_monthly_results", entero)
    monkeypatch.setattr(unidades_api, "pl_de_la_unidad", de_unidad)
    return asyncio.run(C.consolidado_propia(year=2027, tipo="BUDGET", version="Working",
                                            unidad=unidad, quien="t"))


def _anual(r, codigo):
    return next(x["anual"] for x in r["lineas"] if x["line_code"] == codigo)


def test_sin_unidad_sale_el_consolidado(monkeypatch):
    r = _pedir(monkeypatch, None)
    assert r["unidad"] == ""
    assert _anual(r, "EBT") == 1200


def test_las_dos_unidades_suman_el_consolidado_con_una_en_perdida(monkeypatch):
    """La corrección anual del impuesto le pondría piso de cero a la que pierde."""
    t, h, v = (_pedir(monkeypatch, u) for u in (None, "hotel", "villas"))
    assert (h["unidad"], v["unidad"]) == ("hotel", "villas")
    for c in ("EBT", "INCOME_TAXES", "NET_PROFIT"):
        assert abs(_anual(h, c) + _anual(v, c) - _anual(t, c)) < 0.01, c
