# -*- coding: utf-8 -*-
"""Hotel y Villas por separado. El cálculo vive en `app/engine/unidades.py`."""
from dataclasses import replace
from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.engine import unidades as U
from app.errores import ErrorApi
from app.models.scenario import Scenario

router = APIRouter(tags=["unidades"])


def _exigir_que_exista(unidad: str) -> None:
    if unidad not in U.UNIDADES:
        raise ErrorApi(422, "unidad.desconocida", unidad=unidad)


async def pl_de_la_unidad(session, scenario: Scenario, unidad: str) -> list[dict]:
    """El P&L de los doce meses de una unidad, en la forma de `_monthly_results`."""
    _exigir_que_exista(unidad)
    if not await U.hay_villas(session, scenario):
        from app.api.pl_api import _EMPTY_KPIS, _monthly_results
        todo = await _monthly_results(session, scenario)
        if unidad == U.HOTEL:
            return todo
        return [{"month": m["month"], "kpis": dict(_EMPTY_KPIS),
                 "lines": [replace(ln, amount_usd=Decimal("0")) for ln in m["lines"]]}
                for m in todo]
    exigir_unidad(unidad, scenario)
    return await U.pl_del_ano(session, scenario, unidad)


def exigir_unidad(unidad: str, scenario: Scenario) -> None:
    _exigir_que_exista(unidad)
    if not U.separable(scenario):
        raise ErrorApi(409, "unidad.no_separable",
                       version=f"{scenario.type} {scenario.version} {scenario.year}")


@router.get("/unidades/{scenario_id}/{unidad}/")
async def detalle_de_la_unidad(scenario_id: str, unidad: str,
                               db: AsyncSession = Depends(get_db)):
    """Ingreso y costo de ventas de UNA unidad, mes a mes. Solo lectura."""
    e = await db.get(Scenario, scenario_id)
    if e is None:
        raise ErrorApi(404, "escenario.no_encontrado")
    exigir_unidad(unidad, e)
    return {"scenario_id": scenario_id, "unidad": unidad,
            **await U.detalle(db, e, unidad)}
