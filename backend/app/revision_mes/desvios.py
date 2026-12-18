# -*- coding: utf-8 -*-
"""Qué celda del mes va pintada, en todas las hojas y en todos los niveles.

Owner, 2026-12-17: *«que cuando baje el Excel ya lleve coloreadas las líneas que se
pasan. Si salario Rooms es más alto que Forecast y Budget, la celda de noviembre sale
pintada; si bajo, el puesto con desvío es el que va pintado; si bajo al GL, la cuenta;
y si es una línea del detalle porque la factura no llegó, esa línea sale pintada. Y que
así sea en todos los tabs»*.

Dos marcas, que la pantalla y el Excel pintan igual (`fila["m"] = {columna: marca}`):

* `x` — se pasó: gasto más alto que el Forecast **y** que el Budget, o ingreso más bajo
  que los dos. Es literal: no usa la tolerancia del «Estado» (que tolera un 10%).
* `f` — falta: se esperaba un gasto y casi no llegó. Adentro, lo que hubo el mes
  pasado y este mes no está.

Donde el plan no tiene detalle (el puesto, la factura), no hay contra qué comparar la
línea sola. Ahí se marca la que explica el desvío de su cuenta: la que más subió contra
el mes pasado, y las que sigan hasta completarlo.
"""
from __future__ import annotations

#: Debajo de esto es redondeo, según lo que mide la celda.
_MINIMO = {"pct": .001, "pct2": .0005, "usd2": .05, "n1": .5, "n": .5}
_MINIMO_USD = 1.0
#: Hojas donde la variación no dice si es gasto o ingreso. `+1` gasto: de más es malo; `-1` ingreso.
_SENTIDO = {"resumen": -1, "ingresos": -1, "noche-pax": -1, "ocupacion": -1, "habitaciones": -1}
#: Hojas donde el mes no se llama por su nombre en la columna: `[(real, contra…)]`.
_PARES = {"ocupacion": [("% pagada", "% Budget")],
          "habitaciones": [("Noches que pagan", "Noches Budget"), ("Ingreso", "Ingreso Budget"), ("ADR", "ADR Budget")],
          # Forecast y Budget son del año: se comparan contra el total, no contra el mes.
          "pl-meses": [("Total año", "Forecast año", "Budget año")]}


def _grupos(h: dict, mes_pasado: str, hay: dict) -> list[dict]:
    """Las columnas que se comparan: `{a, plan: [...], p: mes pasado, var: la de variación}`."""
    cols = h["cols"]
    if h["clave"] in _PARES:
        # «Forecast November CF año» es «Forecast año»: el rótulo lleva la versión.
        llave = lambda t: next((f"{x} año" for x in ("Forecast", "Budget") if t.startswith(x) and t.endswith(" año")), t)   # noqa: E731
        donde = {llave(c["t"]): j for j, c in enumerate(cols)}
        ver = lambda t: hay["F"] if t.startswith("Forecast") else hay["B"]   # noqa: E731
        return [dict(a=donde[a], plan=[donde[t] for t in plan if t in donde and ver(t)], p=None,
                     var=next((j for j, c in enumerate(cols) if c["f"] in ("var", "fav")), None)) for a, *plan in _PARES[h["clave"]] if a in donde]
    fuera, inicios = [], [j for j, c in enumerate(cols) if c.get("v") == "A"]
    for i, a in enumerate(inicios):
        fin = inicios[i + 1] if i + 1 < len(inicios) else len(cols)
        plan = {}
        for j in range(a + 1, fin):
            v = cols[j].get("v")
            if v in ("F", "B") and v not in plan and hay[v] and not (cols[j]["f"].startswith("pct") and not cols[a]["f"].startswith("pct")):
                plan[v] = j
        p = next((j for j, c in enumerate(cols) if i == 0 and c["t"].split(" ")[-1] == mes_pasado and c["f"] == "usd"), None)
        fuera.append(dict(a=a, plan=list(plan.values()), p=p, var=next((j for j in range(a + 1, fin) if cols[j]["t"].startswith("Var")), None)))
    return [g for g in fuera if g["plan"]]


