# -*- coding: utf-8 -*-
"""Control del Budget por departamento — la pantalla de los gerentes y sus avisos.

Owner, 2026-12-11 (ver `app/engine/control_budget.py` para el porqué de cada
número). Decisiones del owner ese día:

* Avisos por **correo + pantalla**.
* Lo permitido: **lo variable sigue la ocupación**, lo fijo queda en el Budget.
* Planilla: los gerentes ven **puesto y FTE** (headcount), sin montos ni salarios.
  Los nombres, solo quien administra (owner, 2026-12-11: «para los gerentes, solo
  poner posición»).
* La plata que el gerente controla es **solo OPEX (7xxx)**: el total del
  departamento, los avisos de exceso y el anticipo del mes siguiente. El costo de
  ventas se controla por su indicador y la planilla por headcount (owner,
  2026-12-11: «ellos deben preocuparse solo por OPEX»).
* El gasto real entra con el **Pre-Cierre que el owner sube cada viernes**
  (*«yo subo pre cierre los viernes y actualiza sus gastos y sus métricas»*):
  los avisos de exceso salen después de cada subida. El mes en curso queda
  A MEDIAS hasta el cierre: la pantalla dice hasta qué fecha llega el dato.

⚠️ **Lo que ve cada uno.** Un admin ve todos los departamentos. Cualquier otro
usuario ve SOLO los departamentos donde es encargado o vigilante: la lista y el
detalle se filtran acá, en el backend, no escondiendo botones en la pantalla.

⚠️ **Los salarios no salen de este módulo.** La planilla viaja con nombre,
puesto y FTE; el monto de planilla viaja sólo como total por cuenta del
departamento — el mismo que ya está en el mayor.
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_admin, get_current_user, lector_del_consolidado
from app.db import get_db, get_session
from app.engine import break_even as be
from app.engine import control_budget as cb
from app.engine.pl_engine import consolidate_dept, consolidate_dept_raiz
from app.errores import ErrorApi
from app.hotel_actual import HOTEL_ID
from app.models.control_budget import (ROLES_CONTROL, ControlAviso, ControlConfig,
                                       ControlResponsable)
from app.models.department_catalog import DepartmentCatalog
from app.models.payroll_position import PayrollPosition, get_fte, es_contrato
from app.models.scenario import Scenario, actual_de_verdad
from app.models.user import User

log = logging.getLogger(__name__)
router = APIRouter()

MESES_ES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
            "setiembre", "octubre", "noviembre", "diciembre"]
_TZ_CR = timezone(timedelta(hours=-6))   # Costa Rica no tiene horario de verano


# ───────────────────────────── configuración ─────────────────────────────
async def _config(db: AsyncSession) -> dict[str, str]:
    filas = (await db.execute(select(ControlConfig).where(
        ControlConfig.hotel_id == HOTEL_ID))).scalars().all()
    return {f.clave: f.valor for f in filas}


async def _poner_config(db: AsyncSession, clave: str, valor: str) -> None:
    fila = (await db.execute(select(ControlConfig).where(
        ControlConfig.hotel_id == HOTEL_ID, ControlConfig.clave == clave))).scalar_one_or_none()
    if fila is None:
        db.add(ControlConfig(hotel_id=HOTEL_ID, clave=clave, valor=valor))
    else:
        fila.valor = valor


def _umbral(cfg: dict) -> float:
    try:
        u = float(cfg.get("umbral_amarillo") or cb.UMBRAL_AMARILLO)
        return u if 0 < u <= 1 else cb.UMBRAL_AMARILLO
    except ValueError:
        return cb.UMBRAL_AMARILLO


async def _presupuesto(db: AsyncSession, anio: int, cfg: dict) -> Scenario | None:
    """El Budget contra el que se controla el año.

    El que eligió el admin; si no eligió, el Budget más reciente del año. No se
    adivina con el nombre de la versión: cada hotel les pone otro.
    """
    elegido = cfg.get(f"presupuesto_{anio}")
    if elegido:
        esc = await db.get(Scenario, elegido)
        if esc is not None:
            return esc
    return (await db.execute(
        select(Scenario).where(Scenario.hotel_id == HOTEL_ID, Scenario.year == anio,
                               Scenario.type == "BUDGET")
        .order_by(Scenario.created_at.desc()))).scalars().first()


def _etiqueta(esc: Scenario | None) -> dict | None:
    if esc is None:
        return None
    return {"id": esc.id, "tipo": esc.type, "anio": esc.year, "version": esc.version}


# ───────────────────────────── permisos ─────────────────────────────
async def _responsables(db: AsyncSession) -> list[ControlResponsable]:
    return list((await db.execute(select(ControlResponsable).where(
        ControlResponsable.hotel_id == HOTEL_ID))).scalars().all())


async def _visibles(db: AsyncSession, user: User) -> set[str] | None:
    """None = todo (admin). Si no, los departamentos donde responde por algo."""
    if user.role == "admin":
        return None
    yo = (user.email or "").strip().lower()
    return {r.dept_code for r in await _responsables(db) if r.email.strip().lower() == yo}


def _quien(r: ControlResponsable) -> str:
    return r.nombre or r.email


# ───────────────────────────── los datos ─────────────────────────────
async def _ocupacion_de(db: AsyncSession, esc: Scenario | None) -> list[float | None]:
    """Noches ocupadas por mes de un escenario. None donde no hay dato."""
    if esc is None:
        return [None] * 12
    from app.models.scenario_stat import ScenarioStat
    filas = (await db.execute(select(ScenarioStat).where(
        ScenarioStat.scenario_id == esc.id))).scalars().all()
    out: list[float | None] = [None] * 12
    for f in filas:
        if 1 <= f.month <= 12 and f.rooms_occupied:
            out[f.month - 1] = float(f.rooms_occupied)
    if any(v for v in out) or esc.type == "ACTUAL":
        return out
    # Un Budget por drivers puede no tener la tabla llena: se toma del P&L.
    try:
        from app.api.pl_api import _monthly_results
        for r in await _monthly_results(db, esc):
            occ = (r.get("kpis") or {}).get("rooms_occupied")
            if occ:
                out[r["month"] - 1] = float(occ)
    except Exception:   # noqa: BLE001 — sin ocupación queda el Budget, no un 500
        log.exception("control: no se pudo leer la ocupación de %s", esc.id)
    return out


async def _pacing(db: AsyncSession, anio: int) -> tuple[list, list]:
    """(en libros, proyección) por mes, del pacing de habitaciones."""
    otb, proy = [None] * 12, [None] * 12
    try:
        from app.api.pacing_api import _tecnico
        r = await _tecnico(db, anio, "rooms", "avail", "auto", "es")
        for m in r.get("meses") or []:
            i = int(m.get("i") or 0) - 1
            if 0 <= i < 12:
                otb[i] = float(m.get("otb") or 0) or None
                proy[i] = float(m.get("proj") or 0) or None
    except Exception:   # noqa: BLE001
        log.exception("control: no se pudo leer el pacing de %s", anio)
    return otb, proy


async def _filas_gasto(db: AsyncSession, esc: Scenario | None) -> tuple[list[dict], list[dict]]:
    """(gasto, ingreso) del mayor del escenario. El ingreso sólo sirve para las
    métricas de costo (food cost %, beverage cost %)."""
    if esc is None:
        return [], []
    from app.api import gl_api
    grilla, *_ = await gl_api._grilla(db, esc)
    grilla = [r for r in grilla if r.get("categoria") != "STATISTICS"]
    return ([r for r in grilla if r["clase"] in cb.CLASES_DE_GASTO],
            [r for r in grilla if r["clase"] == "4"])


async def _nombres_dept(db: AsyncSession) -> dict[str, str]:
    return {d.dept_code: (d.dept_name or d.dept_code)
            for d in (await db.execute(select(DepartmentCatalog))).scalars()}


def _cadena(dept: str) -> list[str]:
    """El departamento y sus padres, hasta la raíz."""
    out = [dept]
    while True:
        p = consolidate_dept(out[-1])
        if not p or p == out[-1] or p in out:
            return out
        out.append(p)


def _reglas_de(cfg: dict) -> list[cb.Regla]:
    """Las unidades de control. Se pueden reemplazar con `unidades` (JSON) en la
    configuración; si no, las de CWL que definió el owner."""
    import json
    crudo = cfg.get("unidades")
    if crudo:
        try:
            return cb.reglas_desde(json.loads(crudo))
        except (ValueError, TypeError):
            log.warning("control: «unidades» no es un JSON válido; uso las de la semilla del hotel")
    return cb.config_del_hotel(HOTEL_ID)["reglas"]


def _sdg_personal() -> tuple[list[dict] | None, str]:
    """El personal activo de la app de SDG. (None, motivo) si no se puede leer.

    Variables: SDG_API_URL (p. ej. https://sdg-rh-management.up.railway.app),
    SDG_API_KEY (la SERVICIO_API_KEY de SDG) y SDG_PROPIEDAD (default corcovado).
    """
    import json
    import os
    import urllib.request
    base = (os.getenv("SDG_API_URL") or "").rstrip("/")
    llave = os.getenv("SDG_API_KEY") or ""
    if not base or not llave:
        return None, "SDG no está conectado (faltan SDG_API_URL y SDG_API_KEY)."
    prop = os.getenv("SDG_PROPIEDAD") or "corcovado"
    req = urllib.request.Request(f"{base}/api/servicio/personal-activo?propiedad={prop}",
                                 headers={"X-API-Key": llave, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode("utf-8")).get("personas") or [], ""
    except Exception as e:   # noqa: BLE001 — sin SDG queda el Budget, no un 500
        log.warning("control: no se pudo leer SDG: %s", e)
        return None, f"No se pudo leer SDG: {e}"


def _sdg_horarios(desde: str, hasta: str) -> tuple[dict | None, str]:
    """Los turnos asignados en SDG para el rango. (None, motivo) si no se puede leer."""
    import json
    import os
    import urllib.parse
    import urllib.request
    base = (os.getenv("SDG_API_URL") or "").rstrip("/")
    llave = os.getenv("SDG_API_KEY") or ""
    if not base or not llave:
        return None, "SDG no está conectado (faltan SDG_API_URL y SDG_API_KEY)."
    q = urllib.parse.urlencode({"propiedad": os.getenv("SDG_PROPIEDAD") or "corcovado",
                                "desde": desde, "hasta": hasta})
    req = urllib.request.Request(f"{base}/api/servicio/horarios?{q}",
                                 headers={"X-API-Key": llave, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode("utf-8")), ""
    except Exception as e:   # noqa: BLE001
        log.warning("control: no se pudo leer el horario de SDG: %s", e)
        return None, f"No se pudo leer el horario de SDG: {e}"


#: Jornada ordinaria en Costa Rica: 48 horas por semana. Una posición con FTE 1,00
#: del Budget equivale a 48 h / 7 días en promedio por día calendario.
HORAS_SEMANA_FTE = 48.0


_CACHE: dict = {}
_CACHE_SEG = 90


async def _contexto(db: AsyncSession, anio: int) -> dict:
    """Todo lo que la pantalla y los avisos necesitan del año, armado una vez."""
    cfg = await _config(db)
    pres = await _presupuesto(db, anio, cfg)
    if pres is None:
        raise ErrorApi(404, "control.sin_presupuesto", anio=anio)
    actual = (await db.execute(
        select(Scenario).where(Scenario.hotel_id == HOTEL_ID, Scenario.year == anio,
                               actual_de_verdad())
        .order_by(Scenario.created_at.desc()))).scalars().first()
    espejo = (await db.execute(
        select(Scenario).where(Scenario.hotel_id == HOTEL_ID, Scenario.year == anio,
                               Scenario.es_precierre.is_(True)))).scalars().first()

    auditorias = await _auditorias_por_mes(db, anio)
    precierres = await _precierres_vivos(db, anio)
    llave = (anio, pres.id, getattr(pres, "last_recalc_at", None),
             actual.id if actual else None, espejo.id if espejo else None,
             tuple(sorted((m, a["subido"]) for m, a in auditorias.items())),
             tuple(sorted(precierres.items())),
             tuple(sorted(cfg.items())))
    hit = _CACHE.get(anio)
    if hit and hit[0] == llave and time.monotonic() - hit[1] < _CACHE_SEG:
        return hit[2]

    from app.api.break_even_api import _reglas
    exactas, por_linea = be._indexar(await _reglas(db))

    lineas: dict[tuple[str, str], cb.Linea] = {}
    reglas = _reglas_de(cfg)
    nombres_unidad: dict[str, str] = {}

    def unidad(dept: str, cuenta: str) -> str:
        u, n = cb.unidad_de(_cadena(dept), cuenta, reglas)
        if n:
            nombres_unidad[u] = n
        return u

    def linea(r: dict) -> cb.Linea:
        raiz = unidad(r["dept_code"], r["account_code"])
        k = (raiz, r["account_code"])
        ln = lineas.get(k)
        if ln is None:
            regla = be.resolver(be.Monto(r["dept_code"], r["account_code"],
                                         r.get("pl_line_code") or "", 0), exactas, por_linea)
            ln = lineas[k] = cb.Linea(dept=raiz, cuenta=r["account_code"],
                                      nombre=r.get("account_name") or "",
                                      pct_variable=float(regla.pct_variable) if regla else 0.0)
        if not ln.nombre and r.get("account_name"):
            ln.nombre = r["account_name"]
        ln.subdeptos.add(r["dept_code"])
        return ln

    # Ingreso por (unidad, cuenta) y mes, en positivo (la grilla lo trae negativo).
    ingreso_pres: dict = defaultdict(lambda: [0.0] * 12)
    ingreso_real: dict = defaultdict(lambda: [0.0] * 12)

    def sumar_ingreso(dest: dict, filas: list[dict], meses: set[int] | None) -> None:
        for r in filas:
            k = (unidad(r["dept_code"], r["account_code"]), r["account_code"][:4])
            for i in range(12):
                if meses is None or (i + 1) in meses:
                    dest[k][i] -= float(r["meses"][i] or 0)

    gasto_pres, ing_pres = await _filas_gasto(db, pres)
    sumar_ingreso(ingreso_pres, ing_pres, None)
    for r in gasto_pres:
        ln = linea(r)
        for i in range(12):
            ln.presupuesto[i] += float(r["meses"][i] or 0)

    from app.engine.meses_cerrados import meses_con_dato
    meses_reales: set[int] = set()
    if actual is not None:
        cerrados = await meses_con_dato(db, actual.id)
        meses_reales |= cerrados
        g_act, i_act = await _filas_gasto(db, actual)
        sumar_ingreso(ingreso_real, i_act, cerrados)
        for r in g_act:
            ln = linea(r)
            for i in range(12):
                if (i + 1) in cerrados:
                    ln.gastado[i] += float(r["meses"][i] or 0)
        # Cafetería y Lavandería, que el cierre deja fuera: del mayor de ese mes.
        from app.importers.gl_detail_importer import ALLOCATION_EXCLUDE
        falta = cb.reparto_que_falta(g_act, cerrados, set(auditorias), ALLOCATION_EXCLUDE)
        if falta:
            g_rep, _ = await _filas_de_la_auditoria(db, anio, set().union(*falta.values()))
            for r in g_rep:
                if r["clase"] not in ALLOCATION_EXCLUDE.get(r["dept_code"], ()):
                    continue
                for m in falta.get(r["dept_code"], ()):
                    if r["meses"][m - 1]:
                        linea(r).gastado[m - 1] += r["meses"][m - 1]
    # QUÉ MES SALE DE DÓNDE. Owner, 2026-12-12: «que tome meses cerrados y solo el
    # mes que no se ha cerrado para construir el actual… actual hasta octubre, más
    # forecast de noviembre, para precierre de diciembre». El espejo guarda varios
    # meses (de pre-cierres viejos o subidos al mes equivocado: el 12-dic el archivo
    # de diciembre quedó también como noviembre): un mes del espejo vale solo si
    # cuadra con su Pre-Cierre vivo. Los meses sin cerrar y sin Pre-Cierre salen del
    # Forecast vigente (★), marcados como forecast: no son gasto real y no disparan
    # avisos de exceso.
    # Owner, 2026-12-15: «ocupo estandarizar los meses». Cada mes sin ACTUAL toma
    # su propio Pre-Cierre vivo si el espejo cuadra con él (cb.origen_de_meses);
    # solo los que no tienen caen al Forecast.
    mes_pc = await _mes_en_precierre(db, anio) if espejo is not None else None
    # Owner, 2026-12-29: basta con subir la Auditoría. Si es más nueva que el Pre-Cierre
    # del mes, ese mes sale entero del mayor: el gasto Y el ingreso, porque el food cost %
    # divide uno por el otro y con dos cortes distintos saldría inflado.
    meses_auditoria = cb.meses_de_la_auditoria(
        meses_reales, {m: a["subido"] for m, a in auditorias.items()}, precierres)
    al_dia: set[int] = set(meses_auditoria)
    if meses_auditoria:
        mes_pc = max(meses_auditoria | {mes_pc or 0})
    if espejo is not None:
        from app.api.precierre_api import espejo_al_dia
        cerrado_hasta = max(meses_reales) if meses_reales else 0
        for m in await _meses_con_precierre(db, anio):
            if m > cerrado_hasta and m not in al_dia:
                e = await espejo_al_dia(anio, m, db=db, _=None)
                if e.get("al_dia") or (e.get("espejo", {}).get("id") and cb.precierre_sirve(
                        e["diferencia"], e["sin_departamento"])):
                    al_dia.add(m)
    respaldo = cb.auditoria_de_respaldo(meses_reales, set(auditorias), al_dia)
    if respaldo:
        meses_auditoria |= respaldo
        al_dia |= respaldo
        mes_pc = max(respaldo | {mes_pc or 0})
    meses_precierre, meses_forecast = cb.origen_de_meses(meses_reales, al_dia)
    fcst = None
    if meses_forecast:
        # El Forecast que todavía PROYECTA esos meses: el vigente (★) si su corte de
        # actuales es anterior; si no, el de corte más reciente que lo sea. Medido el
        # 12-dic: el ★ «November» tiene actuales hasta 12 y noviembre en $0 (espera el
        # ACTUAL); el que proyecta noviembre es «Working», con actuales hasta octubre.
        candidatos = (await db.execute(select(Scenario).where(
            Scenario.hotel_id == HOTEL_ID, Scenario.year == anio, Scenario.type == "FORECAST",
            Scenario.actuals_through < min(meses_forecast)))).scalars().all()
        fcst = max(candidatos, key=lambda e: (bool(e.is_current_forecast), e.actuals_through or 0,
                                               e.created_at), default=None)
        if fcst is None:
            meses_forecast = set()
        else:
            g_fc, i_fc = await _filas_gasto(db, fcst)
            sumar_ingreso(ingreso_real, i_fc, meses_forecast)
            for r in g_fc:
                ln = linea(r)
                for i in range(12):
                    if (i + 1) in meses_forecast:
                        ln.gastado[i] += float(r["meses"][i] or 0)
            meses_reales |= meses_forecast
    if espejo is not None:
        del_espejo = ((meses_precierre - meses_auditoria)
                      & await meses_con_dato(db, espejo.id)) - meses_reales
        meses_reales |= del_espejo
        g_esp, i_esp = await _filas_gasto(db, espejo)
        sumar_ingreso(ingreso_real, i_esp, del_espejo)
        for r in g_esp:
            ln = linea(r)
            for i in range(12):
                if (i + 1) in del_espejo:
                    ln.gastado[i] += float(r["meses"][i] or 0)
    if meses_auditoria:
        # Va después del espejo a propósito: así las cuentas ya tienen nombre y línea.
        g_aud, i_aud = await _filas_de_la_auditoria(db, anio, meses_auditoria)
        sumar_ingreso(ingreso_real, i_aud, meses_auditoria)
        for r in g_aud:
            ln = linea(r)
            for m in meses_auditoria:
                ln.gastado[m - 1] += r["meses"][m - 1]
        meses_reales |= meses_auditoria
    await _nombrar_cuentas(db, lineas.values())

    # El Forecast de cada mes, cuenta por cuenta (cb.forecast_del_mes): el Checkbook
    # muestra Budget, Forecast, Gastado y la variación contra el Forecast.
    forecasts = (await db.execute(select(Scenario).where(
        Scenario.hotel_id == HOTEL_ID, Scenario.year == anio,
        Scenario.type == "FORECAST"))).scalars().all()
    forecast_por_mes: list[str | None] = [None] * 12
    meses_de: dict[str, tuple[Scenario, set[int]]] = {}
    for m in range(1, 13):
        e = cb.forecast_del_mes(forecasts, m)
        if e is not None:
            forecast_por_mes[m - 1] = e.version
            meses_de.setdefault(e.id, (e, set()))[1].add(m)
    # Un mes sin un Forecast anterior (enero a marzo de 2026: el primero es «April»)
    # se mide contra el Budget, que era la proyección vigente; si no, el YTD sumaría
    # un Forecast de $0 y la variación diría que se gastó todo de más.
    sin_fc = {m for m in range(1, 13) if forecast_por_mes[m - 1] is None}
    for ln in lineas.values():
        for m in sin_fc:
            ln.forecast[m - 1] = ln.presupuesto[m - 1]
    for m in sin_fc:
        forecast_por_mes[m - 1] = "Budget"
    for e, ms in meses_de.values():
        g_f, _ = await _filas_gasto(db, e)
        for r in g_f:
            ln = linea(r)
            for i in range(12):
                if (i + 1) in ms:
                    ln.forecast[i] += float(r["meses"][i] or 0)

    occ_pres = await _ocupacion_de(db, pres)
    occ_real = await _ocupacion_de(db, actual)
    if espejo is not None and meses_precierre:
        occ_esp = await _ocupacion_de(db, espejo)
        for m in meses_precierre:
            if occ_esp[m - 1] and not occ_real[m - 1]:
                occ_real[m - 1] = occ_esp[m - 1]
    if fcst is not None:
        for i, v in enumerate(await _ocupacion_de(db, fcst)):
            if (i + 1) in meses_forecast and v:
                occ_real[i] = v
    otb, proy = await _pacing(db, anio)
    refs = [cb.ocupacion_de_referencia(m, real=occ_real, proyectada=proy, otb=otb,
                                       meses_reales=meses_reales, presupuesto=occ_pres)
            for m in range(1, 13)]
    factores = [cb.factor_ocupacion(refs[i][0], occ_pres[i]) for i in range(12)]
    todas = list(lineas.values())
    cb.calcular_permitidos(todas, factores)

    # Planilla del Budget: nombre, puesto y FTE. Sin salario, a propósito.
    posiciones: dict[str, list[dict]] = defaultdict(list)
    for p in (await db.execute(select(PayrollPosition).where(
            PayrollPosition.scenario_id == pres.id))).scalars():
        fte = [float(get_fte(p, m) or 0) for m in range(1, 13)]
        if not any(fte):
            continue
        posiciones[unidad(p.dept_code, "6000")].append({
            "nombre": (p.employee_name or "").strip() or "VACANTE",
            "puesto": (p.position_name or "").strip(),
            "subdepto": p.dept_code, "contrato": bool(es_contrato(p)), "fte": fte})

    # El checkbook OPEX del Budget, línea por línea (800, 801…): lo que el
    # departamento dijo que iba a comprar. El real llega por cuenta, no por
    # línea (el mayor no tiene ese tercer nivel): las líneas son la explicación
    # del presupuesto de la cuenta, no algo contra lo que se mida el gasto.
    from app.models.opex_entry import OpexEntry
    _M = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
    checkbook: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for e in (await db.execute(select(OpexEntry).where(OpexEntry.scenario_id == pres.id))).scalars():
        meses = [float(getattr(e, m) or 0) for m in _M]
        if not any(meses):
            continue
        checkbook[(unidad(e.dept_code, e.account_code), e.account_code)].append({
            "detalle": e.detail_code or "", "descripcion": (e.detail_desc or "").strip(),
            "subdepto": e.dept_code, "meses": meses})

    fte_real: dict[str, list[float | None]] = defaultdict(lambda: [None] * 12)
    if actual is not None:
        from app.models.actual_dept_fte import ActualDeptFte
        for f in (await db.execute(select(ActualDeptFte).where(
                ActualDeptFte.scenario_id == actual.id))).scalars():
            if 1 <= f.month <= 12:
                fila = fte_real[unidad(f.dept_code, "6000")]
                fila[f.month - 1] = (fila[f.month - 1] or 0) + float(f.fte or 0)

    personas, motivo_sdg = await asyncio.to_thread(_sdg_personal)
    reales_sdg: dict[str, list[dict]] = {}
    if personas is not None:
        reales_sdg = cb.ubicar_personas(
            personas, posiciones, lambda d: unidad(d, "6000"),
            cb.config_del_hotel(HOTEL_ID)["sdg_departamento"],
            cb.config_del_hotel(HOTEL_ID)["sdg_puesto"])

    ctx = {
        "anio": anio, "cfg": cfg, "sdg": reales_sdg, "sdg_motivo": motivo_sdg,
        "sdg_conectado": personas is not None, "umbral": _umbral(cfg),
        "presupuesto": pres, "actual": actual, "espejo": espejo,
        "meses_reales": meses_reales, "lineas": todas,
        "meses_forecast": meses_forecast, "forecast": fcst, "mes_en_precierre": mes_pc,
        "meses_precierre": meses_precierre, "forecast_por_mes": forecast_por_mes,
        "auditoria_por_mes": {m: auditorias[m] for m in sorted(meses_auditoria)},
        "ocupacion": {"presupuesto": occ_pres, "real": occ_real, "en_libros": otb,
                      "proyeccion": proy, "referencia": [r[0] for r in refs],
                      "fuente": [r[1] for r in refs], "factor": factores},
        "posiciones": posiciones, "fte_real": fte_real, "checkbook": checkbook,
        "ingreso_pres": ingreso_pres, "ingreso_real": ingreso_real,
        "nombres": {**await _nombres_dept(db), **nombres_unidad},
    }
    _CACHE[anio] = (llave, time.monotonic(), ctx)
    return ctx


def _suma(lineas: list[cb.Linea], campo: str) -> list[float]:
    return [sum(getattr(ln, campo)[i] for ln in lineas) for i in range(12)]


def _hc(posiciones: list[dict]) -> list[float]:
    return [round(sum(p["fte"][i] for p in posiciones), 2) for i in range(12)]


def _mes_actual_cr() -> tuple[int, int]:
    hoy = datetime.now(_TZ_CR)
    return hoy.year, hoy.month


# ───────────────────────────── endpoints de lectura ─────────────────────────────
@router.get("/control-budget/{anio}/")
async def resumen(anio: int, user: User = Depends(get_current_user),
                  db: AsyncSession = Depends(get_db)):
    """Todos los departamentos que el usuario puede ver, con sus doce meses."""
    return await _armar_resumen(db, anio, await _visibles(db, user), user.role == "admin")


async def _mes_en_precierre(db: AsyncSession, anio: int) -> int | None:
    """El mes que se está pre-cerrando: el más alto con una carga viva (no descartada)."""
    from sqlalchemy import func
    from app.models.precierre import Precierre
    return (await db.execute(select(func.max(Precierre.mes)).where(
        Precierre.hotel_id == HOTEL_ID, Precierre.anio == anio,
        Precierre.estado != "descartado"))).scalar()


async def _meses_con_precierre(db: AsyncSession, anio: int) -> set[int]:
    """Los meses con una carga viva (no descartada) del Pre-Cierre."""
    from app.models.precierre import Precierre
    return {m for (m,) in (await db.execute(select(Precierre.mes).where(
        Precierre.hotel_id == HOTEL_ID, Precierre.anio == anio,
        Precierre.estado != "descartado").distinct())).all()}


async def _precierres_vivos(db: AsyncSession, anio: int) -> dict[int, datetime]:
    """Cuándo se subió el Pre-Cierre vivo de cada mes."""
    from sqlalchemy import func
    from app.models.precierre import Precierre
    return {m: t for m, t in (await db.execute(select(
        Precierre.mes, func.max(Precierre.creado_en)).where(
        Precierre.hotel_id == HOTEL_ID, Precierre.anio == anio,
        Precierre.estado != "descartado").group_by(Precierre.mes))).all() if t}


async def _auditorias_por_mes(db: AsyncSession, anio: int) -> dict[int, dict]:
    """El mayor guardado de cada mes (Auditoría del mayor): cuándo se subió y qué archivo."""
    from sqlalchemy import func
    from app.models.mayor_movimiento import MayorMovimiento as M
    return {m: {"subido": t, "archivo": a or ""} for m, t, a in (await db.execute(select(
        M.mes, func.max(M.subido_en), func.max(M.archivo)).where(
        M.hotel_id == HOTEL_ID, M.anio == anio).group_by(M.mes))).all() if t}


async def _filas_de_la_auditoria(db: AsyncSession, anio: int,
                                 meses: set[int]) -> tuple[list[dict], list[dict]]:
    """(gasto, ingreso) del mayor de esos meses, con la forma de `_filas_gasto`.

    El mismo puente de departamentos y el mismo signo que el detalle por factura: lo que
    se abre al tocar una cuenta suma lo que dice su fila.
    """
    from app.api.auditoria_gl_api import _puente_de_departamentos
    from app.api.precierre_api import _mayor_del_mes
    puente = _puente_de_departamentos()
    filas: dict[tuple[str, str], dict] = {}
    for m in sorted(meses):
        netos, _exacto = await _mayor_del_mes(db, anio, m, "USD") or ({}, False)
        for cuenta, neto in netos.items():
            seg = (cuenta or "").split("-")
            if len(seg) < 2 or seg[0][:1] not in ("4", *cb.CLASES_DE_GASTO):
                continue
            dept = puente.get(seg[1]) or seg[1]
            f = filas.setdefault((dept, seg[0]), {
                "dept_code": dept, "account_code": seg[0], "clase": seg[0][:1],
                "account_name": "", "pl_line_code": "", "meses": [0.0] * 12})
            f["meses"][m - 1] += float(neto)
    return ([f for f in filas.values() if f["clase"] != "4"],
            [f for f in filas.values() if f["clase"] == "4"])


async def _nombrar_cuentas(db: AsyncSession, lineas) -> None:
    """Nombre del catálogo para una cuenta que solo está en la Auditoría."""
    from app.models.account import Account
    sin = {ln.cuenta for ln in lineas if not ln.nombre}
    if not sin:
        return
    nombres = dict((await db.execute(select(Account.seg1, Account.descripcion).where(
        Account.seg1.in_(sin)).order_by(Account.code_full.desc()))).all())
    for ln in lineas:
        if not ln.nombre:
            # El catálogo antepone el departamento: «IT / COST OF CELL PHONE».
            ln.nombre = (nombres.get(ln.cuenta) or "").split(" / ")[-1].strip()


async def _tipo_de_cambio_del_mayor(db: AsyncSession, anio: int, mes: int) -> float | None:
    """El colón promedio del mes, pesado por el monto de cada asiento."""
    from sqlalchemy import func
    from app.models.mayor_movimiento import MayorMovimiento as M
    peso = func.abs(M.debito - M.credito)
    tc, total = (await db.execute(select(func.sum(peso * M.tc), func.sum(peso)).where(
        M.hotel_id == HOTEL_ID, M.anio == anio, M.mes == mes, M.tc > 1))).one()
    return round(float(tc) / float(total), 2) if tc and total else None


async def _con_la_auditoria(db: AsyncSession, anio: int, auditoria: dict[int, dict],
                            ultimo: dict | None, por_mes: dict[int, dict]) -> tuple[dict | None, dict]:
    """Los datos de la carga, con la Auditoría en los meses donde manda ella.

    La hora importa para la plata: CWL OPS suma a la contabilidad los pedidos recibidos
    DESPUÉS de la carga. Con la del Pre-Cierre viejo contaría dos veces lo que la
    Auditoría ya trae.
    """
    por_mes = dict(por_mes)
    for m, a in auditoria.items():
        previo = por_mes.get(m) or {}
        por_mes[m] = {"subido": a["subido"].isoformat(), "fuente": "auditoria",
                      "tipo_cambio": previo.get("tipo_cambio")
                      or await _tipo_de_cambio_del_mayor(db, anio, m)}
    if auditoria and max(auditoria) >= (ultimo or {}).get("mes", 0):
        m = max(auditoria)
        ultimo = {"mes": m, "estado": "borrador", "subido": auditoria[m]["subido"].isoformat(),
                  "fuente": "auditoria", "archivo": auditoria[m]["archivo"]}
    return ultimo, por_mes


async def _ultimo_precierre(db: AsyncSession, anio: int) -> dict | None:
    from app.models.precierre import Precierre
    # El del mes más alto: dos cargas del mismo minuto (como el 12-dic) no deciden por hora.
    pc = (await db.execute(select(Precierre).where(
        Precierre.hotel_id == HOTEL_ID, Precierre.anio == anio, Precierre.estado != "descartado")
        .order_by(Precierre.mes.desc(), Precierre.creado_en.desc()))).scalars().first()
    if pc is None:
        return None
    return {"mes": pc.mes, "estado": pc.estado,
            "subido": pc.creado_en.isoformat() if pc.creado_en else None}


async def _precierre_por_mes(db: AsyncSession, anio: int) -> dict:
    """Por cada mes con Pre-Cierre vigente: cuándo se subió y el tipo de cambio que trae.

    Owner, 2026-12-15: en CWL OPS el Checkbook suma «contabilidad + pedidos». Los pedidos
    de Proveeduría están en colones y solo cuentan los que la contabilidad todavía no
    tiene: lo recibido después de subir el Pre-Cierre. Por eso hacen falta la hora de
    la carga y el colón del mes. El tipo de cambio sale del propio Pre-Cierre (colones ÷
    dólares de sus filas), que es el que usó la contabilidad.
    """
    from sqlalchemy import func
    from app.models.precierre import Precierre, PrecierreFila
    vigentes = (await db.execute(select(Precierre).where(
        Precierre.hotel_id == HOTEL_ID, Precierre.anio == anio, Precierre.estado == "borrador")
        .order_by(Precierre.mes, Precierre.creado_en.desc()))).scalars().all()
    out: dict[int, dict] = {}
    for pc in vigentes:
        if pc.mes in out:
            continue
        crc, usd = (await db.execute(select(
            func.sum(func.abs(PrecierreFila.mes_crc)), func.sum(func.abs(PrecierreFila.mes_usd)))
            .where(PrecierreFila.precierre_id == pc.id, PrecierreFila.mes_crc.is_not(None)))).one()
        tc = round(float(crc) / float(usd), 2) if crc and usd and float(usd) > 0 else None
        out[pc.mes] = {"subido": pc.creado_en.isoformat() if pc.creado_en else None, "tipo_cambio": tc}
    return out


async def _armar_resumen(db: AsyncSession, anio: int, vis: set[str] | None, es_admin: bool) -> dict:
    ctx = await _contexto(db, anio)
    resp = await _responsables(db)
    por_dept: dict[str, list[cb.Linea]] = defaultdict(list)
    for ln in ctx["lineas"]:
        por_dept[ln.dept].append(ln)
    deptos = []
    for d in sorted(set(por_dept) | set(ctx["posiciones"])):
        if vis is not None and d not in vis:
            continue
        ls = [x for x in por_dept.get(d, []) if cb.es_opex(x)]
        pres, perm, gast = _suma(ls, "presupuesto"), _suma(ls, "permitido"), _suma(ls, "gastado")
        lc = [x for x in por_dept.get(d, []) if cb.es_costo(x)]
        c_pres, c_perm, c_gast = _suma(lc, "presupuesto"), _suma(lc, "permitido"), _suma(lc, "gastado")
        if (not any(pres) and not any(gast) and not any(c_pres) and not any(c_gast)
                and not ctx["posiciones"].get(d)):
            continue
        deptos.append({
            "dept": d, "nombre": ctx["nombres"].get(d, d),
            "presupuesto": pres, "permitido": perm, "gastado": gast,
            "nivel": [cb.nivel(gast[i], perm[i], ctx["umbral"]) if (i + 1) in ctx["meses_reales"]
                      else "" for i in range(12)],
            # El costo de ventas, aparte del OPEX; None si la unidad no vende nada.
            "costo": ({"presupuesto": c_pres, "permitido": c_perm, "gastado": c_gast,
                       "nivel": [cb.nivel(c_gast[i], c_perm[i], ctx["umbral"])
                                 if (i + 1) in ctx["meses_reales"] else "" for i in range(12)]}
                      if any(c_pres) or any(c_gast) else None),
            "headcount_presupuesto": _hc(ctx["posiciones"].get(d, [])),
            "headcount_real": ctx["fte_real"].get(d, [None] * 12),
            "personas_sdg": len(ctx["sdg"].get(d, [])) if ctx["sdg_conectado"] else None,
            "encargados": sorted({_quien(r) for r in resp
                                  if r.dept_code == d and not r.account_code}),
        })
    ultimo, por_mes = await _con_la_auditoria(
        db, anio, ctx["auditoria_por_mes"], await _ultimo_precierre(db, anio),
        await _precierre_por_mes(db, anio))
    return {
        "anio": anio, "es_admin": es_admin,
        "presupuesto": _etiqueta(ctx["presupuesto"]), "actual": _etiqueta(ctx["actual"]),
        "precierre": _etiqueta(ctx["espejo"]),
        "ultimo_precierre": ultimo,
        "precierre_por_mes": {str(m): v for m, v in por_mes.items()},
        "meses_auditoria": sorted(ctx["auditoria_por_mes"]),
        "meses_reales": sorted(ctx["meses_reales"]), "umbral": ctx["umbral"],
        "meses_forecast": sorted(ctx["meses_forecast"]), "forecast": _etiqueta(ctx["forecast"]),
        "mes_en_precierre": ctx["mes_en_precierre"],
        "meses_precierre": sorted(ctx["meses_precierre"]),
        "ocupacion": ctx["ocupacion"], "departamentos": deptos,
        "sdg": {"conectado": ctx["sdg_conectado"], "motivo": ctx["sdg_motivo"],
                "sin_departamento": [{k: p.get(k) for k in ("nombre", "apellidos", "departamento", "puesto")}
                                     for p in ctx["sdg"].get("SIN_DEPTO", [])]},
    }


@router.get("/control-budget/{anio}/dept/{dept}/")
async def detalle(anio: int, dept: str, user: User = Depends(get_current_user),
                  db: AsyncSession = Depends(get_db)):
    """Un departamento: cuenta por cuenta, su planilla y los cambios de cada mes."""
    vis = await _visibles(db, user)
    if vis is not None and dept not in vis:
        raise ErrorApi(403, "control.sin_acceso")
    return await _armar_detalle(db, anio, dept)


async def _armar_detalle(db: AsyncSession, anio: int, dept: str) -> dict:
    ctx = await _contexto(db, anio)
    resp = await _responsables(db)
    vig = defaultdict(list)
    for r in resp:
        if r.dept_code == dept and r.account_code:
            vig[r.account_code].append(_quien(r))
    cuentas = []
    for ln in sorted((x for x in ctx["lineas"] if x.dept == dept), key=lambda x: x.cuenta):
        if not any(ln.presupuesto) and not any(ln.gastado) and not any(ln.forecast):
            continue
        cuentas.append({
            "cuenta": ln.cuenta, "nombre": ln.nombre, "clase": ln.clase,
            "pct_variable": 0.0 if ln.clase == cb.CLASE_PLANILLA else ln.pct_variable,
            "subdeptos": sorted(ln.subdeptos),
            "presupuesto": ln.presupuesto, "permitido": ln.permitido, "gastado": ln.gastado,
            "forecast": ln.forecast,
            "nivel": [cb.nivel(ln.gastado[i], ln.permitido[i], ctx["umbral"])
                      if (i + 1) in ctx["meses_reales"] else "" for i in range(12)],
            "vigilantes": sorted(vig.get(ln.cuenta, [])),
            "lineas_checkbook": sorted(ctx["checkbook"].get((dept, ln.cuenta), []),
                                       key=lambda x: (x["subdepto"], x["detalle"])),
        })
    pos = sorted(ctx["posiciones"].get(dept, []), key=lambda p: (p["subdepto"], p["puesto"], p["nombre"]))
    metricas = []
    for u, nombre, quien, (cd, ch), (idd, ih) in cb.config_del_hotel(HOTEL_ID)["metricas"]:
        if u != dept:
            continue
        lns = [x for x in ctx["lineas"] if x.dept == dept and cd <= x.cuenta[:4] <= ch]
        def ingreso(fuente: dict) -> list[float]:
            return [sum(v[i] for (uu, c), v in fuente.items() if uu == dept and idd <= c <= ih)
                    for i in range(12)]
        metricas.append({
            "nombre": nombre, "quien": quien,
            "costo_presupuesto": _suma(lns, "presupuesto"), "costo_real": _suma(lns, "gastado"),
            "ingreso_presupuesto": ingreso(ctx["ingreso_pres"]), "ingreso_real": ingreso(ctx["ingreso_real"]),
        })
    hc_sub: dict = defaultdict(lambda: [0.0] * 12)
    for p in pos:
        for i in range(12):
            hc_sub[p["subdepto"]][i] += p["fte"][i]
    return {
        "anio": anio, "dept": dept, "nombre": ctx["nombres"].get(dept, dept),
        "meses_reales": sorted(ctx["meses_reales"]), "umbral": ctx["umbral"],
        "meses_forecast": sorted(ctx["meses_forecast"]), "forecast": _etiqueta(ctx["forecast"]),
        "mes_en_precierre": ctx["mes_en_precierre"],
        "meses_precierre": sorted(ctx["meses_precierre"]), "forecast_por_mes": ctx["forecast_por_mes"],
        "ocupacion": ctx["ocupacion"], "cuentas": cuentas, "posiciones": pos,
        "headcount_presupuesto": _hc(pos),
        "headcount_por_subdepto": [{"subdepto": k, "nombre": ctx["nombres"].get(k, k),
                                    "fte": [round(x, 2) for x in v]} for k, v in sorted(hc_sub.items())],
        "metricas": metricas,
        "sdg_conectado": ctx["sdg_conectado"], "sdg_motivo": ctx["sdg_motivo"],
        "personas_sdg": ctx["sdg"].get(dept, []),
        "exceso_sdg": cb.exceso_por_mes(ctx["sdg"].get(dept, []), pos) if ctx["sdg_conectado"] else [],
        "headcount_real": ctx["fte_real"].get(dept, [None] * 12),
        "cambios": [cb.cambios_de_planilla(pos, m) for m in range(1, 13)],
        "encargados": sorted({_quien(r) for r in resp
                              if r.dept_code == dept and not r.account_code}),
    }


# ───────────────────────────── configuración (admin) ─────────────────────────────
class ConfigIn(BaseModel):
    anio: int | None = None
    presupuesto_id: str | None = None
    umbral_amarillo: float | None = None
    copia_a: str | None = None
    avisos_automaticos: bool | None = None


class ResponsableIn(BaseModel):
    email: str
    nombre: str = ""
    dept_code: str
    account_code: str = ""
    rol: str = "encargado"


@router.get("/control-budget-config/")
async def ver_config(admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    cfg = await _config(db)
    budgets = (await db.execute(select(Scenario).where(
        Scenario.hotel_id == HOTEL_ID, Scenario.type == "BUDGET")
        .order_by(Scenario.year.desc(), Scenario.created_at.desc()))).scalars().all()
    usuarios = (await db.execute(select(User).where(User.active.is_(True))
                                 .order_by(User.name))).scalars().all()
    deptos = (await db.execute(select(DepartmentCatalog).where(DepartmentCatalog.active.is_(True))
                               .order_by(DepartmentCatalog.display_order))).scalars().all()
    from app.guillermo import correo
    con = correo.estado(cfg.get("copia_a"))
    return {
        "config": cfg,
        "presupuestos": [_etiqueta(b) for b in budgets],
        "usuarios": [{"id": u.id, "nombre": u.name, "email": u.email, "rol": u.role} for u in usuarios],
        "departamentos": sorted(
            {**{d.dept_code: d.dept_name for d in deptos
                if consolidate_dept_raiz(d.dept_code) == d.dept_code},
             **{r.unidad: r.nombre for r in _reglas_de(cfg)}}.items()),
        "responsables": [{"id": r.id, "email": r.email, "nombre": r.nombre, "dept_code": r.dept_code,
                          "account_code": r.account_code, "rol": r.rol}
                         for r in await _responsables(db)],
        "correo": {"configurado": con.configurado, "motivo": con.motivo, "remitente": con.remitente},
    }


@router.put("/control-budget-config/")
async def guardar_config(body: ConfigIn, admin: User = Depends(get_current_admin),
                         db: AsyncSession = Depends(get_db)):
    if body.anio and body.presupuesto_id is not None:
        await _poner_config(db, f"presupuesto_{body.anio}", body.presupuesto_id)
    if body.umbral_amarillo is not None:
        await _poner_config(db, "umbral_amarillo", str(body.umbral_amarillo))
    if body.copia_a is not None:
        await _poner_config(db, "copia_a", body.copia_a.strip())
    if body.avisos_automaticos is not None:
        await _poner_config(db, "avisos_automaticos", "1" if body.avisos_automaticos else "0")
    await db.commit()
    _CACHE.clear()
    return await ver_config(admin, db)


@router.put("/control-budget-config/responsables/")
async def guardar_responsables(body: list[ResponsableIn], admin: User = Depends(get_current_admin),
                               db: AsyncSession = Depends(get_db)):
    """Reemplaza la lista entera. El encargado no lleva cuenta; el vigilante sí."""
    vistos = set()
    nuevos = []
    for r in body:
        rol = (r.rol or "").strip().lower()
        if rol not in ROLES_CONTROL:
            raise ErrorApi(422, "control.rol_invalido", rol=r.rol)
        cuenta = (r.account_code or "").strip() if rol == "vigilante" else ""
        email = (r.email or "").strip().lower()
        if "@" not in email:
            continue
        k = (r.dept_code.strip(), cuenta, email)
        if k in vistos:
            continue
        vistos.add(k)
        nuevos.append(ControlResponsable(hotel_id=HOTEL_ID, email=email, nombre=(r.nombre or "").strip(),
                                         dept_code=k[0], account_code=cuenta, rol=rol))
    await db.execute(delete(ControlResponsable).where(ControlResponsable.hotel_id == HOTEL_ID))
    db.add_all(nuevos)
    await db.commit()
    return await ver_config(admin, db)


# ───────────────────────────── avisos ─────────────────────────────
async def _armar_avisos(db: AsyncSession, anio: int, hoy: tuple[int, int]) -> list[dict]:
    """Los avisos que tocan hoy, sin filtrar todavía por lo ya enviado."""
    out: list[dict] = []
    ctx = await _contexto(db, anio)
    reales = sorted(ctx["meses_reales"] - ctx["meses_forecast"])   # el forecast no es gasto real
    if reales:
        # Los dos últimos meses con dato: el que se está cargando y el anterior,
        # que puede haber cerrado con ajustes. Los viejos ya se avisaron.
        out += cb.avisos_de_exceso([x for x in ctx["lineas"] if cb.es_controlable(x)], reales[-2:], ctx["umbral"])

    # El anticipo: en el mes M se avisa lo del mes M+1.
    a_hoy, m_hoy = hoy
    a_sig, m_sig = (a_hoy + 1, 1) if m_hoy == 12 else (a_hoy, m_hoy + 1)
    try:
        ctx_sig = ctx if a_sig == anio else await _contexto(db, a_sig)
    except ErrorApi:
        ctx_sig = None
    if ctx_sig is not None:
        i = m_sig - 1
        por_dept = defaultdict(list)
        for ln in ctx_sig["lineas"]:
            if cb.es_opex(ln):
                por_dept[ln.dept].append(ln)
        for d in sorted(set(por_dept) | set(ctx_sig["posiciones"])):
            ls = por_dept.get(d, [])
            pos = ctx_sig["posiciones"].get(d, [])
            pres = sum(x.presupuesto[i] for x in ls)
            perm = sum(x.permitido[i] for x in ls)
            if not pres and not pos:
                continue
            cambios = cb.cambios_de_planilla(pos, m_sig)
            sobran = (cb.exceso_por_mes(ctx_sig["sdg"].get(d, []), pos)[i]
                      if ctx_sig.get("sdg_conectado") else None)
            cuentas = sorted(({"cuenta": x.cuenta, "nombre": x.nombre,
                               "presupuesto": x.presupuesto[i], "permitido": x.permitido[i]}
                              for x in ls if x.permitido[i] or x.presupuesto[i]),
                             key=lambda c: -c["permitido"])
            out.append({"tipo": "anticipo", "anio": a_sig, "mes": m_sig, "dept": d, "cuenta": "",
                        "nombre": ctx_sig["nombres"].get(d, d), "nivel": "info",
                        "presupuesto": pres, "permitido": perm,
                        "ocupacion_presupuesto": ctx_sig["ocupacion"]["presupuesto"][i],
                        "ocupacion_referencia": ctx_sig["ocupacion"]["referencia"][i],
                        "fuente": ctx_sig["ocupacion"]["fuente"][i],
                        "headcount": round(sum(p["fte"][i] for p in pos), 2),
                        "salen": cambios["salen"], "entran": cambios["entran"], "sdg": sobran,
                        "cuentas": cuentas})
    for a in out:
        a.setdefault("anio", anio)
        a["dept_nombre"] = (ctx_sig if a["tipo"] == "anticipo" and ctx_sig else ctx)["nombres"].get(a["dept"], a["dept"])
    return out


def _texto_exceso(a: dict) -> str:
    pct = (a["gastado"] / a["permitido"] * 100) if a["permitido"] else None
    estado = "SE PASÓ" if a["nivel"] == "rojo" else "está cerca del tope"
    pct_txt = f" ({pct:.0f}% de lo permitido)" if pct is not None else " (sin presupuesto)"
    return (f"- {a['dept_nombre']} · {a['cuenta']} {a['nombre']} · {MESES_ES[a['mes'] - 1]}: "
            f"{estado}. Gastado {cb.usd(a['gastado'])} contra {cb.usd(a['permitido'])} permitido{pct_txt}.")


def _texto_anticipo(a: dict) -> str:
    mes = f"{MESES_ES[a['mes'] - 1]} {a['anio']}"
    lineas = [f"{a['dept_nombre']} — {mes}",
              f"  OPEX que puede gastar: {cb.usd(a['permitido'])} (Budget OPEX {cb.usd(a['presupuesto'])})."]
    if a.get("ocupacion_referencia") and a.get("ocupacion_presupuesto"):
        fuente = {"proyeccion": "proyección", "en_libros": "en libros", "real": "real"}.get(a["fuente"], a["fuente"])
        lineas.append(f"  Ocupación: {a['ocupacion_referencia']:,.0f} noches {fuente} contra "
                      f"{a['ocupacion_presupuesto']:,.0f} del Budget.")
    lineas.append(f"  Headcount del Budget: {a['headcount']:.1f} FTE.")
    sdg = a.get("sdg")
    if sdg:
        lineas.append(f"  Gente activa hoy (SDG): {sdg['personas']} · plazas del Budget ese mes: {sdg['plazas_budget']}.")
        if sdg["sobran"]:
            lineas.append(f"  Sobran {sdg['sobran']}. Por fecha de ingreso, los más nuevos:")
            lineas += [f"    · {p['puesto']} (ingresó {p['fecha_ingreso'] or 'sin fecha'})"
                       for p in sdg["candidatos"]]
    if a["salen"]:
        lineas.append("  Deben salir o bajar jornada:")
        lineas += [f"    · {p['puesto']} ({p['fte_antes']:.1f} → {p['fte_ahora']:.1f})" for p in a["salen"]]
    if a["entran"]:
        lineas.append("  Entran o suben jornada:")
        lineas += [f"    · {p['puesto']} ({p['fte_antes']:.1f} → {p['fte_ahora']:.1f})" for p in a["entran"]]
    top = [c for c in a["cuentas"] if c["permitido"] > 0][:8]
    if top:
        lineas.append("  Cuentas OPEX principales (permitido):")
        lineas += [f"    · {c['cuenta']} {c['nombre']}: {cb.usd(c['permitido'])}" for c in top]
    return "\n".join(lineas)


async def _destinatarios(db: AsyncSession, avisos: list[dict], cfg: dict) -> dict[str, list[dict]]:
    """correo → los avisos que le tocan. Encargado: todo su departamento.
    Vigilante: su cuenta (y el anticipo de su departamento). Copia: todo."""
    resp = await _responsables(db)
    from app.guillermo import correo
    copia = correo.destinatarios_de(cfg.get("copia_a"))
    por_correo: dict[str, list[dict]] = defaultdict(list)
    for a in avisos:
        para = set(copia)
        for r in resp:
            if r.dept_code != a["dept"]:
                continue
            if not r.account_code or a["tipo"] == "anticipo" or r.account_code == a["cuenta"]:
                para.add(r.email)
        for e in para:
            por_correo[e].append(a)
    return por_correo


def _cuerpo(avisos: list[dict]) -> tuple[str, str]:
    exc = [a for a in avisos if a["tipo"] == "exceso"]
    ant = [a for a in avisos if a["tipo"] == "anticipo"]
    partes = []
    if exc:
        rojos = [a for a in exc if a["nivel"] == "rojo"]
        partes.append("CUENTAS PASADAS O CERCA DEL TOPE\n" + "\n".join(
            _texto_exceso(a) for a in sorted(exc, key=lambda a: (a["nivel"] != "rojo", a["dept"], a["cuenta"]))))
    if ant:
        partes.append("LO QUE PUEDEN GASTAR EL MES QUE VIENE\n\n" + "\n\n".join(_texto_anticipo(a) for a in ant))
    if exc and ant:
        asunto = f"Control del Budget: {len(exc)} cuenta(s) en alerta y el plan del mes que viene"
    elif exc:
        n_rojo = sum(1 for a in exc if a["nivel"] == "rojo")
        asunto = (f"Control del Budget: {n_rojo} cuenta(s) se pasaron" if n_rojo
                  else f"Control del Budget: {len(exc)} cuenta(s) cerca del tope")
    else:
        a = ant[0]
        asunto = f"Control del Budget: lo que pueden gastar en {MESES_ES[a['mes'] - 1]} {a['anio']}"
    pie = ("\n\n—\nLo permitido = parte fija del Budget + parte variable ajustada por la ocupación. "
           "El detalle por cuenta está en FinPlan → Control del Budget.")
    return asunto, "\n\n".join(partes) + pie


async def _ya_enviados(db: AsyncSession) -> set[tuple]:
    return {(a.anio, a.mes, a.tipo, a.dept_code, a.account_code, a.nivel)
            for a in (await db.execute(select(ControlAviso).where(
                ControlAviso.hotel_id == HOTEL_ID))).scalars()}


def _llave(a: dict) -> tuple:
    return (a["anio"], a["mes"], a["tipo"], a["dept"], a["cuenta"], a["nivel"])


async def correr_avisos(db: AsyncSession, anio: int, *, enviar: bool) -> dict:
    """Arma los avisos que tocan, saca los ya enviados y (si `enviar`) los manda.

    Un aviso queda registrado sólo si salió a alguien: si todavía no hay
    responsable para ese departamento, se vuelve a intentar en la próxima
    corrida en vez de perderse.
    """
    cfg = await _config(db)
    avisos = await _armar_avisos(db, anio, _mes_actual_cr())
    enviados = await _ya_enviados(db)
    nuevos = [a for a in avisos if _llave(a) not in enviados]
    por_correo = await _destinatarios(db, nuevos, cfg)
    from app.guillermo import correo
    con = correo.estado(None)
    correos, salieron = [], defaultdict(set)
    for email, lista in sorted(por_correo.items()):
        asunto, cuerpo = _cuerpo(lista)
        ok, motivo = (False, "vista previa")
        if enviar and con.configurado:
            ok, motivo = await asyncio.to_thread(correo.enviar, asunto, cuerpo, email)
            if ok:
                for a in lista:
                    salieron[_llave(a)].add(email)
        correos.append({"para": email, "asunto": asunto, "cuerpo": cuerpo,
                        "avisos": len(lista), "enviado": ok, "motivo": motivo})
    if enviar:
        for a in nuevos:
            para = salieron.get(_llave(a))
            if not para:
                continue
            det = (_texto_exceso(a) if a["tipo"] == "exceso" else
                   f"Permitido {cb.usd(a['permitido'])} · Budget {cb.usd(a['presupuesto'])}")
            db.add(ControlAviso(hotel_id=HOTEL_ID, anio=a["anio"], mes=a["mes"], tipo=a["tipo"],
                                dept_code=a["dept"], account_code=a["cuenta"], nivel=a["nivel"],
                                detalle=det[:400], enviado_a=", ".join(sorted(para))[:400]))
        await db.commit()
    sin_responsable = sorted({a["dept_nombre"] for a in nuevos
                              if not any(a in l for l in por_correo.values())})
    return {"avisos_nuevos": len(nuevos), "ya_enviados": len(avisos) - len(nuevos),
            "correo_configurado": con.configurado, "motivo_correo": con.motivo,
            "sin_responsable": sin_responsable, "correos": correos,
            "pendientes": [{k: v for k, v in a.items() if k not in ("cuentas",)} for a in nuevos]}


@router.post("/control-budget/{anio}/avisos/")
async def avisos(anio: int, enviar: bool = Query(False), admin: User = Depends(get_current_admin),
                 db: AsyncSession = Depends(get_db)):
    """Vista previa (por defecto) o envío de los avisos que tocan hoy."""
    return await correr_avisos(db, anio, enviar=enviar)


@router.get("/control-budget/{anio}/avisos/historial/")
async def historial(anio: int, user: User = Depends(get_current_user),
                    db: AsyncSession = Depends(get_db)):
    vis = await _visibles(db, user)
    filas = (await db.execute(select(ControlAviso).where(
        ControlAviso.hotel_id == HOTEL_ID, ControlAviso.anio == anio)
        .order_by(ControlAviso.creado_en.desc()).limit(300))).scalars().all()
    return [{"mes": f.mes, "tipo": f.tipo, "dept": f.dept_code, "cuenta": f.account_code,
             "nivel": f.nivel, "detalle": f.detalle, "enviado_a": f.enviado_a,
             "creado_en": f.creado_en.isoformat() if f.creado_en else None}
            for f in filas if vis is None or f.dept_code in vis]


async def avisar_tras_subida(anio: int) -> None:
    """Se llama DESPUÉS de que una subida del mayor quedó guardada.

    Nunca levanta: una falla de los avisos no puede tumbar una subida que ya
    se grabó. Corre en su propia sesión para no tocar la de la subida.
    """
    try:
        async with get_session() as db:
            cfg = await _config(db)
            if cfg.get("avisos_automaticos", "1") != "1":
                return
            _CACHE.clear()
            await correr_avisos(db, anio, enviar=True)
    except Exception:   # noqa: BLE001
        log.exception("control: los avisos tras la subida de %s fallaron", anio)


# ───────────────────────────── para la app de Operaciones ─────────────────────────────
#: Owner, 2026-12-11: *«el app que usa operación es el app ops… sería bueno abrir
#: un tab ahí y meter todo esto»*. La app de Operaciones le pide los números a
#: FinPlan con la llave de solo lectura (la misma del Excel en vivo), desde SU
#: servidor: la llave nunca llega al navegador.
#:
#: ⚠️ La app de Operaciones no tiene login (decisión del owner, 2026-07-27): lo
#: que sale por acá lo ve cualquiera con la URL de Ops. Por eso este camino no
#: lleva salarios — ningún camino de este módulo los lleva.
servicio_router = APIRouter()


@servicio_router.get("/control-budget-servicio/{anio}/")
async def servicio_resumen(anio: int, quien: str = Depends(lector_del_consolidado),
                           db: AsyncSession = Depends(get_db)):
    r = await _armar_resumen(db, anio, None, False)
    r["departamentos"] = _sin_apagados(r["departamentos"], await _apagados_del_hotel(db))
    return r


# Owner, 2026-12-18, desde CWL OPS: «hay departamentos mezclados». Eran el Club Madresal
# (260) y el Área Recreativa (270): sus puestos están en el Budget de CWL, pero en el
# provisionamiento están apagados para este hotel (en Planilla ya no salen: «ellos acá no
# existen», 2026-11-22). El servicio que lee CWL OPS los dejaba pasar y allá aparecían
# como departamentos de Corcovado, en $0.
#
# Se esconde lo apagado en las TRES dimensiones que mira el control (OPEX, costo y
# planilla); uno apagado solo en una sigue saliendo (Administración tiene la planilla
# apagada y su OPEX sí se controla). Y si algo apagado tiene un gasto real, sale igual:
# el provisionamiento filtra la vista, nunca la plata, y esconderlo sería esconder un gasto.
_DIMS_DEL_CONTROL = ("OPEX", "COST", "PAYROLL")


async def _apagados_del_hotel(db: AsyncSession) -> set[str]:
    from app.api.provisioning_api import depts_habilitados
    por_dim = [await depts_habilitados(db, HOTEL_ID, d) or set() for d in _DIMS_DEL_CONTROL]
    return set.intersection(*por_dim)


def _sin_apagados(departamentos: list[dict], apagados: set[str]) -> list[dict]:
    def con_gasto(d: dict) -> bool:
        return any(d.get("gastado") or []) or any(((d.get("costo") or {}).get("gastado")) or [])
    return [d for d in departamentos if d["dept"] not in apagados or con_gasto(d)]


@servicio_router.get("/control-budget-servicio/{anio}/dept/{dept}/")
async def servicio_detalle(anio: int, dept: str, quien: str = Depends(lector_del_consolidado),
                           db: AsyncSession = Depends(get_db)):
    return await _armar_detalle(db, anio, dept)


def _documento(num_doc: str | None) -> str:
    """El número de factura, si llegó entero.

    Medido el 2026-12-12 en el mayor de diciembre: Integrity exporta el número de
    documento como número y Excel lo guarda en notación científica
    («1.00015010000023e+17»): los últimos dígitos se perdieron y mostrarlo engaña.
    En ese caso no se muestra; la pantalla usa el número de asiento, que sí está.
    """
    import re
    d = (num_doc or "").strip()
    return "" if re.fullmatch(r"[\d.]+[eE][+-]?\d+", d) else d


async def _gasto_de_la_cuenta(db: AsyncSession, anio: int, dept: str, cuenta: str,
                              desde: int, hasta: int, limite: int) -> dict:
    """El detalle del gasto de UNA cuenta de UNA unidad, del mayor de Integrity.

    Owner, 2026-12-12: *«que yo pueda darle click a la cuenta y me baje hasta el
    detalle de lo que se ha comprado, hasta por vendor, factura y costo. Un
    summary de la cuenta»*.

    Sale de `mayor_movimientos` (el Full Detail que se sube en Auditoría del
    mayor), con el MISMO camino que arma la unidad de control: puente de
    departamentos de Integrity → FinPlan, después la cadena hasta el padre y las
    reglas del hotel. Así lo que se abre es lo de la fila que se tocó (Rooms trae
    también Housekeeping y Villas).

    El gastado de la pantalla sale de este mismo mayor cuando es más nuevo que el
    Pre-Cierre del mes (cb.meses_de_la_auditoria). Si manda el Pre-Cierre, los dos
    pueden diferir en un mes a medias.
    """
    from app.api.auditoria_gl_api import _puente_de_departamentos, _usd
    from app.importers.integrity_final import signo_de
    from app.models.mayor_movimiento import MayorMovimiento

    reglas = _reglas_de(await _config(db))
    puente = _puente_de_departamentos()
    filas = (await db.execute(select(MayorMovimiento).where(
        MayorMovimiento.hotel_id == HOTEL_ID, MayorMovimiento.anio == anio,
        MayorMovimiento.mes >= desde, MayorMovimiento.mes <= hasta,
        MayorMovimiento.seg1 == cuenta))).scalars().all()
    meses_con_mayor = sorted({m for (m,) in (await db.execute(
        select(MayorMovimiento.mes).where(MayorMovimiento.hotel_id == HOTEL_ID,
                                          MayorMovimiento.anio == anio).distinct())).all()})
    mias = [f for f in filas
            if cb.unidad_de(_cadena(puente.get(f.seg2, f.seg2)), cuenta, reglas)[0] == dept]
    mias.sort(key=lambda f: (f.mes, f.fecha, f.asiento, f.linea))

    def monto(f) -> float:
        return signo_de(f.seg1) * _usd(f)

    por_prov: dict[str, dict] = {}
    por_mes = [0.0] * 12
    for f in mias:
        m = monto(f)
        k = (f.descripcion or "").strip() or "(sin proveedor)"
        p = por_prov.setdefault(k, {"proveedor": k, "lineas": 0, "total": 0.0, "articulos": set()})
        p["lineas"] += 1
        p["total"] += m
        if (f.referencia or "").strip():
            p["articulos"].add(f.referencia.strip())
        por_mes[f.mes - 1] += m
    proveedores = sorted(por_prov.values(), key=lambda p: -abs(p["total"]))
    return {
        "anio": anio, "dept": dept, "cuenta": cuenta, "desde": desde, "hasta": hasta,
        "meses_con_mayor": meses_con_mayor,
        "lineas": len(mias), "total": round(sum(monto(f) for f in mias), 2),
        "por_mes": [round(v, 2) for v in por_mes],
        "proveedores": [{"proveedor": p["proveedor"], "lineas": p["lineas"],
                         "total": round(p["total"], 2),
                         "articulos": sorted(p["articulos"])[:6]} for p in proveedores],
        "recortado": len(mias) > limite,
        "filas": [{"mes": f.mes, "fecha": f.fecha, "proveedor": f.descripcion,
                   "articulo": f.referencia, "documento": _documento(f.num_doc), "asiento": f.asiento,
                   "detalle": f.desc_asiento, "subdepto": puente.get(f.seg2, f.seg2),
                   "monto": round(monto(f), 2)} for f in mias[:limite]],
    }


@servicio_router.get("/control-budget-servicio/{anio}/dept/{dept}/cuenta/{cuenta}/")
async def servicio_gasto_de_cuenta(anio: int, dept: str, cuenta: str,
                                   desde: int = Query(1, ge=1, le=12), hasta: int = Query(12, ge=1, le=12),
                                   limite: int = Query(500, ge=1, le=3000),
                                   quien: str = Depends(lector_del_consolidado),
                                   db: AsyncSession = Depends(get_db)):
    if desde > hasta or not cuenta.isdigit():
        raise ErrorApi(422, "control.cuenta_invalida")
    return await _gasto_de_la_cuenta(db, anio, dept.strip(), cuenta.strip(), desde, hasta, limite)


@servicio_router.get("/control-budget-servicio/{anio}/dept/{dept}/horario/")
async def horario_del_departamento(
    anio: int, dept: str, desde: str = Query(...), hasta: str = Query(...),
    db: AsyncSession = Depends(get_db), _=Depends(lector_del_consolidado),
):
    """El labour schedule del departamento: los turnos de SDG de cada persona, por día.

    Owner, 2026-12-12: «un tab por departamento del labour schedule… a la par de
    headcount; los horarios del personal están en el app de SDG». Cada persona se
    ubica en su departamento igual que en el headcount (por nombre contra el Budget, y
    si no, por puesto o departamento de SDG). Las horas salen del turno; se comparan
    contra el FTE del Budget del mes (48 h por semana por FTE).
    """
    try:
        d0, d1 = date.fromisoformat(desde), date.fromisoformat(hasta)
    except ValueError:
        raise ErrorApi(422, "control.rango_invalido")
    if d1 < d0 or (d1 - d0).days > 62:
        raise ErrorApi(422, "control.rango_invalido")
    ctx = await _contexto(db, anio)
    dias = [(d0 + timedelta(days=i)).isoformat() for i in range((d1 - d0).days + 1)]
    hc = _hc(ctx["posiciones"].get(dept, []))
    fte_dia = [hc[date.fromisoformat(f).month - 1] if date.fromisoformat(f).year == anio else None for f in dias]
    base = {"anio": anio, "dept": dept, "nombre": ctx["nombres"].get(dept, dept), "dias": dias,
            "fte_budget": fte_dia, "horas_semana_fte": HORAS_SEMANA_FTE}
    datos, motivo = await asyncio.to_thread(_sdg_horarios, desde, hasta)
    if datos is None:
        return {**base, "conectado": False, "motivo": motivo, "personas": [], "por_dia": [],
                "subdeptos": []}
    reglas = _reglas_de(await _config(db))
    gente = datos.get("personas") or []
    for i, p in enumerate(gente):
        p["_i"] = i
    conf = cb.config_del_hotel(HOTEL_ID)

    def ubicar(posiciones):
        r = cb.ubicar_personas(gente, posiciones, lambda d: cb.unidad_de(_cadena(d), "6000", reglas)[0],
                               conf["sdg_departamento"], conf["sdg_puesto"])
        return {p["_i"]: (u, p) for u, ps in r.items() for p in ps}
    # A cada persona se la busca por nombre en el Budget del año; si no está, en el
    # del año siguiente. Medido el 2026-12-12: contra el Budget 2026 casi nadie se
    # encuentra por nombre y contra el 2027 sí (136 de 151): en diciembre la gente de
    # hoy es la del Budget que viene.
    lugar = ubicar(ctx["posiciones"])
    try:
        sig = ubicar((await _contexto(db, anio + 1))["posiciones"])
    except ErrorApi:
        sig = {}
    for i, (u, p) in list(lugar.items()):
        if not p.get("en_budget") and i in sig and sig[i][1].get("en_budget"):
            lugar[i] = sig[i]
    mias = {i: p for i, (u, p) in lugar.items() if u == dept}
    personas: dict[int, dict] = {}
    sin_turno = 0
    for a in datos.get("asignaciones") or []:
        p = mias.get(a.get("persona"))
        if p is None or a.get("fecha") not in dias:
            continue
        fila = personas.setdefault(p["_i"], {
            "nombre": p.get("nombre", ""), "apellidos": p.get("apellidos", ""),
            "puesto": p.get("puesto", ""), "subdepto": p.get("subdepto") or dept,
            "en_budget": p.get("en_budget", False), "turnos": {}, "horas": 0.0})
        horas = cb.horas_de_turno(a.get("tramos"))
        sin_turno += not a.get("turno")
        fila["turnos"][a["fecha"]] = {"turno": a.get("turno") or "", "lugar": a.get("lugar") or "",
                                      "tramos": a.get("tramos") or [], "horas": horas}
        fila["horas"] = round(fila["horas"] + horas, 2)
    lista = sorted(personas.values(), key=lambda x: (x["subdepto"], x["puesto"], x["apellidos"], x["nombre"]))
    por_dia = []
    for k, f in enumerate(dias):
        tr = [x["turnos"][f] for x in lista if f in x["turnos"]]
        horas = round(sum(t["horas"] for t in tr), 2)
        fte = fte_dia[k]
        por_dia.append({"fecha": f, "personas": len(tr), "horas": horas,
                        "horas_budget": round(fte * HORAS_SEMANA_FTE / 7, 2) if fte is not None else None})
    subs = sorted({x["subdepto"] for x in lista})
    return {**base, "conectado": True, "motivo": "", "personas": lista, "por_dia": por_dia,
            "subdeptos": [{"subdepto": s_, "nombre": ctx["nombres"].get(s_, s_)} for s_ in subs],
            "sin_turno": sin_turno}


_TAREAS: set = set()


def lanzar_avisos(anio: int) -> None:
    """Dispara los avisos en segundo plano: la subida responde sin esperar el correo.

    Se guarda la tarea: una tarea de asyncio sin referencia la puede recoger el
    recolector de basura a mitad de camino.
    """
    try:
        t = asyncio.get_running_loop().create_task(avisar_tras_subida(anio))
        _TAREAS.add(t)
        t.add_done_callback(_TAREAS.discard)
    except Exception:   # noqa: BLE001
        log.exception("control: no se pudieron lanzar los avisos de %s", anio)
