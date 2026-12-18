# -*- coding: utf-8 -*-
"""La revisión del mes: se elige el mes, se aprieta un botón y sale el reporte.

Owner, 2026-12-16: *«puede ser un reporte que yo genero más bien directamente de
FinPlan, yo subo a Pre-Cierre y Audit los reportes, y se aprieta botón y corre el
reporte, para que viva en FinPlan»* · *«que pregunte qué mes»*.

**No guarda nada y no escribe en ninguna tabla.** Cada corrida lee lo que esté
subido y lo arma de nuevo: si corrigen un asiento y vuelven a subir el mayor, la
siguiente corrida ya lo trae. Guardar el resultado habría creado una segunda
versión de las cifras, vieja desde el minuto en que suben otro archivo.

De dónde sale cada cosa:

* **el mes y el mes pasado**, por cuenta: el espejo del Pre-Cierre; si ese mes ya
  no está ahí, el ACTUAL real; y si tampoco, el mayor. El reporte dice cuál usó.
* **Budget y Forecast**: `gl_api._grilla`, el mismo armado del reporte de GL. Una
  segunda lectura terminaría dando otra cifra.
* **proveedor, factura y asiento**: el mayor guardado (Audit Report).
* **noches, segmento, cortesías**: las reservas y el History & Forecast de Pacing.
* **saldos y quién ajustó**: el Trial Balance, el Deposit Ledger y el reporte de ajustes.

El cálculo vive en `app/revision_mes/`, que no conoce la base ni la red.
"""
from __future__ import annotations

import asyncio
import calendar
from datetime import date, timedelta
from types import SimpleNamespace

from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auditoria_gl_api import MESES_ES, _puente_de_departamentos
from app.auth import get_current_user
from app.db import get_db
from app.engine import auditoria_gl
from app.errores import ErrorApi
from app.hotel_actual import HOTEL_ID
from app.models.deposit import DepositLoad
from app.models.mapping import ReportLineConfig
from app.models.mayor_movimiento import MayorMovimiento
from app.models.opex_entry import OpexEntry
from app.models.pacing import PacingReservation, PacingResvLoad, PacingSnapshot
from app.models.precierre import Precierre
from app.models.revision_anexo import RevisionAnexo
from app.models.room_type_config import RoomTypeConfig
from app.models.scenario import Scenario, actual_de_verdad
from app.models.scenario_stat import ScenarioStat
from app.revision_mes import Insumos, armar, movimientos
from app.revision_mes.base import UMBRAL_PCT, UMBRAL_USD, mes_menos

router = APIRouter(tags=["revision-mes"])

#: El mes y cuántos hacia atrás se miran: hacen falta tres para decir que una
#: factura es rutinaria.
MESES_ATRAS = 3
#: El reporte de donde sale el ORDEN de los renglones del P&L.
REPORTE_PL = "P&L_DETAIL_OWNERS"

_CAMPOS = ("cuenta", "seg1", "seg2", "seg3", "asiento", "linea", "fecha",
           "descripcion", "desc_asiento", "origen", "referencia", "num_doc",
           "tc", "moneda", "debito", "credito", "moneda_archivo")


def _validar(anio: int, mes: int) -> None:
    if not 1 <= mes <= 12 or not 2000 <= anio <= 2100:
        raise ErrorApi(422, "precierre.mes_invalido")


def _limites(anio: int, mes: int) -> tuple[str, str]:
    return (date(anio, mes, 1).isoformat(),
            date(anio, mes, calendar.monthrange(anio, mes)[1]).isoformat())


def _dma(iso: str) -> str:
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}"


async def _lineas(db: AsyncSession, anio: int, mes: int) -> list:
    """El mayor guardado de un mes, como lo entrega el lector del archivo."""
    from app.importers.balance_comprobacion import Linea

    filas = (await db.execute(
        select(*[getattr(MayorMovimiento, c) for c in _CAMPOS]).where(
            MayorMovimiento.hotel_id == HOTEL_ID, MayorMovimiento.anio == anio,
            MayorMovimiento.mes == mes))).all()
    return [Linea(**{**dict(f._mapping), "tc": float(f.tc or 0),
                     "debito": float(f.debito or 0), "credito": float(f.credito or 0),
                     "moneda_archivo": f.moneda_archivo or "COL"}) for f in filas]


async def _tipos_de_cambio(db: AsyncSession, meses: list[tuple[int, int]]) -> dict:
    """El TC de cada mes: el del Pre-Cierre vigente.

    Es UNO por mes y no el de cada línea del mayor: con el del Pre-Cierre el
    mayor calza al centavo con el P&L; con el de cada línea, no.
    """
    filas = (await db.execute(
        select(Precierre).where(Precierre.hotel_id == HOTEL_ID,
                                Precierre.anio.in_({a for a, _ in meses}),
                                Precierre.estado != "descartado")
        .order_by(Precierre.creado_en))).scalars().all()
    return {(p.anio, p.mes): float(p.tc) for p in filas
            if (p.anio, p.mes) in meses and p.tc}


async def _monedas_distintas(db: AsyncSession, lineas: dict) -> list[str]:
    """Los meses donde el Pre-Cierre vigente y el mayor no vienen en la misma moneda."""
    filas = (await db.execute(
        select(Precierre).where(Precierre.hotel_id == HOTEL_ID,
                                Precierre.anio.in_({a for a, _ in lineas}),
                                Precierre.estado != "descartado")
        .order_by(Precierre.creado_en))).scalars().all()
    del_pc = {(p.anio, p.mes): p.moneda for p in filas}
    return [f"{m:02d}/{a}" for (a, m), ls in lineas.items() if ls and (a, m) in del_pc
            and (del_pc[(a, m)] == "USD") != (ls[0].moneda_archivo or "COL").upper().startswith("DOL")]


async def _escenarios(db: AsyncSession, anio: int, tipo: str) -> list[Scenario]:
    return list((await db.execute(
        select(Scenario).where(Scenario.hotel_id == HOTEL_ID, Scenario.year == anio,
                               Scenario.type == tipo)
        .order_by(Scenario.created_at.desc()))).scalars().all())


