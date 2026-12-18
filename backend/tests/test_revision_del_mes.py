# -*- coding: utf-8 -*-
"""Revisión del Mes: lo que se rompería sin que nadie lo note.

Owner, 2026-12-16: *«que pregunte qué mes»* · *«que todo el ingreso del mes de
alguna manera pegue con lo que se aplicó en el mes»* · *«las cortesías e in house
que vengan separadas de las pagadas»*.

Son cifras que se leen y se creen. Lo de acá cuida las que pueden salir mal
**sin dar error**: un cobro leído como aplicación, una versión en cero leída como
presupuesto, una cortesía contada como noche vendida.

Todos los datos son inventados.
"""
from types import SimpleNamespace as NS

import pytest
import pytest_asyncio

from app.importers.balance_comprobacion import Linea
from app.revision_mes import Insumos, armar, movimientos
from app.revision_mes.ingresos import (
    COB, DEP, HUE, Ingresos, base_de_cobros, codigo_propina, de_opera,
    noches_de_reservas, tipo_de_pago)

AM = (2026, 11)
DEPOSITO, CASA, CXC = "2000-0001-003-161-000-00-00", "1000-0001-004-200-000-00-00", "1000-0001-004-203-000-00-00"
IVA, SERV = "2000-0001-005-001-207-00-00", "2000-0001-003-188-001-00-00"
BAC = "1000-0001-002-001-006-02-00"
ROOMS, FOOD = "4000-0110-002-000-000-01-00", "4110-0120-001-000-000-00-00"


def L(cta, monto, as_="1", prov="", desc="", o="CON", f="05/11/26", ref=""):
    """Una línea en dólares. Monto positivo = débito, como la trae Integrity."""
    s = cta.split("-")
    return Linea(cuenta=cta, seg1=s[0], seg2=s[1], seg3=s[2], asiento=as_, linea="1", fecha=f,
                 descripcion=prov, desc_asiento=desc, origen=o, referencia=ref, num_doc="", tc=450.0,
                 moneda="DOL", debito=max(monto, 0.0), credito=max(-monto, 0.0), moneda_archivo="DOL")


def mov(*lineas):
    return movimientos(lineas, AM, 450.0, {})


def suma(bc, led, co=None):
    return round(sum(x["v"] for x in bc if x["led"] == led and co in (None, x["co"])), 2)


def hoja(r, clave):
    return next(h for h in r["hojas"] if h["clave"] == clave)


# ── Cobros: las dos formas en que la interfaz registró ───────────────────────

NUEVO = dict(desc="COWLCR - Ingresos 05/11/2026")
VIEJO = dict(desc="OPL - Ingresos Opera/Simphony 05/10/2026")


def test_formato_nuevo_el_pago_va_aparte():
    """Desde noviembre 2026: el asiento del día sólo tiene ingreso y aplicación."""
    N = mov(L(ROOMS, -1000, **NUEVO), L(IVA, -130, **NUEVO), L(DEPOSITO, 800, **NUEVO), L(CASA, 330, **NUEVO),
            L(DEPOSITO, -500, as_="2", prov="3722 - visa", desc="Deposito", o="BAN"),
            L(BAC, 500, as_="2", prov="3722 - visa", desc="Deposito", o="BAN"))
    bc = base_de_cobros(N)
    assert suma(bc, DEP, "Aplicado a estadías") == -800
    assert suma(bc, DEP, "Recibido") == 500
    assert suma(bc, HUE, "Cargos de estadía") == -330
    assert suma(bc, "IVA") == 130


def test_formato_viejo_un_deposito_COBRADO_no_es_uno_aplicado():
    """Hasta octubre 2026 el pago viene DENTRO del asiento del ingreso.

    Sin separarlo, los 500 que entraron se restaban de los 800 aplicados y el
    reporte decía que se aplicaron 300: lo contrario de lo que pasó.
    """
    N = mov(L(ROOMS, -1000, **VIEJO), L(DEPOSITO, 800, prov="DEPOSIT TRANSFER AT CHECK IN", **VIEJO),
            L(CASA, 200, prov="IN HOUSE", **VIEJO),
            L(DEPOSITO, -500, prov="PAYMENT BAC USD VISA", **VIEJO), L(BAC, 500, prov="PAYMENT BAC USD VISA", **VIEJO))
    bc = base_de_cobros(N)
    assert suma(bc, DEP, "Aplicado a estadías") == -800
    assert suma(bc, DEP, "Recibido") == 500
    assert suma(bc, HUE, "Cobrado en el hotel") == 0
    assert {x["tp"] for x in bc if x["co"] == "Recibido"} == {"Tarjeta Visa"}


