# -*- coding: utf-8 -*-
"""Saca de la base (solo lectura) todo lo que necesita la presentación de junta.

Escribe data.json y data_sup.json en la carpeta que se le indique. Lo llama
armar.py; se puede correr solo para revisar los datos:

    python -m scripts.presentacion_junta.extraer <carpeta> --budget 2027:Working --forecast 2026:actual

⚠️ CANDADO: el hotel de la base TIENE que ser el de este repo (app.hotel_actual).
`scripts/_prodenv.py` lee un caché de variables y, si apunta a otro hotel, los
números salen completos, cuadrados… y de otra propiedad. Por eso se compara el
hotel_id de los escenarios contra HOTEL_ID antes de leer nada.
"""
from __future__ import annotations

import asyncio, datetime, json, os, sys, traceback

AQUI = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(os.path.dirname(AQUI))
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)

MESES_EN = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August',
            'September', 'October', 'November', 'December']
Q = "presentacion-junta"


def limpio(x):
    return json.loads(json.dumps(x, default=lambda o: o.isoformat() if hasattr(o, "isoformat")
                                 else float(o) if hasattr(o, "__float__") else str(o)))


async def extraer(carpeta: str, yb: int, vb: str, yf: int, vf: str | None) -> dict:
    """vf=None o 'actual' → el Forecast marcado ★ Current de ese año."""
    from sqlalchemy import select
    from app.db import SessionLocal
    from app import hotel_actual
    from app.engine import pl_engine
    from app.models.scenario import Scenario
    from app.models.hotel import Hotel
    from app.models.department_catalog import DepartmentCatalog
    from app.api import consolidado_api as ca, consolidado_planilla_api as cp, consolidado_rooms_api as cr
    from app.api import revenue_api as ra

    data = {"hora": datetime.datetime.now().isoformat(timespec="minutes"), "err": {}}
    async with SessionLocal() as db:
        try:
            hoteles = sorted({h for (h,) in (await db.execute(select(Scenario.hotel_id).distinct())).all()})
            if hoteles != [hotel_actual.HOTEL_ID]:
                raise SystemExit(f"CANDADO: la base tiene escenarios de {hoteles} y este repo es "
                                 f"{hotel_actual.HOTEL_ID}. Revisar FINPLAN_PGVARS antes de seguir.")
            hotel = await db.get(Hotel, hotel_actual.HOTEL_ID)
            nombre = (getattr(hotel, "display_name", None) or getattr(hotel, "name", None)
                      or hotel_actual.HOTEL_NAME)
            cat = (await db.execute(select(DepartmentCatalog))).scalars().all()
            pl_engine.set_dept_catalog([{"dept_code": r.dept_code, "default_pl_group": r.default_pl_group,
                                         "parent_dept_code": r.parent_dept_code} for r in cat])
            data["deptos"] = {r.dept_code: {"name": r.dept_name, "grupo": r.default_pl_group,
                                            "padre": r.parent_dept_code} for r in cat}
            sb = (await db.execute(select(Scenario).where(Scenario.year == yb, Scenario.type == "BUDGET",
                                                          Scenario.version == vb))).scalars().all()
            if len(sb) != 1:
                raise SystemExit(f"Budget {yb} '{vb}': {len(sb)} escenarios (tiene que ser uno).")
            qf = select(Scenario).where(Scenario.year == yf, Scenario.type == "FORECAST")
            qf = qf.where(Scenario.is_current_forecast.is_(True)) if vf in (None, "", "actual") \
                else qf.where(Scenario.version == vf)
            sf = (await db.execute(qf)).scalars().all()
            if len(sf) != 1:
                raise SystemExit(f"Forecast {yf} '{vf or '★ Current'}': {len(sf)} escenarios (tiene que ser uno).")
            b, f = sb[0], sf[0]
            ids = {"B27": b.id, "F26": f.id}
            data["esc"] = {"B27": {"version": b.version, "year": b.year, "type": b.type},
                           "F26": {"version": f.version, "year": f.year, "type": f.type,
                                   "actuals_through": f.actuals_through, "current": f.is_current_forecast}}
            v = (f.version or "").strip()
            fc_mes = v if v in MESES_EN else (MESES_EN[f.actuals_through] if 0 <= (f.actuals_through or 0) < 12 else v)
            data["meta"] = {"hotel": hotel_actual.HOTEL_ID, "hotel_name": nombre, "yb": yb, "yf": yf,
                            "fc_version": f.version, "fc_mes": fc_mes, "bu_version": b.version,
                            "rooms": getattr(hotel, "rooms", None), "closed_months": getattr(hotel, "closed_months", "")}
            E = {"B27": (yb, "BUDGET", b.version), "F26": (yf, "FORECAST", f.version)}
        finally:
            await db.rollback()   # solo lectura: nada se escribe nunca
    print("hotel:", data["meta"]["hotel"], "·", data["esc"])

    async def correr(nombre, mod, fn, **kw):
        """Una sección que falla —o un endpoint que este repo todavía no tiene— no
        tumba las otras: queda en data['err'] y la presentación la salta."""
        try:
            if not hasattr(mod, fn):
                raise AttributeError(f"{mod.__name__}.{fn} no existe en este repo")
            data[nombre] = limpio(await getattr(mod, fn)(**kw))
        except Exception as e:
            data["err"][nombre] = repr(e)
            print("ERR", nombre, repr(e)[:200])
            traceback.print_exc(limit=2)

    for k, (y, t, vv) in E.items():
        await correr(f"propia_{k}", ca, "consolidado_propia", year=y, tipo=t, version=vv, quien=Q)
        await correr(f"gl_{k}", ca, "consolidado_gl", year=y, tipo=t, version=vv, catalogo=False, quien=Q)
        await correr(f"posiciones_{k}", cp, "consolidado_posiciones", year=y, tipo=t, version=vv, quien=Q)
        await correr(f"planilla_{k}", cp, "consolidado_planilla", year=y, tipo=t, version=vv, quien=Q)
        await correr(f"opex_{k}", cp, "consolidado_opex", year=y, tipo=t, version=vv, quien=Q)
        await correr(f"costos_{k}", cp, "consolidado_costos", year=y, tipo=t, version=vv, quien=Q)
        await correr(f"nonop_{k}", cp, "consolidado_nonop", year=y, tipo=t, version=vv, quien=Q)
        await correr(f"hab_{k}", cp, "consolidado_habitaciones", year=y, tipo=t, version=vv, quien=Q)
        async with SessionLocal() as db:
            await correr(f"supuestos_{k}", cr, "revenue_supuestos", year=y, tipo=t, version=vv, db=db, quien=Q)
            await db.rollback()
    for k, sid in ids.items():
        async with SessionLocal() as db:
            await correr(f"rooms_{k}", cr, "rooms_escenario", scenario_id=sid, db=db, quien=Q)
            await db.rollback()
        async with SessionLocal() as db:
            await correr(f"rack_{k}", cr, "rooms_rack_rooms", scenario_id=sid, db=db, quien=Q)
            await db.rollback()
    for y in (yf, yb):
        async with SessionLocal() as db:
            await correr(f"chmix_{y}", cr, "channel_mix", year=y, metric="rooms", db=db, quien=Q)
            await db.rollback()
    async with SessionLocal() as db:
        await correr("pacing", cr, "rooms_pacing", year=yb, db=db, quien=Q)
        await db.rollback()
    sup = {}
    async with SessionLocal() as db:
        try:
            for k, sid in ids.items():
                sc = await db.get(Scenario, sid)
                if not hasattr(ra, "get_supuestos_ingreso"):
                    sup[k] = {"source": getattr(sc, "revenue_source", None), "supuestos": {}}
                    continue
                g = await ra.get_supuestos_ingreso(sid, db)
                sup[k] = {"source": getattr(sc, "revenue_source", None), **json.loads(json.dumps(g, default=str))}
        finally:
            await db.rollback()
    os.makedirs(carpeta, exist_ok=True)
    json.dump(data, open(os.path.join(carpeta, "data.json"), "w", encoding="utf-8"), ensure_ascii=False)
    json.dump(sup, open(os.path.join(carpeta, "data_sup.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if data["err"]:
        print("secciones con error:", list(data["err"]))
    return data
