"""Repone en el ACTUAL el detalle de Cafetería (0220) / Lavandería (0161) guardado en el repo.

El ACTUAL no trae ese detalle desde el archivo de Integrity: la importación lo
excluye por la regla permanente (`ALLOCATION_EXCLUDE`). Para que el Forecast
—que toma del ACTUAL los meses cerrados— muestre Cafetería completa, se cargó a
mano y se guardó en `app/seed_data/<HOTEL>/allocation_detalle/<año>_actual.json`.

La subida ya no lo borra mientras el bloque cuadre
(`bloques_de_allocation_que_sobreviven`). Si igual se pierde —un reemplazo a
mano, una copia, una restauración—, este script lo repone.

Uso (desde backend/):
    python -m scripts.reponer_detalle_allocation 2026            # prueba, rollback
    python -m scripts.reponer_detalle_allocation 2026 --aplicar  # escribe

Solo escribe si, en los 12 meses, el ingreso, el GOP y la utilidad del ACTUAL
quedan iguales al centavo y cada departamento netea a 0 cada mes.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from decimal import Decimal
from pathlib import Path

from scripts._prodenv import usar_produccion

usar_produccion()

from sqlalchemy import select  # noqa: E402

from app.db import SessionLocal  # noqa: E402
from app.engine import pl_engine, recalculate as rc  # noqa: E402
from app.hotel_actual import HOTEL_ID  # noqa: E402
from app.models.actual_entry import ActualEntry  # noqa: E402
from app.models.department_catalog import DepartmentCatalog  # noqa: E402
from app.models.scenario import Scenario  # noqa: E402

MESES = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
LINEAS_QUE_NO_SE_MUEVEN = ("TOTAL_REVENUES", "GOP", "NET_PROFIT")


def ruta(anio: int) -> Path:
    return (Path(__file__).resolve().parents[1] / "app" / "seed_data" / HOTEL_ID
            / "allocation_detalle" / f"{anio}_actual.json")


async def foto(db, sc) -> dict:
    rev = await rc.load_revenue_results(db, sc)
    out = {}
    for m in range(1, 13):
        for linea in await rc.compute_pl_month(db, sc, m, rev):
            if linea.line_code in LINEAS_QUE_NO_SE_MUEVEN:
                out[(m, linea.line_code)] = Decimal(str(linea.amount_usd or 0))
    return out


async def main(anio: int, aplicar: bool) -> int:
    datos = json.loads(ruta(anio).read_text(encoding="utf-8"))
    filas = datos["filas"]
    # El archivo tiene que cuadrar solo, antes de tocar la base.
    for dept in {f["dept_code"] for f in filas}:
        for i, m in enumerate(MESES):
            s = sum(Decimal(str(f[m])) for f in filas if f["dept_code"] == dept)
            if abs(s) > Decimal("0.01"):
                print(f"El archivo no cuadra: {dept} {m} = {s}. No se escribe nada.")
                return 1

    async with SessionLocal() as db:
        cat = (await db.execute(select(DepartmentCatalog))).scalars().all()
        pl_engine.set_dept_catalog([{"dept_code": r.dept_code, "default_pl_group": r.default_pl_group,
                                     "parent_dept_code": r.parent_dept_code} for r in cat])
        # El ACTUAL que importa es el que lee el Forecast vigente: de ahí salen
        # sus meses cerrados. Puede haber más de un ACTUAL del año.
        fc = (await db.execute(select(Scenario).where(
            Scenario.hotel_id == HOTEL_ID, Scenario.year == anio, Scenario.type == "FORECAST",
            Scenario.is_current_forecast == True))).scalars().first()  # noqa: E712
        sc = await rc.linked_actual_scenario(db, fc) if fc else None
        if sc is None:
            print(f"No hay Forecast vigente {anio} de {HOTEL_ID} con un ACTUAL enlazado.")
            return 1
        print(f"ACTUAL {sc.version} {sc.year} ({sc.id})")
        antes = await foto(db, sc)
        existentes = {(e.dept_code, e.account_code, e.outlet or ""): e for e in (await db.execute(
            select(ActualEntry).where(ActualEntry.scenario_id == sc.id,
                                      ActualEntry.dept_code.in_({f["dept_code"] for f in filas})))).scalars().all()}
        cambios = 0
        for f in filas:
            k = (f["dept_code"], f["account_code"], f.get("outlet") or "")
            e = existentes.get(k)
            if e is None:
                e = ActualEntry(scenario_id=sc.id, hotel_id=sc.hotel_id, dept_code=k[0],
                                account_code=k[1], outlet=k[2], account_name=f.get("account_name") or k[1],
                                **{m: Decimal("0") for m in MESES})
                db.add(e)
            for m in MESES:
                v = Decimal(str(f[m]))
                if Decimal(str(getattr(e, m) or 0)) != v:
                    setattr(e, m, v)
                    cambios += 1
        await db.flush()
        despues = await foto(db, sc)
        movidas = [(k, antes.get(k), despues.get(k)) for k in set(antes) | set(despues)
                   if abs((antes.get(k) or 0) - (despues.get(k) or 0)) > Decimal("0.005")]
        print(f"Celdas que cambian: {cambios}. Ingreso/GOP/utilidad que se mueven: {len(movidas)}")
        for x in sorted(movidas):
            print("  ", x)
        if aplicar and not movidas:
            await db.commit()
            print("ESCRITO.")
        else:
            await db.rollback()
            print("Prueba: rollback." if not aplicar else "NO se escribió: el P&L se movía.")
    return 0


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        print(__doc__)
        sys.exit(1)
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    sys.exit(asyncio.run(main(int(args[0]), "--aplicar" in sys.argv)))
