# -*- coding: utf-8 -*-
"""EN UNA VERSIÓN POR DRIVERS, CADA LÍNEA DEL CHECKBOOK DE INGRESOS TIENE UN DUEÑO.

Owner, 2026-12-10: escribió en el checkbook del Budget 2027 Working (Retail
+13.000; Food −74.030; Tours −66.980…). La versión leía drivers: el guardado se
aceptó como «espejo», el Recalcular lo pisó y el P&L nunca se movió. «No sé
cuándo debe ser por driver y cuándo por otra cosa… estandaricemos.»

Lo que sostienen estas pruebas:
  1. Escribir en una línea calculada (Rooms, Food…) o de otro driver (Spa, Club)
     se RECHAZA con 409 y no se guarda nada — ni las otras líneas.
  2. Las líneas manuales (Retail, Lavandería, Innoceana, F&B Misc) se guardan
     donde el P&L las lee y quedan en el registro de cambios.
  3. Mover el P&L sigue siendo solo de administradores.
  4. La pantalla sabe el dueño de cada línea.
"""
import inspect
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.api import revenue_api as ra
from app.errores import ErrorApi
from app.models.revenue_entry import REVENUE_LINES

MESES = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]


def _fila(line, monto):
    return SimpleNamespace(line=line, **{m: Decimal(str(monto)) for m in MESES})


class _Db:
    def __init__(self):
        self.commits = 0

    async def commit(self):
        self.commits += 1


def _escenario():
    return SimpleNamespace(id="esc-1", hotel_id="CWL", revenue_source="drivers")


@pytest.fixture
def espias(monkeypatch):
    llamadas = {"persistir": [], "registrar": []}

    async def _persistir(db, escenario, montos):
        llamadas["persistir"].append(montos)

    def _registrar(*a, **k):
        llamadas["registrar"].append(a)

    async def _sin_master(db, sid):
        return None

    monkeypatch.setattr(ra, "persistir_ingreso_de_driver", _persistir)
    monkeypatch.setattr(ra, "registrar_cambio_ingreso", _registrar)
    monkeypatch.setattr(ra, "_sm_de", _sin_master)
    return llamadas


ADMIN = SimpleNamespace(email="admin@x.test", role="admin")
COLABORADOR = SimpleNamespace(email="c@x.test", role="collaborator")


def test_cada_linea_tiene_un_dueno_y_las_manuales_son_cinco():
    duenos = {ln: ra.dueno_de_linea(ln) for ln in REVENUE_LINES}
    assert set(duenos.values()) <= {"drivers", "spa", "club", "manual"}
    assert sorted(ln for ln, d in duenos.items() if d == "manual") == [
        "FNB_MISC", "INNOCEANA", "LAUNDRY", "MISC_OTHER", "RETAIL"]
    for ln in ("ROOMS", "FOOD", "BEVERAGE", "ACTIVITIES", "TRANSPORT", "SUSTAINABILITY"):
        assert duenos[ln] == "drivers"


@pytest.mark.asyncio
async def test_una_linea_calculada_se_rechaza_y_no_se_guarda_nada(espias):
    db = _Db()
    antes = {"FOOD": Decimal("1200"), "RETAIL": Decimal("120")}
    despues = {"FOOD": Decimal("600"), "RETAIL": Decimal("240")}
    filas = [_fila("FOOD", 50), _fila("RETAIL", 20)]
    with pytest.raises(ErrorApi) as e:
        await ra._guardar_checkbook_en_drivers(db, _escenario(), filas, antes, despues, ADMIN)
    assert e.value.status_code == 409
    assert e.value.clave == "revenue.linea_de_drivers"
    assert "Food" in e.value.detail["mensaje"]
    # Ni la línea manual se guarda: el guardado es todo o nada.
    assert espias["persistir"] == [] and espias["registrar"] == [] and db.commits == 0


@pytest.mark.asyncio
async def test_una_linea_manual_llega_al_pl_y_queda_registrada(espias):
    db = _Db()
    antes = {"FOOD": Decimal("1200"), "RETAIL": Decimal("120")}
    despues = {"FOOD": Decimal("1200"), "RETAIL": Decimal("240")}
    filas = [_fila("FOOD", 100), _fila("RETAIL", 20)]
    r = await ra._guardar_checkbook_en_drivers(db, _escenario(), filas, antes, despues, ADMIN)
    assert r["mueve_el_pl"] is True and r["saved"] == 1
    assert r["total_antes"] == 1320.0 and r["total_despues"] == 1440.0
    # Solo la línea que cambió, y por el camino que el P&L lee en modo drivers.
    assert list(espias["persistir"][0]) == ["RETAIL"]
    assert espias["persistir"][0]["RETAIL"] == [Decimal("20")] * 12
    assert len(espias["registrar"]) == 1 and db.commits == 1


@pytest.mark.asyncio
async def test_un_colaborador_no_mueve_el_pl(espias):  # noqa: D103
    with pytest.raises(Exception) as e:
        await ra._guardar_checkbook_en_drivers(
            _Db(), _escenario(), [_fila("RETAIL", 20)],
            {"RETAIL": Decimal("120")}, {"RETAIL": Decimal("240")}, COLABORADOR)
    assert getattr(e.value, "status_code", None) == 403
    assert espias["persistir"] == []


@pytest.mark.asyncio
async def test_sin_cambios_no_escribe_nada(espias):
    db = _Db()
    r = await ra._guardar_checkbook_en_drivers(
        db, _escenario(), [_fila("FOOD", 100)], {"FOOD": Decimal("1200")}, {"FOOD": Decimal("1200")}, ADMIN)
    assert r["saved"] == 0 and r["mueve_el_pl"] is False
    assert espias["persistir"] == [] and db.commits == 0


def test_el_guardado_en_drivers_ya_no_es_un_espejo_que_se_pierde():
    src = inspect.getsource(ra.bulk_replace_revenue_checkbook)
    assert "_guardar_checkbook_en_drivers" in src
    assert "espejo (la versión lee drivers)" not in src


def test_la_pantalla_recibe_el_dueno_de_cada_linea():
    assert '"dueno"' in inspect.getsource(ra.get_revenue_checkbook)
