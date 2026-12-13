"""Owner 14-dic-2026: cualquier versión de Budget del año corre el cash flow con
los criterios y la caja inicial del Working; solo cambian los montos del P&L."""
import asyncio
from types import SimpleNamespace

from app.api import _cashflow_criterios as cc


class _Res:
    def __init__(self, items): self._i = items
    def scalars(self): return self
    def all(self): return self._i


class _Sess:
    def __init__(self, items): self._i = items
    async def execute(self, _q): return _Res(self._i)


def _s(id_, version, type_="BUDGET"):
    return SimpleNamespace(id=id_, version=version, type=type_, hotel_id="CWL", year=2027)


def test_draft_toma_el_working():
    w, d3 = _s("w", "Working"), _s("d3", "Draft3")
    assert asyncio.run(cc.working_del_anio(_Sess([w, d3]), d3)) is w


def test_working_y_forecast_no_heredan():
    w, f = _s("w", "Working"), _s("f", "November CF", "FORECAST")
    assert asyncio.run(cc.working_del_anio(_Sess([w]), w)) is None
    assert asyncio.run(cc.working_del_anio(_Sess([w]), f)) is None