#: Cómo empieza el nombre de un Forecast hecho en cada mes («November CF», «Dic…»).
_PREFIJO_MES = {1: ("jan", "ene"), 2: ("feb",), 3: ("mar",), 4: ("apr", "abr"), 5: ("may",), 6: ("jun",),
                7: ("jul",), 8: ("aug", "ago"), 9: ("sep", "set"), 10: ("oct",), 11: ("nov",), 12: ("dec", "dic")}


def _por_defecto(lista: list[Scenario], tipo: str, mes: int | None = None) -> Scenario | None:
    """Qué versión se compara si nadie eligió.

    Budget: el bloqueado o aprobado (el Budget se congela al aprobarlo); si no
    hay, el que se llama «Final»; si no, el más reciente.

    Forecast: el **del mes que se revisa** —el que lleva su nombre— y, entre esos,
    el ★ Current si es uno de ellos. Si ninguno lleva el nombre del mes, el ★
    Current. Owner, 2026-12-18: «Forecast año es Forecast Noviembre» y «apenas lo
    voy a correr, en mi caso va a ser Diciembre»: cuando el ★ pase a ser el de
    diciembre, noviembre se sigue comparando contra el de noviembre. El ★ ya trae
    el real del mes y contra él no hay nada que ver.
    """
    if tipo == "BUDGET":
        for prueba in (lambda e: e.status in ("locked", "approved"),
                       lambda e: "final" in (e.version or "").lower()):
            for e in lista:
                if prueba(e):
                    return e
    else:
        cur = lambda e: bool(getattr(e, "is_current_forecast", False))   # noqa: E731
        if mes:
            del_mes = [e for e in lista
                       if (e.version or "").strip().lower().startswith(_PREFIJO_MES[mes])]
            # Primero el que todavía proyecta el mes (sus actuales llegan antes):
            # «November» y no «November CF», que ya marca noviembre como real.
            del_mes.sort(key=lambda e: (not ((e.actuals_through or 0) < mes), not cur(e)))
            if del_mes:
                return del_mes[0]
        for e in lista:
            if cur(e):
                return e
    return lista[0] if lista else None


async def _elegir(db, anio: int, tipo: str, pedido: str | None, mes: int | None = None) -> Scenario | None:
    lista = await _escenarios(db, anio, tipo)
    if pedido:
        esc = next((e for e in lista if e.id == pedido), None)
        # ⚠️ Un id de otro año, de otro tipo o de otra propiedad no se acepta: la
        # comparación saldría igual de bien dibujada y contra lo que no es.
        if esc is None:
            raise ErrorApi(404, "escenario.no_encontrado")
        return esc
    return _por_defecto(lista, tipo, mes)


def _corte_antes_de(esc: Scenario, mes: int):
    """El Forecast con `mes` y lo que sigue como se había PROYECTADO, no pisado por el real.

    ⚠️ Al subir un Pre-Cierre o un Actual, `import_gl_detail` avanza el corte
    (`actuals_through`) del Forecast vigente, y desde ahí el mes cerrado se lee del
    ACTUAL. Para el P&L está bien; para esta revisión dejaría la columna Forecast
    igual al real —o vacía, si el ACTUAL todavía no está— justo en el mes que se
    quiere comparar. Lo proyectado sigue guardado en el propio escenario.

    Los meses anteriores quedan como los muestra FinPlan, con lo real: es lo que
    hace que el Forecast acumulado sea «cerrado + proyección».

    Devuelve una copia suelta, y no el objeto de la sesión con otro corte: tocar
    ése podría terminar escrito en la base.
    """
    copia = {a.key: getattr(esc, a.key) for a in sa_inspect(esc).mapper.column_attrs}
    return SimpleNamespace(**{**copia, "actuals_through": min(esc.actuals_through or 0, mes - 1)})


async def _estados(db, anio: int, mes: int, gl: dict, cache: dict) -> tuple[dict, list[int], dict]:
    """Las cuentas de los estados financieros y qué meses del año no están cerrados.

    El año en curso se arma mes por mes: hasta el mes pasado manda el ACTUAL y el
    Pre-Cierre sólo suple al mes que todavía no se cerró; el mes que se revisa es
    al revés, la misma columna que el resto del reporte.
    """
    async def de(e):
        if e.id not in cache:
            cache[e.id] = await _cuentas(db, e)
        return cache[e.id]

    def toca(filas, m):
        return any(abs(r["meses"][m - 1]) > 0.005 for r in filas)

    def solo(filas, meses):
        return [{**r, "meses": [v if i + 1 in meses else 0.0 for i, v in enumerate(r["meses"])]} for r in filas]

    pl = {"B": gl.get("B") or [], "F": gl.get("F") or [], "P": gl.get("P") or [], "Y1": [], "Y2": []}
    for col, a in (("Y1", anio - 1), ("Y2", anio - 2)):
        for e in await _escenarios(db, a, "ACTUAL"):
            filas = [] if getattr(e, "es_precierre", False) else await de(e)
            if any(toca(filas, m) for m in range(1, 13)):
                pl[col] = filas
                break
    este = sorted(await _escenarios(db, anio, "ACTUAL"), key=lambda e: bool(getattr(e, "es_precierre", False)))
    de_quien, faltan = {}, []
    for m in range(1, mes):
        for e in este:
            if toca(await de(e), m):
                de_quien.setdefault(e.id, set()).add(m)
                break
        else:
            faltan.append(m)
    # El mes que se revisa y el mes pasado: si el ACTUAL ya los tiene, manda el
    # ACTUAL; el Pre-Cierre sólo suple al mes que todavía no se pasó a final.
    # Owner, 2026-12-18: «si tuviera actual para noviembre entonces se toma el
    # actual y no el precierre». El resto de la revisión sigue con el Pre-Cierre.
    fuente = {}

    async def del_actual(a, m):
        for e in await _escenarios(db, a, "ACTUAL"):
            if not getattr(e, "es_precierre", False) and toca(await de(e), m):
                return solo(cache[e.id], {m}), _rotulo("Actual", e.version)
        return None, None

    filas, rot = await del_actual(anio, mes)
    fuente["C"] = rot or ""
    pl["C"] = ([r for id_, meses in de_quien.items() for r in solo(cache[id_], meses)]
               + (filas if filas is not None else solo(gl.get("A") or [], {mes})))
    a_p, m_p = (anio - 1, 12) if mes == 1 else (anio, mes - 1)
    filas, rot = await del_actual(a_p, m_p)
    if filas is not None:
        pl["P"], fuente["P"] = filas, rot
    return pl, faltan, fuente


