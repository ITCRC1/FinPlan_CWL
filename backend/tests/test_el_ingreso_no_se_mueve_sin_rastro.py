# -*- coding: utf-8 -*-
"""EL INGRESO DE UNA VERSIÓN NO SE MUEVE SIN AVISO NI SIN RASTRO.

Owner, 2026-12-03: el Budget 2027 Working pasó de leer el ingreso de los drivers
(ocupación × tarifa × paquete) a leer el checkbook, que traía el colchón del 7 %
que no consume. El ingreso del año bajó $208.052, mayo/junio/agosto volvieron a
pérdida, y nadie supo quién, cuándo ni cuánto antes de verlo en el P&L.

Lo que estas pruebas sostienen:
  1. Cambiar la fuente es SOLO de administradores.
  2. Antes de cambiarla, hay un endpoint que dice cuánto se mueve (sin escribir).
  3. Cada cambio de fuente, guardado del checkbook y «pasar al checkbook» deja
     una fila en `cambios_de_ingreso` con quién, cuándo y el total antes/después.
  4. El cambio hecho desde Claude (conector) también queda registrado.
"""
import inspect
import pathlib
from decimal import Decimal

import pytest

from app.api import _cambios_de_ingreso as ci
from app.api import revenue_api as ra
from app.auth import get_current_user
from app.models.cambio_ingreso import CambioIngreso

BACKEND = pathlib.Path(__file__).resolve().parents[1]


def _dependencia(func, nombre):
    return inspect.signature(func).parameters[nombre].default.dependency


# ── 1. quién puede ────────────────────────────────────────────────────────────
def test_cambiar_la_fuente_sabe_quien_lo_hace():
    assert _dependencia(ra.set_revenue_source, "user") is get_current_user


def test_guardar_y_pasar_al_checkbook_saben_quien_lo_hace():
    assert _dependencia(ra.bulk_replace_revenue_checkbook, "user") is get_current_user
    assert _dependencia(ra.push_revenue_to_checkbook, "user") is get_current_user
    # Y los dos frenan a quien no es admin cuando de verdad mueven el ingreso.
    for f in (ra.bulk_replace_revenue_checkbook, ra.push_revenue_to_checkbook):
        src = inspect.getsource(f)
        assert '!= "admin"' in src and "status_code=403" in src, f.__name__


# ── 2 y 3. aviso e historia, con una sesión de mentira ────────────────────────
class _Escenario:
    def __init__(self, fuente="drivers"):
        self.id = "esc-1"
        self.hotel_id = "CWL"
        self.revenue_source = fuente

    def assert_editable(self):
        return None


class _Db:
    def __init__(self):
        self.agregados = []
        self.commits = 0

    def add(self, obj):
        self.agregados.append(obj)

    async def commit(self):
        self.commits += 1


class _Usuario:
    email = "admin@ejemplo.test"
    role = "admin"


class _Colaborador:
    email = "colaborador@ejemplo.test"
    role = "collaborator"


def _fuentes(monkeypatch, escenario, totales):
    async def _get(_sid, _db):
        return escenario

    async def _por_fuente(_db, _esc, fuente):
        lineas = totales[fuente]
        return sum(lineas.values(), Decimal("0")), lineas

    monkeypatch.setattr(ra, "_get_scenario_or_404", _get)
    monkeypatch.setattr(ra, "ingreso_por_fuente", _por_fuente)


TOTALES = {
    "drivers": {"ROOMS": Decimal("3533456.59"), "FOOD": Decimal("1000000")},
    "checkbook": {"ROOMS": Decimal("3533456.59"), "FOOD": Decimal("924737")},
}


@pytest.mark.asyncio
async def test_el_impacto_se_ve_antes_y_no_escribe(monkeypatch):
    esc, db = _Escenario("drivers"), _Db()
    _fuentes(monkeypatch, esc, TOTALES)
    r = await ra.impacto_de_cambiar_fuente("esc-1", a="checkbook", db=db)
    assert r["fuente_actual"] == "drivers" and r["fuente_nueva"] == "checkbook"
    assert r["diferencia"] == pytest.approx(-75263.0)
    assert [x["linea"] for x in r["por_linea"]] == ["FOOD"]   # solo lo que cambia
    assert esc.revenue_source == "drivers"                    # no tocó la versión
    assert db.agregados == [] and db.commits == 0


