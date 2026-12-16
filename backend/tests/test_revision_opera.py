# -*- coding: utf-8 -*-
"""Saldos de Opera y quién ajustó: lo que se prepara antes de tener los archivos.

Owner, 2026-12-16: *«ver qué reversaron, y quién lo hizo»* · *«dejá todo listo
para hacerlo más adelante»*. Todos los datos son inventados.
"""
import io
from types import SimpleNamespace as NS

import pytest

from app.importers import opera_revision as O
from app.revision_mes import Insumos, armar
from tests.test_revision_del_mes import AM, DEPOSITO, L, NUEVO, ROOMS, base, hoja, mov  # noqa: F401

TB = """
                     Hotel de Prueba Costa Rica                 01-12-26
                              Trial Balance                        06:59
       Deposit Ledger Activity                                 - 1,749.92
       Guest Ledger Balance                                    - 7,599.35
 Guest Ledger
       Balance Yesterday                                       - 5,019.96
            Payments                                          - 11,606.81
       Balance Today                                           - 7,599.35
 AR Ledger
       Balance Yesterday                                       110,766.80
       Balance Today                                           118,908.13
 Deposit Ledger
       Balance Yesterday                                        - 1,200.00
            3753      PAYMENT VISA              342.00
       Balance Today                                            - 1,500.00
 Package Ledger
       Balance Yesterday                                            339.00
       Balance Actual                                               500.00
       Balance Today                                                339.00
 Hotel Balance                                                - 940,450.65
 Filter   Date: 30-11-26   trial_balance
"""


@pytest.fixture
def pdf(monkeypatch):
    import pypdf

    def poner(texto):
        monkeypatch.setattr(pypdf, "PdfReader", lambda _: NS(pages=[NS(extract_text=lambda **k: texto)]))
    return poner


def test_trial_balance_lee_el_dia_FILTRADO_y_no_el_de_impresion(pdf):
    pdf(TB)
    r = O.leer_trial_balance(b"", "Hotel de Prueba")
    assert r["fecha"] == "2026-11-30"
    assert r["ledgers"] == {"guest": {"ayer": -5019.96, "hoy": -7599.35}, "ar": {"ayer": 110766.80, "hoy": 118908.13},
                            "deposito": {"ayer": -1200.0, "hoy": -1500.0}, "paquete": {"ayer": 339.0, "hoy": 339.0}}


@pytest.mark.parametrize("texto,hotel,dice", [
    (TB, "Otro Hotel", "no es de Otro Hotel"), ("Cashier Audit", "", "no es un Trial Balance"),
    (TB.replace(" Deposit Ledger\n", " Otro\n"), "", "Deposit Ledger"), (TB.replace("Date: 30-11-26", ""), "", "fecha")])
def test_trial_balance_que_no_sirve_dice_por_que(pdf, texto, hotel, dice):
    pdf(texto)
    with pytest.raises(O.ArchivoNoReconocido, match=dice):
        O.leer_trial_balance(b"", hotel)


@pytest.mark.parametrize("v,n", [("- 1,048.00", -1048), ("(25.50)", -25.5), ("1,048.00-", -1048), (" 342.00", 342),
                                 ("$5", 5), ("", None), (None, None), ("Total", None), (0, 0), ("1.2.3", None)])
def test_numero(v, n):
    assert O.numero(v) == n


@pytest.mark.parametrize("v,f", [("07-12-26", "2026-12-07"), ("07-DEC-26", "2026-12-07"), ("07/12/2026 10:30", "2026-12-07"),
                                 ("2026-12-07T10:30:00", "2026-12-07"), ("07-AGO-2026", "2026-08-07"), ("32-12-26", None), ("", None)])
def test_fecha_dia_primero(v, f):
    assert (O.fecha(v).isoformat() if O.fecha(v) else None) == f


# ── Ajustes con usuario ──────────────────────────────────────────────────────