def _ya_trae_el_real(forecast: list[dict], real: list[dict] | None, mes: int) -> bool:
    """¿El Forecast guardó adentro el real de ese mes?

    Pasa con los que se arman después del cierre: copian los meses cerrados. Se
    mira cuenta por cuenta, que es lo que distingue una copia de una proyección
    que acertó el total. En 2026 las copias dieron 85-92 % de cuentas iguales y la
    proyección de noviembre, 1 %: el resto son reclasificaciones posteriores.
    """
    def por_cuenta(filas):
        z: dict[tuple, float] = {}
        for f in filas or []:
            k = (f["dept"], f["cuenta"])
            z[k] = z.get(k, 0.0) + f["meses"][mes - 1]
        return z

    a, b = por_cuenta(real), por_cuenta(forecast)
    vivas = [k for k, v in a.items() if abs(v) >= 1]
    iguales = sum(abs(a[k] - b.get(k, 0.0)) <= .02 * abs(a[k]) for k in vivas)
    return bool(vivas) and iguales >= .75 * len(vivas)


def _rotulo(que: str, version: str | None) -> str:
    """«Budget Final», pero no «Forecast Forecast Octubre»."""
    v = (version or "").strip()
    return v if v.lower().startswith(que.lower()) else f"{que} {v}".strip()


async def _cuentas(db, esc: Scenario) -> list[dict]:
    from app.api import gl_api

    grilla = (await gl_api._grilla(db, esc, catalogo=False))[0]
    return [{"dept": r["dept_code"], "cuenta": r["account_code"],
             "nombre": r["account_name"], "seccion": r["pl_section"],
             "linea": r["pl_line_code"], "renglon": r["pl_line_name"],
             "categoria": r["categoria"],
             "meses": [float(x or 0) for x in r["meses"]]} for r in grilla]


async def _plazas(db, esc: Scenario, puente: dict[str, str]) -> list[dict]:
    """Los puestos de esa versión con sus plazas y su costo por mes.

    Sin el nombre de la persona ni su salario: para comparar no hacen falta. Las
    filas `GL` son el total del departamento, no un puesto.
    """
    from app.api import payroll_position_report_api as rep

    r = await rep.planilla_por_posicion(esc.id, "", db)
    return [{"dept": f["dept_code"], "depto": puente.get(f["dept_code"], f["dept_code"]), "codigo": f["position_code"], "puesto": f["position_name"] or "",
             "fte": f["fte"], "costo": [sum(v[m] for v in f["meses"].values()) for m in range(12)]}
            for f in r["rows"] if f["position_code"] != rep.CODIGO_GL]


async def _noches_del_plan(db, esc: Scenario, mes: int) -> dict:
    """Noches, pax y disponibles del mes, como las muestra el encabezado del P&L."""
    from app.api import pl_api

    for m in await pl_api._monthly_results(db, esc):
        if m["month"] == mes:
            k = m["kpis"] or {}
            return {"noches": float(k.get("rooms_occupied") or 0),
                    "pax": float(k.get("guests") or 0),
                    "disponibles": float(k.get("rooms_available") or 0)}
    return {}


async def _tipos_del_budget(db, esc: Scenario, mes: int) -> list[dict]:
    from app.api import revenue_api

    r = await revenue_api.get_revenue_by_room_type(esc.id, db)
    filas = {k: f for m in r["months"] if m["month"] == mes for f in m["rows"]
             for k in (f.get("room_type_id"), f.get("room_type_code")) if k}
    rts = (await db.execute(select(RoomTypeConfig).where(
        RoomTypeConfig.hotel_id == HOTEL_ID).order_by(RoomTypeConfig.sort_order))).scalars().all()
    fuera = []
    for rt in rts:
        if not rt.active or (rt.vigente_desde_anio and rt.vigente_desde_anio > esc.year):
            continue
        f = filas.get(rt.id) or filas.get(rt.code) or {}
        fuera.append({"codigo": rt.code or "", "tipo": rt.name, "unidades": rt.units or 0,
                      "ocupadas": float(f.get("nights_occupied") or 0),
                      "ingreso": float(f.get("revenue") or 0)})
    return fuera


async def _rack_y_comision(db, esc: Scenario, mes: int) -> tuple[dict, dict]:
    from app.api import revenue_api

    col = revenue_api._RR_MONTHS[mes - 1]
    rack = {str(x["code"] or "")[-2:]: float(x[col] or 0)
            for x in (await revenue_api.get_rack_rates(esc.id, db))["rooms"]}
    alias = {"travel agency": "TA", "ta": "TA", "otas": "OTA", "ota": "OTA"}
    com = {}
    for c in (await revenue_api.get_channels_config(esc.id, db))["channels"]:
        k = alias.get(str(c["channel"]).strip().lower())
        if k:
            com[k] = float(c["comm"][mes - 1] or 0)
    return rack, com