@pytest.mark.asyncio
async def test_cambiar_la_fuente_deja_quien_cuando_y_cuanto(monkeypatch):
    esc, db = _Escenario("drivers"), _Db()
    _fuentes(monkeypatch, esc, TOTALES)
    r = await ra.set_revenue_source("esc-1", ra.RevenueSourceUpdate(revenue_source="checkbook"),
                                    db=db, user=_Usuario())
    assert r["updated"] is True and esc.revenue_source == "checkbook"
    [fila] = db.agregados
    assert isinstance(fila, CambioIngreso)
    assert (fila.quien, fila.accion, fila.antes, fila.despues) == (
        "admin@ejemplo.test", "fuente", "drivers", "checkbook")
    assert fila.total_despues - fila.total_antes == Decimal("-75263.00")
    assert "FOOD" in fila.detalle
    assert db.commits == 1


@pytest.mark.asyncio
async def test_poner_la_misma_fuente_no_registra_nada(monkeypatch):
    esc, db = _Escenario("drivers"), _Db()
    _fuentes(monkeypatch, esc, TOTALES)
    r = await ra.set_revenue_source("esc-1", ra.RevenueSourceUpdate(revenue_source="drivers"),
                                    db=db, user=_Usuario())
    assert r["updated"] is False
    assert db.agregados == [] and db.commits == 0


@pytest.mark.asyncio
async def test_un_colaborador_no_puede_cambiar_la_fuente_si_mueve_plata(monkeypatch):
    from fastapi import HTTPException
    esc, db = _Escenario("drivers"), _Db()
    _fuentes(monkeypatch, esc, TOTALES)
    with pytest.raises(HTTPException) as e:
        await ra.set_revenue_source("esc-1", ra.RevenueSourceUpdate(revenue_source="checkbook"),
                                    db=db, user=_Colaborador())
    assert e.value.status_code == 403
    assert esc.revenue_source == "drivers" and db.agregados == [] and db.commits == 0


@pytest.mark.asyncio
async def test_una_version_vacia_la_cambia_cualquiera_y_queda_anotado(monkeypatch):
    """La pantalla de Escenarios pone «checkbook» al crear la versión: $0 → $0."""
    esc, db = _Escenario("drivers"), _Db()
    _fuentes(monkeypatch, esc, {"drivers": {}, "checkbook": {}})
    r = await ra.set_revenue_source("esc-1", ra.RevenueSourceUpdate(revenue_source="checkbook"),
                                    db=db, user=_Colaborador())
    assert r["updated"] is True and esc.revenue_source == "checkbook"
    assert db.agregados[0].quien == "colaborador@ejemplo.test"


def test_el_detalle_va_de_la_linea_que_mas_mueve_a_la_que_menos():
    antes = {"FOOD": Decimal("1000"), "ACTIVITIES": Decimal("500"), "ROOMS": Decimal("10")}
    despues = {"FOOD": Decimal("900"), "ACTIVITIES": Decimal("0"), "ROOMS": Decimal("10")}
    assert ci.detalle_por_linea(antes, despues) == "ACTIVITIES -500 · FOOD -100"


def test_la_vista_con_otra_fuente_no_toca_la_version():
    esc = _Escenario("checkbook")
    vista = ci._ConFuente(esc, "drivers")
    assert vista.revenue_source == "drivers" and vista.hotel_id == "CWL"
    assert esc.revenue_source == "checkbook"


# ── 4. todos los caminos dejan rastro ─────────────────────────────────────────
def test_todos_los_caminos_que_mueven_el_ingreso_registran():
    for f in (ra.set_revenue_source, ra.bulk_replace_revenue_checkbook, ra.push_revenue_to_checkbook):
        assert "registrar_cambio_ingreso(" in inspect.getsource(f), f.__name__
    from app import claude_escritura
    src = inspect.getsource(claude_escritura.fuente_ingresos)
    assert "registrar(" in src and '"fuente_conector"' in src


def test_la_tabla_existe_en_la_migracion_con_las_columnas_del_modelo():
    mig = (BACKEND / "alembic" / "versions" / "170_cambios_de_ingreso.py").read_text(encoding="utf-8")
    assert '"cambios_de_ingreso"' in mig
    for col in CambioIngreso.__table__.columns:
        assert f'"{col.name}"' in mig, col.name