def test_formato_viejo_lo_pagado_en_el_hotel_sale_como_cobro():
    """El banco entra en el asiento y la cuenta de huéspedes ya sale neta."""
    N = mov(L(ROOMS, -300, **VIEJO), L(CASA, 200, prov="IN HOUSE", **VIEJO),
            L(BAC, 100, prov="PAYMENT BAC USD AMEX", **VIEJO))
    bc = base_de_cobros(N)
    assert suma(bc, HUE, "Cobrado en el hotel") == 100
    # Lo que se le cargó al huésped es el ingreso entero, no lo que quedó debiendo.
    assert -suma(bc, HUE, "Cargos de estadía") - suma(bc, HUE, "Créditos de Opera") == 300


def test_un_pago_que_opera_junto_en_una_linea_no_se_cuenta_dos_veces():
    """Banco: 650 en una línea. Ledger: 500 de depósito. Los otros 150, en el hotel."""
    N = mov(L(ROOMS, -150, **VIEJO), L(DEPOSITO, -500, prov="PAYMENT BAC USD VISA", **VIEJO),
            L(BAC, 650, prov="PAYMENT BAC USD VISA", **VIEJO))
    bc = base_de_cobros(N)
    assert suma(bc, DEP, "Recibido") == 500
    assert suma(bc, HUE, "Cobrado en el hotel") == 150


@pytest.mark.parametrize("f", [NUEVO, VIEJO])
def test_lo_facturado_calza_con_lo_aplicado(f):
    """*«que todo el ingreso del mes pegue con lo que se aplicó»*: diferencia cero."""
    N = [L(ROOMS, -1000, **f), L(FOOD, -200, **f), L(IVA, -156, **f), L(SERV, -20, **f),
         L(DEPOSITO, 900, **f), L(CASA, 476, **f),
         # Un interés que registró contabilidad: es ingreso y no se le factura a nadie.
         L("4800-0170-001-000-000-00-00", -70, as_="9", desc="CXC:INTERESES", o="CXC"),
         L(BAC, 70, as_="9", desc="CXC:INTERESES", o="CXC")]
    r = armar(Insumos(*AM, {AM: mov(*N)}))
    c = {x["v"][0]: x["v"] for x in hoja(r, "cobros")["filas"]}
    assert c["TOTAL FACTURADO A HUÉSPEDES"][1] == pytest.approx(1376)
    assert c["DIFERENCIA (debe ser cero)"][1] == pytest.approx(0, abs=.01)


def test_facturado_a_agencias_el_mismo_dia_tambien_aplica():
    N = mov(L(ROOMS, -1000, **VIEJO), L(CXC, 1000, prov="CUENTAS POR COBRAR CXC", **VIEJO))
    assert suma(base_de_cobros(N), COB, "Facturado a agencias") == -1000
    r = armar(Insumos(*AM, {AM: N}))
    assert next(x["v"][1] for x in hoja(r, "cobros")["filas"]
                if x["v"][0].startswith("DIFERENCIA")) == pytest.approx(0, abs=.01)


def test_el_asiento_de_formas_de_pago_no_es_de_ingreso():
    N = mov(L(ROOMS, -1, **NUEVO), L(DEPOSITO, 1, as_="7", desc="COWLCR - Formas de pago 05/11/2026"))
    assert de_opera(N) == {"1"}


@pytest.mark.parametrize("texto,tipo", [
    ("3722 - VISA", "Tarjeta Visa"), ("PAYMENT BNCR USD MC", "Tarjeta MasterCard"),
    ("PAYMENT BCR WIRE USD", "Transferencia"), ("PAYMENT CASH CRC", "Efectivo"),
    ("PAYMENT BAC-COMPRAC USD", "Compra en línea"), ("cualquier cosa", "Devoluciones y otros")])
def test_tipo_de_pago(texto, tipo):
    assert tipo_de_pago(texto) == tipo


@pytest.mark.parametrize("nuevo,viejo", [
    ("1053 - F&B Service Charge 10%", "F&B Service Charge 10%"),
    ("1054 - F&B EXTRA TIPS", "F&B EXTRA TIPS"), ("1055 - EXTRA TIPS-OPERATION", "EXTRA TIPS-OPERATION")])