async def _opera(db, anio: int, mes: int) -> dict:
    """Todo lo de Opera: reservas que tocan el mes, History & Forecast, saldos y ajustes."""
    ini, fin = _limites(anio, mes)
    antes = (date.fromisoformat(ini) - timedelta(days=90)).isoformat()
    reservas = (await db.execute(select(PacingReservation).where(
        PacingReservation.hotel_id == HOTEL_ID, PacingReservation.arr >= antes,
        PacingReservation.arr <= fin))).scalars().all()
    reservas = [r for r in reservas
                if (date.fromisoformat(r.arr) + timedelta(days=max(r.nts or 0, 0))).isoformat() > ini]
    historia: dict[str, dict] = {}
    # En orden de corte: la foto más nueva pisa a la vieja, día por día.
    for s in (await db.execute(select(PacingSnapshot).where(
            PacingSnapshot.hotel_id == HOTEL_ID, PacingSnapshot.date_to >= ini,
            PacingSnapshot.date_from <= fin).order_by(PacingSnapshot.as_of))).scalars():
        historia.setdefault(s.kind, {}).update(
            {d: v for d, v in (s.days or {}).items() if ini <= d <= fin})
    historia = {k: v for k, v in historia.items() if v}
    desde = (date.fromisoformat(ini) - timedelta(days=10)).isoformat()
    hasta = (date.fromisoformat(fin) + timedelta(days=10)).isoformat()
    cortes = [{"as_of": c.as_of, "total": abs(float(c.total_amt or 0))}
              for c in (await db.execute(select(DepositLoad).where(
                  DepositLoad.hotel_id == HOTEL_ID, DepositLoad.as_of >= desde,
                  DepositLoad.as_of <= hasta).order_by(DepositLoad.as_of))).scalars()]
    anexos = {(a.tipo, a.clave): a.datos or {} for a in (await db.execute(
        select(RevisionAnexo).where(RevisionAnexo.hotel_id == HOTEL_ID,
                                    RevisionAnexo.clave.in_([f"{anio}-{mes:02d}", *_bordes(anio, mes)])))).scalars()}
    return {"reservas": reservas, "historia": historia, "cortes": cortes,
            "saldos": _saldos(anexos, cortes, anio, mes),
            "ajustes": anexos.get(("ajustes", f"{anio}-{mes:02d}"), {}).get("filas", [])}


def _bordes(anio: int, mes: int) -> list[str]:
    """El último día del mes pasado, el 1.º, el último y el 1.º del que sigue."""
    ini, fin = (date.fromisoformat(x) for x in _limites(anio, mes))
    un = timedelta(days=1)
    return [x.isoformat() for x in (ini - un, ini, fin, fin + un)]


def _saldos(anexos: dict, cortes: list[dict], anio: int, mes: int) -> dict[str, tuple]:
    """El saldo de cada ledger al empezar y al cerrar el mes; `None` si no está.

    Sirve el Trial Balance del último día (su «hoy») o el del día siguiente (su
    «ayer»). Para depósitos, si no hay, el Deposit Ledger con corte de ESE día: uno
    de otro día no cierra nada y se vería como una diferencia que no existe.
    """
    antes, primero, ultimo, despues = _bordes(anio, mes)
    por_corte = {c["as_of"]: c["total"] for c in cortes}
    fuera = {}
    for k in ("deposito", "guest", "ar"):
        signo = -1 if k == "deposito" else 1       # Opera lleva los depósitos en negativo

        def del_dia(cierre, siguiente):
            for dia, campo in ((cierre, "hoy"), (siguiente, "ayer")):
                v = anexos.get(("saldos", dia), {}).get("ledgers", {}).get(k, {}).get(campo)   # noqa: B023
                if v is not None:
                    return signo * v      # noqa: B023
            return por_corte.get(cierre) if k == "deposito" else None   # noqa: B023
        fuera[k] = (del_dia(antes, primero), del_dia(ultimo, despues))
    return fuera


def _proyectados(historia: dict, anio: int, mes: int) -> int:
    """Días del mes que el History & Forecast todavía trae como proyección."""
    dias = historia.get("rooms") or historia.get("total") or {}
    return sum(1 for v in dias.values() if len(v) > 8 and not v[8])


