# -*- coding: utf-8 -*-
"""Arma la presentación de junta de ESTE hotel: Budget contra el Forecast vigente.

    cd backend
    python -m scripts.presentacion_junta.armar --budget 2027:Working --forecast 2026:actual

--forecast AÑO:actual  toma el Forecast marcado ★ Current; AÑO:<versión> uno por nombre.
--pgvars               variables de la base de ESTE hotel. Por defecto
                       %TEMP%/claude/pgvars_<HOTEL_ID>.json (CWL acepta también pgvars.json).
--salida               archivo .pptx. Por defecto, un borrador numerado en
                       Documents/Claude-Borradores/<carpeta del repo>/.

Solo lee la base. Necesita python-pptx en el entorno (requirements-presentacion.txt);
no va en requirements.txt porque el servidor no arma la presentación.
"""
from __future__ import annotations

import argparse, asyncio, datetime, glob, os, re, subprocess, sys

AQUI = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(os.path.dirname(AQUI))
REPO = os.path.dirname(BACKEND)
sys.path.insert(0, BACKEND)
sys.stdout.reconfigure(encoding="utf-8")


def _par(txt: str):
    y, _, v = txt.partition(":")
    return int(y), (v or None)


def _salida_por_defecto(hotel: str, yb: int, yf: int, fc_mes: str) -> str:
    base = os.path.join(os.path.expanduser("~"), "Documents", "Claude-Borradores", os.path.basename(REPO))
    os.makedirs(base, exist_ok=True)
    raiz = f"{datetime.date.today():%Y-%m-%d}_{hotel}_Board_Presentation_Budget{yb}_vs_Forecast_{fc_mes[:3]}{yf}"
    n = 1 + max([int(m.group(1)) for f in glob.glob(os.path.join(base, raiz + "_v*.pptx"))
                 if (m := re.search(r"_v(\d+)\.pptx$", f))] or [0])
    return os.path.join(base, f"{raiz}_v{n}.pptx")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--budget", default=f"{datetime.date.today().year + 1}:Working")
    ap.add_argument("--forecast", default=f"{datetime.date.today().year}:actual")
    ap.add_argument("--pgvars", default=None)
    ap.add_argument("--salida", default=None)
    a = ap.parse_args()

    from app import hotel_actual    # no toca la base: solo lee HOTEL_ID del entorno/repo
    hotel = hotel_actual.HOTEL_ID
    tmp = os.path.join(os.environ.get("TEMP", "/tmp"), "claude")
    pg = a.pgvars or os.environ.get("FINPLAN_PGVARS") or os.path.join(tmp, f"pgvars_{hotel}.json")
    if not os.path.exists(pg) and hotel == "CWL" and not a.pgvars:
        pg = os.path.join(tmp, "pgvars.json")
    if not os.environ.get("DATABASE_URL") and not os.path.exists(pg):
        raise SystemExit(f"No están las variables de la base de {hotel}: {pg}\n"
                         f"Sacarlas desde la carpeta del repo con: railway variables --service Postgres --json > {pg}")
    os.environ["FINPLAN_PGVARS"] = pg
    from scripts._prodenv import usar_produccion
    usar_produccion(pg)

    from scripts.presentacion_junta.extraer import extraer
    yb, vb = _par(a.budget)
    yf, vf = _par(a.forecast)
    trabajo = os.path.join(tmp, f"presentacion_junta_{hotel}")
    data = asyncio.run(extraer(trabajo, yb, vb or "Working", yf, vf))
    salida = a.salida or _salida_por_defecto(hotel, yb, yf, data["meta"]["fc_mes"])
    r = subprocess.run([sys.executable, os.path.join(AQUI, "armar_pptx.py"), os.path.join(AQUI, "plantilla.pptx"),
                        os.path.join(trabajo, "data.json"), salida])
    if r.returncode:
        raise SystemExit(r.returncode)
    print("presentación:", salida)


if __name__ == "__main__":
    main()
