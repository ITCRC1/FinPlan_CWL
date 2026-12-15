# -*- coding: utf-8 -*-
"""Hotel y Villas por separado. El cálculo vive en `app/engine/unidades.py`."""
from dataclasses import replace
from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api._candado import candado
from app.db import get_db
from app.engine import reparto_villas as RV
from app.engine import unidades as U
from app.errores import ErrorApi
from app.models.department_catalog import DepartmentCatalog
from app.models.scenario import Scenario
from app.models.villas_allocation_config import VillasAllocationConfig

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
        # Con las líneas del reparto en cero: un año sin Villas no reparte nada, pero
        # la comparación contra el que sí necesita los mismos renglones.
        if unidad == U.HOTEL:
            return [{**m, "lines": RV.con_lineas(m["lines"])} for m in todo]
        return [{"month": m["month"], "kpis": dict(_EMPTY_KPIS),
                 "lines": RV.con_lineas([replace(ln, amount_usd=Decimal("0"))
                                         for ln in m["lines"]])}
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


class FilaReparto(BaseModel):
    concepto: str
    base: str
    pct: Decimal = Field(default=Decimal("0"), ge=0, le=1)      # fracción
    monto_anual: Decimal = Field(default=Decimal("0"), ge=0)
    active: bool = True
    #: Cuentas que no entran: "subdepartamento|cuenta".
    excluidas: list[str] = Field(default_factory=list, max_length=3000)


async def _version_con_villas(db: AsyncSession, scenario_id: str) -> Scenario:
    e = await db.get(Scenario, scenario_id)
    if e is None:
        raise ErrorApi(404, "escenario.no_encontrado")
    exigir_unidad(U.VILLAS, e)
    return e


async def _tablero_con_nombres(db: AsyncSession, e: Scenario) -> dict:
    from app.api.gl_api import _nombres_de_cuenta_checkbook
    from app.api.scenarios_api import _PAYROLL_NAMES
    t = await U.tablero(db, e)
    cuentas = {**(await _nombres_de_cuenta_checkbook(db, e.id)), **_PAYROLL_NAMES}
    deptos = {d.dept_code: (d.name_en or d.dept_name) for d in (await db.execute(
        select(DepartmentCatalog))).scalars()}
    for f in t["filas"]:
        for c in f["cuentas"]:
            c["account_name"] = cuentas.get(c["account_code"], "")
            c["dept_name"] = deptos.get(c["dept_code"], "")
    return t


@router.get("/villas-allocation/{scenario_id}/")
async def ver_reparto_a_villas(scenario_id: str, db: AsyncSession = Depends(get_db)):
    """El tablero de servicios compartidos. Lo que nadie guardó viene apagado."""
    return await _tablero_con_nombres(db, await _version_con_villas(db, scenario_id))


@router.put("/villas-allocation/{scenario_id}/")
async def guardar_reparto_a_villas(scenario_id: str, filas: list[FilaReparto],
                                   db: AsyncSession = Depends(get_db)):
    """Guarda el tablero. No hay que recalcular: el P&L de cada unidad lo lee en vivo
    y el consolidado no cambia."""
    await candado(db, scenario_id)
    e = await _version_con_villas(db, scenario_id)
    for f in filas:
        if f.concepto not in RV.POR_CODIGO or f.base not in RV.POR_CODIGO[f.concepto].bases:
            raise ErrorApi(422, "unidad.reparto_invalido", concepto=f.concepto, base=f.base)
    hay = {c.concepto: c for c in (await db.execute(select(VillasAllocationConfig).where(
        VillasAllocationConfig.scenario_id == scenario_id))).scalars()}
    for f in filas:
        c = hay.get(f.concepto)
        if c is None:
            c = VillasAllocationConfig(scenario_id=scenario_id, hotel_id=e.hotel_id,
                                       concepto=f.concepto)
            db.add(c)
            hay[f.concepto] = c
        c.base, c.pct, c.monto_anual, c.active = f.base, f.pct, f.monto_anual, f.active
        c.excluidas = sorted(set(f.excluidas))
        c.updated_at = datetime.utcnow()
    await db.commit()
    return await _tablero_con_nombres(db, e)