async def _insumos(db: AsyncSession, anio: int, mes: int, budget: str | None,
                   forecast: str | None, umbral_usd: float, umbral_pct: float) -> Insumos:
    am = (anio, mes)
    meses = [mes_menos(am, n) for n in range(MESES_ATRAS, -1, -1)]
    puente = _puente_de_departamentos()
    tc = await _tipos_de_cambio(db, meses)
    avisos: list[str] = []

    lineas = {k: await _lineas(db, *k) for k in meses}
    if not lineas[am]:
        raise ErrorApi(409, "revision_mes.falta_el_mayor", mes=MESES_ES[mes - 1], anio=anio)
    mayor = {k: movimientos(v, k, tc.get(k), puente) for k, v in lineas.items() if v}
    sin_tc = [f"{m:02d}/{a}" for a, m in mayor if (a, m) not in tc]
    if sin_tc:
        avisos.append(f"Sin Pre-Cierre en {', '.join(sin_tc)}: los colones se convierten con el tipo de cambio de cada línea, y puede no calzar al centavo.")

    mezclados = await _monedas_distintas(db, lineas)
    if mezclados:
        avisos.append(f"En {', '.join(mezclados)} el Pre-Cierre y el Audit Report se subieron en monedas distintas: uno se convierte con el tipo de cambio del mes y no calza al centavo. Conviene subir los dos en la misma moneda.")

    esc_b = await _elegir(db, anio, "BUDGET", budget)
    esc_f = await _elegir(db, anio, "FORECAST", forecast, mes)

    # ── Las cuentas de cada columna ──────────────────────────────────────────
    gl: dict[str, list[dict]] = {}
    version: dict[str, str] = {}
    cache: dict[str, list[dict]] = {}
    nombre_mes = lambda k: MESES_ES[k[1] - 1]   # noqa: E731
    for col, k in (("P", mes_menos(am, 1)), ("A", am)):
        reales = await _escenarios(db, k[0], "ACTUAL")
        orden = ([e for e in reales if getattr(e, "es_precierre", False)]
                 + [e for e in reales if not getattr(e, "es_precierre", False)])
        for e in orden:
            if e.id not in cache:
                cache[e.id] = await _cuentas(db, e)
            if any(abs(r["meses"][k[1] - 1]) > 0.005 for r in cache[e.id]):
                gl[col] = cache[e.id]
                version[col] = "Pre-Cierre" if getattr(e, "es_precierre", False) else _rotulo("Actual", e.version)
                break
        else:
            version[col] = "Mayor" if k in mayor else "Sin datos"
            avisos.append(f"{nombre_mes(k)} no está en Pre-Cierre ni en Actual: "
                          + ("sus cifras salen del mayor." if k in mayor else "la columna sale vacía."))
    for col, e, que in (("B", esc_b, "Budget"), ("F", esc_f, "Forecast")):
        if e is None:
            avisos.append(f"No hay {que} {anio} en FinPlan.")
            continue
        gl[col], version[col] = await _cuentas(db, _corte_antes_de(e, mes)), _rotulo(que, e.version)
        if col == "F":
            if _ya_trae_el_real(gl["F"], gl.get("A"), mes):
                avisos.append(f"{version['F']} ya trae las cifras reales de {MESES_ES[mes - 1]}: comparar contra él "
                              "no dice nada. Elegí un Forecast hecho antes de ese mes.")
            elif (e.actuals_through or 0) >= mes:
                avisos.append(f"{MESES_ES[mes - 1]} ya está cerrado en {version['F']}. "
                              "Se compara contra lo que ese Forecast había proyectado, no contra el real.")

    pl, sin_cierre, fuente_estados = await _estados(db, anio, mes, gl, cache)
    # El Current Forecast del Full Year siempre se completa con el ★ Current, aunque
    # para comparar se haya elegido otro Forecast. Owner, 2026-12-18: «siempre
    # current forecast es el que tiene el check de current».
    actual_fc = next((e for e in await _escenarios(db, anio, "FORECAST")
                      if getattr(e, "is_current_forecast", False)), None)
    if actual_fc is not None:
        pl["FCUR"] = (gl.get("F") if esc_f is not None and esc_f.id == actual_fc.id
                      else await _cuentas(db, _corte_antes_de(actual_fc, mes)))
        fuente_estados["FCUR"] = _rotulo("Forecast", actual_fc.version)
    if sin_cierre and gl.get("A"):
        avisos.append(f"Sin cifras en FinPlan de {', '.join(MESES_ES[m - 1].lower() for m in sin_cierre)}: el P&L YTD no los incluye.")
    plazas = {col: await _plazas(db, e, puente) for col, e in (("B", esc_b), ("F", esc_f)) if e is not None}
    orden = {c: n for c, n in (await db.execute(
        select(ReportLineConfig.line_code, ReportLineConfig.display_order)
        .where(ReportLineConfig.report_id == REPORTE_PL))).all()}

    # ── Noches ───────────────────────────────────────────────────────────────
    noches: dict = {}
    for col, e in (("B", esc_b), ("F", esc_f)):
        if e is not None:
            noches[col] = await _noches_del_plan(db, _corte_antes_de(e, mes), mes)
    for s, a in (await db.execute(
            select(ScenarioStat, Scenario.year)
            .join(Scenario, Scenario.id == ScenarioStat.scenario_id)
            .where(Scenario.hotel_id == HOTEL_ID, actual_de_verdad(),
                   Scenario.year.in_({x for x, _ in meses}))
            .order_by(Scenario.created_at))).all():
        if (a, s.month) in meses and float(s.rooms_occupied or 0):
            noches[(a, s.month)] = {"noches": float(s.rooms_occupied), "pax": float(s.guests or 0),
                                    "disponibles": float(s.rooms_available or 0)}

    villas = {str(c or "")[-2:]: n for c, n in (await db.execute(
        select(RoomTypeConfig.code, RoomTypeConfig.name)
        .where(RoomTypeConfig.hotel_id == HOTEL_ID))).all() if c}
    tipos, rack, comision = [], {}, {}
    base = esc_b or esc_f
    if base is not None:
        tipos = await _tipos_del_budget(db, base, mes)
        rack, comision = await _rack_y_comision(db, base, mes)

    op = await _opera(db, anio, mes)
    if not op["reservas"]:
        avisos.append("Sin reservas de Opera que toquen el mes: no hay segmento, cortesías ni noches por tipo. Subí el Reservations Entered On.")
    if not op["historia"]:
        avisos.append("Sin History & Forecast del mes: falta el cruce del ingreso contra Opera.")
    elif (n := _proyectados(op["historia"], anio, mes)):
        avisos.append(f"El History & Forecast trae {n} días del mes como proyección. Subí uno bajado después del cierre.")
    if None in op["saldos"]["deposito"]:
        antes, _, ultimo, _ = _bordes(anio, mes)
        avisos.append(f"Falta el saldo de Opera al {_dma(antes)} o al {_dma(ultimo)}: no se puede cerrar el saldo de depósitos. Subí el Trial Balance de esos dos días.")
    if not op["ajustes"]:
        avisos.append("Sin el reporte de ajustes de Opera con usuario: se ve qué se ajustó, no quién.")
    faltan = [f"{nombre_mes(k)} {k[0]}" for k in meses if k not in mayor]
    if faltan:
        avisos.append(f"Sin Audit Report de {', '.join(faltan)}: las facturas rutinarias se comparan contra menos meses.")

    # ── Nombres ──────────────────────────────────────────────────────────────
    from app.api.auditoria_api import _catalogo_gl
    from app.api.precierre_api import _catalogo_de_posiciones
    from app.engine import pl_engine

    nombres_detalle: dict[tuple, str] = {}
    ids = [e.id for e in (esc_b, esc_f) if e is not None]
    if ids:
        for d, c, det, desc in (await db.execute(
                select(OpexEntry.dept_code, OpexEntry.account_code, OpexEntry.detail_code,
                       OpexEntry.detail_desc).where(OpexEntry.scenario_id.in_(ids)))).all():
            if (desc or "").strip():
                for dep in {d or "", pl_engine.consolidate_dept(d or "")}:
                    nombres_detalle.setdefault((dep, c or "", det or ""), desc.strip())
    nombres_cuenta: dict[str, str] = {}
    for (_d, c), n in (await _catalogo_gl(db)).items():
        if n:
            nombres_cuenta.setdefault(c, n)

    periodo = f"{MESES_ES[mes - 1]} - {anio}"
    crudos = await asyncio.to_thread(auditoria_gl.revisar, lineas[am], 5, periodo)
    motor = [{**h.dict(), "d": puente.get(h.dept, h.dept)} for h in crudos.hallazgos]

    return Insumos(anio=anio, mes=mes, mayor=mayor, gl=gl, pl=pl, plazas=plazas, orden_lineas=orden,
                   meses_sin_cierre=sin_cierre, version=version, tc=tc, fuente_estados=fuente_estados,
                   noches=noches, tipos=tipos, villas=villas, rack=rack, comision=comision,
                   posiciones=_catalogo_de_posiciones() or {},
                   nombres_detalle=nombres_detalle, nombres_cuenta=nombres_cuenta,
                   motor=motor, avisos=avisos, umbral_usd=umbral_usd,
                   umbral_pct=umbral_pct, hotel=HOTEL_ID, **op)


