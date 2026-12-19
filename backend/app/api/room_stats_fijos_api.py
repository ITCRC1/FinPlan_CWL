"""Meses de Rooms Statistics fijados para reporting.

Owner, 2026-12-18: «necesito que los adr se fijen para reporting» y «los YTD
para cada vez, que venga siempre el que ya recalculamos y que nunca se
recalcule otra vez». Ver app/models/room_stat_fijo.py; la lectura está en
`revenue_api._con_meses_fijados`.
"""
from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.revenue_api import _get_scenario_or_404, _room_stats_from_actuals
from app.auth import get_current_user
from app.db import get_db
from app.errores import ErrorApi
from app.hotel_actual import HOTEL_ID

router = APIRouter()


class FijarRoomStatsIn(BaseModel):
    scenario_id: str
    meses: list[int]
    #: ACTUAL = mes real; FORECAST = mes proyectado (solo lo ven los forecasts).
    tipo: str = "ACTUAL"
    #: Volver a fijar un mes que ya tiene foto. Sin esto se rechaza.
    reemplazar: bool = False


@router.get("/room-stats-fijos/{year}/")
async def listar_room_stats_fijos(year: int, db: AsyncSession = Depends(get_db)):
    """Los meses fijados del año: noches, ingreso, ADR del mes y ADR YTD."""
    from app.models.room_stat_fijo import RoomStatFijo
    fotos = (await db.execute(select(RoomStatFijo).where(
        RoomStatFijo.hotel_id == HOTEL_ID, RoomStatFijo.year == year))).scalars().all()
    out = []
    for tipo in ("ACTUAL", "FORECAST"):
        acu_n = acu_r = 0.0
        for m in range(1, 13):
            fs = [f for f in fotos if f.tipo == tipo and f.month == m]
            if not fs:
                continue
            n = sum(float(f.nights_occupied or 0) for f in fs if f.units)
            r = sum(float(f.revenue or 0) for f in fs)
            acu_n += n
            acu_r += r
            out.append({"tipo": tipo, "month": m, "origen": fs[0].origen,
                        "fijado_en": fs[0].fijado_en.isoformat() if fs[0].fijado_en else None,
                        "fijado_por": fs[0].fijado_por, "nights_occupied": n, "revenue": round(r, 2),
                        "adr": (r / n) if n else 0.0})
    return {"year": year, "meses": out}


@router.post("/room-stats-fijos/fijar/")
async def fijar_room_stats(body: FijarRoomStatsIn, db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    """Toma la foto de los meses pedidos del escenario, tal como Rooms
    Statistics los muestra hoy (con los meses cerrados ya aplicados)."""
    from app.models.room_stat_fijo import RoomStatFijo
    tipo = (body.tipo or "").upper()
    if tipo not in ("ACTUAL", "FORECAST"):
        raise ErrorApi(422, "room_stats_fijos.tipo")
    if not body.meses or any(not 1 <= m <= 12 for m in body.meses):
        raise ErrorApi(422, "mes.fuera_de_rango")
    scen = await _get_scenario_or_404(body.scenario_id, db)
    data = await _room_stats_from_actuals(body.scenario_id, scen.year, db)
    if data is None:
        raise ErrorApi(422, "room_stats_fijos.sin_datos")
    ya = (await db.execute(select(RoomStatFijo.month).where(
        RoomStatFijo.hotel_id == scen.hotel_id, RoomStatFijo.year == scen.year,
        RoomStatFijo.tipo == tipo, RoomStatFijo.month.in_(body.meses)))).scalars().all()
    if ya and not body.reemplazar:
        raise ErrorApi(409, "room_stats_fijos.ya_fijado")
    await db.execute(delete(RoomStatFijo).where(
        RoomStatFijo.hotel_id == scen.hotel_id, RoomStatFijo.year == scen.year,
        RoomStatFijo.tipo == tipo, RoomStatFijo.month.in_(body.meses)))
    origen = f"{scen.type} {scen.version}"
    n = 0
    for mes in sorted(set(body.meses)):
        bloque = next(b for b in data["months"] if b["month"] == mes)
        for r in bloque["rows"]:
            if not r["units"] and not (r["nights_occupied"] or r["revenue"] or r["pax"]):
                continue
            db.add(RoomStatFijo(
                hotel_id=scen.hotel_id, year=scen.year, tipo=tipo, month=mes,
                room_type_name=r["room_type_name"], units=r["units"],
                nights_available=Decimal(str(r["nights_available"])),
                nights_occupied=Decimal(str(r["nights_occupied"])),
                revenue=Decimal(str(r["revenue"])), pax=Decimal(str(r["pax"])),
                origen=origen, fijado_por=getattr(user, "email", None)))
            n += 1
    await db.commit()
    return {"fijados": sorted(set(body.meses)), "tipo": tipo, "filas": n, "origen": origen}


@router.delete("/room-stats-fijos/{year}/{tipo}/{month}/")
async def soltar_room_stats_fijo(year: int, tipo: str, month: int, db: AsyncSession = Depends(get_db),
                                 user=Depends(get_current_user)):
    """Suelta la foto de un mes: Rooms Statistics vuelve a leer el escenario."""
    from app.models.room_stat_fijo import RoomStatFijo
    r = await db.execute(delete(RoomStatFijo).where(
        RoomStatFijo.hotel_id == HOTEL_ID, RoomStatFijo.year == year,
        RoomStatFijo.tipo == tipo.upper(), RoomStatFijo.month == month))
    await db.commit()
    return {"soltados": r.rowcount or 0}