def test_la_propina_se_reconoce_con_codigo_y_sin_codigo(nuevo, viejo):
    assert codigo_propina(nuevo) == codigo_propina(viejo) == nuevo[:4]


@pytest.mark.parametrize("prov,es", [
    ("6000 - Adjusment Room Charge", True), ("Adjusment Room Charge", True),
    ("AdjustRest. Terra Kit Diner Beer", True), ("1000 BAR - WEB", False), ("Retail Drinks", False)])
def test_que_linea_de_ingreso_es_un_ajuste(prov, es):
    assert Ingresos.es_ajuste(mov(L(ROOMS, 10, prov=prov))[0]) is es


# ── Noches: pagadas, cortesías y uso de casa ─────────────────────────────────

def reserva(**k):
    return NS(**{**dict(arr="2026-11-10", nts=2, rms=1, pax=2, st="A", ch="", fl="", room_type="THKB",
                        grupo="", rate="BAR", tarifa_noche=300.0), **k})


def test_cortesia_y_uso_de_casa_van_separadas_de_las_pagadas():
    n = noches_de_reservas([reserva(), reserva(fl="C"), reserva(fl="H")], 2026, 11)
    por = {c: sum(x["hab"] for x in n if x["cond"] == c) for c in {x["cond"] for x in n}}
    assert por == {"Paga": 2, "Cortesía": 2, "Uso de casa": 2}


def test_solo_cuentan_las_noches_DEL_MES():
    """Entra el 29 de noviembre por cuatro noches: dos son de noviembre."""
    assert sum(x["hab"] for x in noches_de_reservas([reserva(arr="2026-11-29", nts=4)], 2026, 11)) == 2
    assert sum(x["hab"] for x in noches_de_reservas([reserva(arr="2026-10-30", nts=4)], 2026, 11)) == 2


def test_canceladas_y_pseudo_habitaciones_no_son_noches():
    assert noches_de_reservas([reserva(st="X"), reserva(room_type="PI")], 2026, 11) == []


@pytest.mark.parametrize("canal,segmento", [
    ("", "Directo"), ("T - SYNXIS WEB", "Página web"), ("T - BOOKING.COM", "OTA (Booking, Expedia)"),
    ("T - UNA AGENCIA", "Agencia individual")])
def test_segmento(canal, segmento):
    assert {x["seg"] for x in noches_de_reservas([reserva(ch=canal)], 2026, 11)} == {segmento}


# ── El semáforo: una versión en cero no es un presupuesto de cero ────────────

OPEX = "7065-0110-800-000-000-00-00"


def cuenta(noviembre):
    return [dict(dept="0110", cuenta="7065", nombre="Cleaning", seccion="OPEX", linea="X", renglon="Rooms",
                 categoria="OPEX", meses=[0.0] * 10 + [float(noviembre), 0.0])]


def correr(**gl):
    return armar(Insumos(*AM, {AM: mov(L(OPEX, 5000, prov="Proveedor", desc="Compra", o="COM"))},
                         gl={k: cuenta(v) for k, v in gl.items()}))


def que(r):
    return {x["v"][0] for x in hoja(r, "hallazgos")["filas"] if x["t"] == "n"}


def test_se_paso_de_budget_y_forecast():
    assert "Se pasó" in que(correr(B=1000, F=1200))


def test_dentro_del_presupuesto_no_avisa():
    assert "Se pasó" not in que(correr(B=5000, F=5100))


def test_se_paso_solo_de_uno():
    assert "Se pasó de uno de los dos" in que(correr(B=1000, F=5000))


def test_forecast_en_cero_se_mide_solo_contra_budget():
    r = correr(B=5000, F=0)
    assert not que(r) & {"Se pasó", "Se pasó de uno de los dos"}
    assert all(t["fc"] is None for t in r["tarjetas"])


def test_sin_budget_ni_forecast_no_opina():
    """Antes salía TODO «pasado» contra un cero que nadie presupuestó."""
    r = correr(B=0, F=0)
    assert not que(r) & {"Se pasó", "Se pasó de uno de los dos", "Sin presupuesto"}
    assert all(t["b"] is None and t["fc"] is None for t in r["tarjetas"])