# ── Lo que se puede elegir ───────────────────────────────────────────────────

@router.get("/revision-mes/opciones/")
async def opciones(db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    """Los meses que tienen Audit Report o Pre-Cierre, del más nuevo al más viejo."""
    con_mayor = {tuple(x) for x in (await db.execute(
        select(MayorMovimiento.anio, MayorMovimiento.mes)
        .where(MayorMovimiento.hotel_id == HOTEL_ID).distinct())).all()}
    con_pc = {tuple(x) for x in (await db.execute(
        select(Precierre.anio, Precierre.mes)
        .where(Precierre.hotel_id == HOTEL_ID, Precierre.estado != "descartado").distinct())).all()}
    return {"umbral_usd": UMBRAL_USD, "umbral_pct": UMBRAL_PCT,
            "meses": [{"anio": a, "mes": m, "mayor": (a, m) in con_mayor, "precierre": (a, m) in con_pc}
                      for a, m in sorted(con_mayor | con_pc, reverse=True)]}


@router.get("/revision-mes/{anio}/{mes}/estado/")
async def estado(anio: int, mes: int, db: AsyncSession = Depends(get_db),
                 _=Depends(get_current_user)):
    """Qué reportes están subidos para ese mes y qué se pierde si falta alguno.

    Se contesta ANTES de correr: un reporte que sale con huecos sin decir por qué
    se lee como «no hubo», cuando lo que pasó es que nadie subió el archivo.
    """
    _validar(anio, mes)
    ini, fin = _limites(anio, mes)
    am = (anio, mes)
    iso = lambda x: x.isoformat() if x else None   # noqa: E731

    async def mayor_de(k):
        n, arch, sub = (await db.execute(
            select(func.count(), func.max(MayorMovimiento.archivo), func.max(MayorMovimiento.subido_en))
            .where(MayorMovimiento.hotel_id == HOTEL_ID, MayorMovimiento.anio == k[0],
                   MayorMovimiento.mes == k[1]))).one()
        return n, arch, iso(sub)

    async def pc_de(k):
        return (await db.execute(select(Precierre).where(
            Precierre.hotel_id == HOTEL_ID, Precierre.anio == k[0], Precierre.mes == k[1],
            Precierre.estado != "descartado").order_by(Precierre.creado_en.desc()))).scalars().first()

    reportes = []

    def r(clave, grupo, obligatorio, estado_, detalle="", archivo=None, subido=None):
        reportes.append({"clave": clave, "grupo": grupo, "obligatorio": obligatorio,
                         "estado": estado_, "detalle": detalle, "archivo": archivo, "subido_en": subido})

    n, arch, sub = await mayor_de(am)
    r("mayor", "contabilidad", True, "ok" if n else "falta", f"{n:,} movimientos" if n else "", arch, sub)
    pc = await pc_de(am)
    r("precierre", "contabilidad", False, "ok" if pc else "falta",
      f"TC {float(pc.tc):,.2f} · archivo en {'dólares' if pc.moneda == 'USD' else 'colones'}" if pc else "", pc.archivo_nombre if pc else None, iso(pc.creado_en) if pc else None)
    ant = mes_menos(am, 1)
    pca = await pc_de(ant)
    r("precierre_anterior", "contabilidad", False, "ok" if pca else "falta",
      f"{MESES_ES[ant[1] - 1]} {ant[0]}", pca.archivo_nombre if pca else None, iso(pca.creado_en) if pca else None)
    previos = [mes_menos(am, x) for x in range(1, MESES_ATRAS + 1)]
    hay = [k for k in previos if (await mayor_de(k))[0]]
    r("mayor_anteriores", "contabilidad", False,
      "ok" if len(hay) == len(previos) else "parcial" if hay else "falta",
      ", ".join(f"{MESES_ES[m - 1]} {a}" for a, m in reversed(hay)))

    op = await _opera(db, anio, mes)
    carga = (await db.execute(select(PacingResvLoad).where(PacingResvLoad.hotel_id == HOTEL_ID)
                              .order_by(PacingResvLoad.uploaded_at.desc()))).scalars().first()
    # Una reserva creada después del último archivo no está: si el archivo se bajó
    # antes de que cerrara el mes, faltan las de los últimos días.
    al_dia = bool(carga and carga.max_ins and carga.max_ins >= fin)
    r("reservas", "opera", False,
      "falta" if not op["reservas"] else "ok" if al_dia else "parcial",
      f"{len(op['reservas']):,} reservas tocan el mes" + (f" · creadas hasta {carga.max_ins}" if carga and carga.max_ins else ""),
      carga.file_name if carga else None, iso(carga.uploaded_at) if carga else None)
    for k in ("rooms", "total"):
        dias = op["historia"].get(k) or {}
        prev = sum(1 for v in dias.values() if len(v) > 8 and not v[8])
        completo = len(dias) == int(fin[8:10]) and not prev
        r(f"history_{k}", "opera", False, "falta" if not dias else "ok" if completo else "parcial",
          f"{len(dias) - prev} de {int(fin[8:10])} días ya ocurridos" if dias else "")
    anexos = {(a.tipo, a.clave): a for a in (await db.execute(
        select(RevisionAnexo).where(RevisionAnexo.hotel_id == HOTEL_ID))).scalars()}
    antes, _, ultimo, _ = _bordes(anio, mes)
    falta = [_dma(d) for d, v in zip((antes, ultimo), op["saldos"]["deposito"]) if v is None]
    r("saldos", "opera", False, "ok" if not falta else "falta" if len(falta) == 2 else "parcial",
      f"Falta al {' y al '.join(falta)}" if falta else f"Al {_dma(antes)} y al {_dma(ultimo)}")
    aj = anexos.get(("ajustes", f"{anio}-{mes:02d}"))
    r("ajustes", "opera", False, "ok" if op["ajustes"] else "falta",
      f"{len(op['ajustes']):,} líneas de {len({x['u'] for x in op['ajustes']})} usuarios" if op["ajustes"] else "",
      aj.archivo if aj else None, iso(aj.subido_en) if aj else None)

    def versiones(lista, tipo):
        d = _por_defecto(lista, tipo, mes)
        return [{"id": e.id, "version": e.version, "status": e.status,
                 "current": bool(getattr(e, "is_current_forecast", False)),
                 "actuals_through": e.actuals_through or 0,
                 "por_defecto": d is not None and e.id == d.id} for e in lista]

    return {"anio": anio, "mes": mes, "desde": ini, "hasta": fin, "puede_correr": bool(n),
            "reportes": reportes,
            "budget": versiones(await _escenarios(db, anio, "BUDGET"), "BUDGET"),
            "forecast": versiones(await _escenarios(db, anio, "FORECAST"), "FORECAST")}


# ── Correr ───────────────────────────────────────────────────────────────────

async def _correr(db, anio, mes, budget, forecast, umbral_usd, umbral_pct) -> dict:
    _validar(anio, mes)
    ins = await _insumos(db, anio, mes, budget, forecast, umbral_usd, umbral_pct)
    # En un hilo: son unos segundos de cálculo puro, y en el bucle dejarían a los
    # demás usuarios esperando.
    return await asyncio.to_thread(armar, ins)


_Q_USD = Query(UMBRAL_USD, ge=0, le=1_000_000, description="desde cuántos dólares se avisa")
_Q_PCT = Query(UMBRAL_PCT, ge=0, le=10, description="y desde qué exceso: 0.10 = 10%")


@router.get("/revision-mes/{anio}/{mes}/")
async def correr(anio: int, mes: int,
                 budget: str | None = Query(None, description="id del Budget; vacío = el aprobado"),
                 forecast: str | None = Query(None, description="id del Forecast; vacío = ★ Current"),
                 umbral_usd: float = _Q_USD, umbral_pct: float = _Q_PCT,
                 db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    """Corre la revisión del mes con lo que haya subido."""
    r = await _correr(db, anio, mes, budget, forecast, umbral_usd, umbral_pct)
    r.pop("movimientos", None)
    return r


@router.get("/revision-mes/{anio}/{mes}/excel/")
async def excel(anio: int, mes: int, budget: str | None = Query(None),
                forecast: str | None = Query(None),
                umbral_usd: float = _Q_USD, umbral_pct: float = _Q_PCT,
                db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    """Las mismas hojas, en un libro."""
    from app.export.revision_del_mes_xlsx import construir

    r = await _correr(db, anio, mes, budget, forecast, umbral_usd, umbral_pct)
    nombre = f"{date.today().isoformat()}_{HOTEL_ID}_Revision_Mes_{MESES_ES[mes - 1]}{anio}.xlsx"
    return Response(await asyncio.to_thread(construir, r),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{nombre}"'})


# ── Pasar plata al Forecast ──────────────────────────────────────────────────
#
# Owner, 2026-12-18: *«un box donde yo pongo el monto que voy a pasar al mes
# siguiente y decirle al sistema agregar al mes forecast tal, y que haga el pase
# automático desde acá»*. Lo que no se gastó (o se gastó de más) en el mes se
# corre al que sigue, cuenta por cuenta, desde la pestaña Actual vs Forecast.
#
# Un Forecast subido saca su P&L del DETALLE por cuenta (`ActualEntry`) mientras
# sus siete totales calcen con el RESUMEN por línea (`ActualPLLine`); si dejan de
# calzar, vuelve al resumen y el pase no se vería. Por eso se mueven los dos con
# la MISMA diferencia: la que produce el motor al recalcular el mes con y sin el
# pase. Lo demás del resumen no se toca.

class PaseIn(BaseModel):
    scenario_id: str
    mes: int = Field(ge=1, le=12)
    depto: str
    cuenta: str
    monto: float = Field(description="en el sentido del P&L: + es más gasto o más ingreso")
    nombre: str = ""


async def _pl_del_detalle(db, sid: str, mes: int) -> dict[str, Decimal]:
    from app.engine import pl_engine
    from app.engine.recalculate import actual_rows_for_month, load_active_account_mappings, load_report_line_config
    filas = await actual_rows_for_month(db, sid, mes)
    # Igual que el motor (`_compute_pl_month_core`): con el mapeo si lo hay; si no, el cálculo por clases.
    mappings, report_lines = await load_active_account_mappings(db), await load_report_line_config(db)
    res = (pl_engine.calculate_pl_from_mapping(filas, mappings, report_lines) if mappings and report_lines
           else pl_engine.calculate_full_pl(**pl_engine.build_actual_inputs(filas)))
    return {L.line_code: Decimal(str(L.amount_usd)) for L in pl_engine.add_pl_aliases(res)}


async def pasar_al_forecast(db, p: PaseIn) -> dict:
    """Suma `monto` a la cuenta del departamento en el mes del Forecast. No hace commit."""
    from app.engine.recalculate import _el_detalle_cuadra, compute_pl_month
    from app.engine import pl_engine
    from app.models.actual_entry import ActualEntry
    from app.models.actual_pl_line import ActualPLLine
    from app.revision_mes.base import eq

    esc = await db.get(Scenario, p.scenario_id)
    if esc is None:
        raise ErrorApi(404, "escenario.no_encontrado")
    if esc.type != "FORECAST":
        raise ErrorApi(422, "pase.no_es_forecast")
    if esc.is_locked:
        raise ErrorApi(409, "escenario.enllavado_big_picture", version=esc.version)
    if p.mes <= (esc.actuals_through or 0):
        raise ErrorApi(409, "pase.mes_cerrado", version=esc.version, mes=MESES_ES[p.mes - 1].lower())
    if abs(p.monto) < 0.005:
        raise ErrorApi(422, "pase.monto_cero")
    if p.cuenta[:1] not in "4567":
        raise ErrorApi(422, "pase.no_llega_al_gop", cuenta=p.cuenta)
    filas = (await db.execute(select(ActualEntry).where(ActualEntry.scenario_id == esc.id))).scalars().all()
    if not filas:
        raise ErrorApi(409, "pase.sin_detalle", version=esc.version)

    linea = lambda L, k: next((float(x.amount_usd) for x in L if x.line_code == k), 0.0)   # noqa: E731
    antes_pl = await compute_pl_month(db, esc, p.mes)
    cuadraba = await _el_detalle_cuadra(db, esc)
    antes = await _pl_del_detalle(db, esc.id, p.mes)

    # La fila del Forecast que corresponde a esa cuenta: la de su departamento
    # o la de un sub-departamento que la revisión junta con él. Si hay varias,
    # la que más pesa ese mes; si no hay, una nueva en el departamento.
    cand = [e for e in filas if eq(str(e.dept_code), str(e.account_code)) == (p.depto, p.cuenta)]
    if cand:
        e = max(cand, key=lambda x: abs(x.get_month(p.mes) or 0))
    else:
        e = ActualEntry(scenario_id=esc.id, hotel_id=esc.hotel_id, dept_code=p.depto, account_code=p.cuenta,
                        account_name=p.nombre or "", outlet="")
        for m in range(1, 13):
            e.set_month(m, Decimal("0"))
        db.add(e)
    # El signo con que se guarda el ingreso no es el mismo en todos los
    # escenarios (un mayor lo trae como crédito; un Forecast subido, en
    # positivo). No se supone: se prueba y se mira qué le hizo al GOP. Más
    # ingreso tiene que subirlo y más gasto bajarlo.
    previo = Decimal(str(e.get_month(p.mes) or 0))
    monto = Decimal(str(round(p.monto, 4)))
    esperado = monto if p.cuenta[:1] == "4" else -monto
    signo = 1
    e.set_month(p.mes, previo + monto)
    await db.flush()
    despues = await _pl_del_detalle(db, esc.id, p.mes)
    mueve = despues.get("TOTAL_GOP", Decimal("0")) - antes.get("TOTAL_GOP", Decimal("0"))
    if abs(mueve + esperado) < abs(mueve - esperado):
        signo = -1
        e.set_month(p.mes, previo - monto)
        await db.flush()
        despues = await _pl_del_detalle(db, esc.id, p.mes)
    mueve = despues.get("TOTAL_GOP", Decimal("0")) - antes.get("TOTAL_GOP", Decimal("0"))
    if abs(mueve - esperado) > Decimal("0.01"):
        # La cuenta no llega al GOP (o cae en una línea que se reparte): no se adivina.
        raise ErrorApi(422, "pase.no_llega_al_gop", cuenta=p.cuenta)
    resumen = (await db.execute(select(ActualPLLine).where(
        ActualPLLine.scenario_id == esc.id, ActualPLLine.month == p.mes))).scalars().all()
    for r in resumen:
        d = despues.get(r.line_code, Decimal("0")) - antes.get(r.line_code, Decimal("0"))
        if d:
            r.amount_usd = (r.amount_usd or Decimal("0")) + d
    await db.flush()
    if cuadraba and resumen and not await _el_detalle_cuadra(db, esc):
        raise ErrorApi(409, "pase.descuadra", version=esc.version)

    despues_pl = await compute_pl_month(db, esc, p.mes)
    gop = lambda L: linea(L, "TOTAL_GOP") or linea(L, "GOP")   # noqa: E731
    return {"forecast": esc.version, "mes": p.mes, "depto": e.dept_code, "cuenta": p.cuenta,
            "monto": p.monto, "cuenta_antes": float(previo) * signo, "cuenta_despues": float(e.get_month(p.mes)) * signo,
            "gop_cambio": float(mueve),
            "gop_antes": gop(antes_pl), "gop_despues": gop(despues_pl),
            "neta_antes": linea(antes_pl, "NET_PROFIT"), "neta_despues": linea(despues_pl, "NET_PROFIT")}


@router.post("/revision-mes/pase-forecast/")
async def pase_forecast(body: PaseIn, db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    """Pasa un monto de una cuenta al mes de un Forecast (lo que se corre al mes siguiente)."""
    r = await pasar_al_forecast(db, body)
    await db.commit()
    return r


@router.get("/revision-mes/destinos-pase/{anio}/{mes}/")
async def destinos_pase(anio: int, mes: int, db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    """A qué Forecast y a qué mes se puede pasar: los que todavía proyectan el mes siguiente.

    Por defecto el ★ Current y el mes que sigue al revisado.
    """
    sig = mes + 1
    lista = [e for e in await _escenarios(db, anio, "FORECAST")
             if not e.is_locked and (e.actuals_through or 0) < 12]
    return {"mes": sig if sig <= 12 else None,
            "forecast": [{"id": e.id, "version": e.version, "current": bool(e.is_current_forecast),
                          "desde_mes": (e.actuals_through or 0) + 1} for e in lista]}