def _sentido(h: dict, f: dict, g: dict) -> int:
    """`1` gasto, `-1` ingreso o utilidad, `0` no es ni bueno ni malo. Lo dice el formato de la variación."""
    if h["clave"] == "costo-fb":
        return -1 if any(x in str(f["v"][0]).lower() for x in ("revenue", "ingreso")) else 1
    fmt = (f.get("f") or {}).get(g["var"], h["cols"][g["var"]]["f"]) if g["var"] is not None else ""
    return 1 if fmt in ("var", "varp") else -1 if fmt in ("fav", "favp") else _SENTIDO.get(h["clave"], 0)


def marcar(h: dict, mes_pasado: str, hay: dict, umbral: float = 500.0) -> dict:
    """Anota en cada fila de la hoja qué celda va pintada. `hay`: qué versiones tienen datos."""
    if h["clave"] == "rutinarias":       # No se compara con un plan: el Estado ya dice qué cargo falta o se pasó.
        a, e = (next(j for j, c in enumerate(h["cols"]) if x(c)) for x in (lambda c: c.get("v") == "A", lambda c: c["f"] == "est"))
        for f in h["filas"]:
            s = (f["v"][e] if e < len(f["v"]) else "") or ""
            if s and s != "OK" and f["t"] != "sec":
                f.setdefault("m", {})[a] = "f" if s.startswith(("NO LLEGÓ", "FALTA")) else "x"
        return h
    grupos = _grupos(h, mes_pasado, hay)
    if not grupos:
        return h
    filas = h["filas"]
    hijos: list[list[int]] = [[] for _ in filas]
    pila, propias = [], []
    ajena = False                        # una sección con su propio encabezado usa las columnas para otra cosa
    for i, f in enumerate(filas):
        if f["t"] == "sec":
            ajena, pila = any(v is not None for v in f["v"][1:]), []
            continue
        if f["t"] in ("nota", "aire") or ajena:
            continue
        while pila and filas[pila[-1]]["n"] >= f["n"]:
            pila.pop()
        if pila:
            hijos[pila[-1]].append(i)
        pila.append(i)
        propias.append(i)

    def num(f, j):
        v = f["v"][j] if j is not None and j < len(f["v"]) else None      # la fila viaja sin sus vacíos del final
        return v if isinstance(v, (int, float)) else None

    for g in grupos:
        a, p = g["a"], g["p"]
        con_plan = {i for i in propias if any(num(filas[i], j) is not None for j in g["plan"])}

        def pintar(i, marca):
            filas[i].setdefault("m", {})[a] = marca

        def bajar(i, falta, s, marca):
            """De la fila pintada a las líneas que explican su desvío, hasta la última."""
            ks = [k for k in hijos[i] if k not in con_plan]
            if not ks or p is None:
                return
            if marca == "f":
                for k in ks:
                    antes, ahora = num(filas[k], p) or 0.0, num(filas[k], a) or 0.0
                    if antes >= _MINIMO_USD and ahora < .25 * antes:
                        pintar(k, "f")
                        bajar(k, 0.0, s, "f")
                return
            subio = sorted(((s * ((num(filas[k], a) or 0.0) - (num(filas[k], p) or 0.0)), k) for k in ks), reverse=True)
            if s > 0:                    # lo que sólo estaba el mes pasado no explica un gasto de más de este mes
                subio = [(d, k) for d, k in subio if (num(filas[k], a) or 0.0) > 0]
                if subio and subio[0][0] <= 0:      # nada subió: ya venía alto, y pesa la línea más grande
                    subio = [(max((num(filas[k], a) or 0.0), 1.0), k) for _, k in sorted(subio, key=lambda x: -(num(filas[x[1]], a) or 0.0))[:1]]
            for d, k in subio:
                if d <= 0 or falta <= 0:
                    break
                pintar(k, "x")
                bajar(k, min(d, falta), s, "x")
                falta -= d

        for i in propias:
            if i not in con_plan:
                continue
            f = filas[i]
            real, s = num(f, a), _sentido(h, f, g)
            plan = [num(f, j) or 0.0 for j in g["plan"]]
            fmt = (f.get("f") or {}).get(a, h["cols"][a]["f"])
            if not s or (real is None and s < 0):
                continue
            real = real or 0.0
            de_mas = min(s * (real - x) for x in plan)
            if de_mas >= _MINIMO.get(fmt, _MINIMO_USD):
                pintar(i, "x")
                bajar(i, de_mas, s, "x")
            elif s > 0 and fmt == "usd" and min(plan) >= umbral and real < .25 * min(plan):
                pintar(i, "f")
                bajar(i, 0.0, s, "f")
    return h