XML = """<FINJRNL><LIST_G_CODE>
 <G_CODE><TRX_CODE>1000</TRX_CODE><TRX_DESC>Accomodation</TRX_DESC><LIST_G_T>
  <G_T><BUSINESS_DATE>05-11-26</BUSINESS_DATE><CASHIER_DEBIT>500</CASHIER_DEBIT><CASHIER_CREDIT/><USER_NAME>ANA</USER_NAME><ROOM>12</ROOM><GUEST_NAME>Perez,Luis</GUEST_NAME><REMARK/></G_T>
  <G_T><BUSINESS_DATE>05-11-26</BUSINESS_DATE><CASHIER_DEBIT>-80</CASHIER_DEBIT><CASHIER_CREDIT/><USER_NAME>ANA</USER_NAME><ROOM>12</ROOM><GUEST_NAME>Perez,Luis</GUEST_NAME><REMARK>Sr. PEREZ se fue antes</REMARK></G_T>
 </LIST_G_T><SUM_DEBIT>420</SUM_DEBIT></G_CODE>
 <G_CODE><TRX_CODE>6706</TRX_CODE><TRX_DESC>Adjusment Sirena Tour</TRX_DESC><LIST_G_T>
  <G_T><BUSINESS_DATE>06-11-26</BUSINESS_DATE><CASHIER_DEBIT>- 1,048.00</CASHIER_DEBIT><CASHIER_CREDIT/><USER_NAME>BETO</USER_NAME><ROOM>3</ROOM></G_T>
 </LIST_G_T></G_CODE>
 <G_CODE><TRX_CODE>3753</TRX_CODE><TRX_DESC>PAYMENT VISA</TRX_DESC><LIST_G_T>
  <G_T><BUSINESS_DATE>06-11-26</BUSINESS_DATE><CASHIER_DEBIT/><CASHIER_CREDIT>900</CASHIER_CREDIT><USER_NAME>ANA</USER_NAME></G_T>
  <G_T><BUSINESS_DATE>07-11-26</BUSINESS_DATE><CASHIER_DEBIT/><CASHIER_CREDIT>-342</CASHIER_CREDIT><USER_NAME>BETO</USER_NAME></G_T>
 </LIST_G_T></G_CODE>
</LIST_G_CODE></FINJRNL>""".encode()


def test_del_diario_completo_quedan_ajustes_reversos_y_pagos_devueltos():
    r = O.leer_ajustes(XML)
    assert [(x["f"], x["c"], x["m"], x["u"], x["t"]) for x in r] == [
        ("2026-11-05", "1000", -80, "ANA", "Reverso"), ("2026-11-06", "6706", -1048, "BETO", "Ajuste"),
        ("2026-11-07", "3753", 342, "BETO", "Pago devuelto")]


def test_el_nombre_del_huesped_no_se_guarda():
    texto = str(O.leer_ajustes(XML)).upper()
    assert "PEREZ" not in texto and "LUIS" not in texto and "SE FUE ANTES" in texto


def test_pagos_en_positivo_no_son_todos_devoluciones():
    """Otro reporte puede traer los cobros en positivo: no son devoluciones."""
    csv = "Trx Code,Description,Date,Amount,User\n1000,Room,05-11-26,500,ANA\n3753,Visa,05-11-26,300,ANA\n3753,Visa,06-11-26,200,ANA\n3753,Visa,07-11-26,-50,BETO\n"
    assert [(x["m"], x["t"]) for x in O.leer_ajustes(csv.encode())] == [(50, "Pago devuelto")]


def test_un_archivo_solo_de_ajustes_no_voltea_los_pagos():
    csv = "Trx Code;Description;Date;Amount;User\n6706;Aj;05-11-26;-10;ANA\n3753;Visa;05-11-26;300;ANA\n"
    assert {(x["m"], x["t"]) for x in O.leer_ajustes(csv.encode())} == {(-10, "Ajuste"), (300, "Pago devuelto")}


def test_excel_con_titulos_arriba_del_encabezado():
    import datetime as dt

    import openpyxl

    wb = openpyxl.Workbook()
    for f in (["Hotel"], [], ["Fecha", "Código", "Descripción", "Monto", "Usuario", "Motivo"],
              [dt.datetime(2026, 11, 5), 6706, "Ajuste tour", -25.5, "ANA", "No salió"], ["Total", None, None, -25.5]):
        wb.active.append(f)
    b = io.BytesIO()
    wb.save(b)
    assert [(x["f"], x["c"], x["m"], x["u"], x["q"]) for x in O.leer_ajustes(b.getvalue())] == [
        ("2026-11-05", "6706", -25.5, "ANA", "No salió")]


@pytest.mark.parametrize("datos,dice", [
    (b"Trx Code,Date,Amount\n6706,05-11-26,-1\n", "usuario"), (b"%PDF-1.7", "XML o Excel"), (b"<A><B>", "incompleto"),
    (b"Trx Code,Date,Amount,User\n", "ning"), (b"", "vac")])
def test_un_archivo_que_no_sirve_dice_que_le_falta(datos, dice):
    with pytest.raises(O.ArchivoNoReconocido, match=dice):
        O.leer_ajustes(datos)


# ── En el reporte ────────────────────────────────────────────────────────────

