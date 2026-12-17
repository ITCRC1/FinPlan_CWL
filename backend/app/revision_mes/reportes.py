# -*- coding: utf-8 -*-
"""Los reportes del menú Reports, con la versión Pre-Cierre al lado.

Owner, 2026-12-16: *«meté estos reportes en Pre-Cierre para poder revisar
ordenadamente: payroll by department, payroll by position, opex, cost»* · *«pero
que tenga la versión Pre-Cierre»* · *«Forecast y Budget del current year»*.

Los del menú muestran una versión por vez y el año entero. Acá va el mes y el
acumulado, contra Forecast y Budget del mismo año.

El Budget y el Forecast pueden traer la planilla sólo por departamento (así está
2026: las plazas existen, pero sin costo). En ese caso el puesto muestra sus
plazas y el dinero se compara en el renglón del departamento: un cero en la
columna Budget de cada puesto se leería como «no estaba presupuestado».
"""
from __future__ import annotations

import collections

from app.revision_mes.base import SUBDEPTO, Contexto, Hoja, div, dnom, eq, norm
from app.revision_mes.estados import Estados
from app.revision_mes.mayor import COLS_MOV, Mayor

GRUPO = "Reportes"


class Reportes:
    def __init__(self, cx: Contexto, estados: Estados, mayor: Mayor):
        self.cx, self.E, self.mayor = cx, estados, mayor

    def _vars(self, real, fc, bu, cf=True, cb=True):
        return [real, fc if cf else None, bu if cb else None,
                *((real - bu, div(real - bu, abs(bu))) if cb else (None, None)),
                *((real - fc, div(real - fc, abs(fc))) if cf else (None, None))]

    # -- por departamento -----------------------------------------------------
    def por_departamento(self, clave, titulo, categoria, cl, detalle):
        """Departamento → cuenta → detalle o puesto → factura. El mes, y al final el acumulado."""
        cx, E = self.cx, self.E
        ms = list(range(1, cx.i.mes + 1))
        var = [("Var vs Budget", "var"), ("%", "varp", 9), ("Var vs Forecast", "var"), ("%", "varp", 9)]
        H = Hoja(clave, titulo, GRUPO,
                 f"{cx.nom_mes} en {cx.ver_mes('A')} contra Forecast y Budget {cx.i.anio}, y el acumulado al final. USD. "
                 f"Se abre por departamento, cuenta, {detalle.lower()} y factura.",
                 [("Departamento / cuenta", "t", 46), (f"{cx.ver_mes('P')} {cx.tP}", "usd", 14), (f"{cx.ver_mes('A')} {cx.tA}", "usd", 14),
                  ("Forecast", "usd"), ("Budget", "usd"), *var, (f"{cx.tA} − {cx.tP}", "var"), ("Estado", "est", 17), *COLS_MOV,
                  (f"YTD {cx.i.anio}", "usd", 14), ("Forecast YTD", "usd"), ("Budget YTD", "usd"), *var])
        H.niveles = ["Departamento", "Cuenta GL", detalle, "Factura y asiento", "Artículo"]
        hay = {x: bool(cx.fuente.get(x)) for x in "FB"}
        Y = collections.defaultdict(lambda: [0.0] * 3)
        if E.hay:
            for x, j, v in E._valores([("C", ms), ("F", ms), ("B", ms)]):
                if x.get("categoria") == categoria:
                    Y[eq(str(x["dept"]), str(x["cuenta"]))][j] += v
        hay_y = E.tiene("F", ms), E.tiene("B", ms)
        T = {(d, c): t for (d, k, c), t in cx.agg.items() if k == cl}
        nada = dict(P=0.0, A=0.0, B=0.0, F=0.0)

        def fila(nombre, t, y, estado, /, **k):
            H.fila([nombre, t["P"], *self._vars(t["A"], t["F"], t["B"], hay["F"], hay["B"]), t["A"] - t["P"],
                    cx.estado(t) if estado else None, *[None] * len(COLS_MOV), *(self._vars(*y, *hay_y) if E.hay else ())], **k)
        suma = lambda vs: {x: sum(v[x] for v in vs) for x in "PABF"}   # noqa: E731
        sumy = lambda ys: [sum(y[j] for y in ys) for j in range(3)]   # noqa: E731
        todo = sorted({*T, *Y})
        orden = cx.deptos(cl)
        tot, toty = [], []
        for d in orden + sorted({d for d, _ in todo} - set(orden)):
            cs = [(c, T.get((d, c), nada), Y[(d, c)] if (d, c) in Y else [0.0] * 3) for dd, c in todo if dd == d]
            cs = [x for x in cs if any(abs(v) >= .5 for v in (*x[1].values(), *x[2]))]
            if not cs:
                continue
            t, y = suma([x[1] for x in cs]), sumy([x[2] for x in cs])
            tot.append(t)
            toty.append(y)
            fila(f"{dnom(d)} ({d})", t, y, False, t="dep", n=1)
            for c, t, y in cs:
                fila(f"{c} {cx.cnom(d, c)}", t, y, True, n=2, t="sub")
                dif = self.mayor.diferencia(d, c, t["P"], t["A"])
                for baja, nom, p, q, txt in [*self.mayor.abrir(d, c), *([dif] if dif else [])]:
                    H.fila([nom, p, q, *[None] * 6, None if baja else q - p, None, *txt], t="n" if baja else "det", n=3 + baja)
        if tot:
            fila("TOTAL", suma(tot), sumy(toty), False, t="tot")
        else:
            H.vacia = "No hay gasto de este tipo en el mes."
        return H

    # -- por puesto -----------------------------------------------------------
    def _plan(self, col):
        """Plazas y costo del mes de cada puesto en esa versión, por código y por nombre.

        El checkbook puede usar el código de Integrity (`501`) o el propio
        (`0112-01`). Cuando no coincide el código, se aparea por el nombre.
        """
        m, fuera = self.cx.i.mes - 1, {}
        for p in self.cx.i.plazas.get(col) or []:
            k = (str(p["dept"]), str(p["codigo"]))
            z = fuera.setdefault(k, dict(plazas=0.0, costo=0.0, nombre=p["puesto"], depto=p["depto"]))
            z["plazas"] += p["fte"][m]
            z["costo"] += p["costo"][m]
        return fuera

    def por_puesto(self):
        """Departamento → subdepartamento → puesto → cuenta GL → detalle.

        Owner, 2026-12-17: «este tab habla de posiciones… debería ser puesto, más abajo
        detalle por GL y más abajo detalle». El puesto va resaltado para que siga
        mandando cuando se abre, y la cuenta pone su monto en la columna que le toca.

        El orden es el de Reports → Payroll by position code, que mandó de modelo: código
        con su subdepartamento, plazas, los meses uno al lado del otro, y al final en qué
        se va. Los meses anteriores son la única vara de cada puesto mientras el
        presupuesto no traiga su costo. El subdepartamento (Front Desk, Housekeeping,
        Kitchen…) es el renglón de Reports → Payroll by department.
        """
        cx = self.cx
        meses = sorted({*cx.meses, cx.ant, cx.am})
        n = len(meses)
        H = Hoja("puesto", "Payroll por puesto", GRUPO, "Qué costó cada puesto, según el mayor. USD. Adentro de cada puesto, sus cuentas GL; adentro de cada cuenta, el detalle.",
                 [("Puesto", "t", 42), ("Código", "t", 11), ("Subdepartamento", "t", 20), ("Plazas Budget", "n1", 10),
                  *((f"Total {cx.ab(m)}", "usd") for m in meses), (f"{cx.tA} − {cx.tP}", "var"), ("Forecast", "usd"), ("Budget", "usd"),
                  ("Var vs Budget", "var"), ("%", "varp", 9), ("Var vs Forecast", "var"), ("%", "varp", 9),
                  ("Salario bruto", "usd"), ("Horas extra", "usd"), ("Comisiones", "usd"), ("Cargas y provisiones", "usd"), ("Cafetería", "usd"), ("Otros", "usd"), *COLS_MOV])
        H.niveles = ["Departamento", "Subdepartamento", "Puesto", "Cuenta GL", "Detalle", "Línea del asiento"]
        B = {"6000": 0, "6001": 1, "6010": 2, "6020": 3, "6021": 3, "6022": 3, "6023": 3, "6025": 4}
        G = collections.defaultdict(lambda: [0.0] * (n + 6))      # los meses y, del actual, en qué se fue
        lineas = collections.defaultdict(lambda: collections.defaultdict(list))
        for j, mes in enumerate(meses):
            for l in cx.i.mayor.get(mes) or []:
                if l.cl == "6":
                    v = G[(l.de[0], l.di, l.s3)]
                    v[j] += l.usd
                    if mes == cx.am:
                        v[n + B.get(l.a, 5)] += l.usd
                    lineas[(l.de[0], l.di, l.s3)][l.a].append(l)
        plan = {x: self._plan(x) for x in "FB"}
        con_costo = {x: any(abs(z["costo"]) >= .5 for z in plan[x].values()) for x in "FB"}
        # Cada puesto del plan se lleva a su fila del mayor; el que no tiene, abre la suya.
        de = collections.defaultdict(lambda: dict(F=0.0, B=0.0, plazas=0.0))
        nombre = {}
        for x in "FB":
            for (di, cod), z in plan[x].items():
                k = next((k for k in G if k[1] == di and k[2] == cod), None) \
                    or next((k for k in G if k[1] == di and norm(cx.pos(k[2])) == norm(z["nombre"])), None) \
                    or (eq(z["depto"], "6000")[0], di, cod)
                if not (z["plazas"] or z["costo"]):
                    continue
                if k not in G:
                    G[k] = [0.0] * (n + 6)
                    nombre[k] = z["nombre"].capitalize()
                de[k][x] += z["costo"]
                if x == "B":
                    de[k]["plazas"] += z["plazas"]
        hay = {x: abs(cx.suma(x, "6")) >= .5 for x in "FB"}

        def fila(cab, v, f, b, cf, cb, plazas, **k):
            H.fila([*cab, plazas or None, *v[:n], v[n - 1] - v[n - 2], *self._vars(v[n - 1], f, b, cf, cb)[1:], *v[n:]], **k)
        S, SF, SB, SP = [0.0] * (n + 6), 0.0, 0.0, 0.0
        ds = {k[0] for k in G}
        for d in [x for x in cx.deptos("6")] + sorted(ds - set(cx.deptos("6"))):
            X = sorted(((k, v) for k, v in G.items() if k[0] == d), key=lambda x: (x[0][1], -x[1][n - 1], x[0][2]))
            f, b = (cx.suma(x, "6", d) for x in "FB")
            if not X and abs(f) < .5 and abs(b) < .5:
                continue
            s = [sum(v[j] for _, v in X) for j in range(n + 6)]
            pl = sum(de[k]["plazas"] for k, _ in X if k in de)
            S, SF, SB, SP = [a + c for a, c in zip(S, s)], SF + f, SB + b, SP + pl
            fila([f"{dnom(d)} ({d})", None, None], s, f, b, hay["F"], hay["B"], pl, t="dep", n=1)
            sub = None
            for k, v in X:
                if k[1] != sub:          # X viene ordenado por subdepartamento
                    sub = k[1]
                    de_el = [(kk, vv) for kk, vv in X if kk[1] == sub]
                    f, b, pl = (sum(de[kk][x] for kk, _ in de_el if kk in de) for x in ("F", "B", "plazas"))
                    nom = SUBDEPTO.get(sub) or dnom(sub)
                    fila([nom, sub, nom], [sum(vv[j] for _, vv in de_el) for j in range(n + 6)], f, b, con_costo["F"], con_costo["B"], pl, t="sub", n=2)
                z = de[k] if k in de else dict(F=0.0, B=0.0, plazas=0.0)
                fila([nombre.get(k) or cx.pos(k[2]), k[2] if k[2].startswith(k[1]) else f"{k[1]}-{k[2]}".strip("-"), SUBDEPTO.get(k[1], k[1])], v, z["F"], z["B"], con_costo["F"], con_costo["B"], z["plazas"], t="sub", n=3)
                for c, ls in sorted(lineas[k].items()):
                    w = [sum(l.usd for l in ls if l.m == mes) for mes in meses]
                    if not any(abs(x) >= .5 for x in w):
                        continue
                    H.fila([f"{c} {cx.cnom('', c)}", None, None, None, *w, w[-1] - w[-2], *[None] * 6, *[w[-1] if j == B.get(c, 5) else None for j in range(6)]], t="det", n=4)
                    for baja, nom, p, q, txt in self.mayor.movimientos([l for l in ls if l.m in (cx.am, cx.ant)]):
                        # «ORDINARIO» se repite por quincena: con la fecha se sabe cuál es cuál.
                        H.fila([nom if baja or not txt[1] else f"{nom} · {txt[1]}", *[None] * (n + 1), p, q, *[None] * 13, *txt], n=5 + baja)
        fila(["TOTAL", None, None], S, SF, SB, hay["F"], hay["B"], SP, t="tot")
        faltan = [cx.i.version.get(x) or t for x, t in (("F", "Forecast"), ("B", "Budget")) if hay[x] and not con_costo[x]]
        if faltan:
            H.nota(f"{' y '.join(faltan)} {'no traen' if len(faltan) > 1 else 'no trae'} costo por puesto, sólo por departamento: el dinero se compara en el renglón del departamento.")
        return H

    def hojas(self) -> list[Hoja]:
        return [self.por_departamento("planilla", "Payroll por departamento", "PAYROLL", "6", "Puesto"), self.por_puesto(),
                self.por_departamento("opex", "Opex por departamento", "OPERATING_EXPENSES", "7", "Detalle"),
                self.por_departamento("costo", "Cost por departamento", "COST_OF_SALES", "5", "Detalle")]