def test_los_limites_los_pone_quien_corre():
    i = Insumos(*AM, {AM: mov(L(OPEX, 1300))}, gl={"B": cuenta(1000), "F": cuenta(1000)})
    assert "Se pasó" not in que(armar(i))          # 300 de más: bajo los 500 de arranque
    i.umbral_usd = 200
    assert "Se pasó" in que(armar(i))


# ── La salida ────────────────────────────────────────────────────────────────

def test_con_un_solo_asiento_no_se_cae_ni_manda_NaN():
    import json

    from app.export.revision_del_mes_xlsx import construir

    r = correr()
    json.dumps(r, allow_nan=False)
    assert construir(r)[:2] == b"PK"
    claves = [h["clave"] for h in r["hojas"]]
    assert claves[0] == "resumen" and len(claves) == len(set(claves))


def test_un_texto_que_empieza_con_igual_no_es_formula():
    """Un proveedor llamado «=HYPERLINK(...)» no puede ejecutarse al abrir el libro."""
    import io

    import openpyxl

    from app.export.revision_del_mes_xlsx import construir

    r = armar(Insumos(*AM, {AM: mov(L(OPEX, 5000, prov="=1+1", desc="=2+2", o="COM"))}))
    for hoja_ in openpyxl.load_workbook(io.BytesIO(construir(r))):
        for fila in hoja_.iter_rows():
            for c in fila:
                assert not (c.data_type == "f" and str(c.value) in ("=1+1", "=2+2")), (hoja_.title, c.coordinate)


# ── La API ───────────────────────────────────────────────────────────────────

@pytest_asyncio.fixture
async def base():
    pytest.importorskip("aiosqlite")
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

    import app.models  # noqa: F401  — registra las tablas
    from app.api import revision_mes_api  # noqa: F401  — y las que no están en app.models
    from app.db import Base

    motor = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with motor.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    async with AsyncSession(motor, expire_on_commit=False) as s:
        yield s
    await motor.dispose()


async def _sembrar(base, mes=11, hotel=None):
    from app.hotel_actual import HOTEL_ID
    from app.models.mayor_movimiento import MayorMovimiento

    for x in (L(ROOMS, -1000, **NUEVO), L(DEPOSITO, 1000, **NUEVO), L(OPEX, 400, as_="3", prov="Proveedor", o="COM")):
        base.add(MayorMovimiento(
            hotel_id=hotel or HOTEL_ID, anio=2026, mes=mes, cuenta=x.cuenta, seg1=x.seg1, seg2=x.seg2, seg3=x.seg3,
            asiento=x.asiento, linea=x.linea, fecha=x.fecha, descripcion=x.descripcion, desc_asiento=x.desc_asiento,
            origen=x.origen, referencia="", num_doc="", tc=450, moneda="DOL", debito=x.debito, credito=x.credito,
            moneda_archivo="DOL"))
    await base.commit()


@pytest.mark.asyncio
async def test_sin_audit_report_lo_dice_y_no_devuelve_un_reporte_en_cero(base):
    from app.api import revision_mes_api as api
    from app.errores import ErrorApi

    with pytest.raises(ErrorApi) as e:
        await api._insumos(base, 2026, 11, None, None, 500, .1)
    assert e.value.status_code == 409


@pytest.mark.asyncio
async def test_un_budget_que_no_existe_es_404_y_no_el_de_por_defecto(base):
    from app.api import revision_mes_api as api
    from app.errores import ErrorApi

    await _sembrar(base)
    with pytest.raises(ErrorApi) as e:
        await api._insumos(base, 2026, 11, "no-existe", None, 500, .1)
    assert e.value.status_code == 404


@pytest.mark.asyncio
async def test_corre_solo_con_el_mayor_y_avisa_lo_que_falta(base):
    from app.api import revision_mes_api as api

    await _sembrar(base)
    i = await api._insumos(base, 2026, 11, None, None, 500, .1)
    r = armar(i)
    assert next(t for t in r["tarjetas"] if t["t"] == "Ingresos")["a"] == pytest.approx(1000)
    texto = " ".join(r["avisos"])
    for falta in ("Pre-Cierre", "Budget", "Forecast", "Opera", "Trial Balance", "usuario"):
        assert falta in texto


