# -*- coding: utf-8 -*-
"""Los meses de Rooms Statistics fijados para reporting no se vuelven a calcular.

Owner, 2026-12-18: *«necesito que los adr se fijen para reporting»* y *«los YTD
para cada vez, que venga siempre el que ya recalculamos y que nunca se recalcule
otra vez»*.

Un mes fijado es una foto (`room_stats_fijos`). Rooms Statistics la lee en vez de
las filas del escenario, así que el ADR del mes y el YTD que salen de ella no se
mueven aunque alguien vuelva a subir el mes o cambie los meses cerrados.
"""
from decimal import Decimal
from types import SimpleNamespace

import pytest
import pytest_asyncio

from app.api import revenue_api as api
from app.api import room_stats_fijos_api as fj
from app.errores import ErrorApi

pytest.importorskip("aiosqlite")


@pytest_asyncio.fixture
async def db():
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from app.models.hotel import Hotel
    from app.models.scenario import Scenario
    from app.models.scenario_master import ScenarioMaster
    from app.models.room_type_config import RoomTypeConfig
    from app.models.actual_room_stat import ActualRoomStat
    from app.models.room_stat_fijo import RoomStatFijo

    eng = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with eng.begin() as c:
        for m in (Hotel, Scenario, ScenarioMaster, RoomTypeConfig, ActualRoomStat, RoomStatFijo):
            await c.run_sync(lambda s, m=m: m.__table__.create(s))
    hacer = async_sessionmaker(eng, expire_on_commit=False)
    async with hacer() as s:
        s.add(Hotel(id="CWL", name="Corcovado Wilderness Lodge", short_name="Corcovado", rooms=30))
        s.add(Scenario(id="act", hotel_id="CWL", year=2026, type="ACTUAL", version="actual", status="draft"))
        s.add(Scenario(id="fc", hotel_id="CWL", year=2026, type="FORECAST", version="December CF", status="draft"))
        for sid, mes, n, r in (("act", 11, 100, 50000), ("fc", 11, 100, 50000), ("fc", 12, 200, 120000)):
            s.add(ActualRoomStat(scenario_id=sid, room_type_name="Treehouse", month=mes, units=5,
                                 nights_available=Decimal(150), nights_occupied=Decimal(n),
                                 revenue=Decimal(r), pax=Decimal(0)))
        await s.commit()
        yield s
    await eng.dispose()


def _mes(data, m):
    return next(b for b in data["months"] if b["month"] == m)["rows"][0]


USR = SimpleNamespace(email="owner@test")


@pytest.mark.asyncio
async def test_un_mes_fijado_no_cambia_si_se_vuelve_a_subir(db):
    from app.models.actual_room_stat import ActualRoomStat
    await fj.fijar_room_stats(fj.FijarRoomStatsIn(scenario_id="act", meses=[11]), db, USR)
    fila = (await db.execute(api.select(ActualRoomStat).where(ActualRoomStat.scenario_id == "act"))).scalars().one()
    fila.nights_occupied, fila.revenue = Decimal(120), Decimal(30000)   # alguien vuelve a subir noviembre
    await db.commit()
    data = await api._room_stats_from_actuals("act", 2026, db)
    nov = _mes(data, 11)
    assert (nov["nights_occupied"], nov["revenue"], nov["adr"]) == (100.0, 50000.0, 500.0)
    assert data["fijados"][11]["tipo"] == "ACTUAL"


@pytest.mark.asyncio
async def test_el_mes_proyectado_fijado_solo_lo_ven_los_forecast(db):
    await fj.fijar_room_stats(fj.FijarRoomStatsIn(scenario_id="fc", meses=[12], tipo="FORECAST"), db, USR)
    fc = await api._room_stats_from_actuals("fc", 2026, db)
    assert _mes(fc, 12)["adr"] == 600.0 and 12 in fc["fijados"]
    act = await api._room_stats_from_actuals("act", 2026, db)
    assert 12 not in act["fijados"], "el ACTUAL espera el cierre de diciembre, no toma el proyectado"


@pytest.mark.asyncio
async def test_las_noches_disponibles_fijadas_no_las_mueve_el_cierre(db):
    from app.models.room_stat_fijo import RoomStatFijo
    await fj.fijar_room_stats(fj.FijarRoomStatsIn(scenario_id="act", meses=[11]), db, USR)
    foto = (await db.execute(api.select(RoomStatFijo))).scalars().one()
    assert float(foto.nights_available) == 150.0
    real = api._room_stats_from_actuals
    # aunque el hotel declarara noviembre cerrado, la foto trae sus noches
    import app.api.revenue_api as m
    viejo = m.meses_cerrados_resueltos
    m.meses_cerrados_resueltos = lambda *a, **k: [11]
    try:
        nov = _mes(await real("act", 2026, db), 11)
    finally:
        m.meses_cerrados_resueltos = viejo
    assert nov["nights_available"] == 150.0


@pytest.mark.asyncio
async def test_volver_a_fijar_hay_que_pedirlo(db):
    await fj.fijar_room_stats(fj.FijarRoomStatsIn(scenario_id="act", meses=[11]), db, USR)
    with pytest.raises(ErrorApi):
        await fj.fijar_room_stats(fj.FijarRoomStatsIn(scenario_id="act", meses=[11]), db, USR)
    await fj.fijar_room_stats(fj.FijarRoomStatsIn(scenario_id="act", meses=[11], reemplazar=True), db, USR)


@pytest.mark.asyncio
async def test_el_budget_no_toma_fotos(db):
    from app.models.scenario import Scenario
    db.add(Scenario(id="bu", hotel_id="CWL", year=2026, type="BUDGET", version="Final", status="draft"))
    await db.commit()
    await fj.fijar_room_stats(fj.FijarRoomStatsIn(scenario_id="act", meses=[11]), db, USR)
    assert await api._room_stats_from_actuals("bu", 2026, db) is None
