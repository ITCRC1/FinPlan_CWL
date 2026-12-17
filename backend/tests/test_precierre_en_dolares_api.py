# -*- coding: utf-8 -*-
"""El Pre-Cierre en dólares, por la puerta y con base. Las reglas sin base están en
`test_precierre_en_dolares.py`."""
import io
from decimal import Decimal as D

import pytest

from app.importers import integrity_final as I
from tests import test_precierre_api as api

FIXTURE, TC = api.FIXTURE, D("454.75")
pytestmark = api.pytestmark
cliente, _limpio = api.cliente, api._limpio


def _libro_en_dolares() -> bytes:
    """El mismo julio, con las dos columnas de montos ya en dólares."""
    from openpyxl import load_workbook
    leido = I.leer(FIXTURE.read_bytes(), TC, {})
    wb = load_workbook(io.BytesIO(FIXTURE.read_bytes()), data_only=True)
    for r in wb[leido["hoja"]].iter_rows():
        for k in ("mes", "acumulado"):
            v = I._dec(r[leido["columnas"][k]].value)
            if v:
                r[leido["columnas"][k]].value = float(v / TC)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


async def _subir(c, data, **extra):
    q = {"tc": "454.75", "mes": "7", "anio": "2026", **extra}
    return await c.post("/api/precierre/?" + "&".join(f"{k}={v}" for k, v in q.items()),
                        files={"file": ("Conc JUL 2026.xlsx", data)})


async def _hoja(c, pid, moneda):
    j = (await c.get(f"/api/precierre/{pid}/?moneda={moneda}")).json()
    return j, {f["clave"]: f["actual"] for f in j["hoja"] if f["clave"]}


@pytest.mark.asyncio
async def test_el_mismo_mes_en_colones_y_en_dolares_da_lo_mismo(cliente, _limpio):
    async with cliente() as c:
        a = (await _subir(c, FIXTURE.read_bytes())).json()
        assert a["moneda"] == "CRC"              # sin decirlo, sigue siendo colones
        _, usd_a = await _hoja(c, a["id"], "USD")
        _, crc_a = await _hoja(c, a["id"], "CRC")
        r = await _subir(c, _libro_en_dolares(), moneda="USD")
        assert r.status_code == 200, r.text
        j, usd_b = await _hoja(c, r.json()["id"], "USD")
        _, crc_b = await _hoja(c, r.json()["id"], "CRC")
        assert j["moneda_archivo"] == "USD" and j["tc"] == 454.75
        assert all(abs(usd_a[k] - usd_b[k]) < 0.05 for k in usd_a)
        assert all(abs(crc_a[k] - crc_b[k]) < 25 for k in crc_a)
        cambios = (await c.get(f"/api/precierre/{r.json()['id']}/cambios/")).json()
        assert cambios["moneda_cambio"] is True
        assert {p["moneda"] for p in (await c.get("/api/precierre/")).json()["precierres"]} == {"CRC", "USD"}


@pytest.mark.asyncio
async def test_si_la_moneda_parece_otra_pregunta_y_no_guarda(cliente, _limpio):
    async with cliente() as c:
        assert (await _subir(c, FIXTURE.read_bytes(), mes="6")).status_code == 200
        r = await _subir(c, _libro_en_dolares())                       # dólares como colones
        assert r.status_code == 409 and r.json()["clave"] == "precierre.moneda_dudosa"
        r = await _subir(c, FIXTURE.read_bytes(), moneda="USD")        # colones como dólares
        assert r.status_code == 409
        assert len((await c.get("/api/precierre/")).json()["precierres"]) == 1
        r = await _subir(c, _libro_en_dolares(), confirmar_moneda="true")
        assert r.status_code == 200                                    # manda quien sube
        assert (await _subir(c, _libro_en_dolares(), mes="8", moneda="USD",
                             confirmar_moneda="true")).status_code == 200


@pytest.mark.asyncio
@pytest.mark.parametrize("pre", ["CRC", "USD"])
@pytest.mark.parametrize("mayor", ["COL", "DOL"])
async def test_la_reversa_se_corrige_en_cualquier_mezcla_de_monedas(cliente, _limpio, pre, mayor):
    """Durante el cambio va a haber meses con un reporte en cada moneda."""
    from sqlalchemy import delete
    from app.api.precierre_api import _mayor_del_mes
    from app.db import SessionLocal
    from app.hotel_actual import HOTEL_ID
    from app.models.mayor_movimiento import MayorMovimiento as M
    tc_del_dia = D("460")
    monto = D("460000") if mayor == "COL" else D("1000")
    async with SessionLocal() as db:
        db.add(M(hotel_id=HOTEL_ID, anio=2031, mes=1, cuenta="6023-0111-500", seg1="6023", seg2="0111",
                 seg3="500", debito=0, credito=monto, tc=tc_del_dia, moneda_archivo=mayor))
        await db.flush()
        sumas, exacto = await _mayor_del_mes(db, 2031, 1, pre)
        await db.execute(delete(M).where(M.anio == 2031))
        await db.rollback()
    assert exacto is (pre == "CRC" and mayor == "COL")
    fila = {"cuenta": "6023-0111", "mes_crc": D("460000") if exacto else D("454750"), "mes_usd": D("1000")}
    if pre == "USD":
        fila["mes_usd"] = D("1010")
    assert len(I.corregir_signos([fila], sumas, TC, moneda=pre,
                                 holgura=0 if exacto else I.HOLGURA_CAMBIARIA)) == 1
    assert fila["mes_usd"] < 0 and fila["mes_crc"] < 0