def _insumos(**k):
    aj = L("4400-0150-001-000-000-00-00", 100, prov="6706 Adjusment Sirena Tour", desc=NUEVO["desc"], f="06/11/26")
    return Insumos(*AM, {AM: mov(L(ROOMS, -1000, **NUEVO), aj, L(DEPOSITO, 900, **NUEVO))}, **k)


AJ = [dict(f="2026-11-06", h="", c="6706", d="Adjusment Sirena Tour", m=-100.0, u="BETO", r="3", q="No salió", t="Ajuste")]


def test_sin_los_archivos_el_reporte_corre_y_lo_dice():
    r = armar(_insumos())
    assert hoja(r, "quien")["vacia"] and "saldo vacío" in str(hoja(r, "cobros")["filas"])
    assert not any("contra Opera" in str(f["v"][0]) for f in hoja(r, "controles")["filas"])


def test_con_los_archivos_sale_quien_y_se_controla():
    r = armar(_insumos(ajustes=AJ, saldos={"deposito": (5000.0, 4100.0), "guest": (None, 3.0), "ar": (10.0, 99.0)}))
    assert [f["v"][0] for f in hoja(r, "quien")["filas"]] == ["TOTAL", "BETO", "6706 Adjusment Sirena Tour"]
    assert any(f["v"][1] == "6706" and f["v"][6] == "BETO" for f in hoja(r, "ajustes")["filas"])
    est = {f["v"][0]: (f["v"][3], f["v"][4]) for f in hoja(r, "controles")["filas"] if len(f["v"]) > 4}
    assert est["Depósitos anticipados: saldo del mayor contra Opera"] == (0, "OK")
    assert est["Cuentas por cobrar: saldo del mayor contra Opera"] == (-89, "VER")
    assert est["Ajustes de ingreso: mayor contra el reporte de Opera"] == (0, "OK")
    assert "Cuenta de huéspedes: saldo del mayor contra Opera" not in est      # falta el saldo inicial


def test_el_saldo_sale_del_ultimo_dia_o_de_la_vispera_del_siguiente():
    from app.api.revision_mes_api import _saldos

    tb = lambda a, h: {"ledgers": {k: {"ayer": a, "hoy": h} for k in ("deposito", "guest", "ar")}}   # noqa: E731
    s = _saldos({("saldos", "2026-10-31"): tb(-1, -2), ("saldos", "2026-12-01"): tb(-3, -4)}, [], 2026, 11)
    assert s == {"deposito": (2, 3), "guest": (-2, -3), "ar": (-2, -3)}
    corte = [{"as_of": "2026-10-31", "total": 7.0}, {"as_of": "2026-11-28", "total": 8.0}]
    assert _saldos({}, corte, 2026, 11) == {"deposito": (7.0, None), "guest": (None, None), "ar": (None, None)}


# ── Subir ────────────────────────────────────────────────────────────────────

def _archivo(datos, nombre="a.xml"):
    async def read():
        return datos
    return NS(read=read, filename=nombre)


@pytest.mark.asyncio
async def test_subir_reemplaza_el_mes_y_no_acepta_otro(base):   # noqa: F811
    from app.api import revision_opera_api as api
    from app.api.revision_mes_api import _opera
    from app.errores import ErrorApi

    u = NS(email="x@y.z")
    assert (await api.subir_ajustes(_archivo(XML), 2026, 11, base, u))["reemplazo"] is False
    r = await api.subir_ajustes(_archivo(XML), 2026, 11, base, u)
    assert (r["filas"], r["usuarios"], r["reemplazo"]) == (3, 2, True)
    with pytest.raises(ErrorApi) as e:
        await api.subir_ajustes(_archivo(XML), 2026, 12, base, u)
    assert e.value.status_code == 422 and "2026-11" in str(e.value.detail)
    assert len((await _opera(base, 2026, 11))["ajustes"]) == 3 and not (await _opera(base, 2026, 12))["ajustes"]


@pytest.mark.asyncio
async def test_el_trial_balance_llega_al_estado(base, pdf, monkeypatch):   # noqa: F811
    from app.api import revision_mes_api, revision_opera_api as api

    monkeypatch.setattr(api, "HOTEL_NAME", "Hotel de Prueba")
    pdf(TB)
    await api.subir_trial_balance(_archivo(b"", "tb.pdf"), base, NS(email="x@y.z"))
    e = await revision_mes_api.estado(2026, 11, base, None)
    s = next(r for r in e["reportes"] if r["clave"] == "saldos")
    assert (s["estado"], s["detalle"]) == ("parcial", "Falta al 31/10/2026")