@pytest.mark.asyncio
async def test_el_forecast_del_mes_cerrado_es_lo_PROYECTADO(base):
    """Subir el Pre-Cierre avanza el corte del Forecast vigente a ese mes.

    Desde ahí FinPlan lee noviembre del ACTUAL. Acá la columna tiene que seguir
    siendo lo que se había proyectado, o se compara el mes contra sí mismo.
    """
    from app.api import revision_mes_api as api
    from app.hotel_actual import HOTEL_ID
    from app.models.actual_entry import ActualEntry
    from app.models.scenario import Scenario

    await _sembrar(base)
    for id_, tipo, monto, extra in (("esc-f", "FORECAST", 250, dict(is_current_forecast=True, actuals_through=11)),
                                    ("esc-a", "ACTUAL", 999, {})):
        base.add(Scenario(id=id_, hotel_id=HOTEL_ID, year=2026, type=tipo, version="V", status="draft",
                          source_mode="imported", **extra))
        base.add(ActualEntry(scenario_id=id_, hotel_id=HOTEL_ID, dept_code="0110", account_code="7065",
                             account_name="Cleaning", outlet="", nov=monto))
    await base.commit()
    i = await api._insumos(base, 2026, 11, None, None, 500, .1)
    assert sum(x["meses"][10] for x in i.gl["F"]) == pytest.approx(250)
    assert any("había proyectado" in a for a in i.avisos)
    # Y el escenario de la base no se toca.
    assert (await base.get(Scenario, "esc-f")).actuals_through == 11 and not base.dirty


@pytest.mark.parametrize("forecast,es", [((1000, 500), True), ((1010, 505), True), ((500, 1000), False), ((0, 0), False)])
def test_un_forecast_que_copio_el_real_se_reconoce(forecast, es):
    """(500, 1000) suma lo mismo que el real y NO es copia: es otra distribución."""
    from app.api.revision_mes_api import _ya_trae_el_real

    f = lambda v: [dict(dept="0110", cuenta=c, meses=[0.0] * 10 + [float(x), 0.0]) for c, x in zip(("7065", "7105"), v)]  # noqa: E731
    assert _ya_trae_el_real(f(forecast), f((1000, 500)), 11) is es
    assert _ya_trae_el_real(f(forecast), None, 11) is False


@pytest.mark.asyncio
async def test_no_se_mezcla_otra_propiedad_ni_otro_mes(base):
    from app.api import revision_mes_api as api

    await _sembrar(base)
    await _sembrar(base, hotel="ZZZ")
    await _sembrar(base, mes=12)
    i = await api._insumos(base, 2026, 11, None, None, 500, .1)
    assert len(i.mayor[AM]) == 3 and (2026, 12) not in i.mayor


@pytest.mark.asyncio
async def test_las_opciones_son_los_meses_que_hay(base):
    from app.api import revision_mes_api as api

    await _sembrar(base)
    await _sembrar(base, mes=10)
    r = await api.opciones(db=base, _=object())
    assert [(m["anio"], m["mes"], m["mayor"], m["precierre"]) for m in r["meses"]] == [
        (2026, 11, True, False), (2026, 10, True, False)]


def test_las_rutas_son_de_solo_lectura():
    """El reporte lee. Si algún día escribe algo, esta prueba obliga a pensarlo.

    La única que escribe es el pase al Forecast (owner, 2026-12-18): mueve una
    cuenta de un Forecast abierto, nunca el Actual ni lo subido del mes.
    """
    from app.api import revision_mes_api as api

    escriben = {"/revision-mes/pase-forecast/"}
    assert api.router.routes
    for ruta in api.router.routes:
        assert ruta.methods == ({"POST"} if ruta.path in escriben else {"GET"}), ruta.path


def test_el_credito_de_reparto_no_es_un_renglon_del_resumen():
    """Owner, 2026-12-18: los créditos de distribución nunca aparecen solos; se
    reparten dentro del gasto del departamento que dejan en cero."""
    caf = "7380-0220-001-000-000-00-00"
    cre = "4999-0220-001-000-000-00-00"
    r = armar(Insumos(*AM, {AM: mov(L(caf, 1000, prov="Proveedor", o="COM"),
                                   L(cre, -1000, desc="Distribución cafetería"))}))
    filas = hoja(r, "resumen")["filas"]
    nombres = [x["v"][0] for x in filas if x.get("v")]
    assert "Reparto interno" not in nombres
    opex = next(x for x in filas if x.get("v") and x["v"][0] == "Opex")
    assert abs(opex["v"][2]) < 0.01      # la cafetería queda en cero DENTRO del opex
