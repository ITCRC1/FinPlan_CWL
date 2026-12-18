# -*- coding: utf-8 -*-
"""Los estados financieros del Cierre Mensual, dentro de la revisión.

Owner, 2026-12-16, con el libro `CWL_Cierre_Mensual`: *«meté los tabs financieros
acá, para tener todo y revisar en Pre-Cierre versus Forecast y Budget»*.

Son sus pestañas, en este orden: P&L del mes, P&L YTD, P&L Full Year (owner,
2026-12-18) y P&L mes a
mes. Cada renglón se abre a las cuentas que lo forman, que es lo que en el libro
hay que ir a buscar a otra pestaña.

Una sola cuenta, dos cortes: por **naturaleza** (ingreso, costo, planilla, opex,
reparto) y por **línea del P&L**. Los dos tienen que dar la misma utilidad, y el
control lo revisa.
"""
from __future__ import annotations

import collections

from app.revision_mes.base import MESES, Contexto, Hoja, div, dnom, eq
from app.revision_mes.mayor import COLS_MOV, Mayor

#: Sección del P&L (o dos, con `|`) → título. `=` es un subtotal corrido.
SECCION = [
    ("REVENUES", "INGRESOS"), ("COST OF SALES", "COSTO DE VENTAS"), ("OPERATING EXPENSES", "GASTOS DEPARTAMENTALES (planilla y opex)"),
    ("=UTILIDAD DEPARTAMENTAL", ""), ("OVERHEAD COST OF SALES|OVERHEAD EXPENSES", "GASTOS NO DISTRIBUIDOS (costo, planilla y opex)"),
    ("=GOP", ""), ("OWNER / NON-OP EXPENSES", "GASTOS DE LA PROPIEDAD"), ("=EBITDA ANTES DE CAPITAL", ""), ("CAPITAL", "CAPITAL"),
    ("=EBITDA DESPUÉS DE CAPITAL", ""), ("FINANCIAL EXPENSES", "GASTOS FINANCIEROS"), ("DEPRECIATION", "DEPRECIACIÓN"),
    ("=UTILIDAD ANTES DE IMPUESTO", ""), ("TAX / NET PROFIT", "IMPUESTO SOBRE LA RENTA"), ("=UTILIDAD NETA", "")]
NATURALEZA = [("REVENUE", "Ingreso"), ("COST_OF_SALES", "Costo de ventas"), ("PAYROLL", "Planilla"),
              ("OPERATING_EXPENSES", "Opex"), ("ALLOCATIONS", "Reparto de Cafetería y Lavandería"),
              ("=GOP", ""), ("BELOW_GOP", "Bajo el GOP (propiedad, capital, financieros, impuesto)"), ("=UTILIDAD NETA", "")]
GAN, GANP = "fav", "favp"         # de más es bueno
GAS, GASP = "var", "varp"         # de más es malo


class Estados:
    """`pl` son las cuentas por año/versión, con sus doce meses y el signo del mayor:

    `Y2` y `Y1` los dos años anteriores · `C` el año en curso: cerrado hasta el mes
    pasado y Pre-Cierre del mes · `F` Forecast · `B` Budget.
    """

    def __init__(self, cx: Contexto, mayor: Mayor):
        self.cx, self.m, self.mayor = cx, cx.i.mes, mayor
        self.pl = dict(cx.i.pl)
        self.hay = bool(self.pl.get("C")) and cx.fuente.get("A") == "gl"
        # El año completo de este año: lo real hasta el mes (`C`) más lo que el
        # Forecast proyecta de los meses que faltan. Owner, 2026-12-18: «Full year
        # solo se le suma forecast al YTD».
        m = self.m
        # Los meses que faltan salen del ★ Current («FCUR»), no del Forecast que se
        # eligió para comparar: «siempre current forecast es el que tiene el check».
        self.pl["CF"] = [*(self.pl.get("C") or []),
                         *({**x, "meses": [v if k + 1 > m else 0.0 for k, v in enumerate(x["meses"])]}
                           for x in (self.pl.get("FCUR") or self.pl.get("F") or []))]

    # -- sumar ----------------------------------------------------------------
    def _valores(self, columnas) -> list[tuple[dict, list[float]]]:
        """Una fila por cuenta con sus columnas. `columnas`: `[(versión, [meses])]`."""
        fuera = []
        for j, (v, meses) in enumerate(columnas):
            for x in self.pl.get(v) or []:
                s = sum(x["meses"][m - 1] for m in meses)
                if s:
                    fuera.append((x, j, float(s)))
        return fuera

    def _tabla(self, columnas, llave):
        """`{llave(fila): {"": totales, (depto, cuenta): totales}}`."""
        n = len(columnas)
        T = collections.defaultdict(lambda: collections.defaultdict(lambda: [0.0] * n))
        for x, j, v in self._valores(columnas):
            k = llave(x)
            T[k][""][j] += v
            T[k][eq(str(x["dept"]), str(x["cuenta"]))][j] += v
        return T

    @staticmethod
    def _seccion(x) -> str:
        return (x.get("seccion") or "").strip().upper()

    def neta(self, columnas) -> list[float]:
        """Utilidad neta de cada columna sumando TODAS las cuentas, tengan línea o no."""
        s = [0.0] * len(columnas)
        for x, j, v in self._valores(columnas):
            s[j] -= v
        return s

    # -- dibujar --------------------------------------------------------------
    def _bloques(self, H, columnas, fila, mayor=None):
        """Escribe los dos cortes. `fila(H, nombre, valores, ganancia, **k)` arma las columnas.

        `mayor`: en qué columna está el mes pasado; la siguiente es el mes. Con él,
        cada cuenta se abre hasta la factura.
        """
        cx, n = self.cx, len(columnas)
        vivo = lambda v: any(abs(x) >= .5 for x in v)   # noqa: E731

        def bajar(d, c, w, sg, nivel):
            """Lo que cuelga de una cuenta de un departamento: detalle, factura y artículo."""
            if mayor is None or not (abs(w[mayor]) >= .5 or abs(w[mayor + 1]) >= .5):
                return
            abajo = self.mayor.abrir(d, c, sg)
            dif = self.mayor.diferencia(d, c, w[mayor], w[mayor + 1], sg)
            for baja, nom, p, q, txt in [*abajo, *([dif] if dif else [])]:
                H.fila([nom, *[None] * mayor, p, q, *[None] * (len(H.cols) - len(COLS_MOV) - mayor - 3), *txt],
                       t="n" if baja else "det", n=nivel + baja, h=3 + baja)

        def cuentas(det, sg, nivel):
            for (d, c), v in sorted(((k, v) for k, v in det.items() if k), key=lambda y: (y[0][1], y[0][0])):
                w = [sg * x for x in v]
                if not vivo(w):
                    continue
                fila(H, f"{c} {cx.cnom(d, c)} · {dnom(d)}", w, sg < 0, n=nivel)
                bajar(d, c, w, sg, nivel + 1)

        def por_cuenta(det, sg):
            """La cuenta sumando todo el hotel, adentro sus departamentos, y de ahí a la factura.

            Con un solo departamento no hay qué sumar: va en el mismo renglón y la
            cuenta abre directo al detalle (owner, 2026-12-17: «¿por qué no seguir
            bajando hasta el último detalle?… para no ir a otra pantalla»).
            """
            C = collections.defaultdict(dict)
            for k, v in det.items():
                if k:
                    C[k[1]][k[0]] = v
            for c, ds in sorted(C.items()):
                w = [sg * sum(v[j] for v in ds.values()) for j in range(n)]
                vivos = [d for d in sorted(ds) if vivo(ds[d])]
                if not vivo(w) and not vivos:
                    continue
                nom = cx.cnom(max(ds, key=lambda d: (bool(cx.nom.get((d, c))), sum(map(abs, ds[d])))), c)
                if len(vivos) == 1:
                    fila(H, f"{c} {nom} · {dnom(vivos[0])}", w, sg < 0, n=2)
                    bajar(vivos[0], c, [sg * x for x in ds[vivos[0]]], sg, 3)
                    continue
                fila(H, f"{c} {nom}", w, sg < 0, n=2)
                for d in vivos:
                    v = [sg * x for x in ds[d]]
                    fila(H, dnom(d), v, sg < 0, n=3)
                    bajar(d, c, v, sg, 4)

        T = self._tabla(columnas, lambda x: x.get("categoria") or "")
        H.sec("RESUMEN POR NATURALEZA")
        ac = [0.0] * n
        for k, nom in NATURALEZA:
            if k[0] == "=":
                fila(H, k[1:], ac, True, t="tot")
                continue
            sg = -1 if k == "REVENUE" else 1
            v = [sg * x for x in T[k][""]] if k in T else [0.0] * n
            fila(H, nom, v, sg < 0, n=1, t="sub")
            por_cuenta(T.get(k, {}), sg)
            ac = [a - sg * x for a, x in zip(ac, v)]
        por_naturaleza = ac

        L = self._tabla(columnas, lambda x: (self._seccion(x), x.get("linea") or "", x.get("renglon") or ""))
        orden = cx.i.orden_lineas
        ac, vistas = [0.0] * n, set()
        for s, nom in SECCION:
            if s[0] == "=":
                fila(H, s[1:], ac, True, t="tot")
                continue
            sg = -1 if s == "REVENUES" else 1
            juntas = s.split("|")
            ls = sorted((k for k in L if k[0] in juntas), key=lambda k: (juntas.index(k[0]), orden.get(k[1], 10 ** 6), k[2]))
            vistas |= set(ls)
            if not any(vivo(L[k][""]) for k in ls):
                continue
            H.sec(nom)
            T_ = [0.0] * n
            for k in ls:
                v = [sg * x for x in L[k][""]]
                T_ = [a + b for a, b in zip(T_, v)]
                if vivo(v):
                    fila(H, k[2] or k[1], v, sg < 0, n=1)
                    cuentas(L[k], sg, 2)
            fila(H, "Total " + nom.split(" (")[0].lower(), T_, sg < 0, t="sub")
            ac = [a - sg * x for a, x in zip(ac, T_)]
        sueltas = [k for k in L if k not in vistas]
        resto = [sum(L[k][""][j] for k in sueltas) for j in range(n)]
        if any(abs(x) >= .5 for x in resto):
            H.sec("CUENTAS SIN LÍNEA EN EL P&L")
            fila(H, "No entran en la utilidad neta por línea", resto, False, n=1)
            for k in sueltas:
                cuentas(L[k], 1, 2)
        return por_naturaleza, ac, resto

    @staticmethod
    def _grupo(v, ganancia, hay) -> tuple[list, list]:
        """Las celdas y formatos de un bloque: … real · Forecast · Budget · variaciones.

        `real` en `None` = ese bloque no se puede armar: sale vacío y sin variación.
        """
        *antes, real, fc, bu = v
        a, b = (GAN, GANP) if ganancia else (GAS, GASP)
        cf, cb = hay if real is not None else (False, False)
        celdas = [*antes, real, fc if cf else None, bu if cb else None,
                  *((real - bu, div(real - bu, abs(bu))) if cb else (None, None)),
                  *((real - fc, div(real - fc, abs(fc))) if cf else (None, None))]
        return celdas, ["usd"] * (len(antes) + 3) + [a, b, a, b]

    def _comparado(self, H, nombre, v, ganancia, **k):
        """… mes o acumulado real · Forecast · Budget · variaciones."""
        celdas, fmts = self._grupo(v, ganancia, self._hay)
        H.fila([nombre, *celdas], f={i + 1: x for i, x in enumerate(fmts)}, **k)

    def con(self, v) -> bool:
        """¿Esa versión trae algo en los meses de la hoja? En cero no es un presupuesto
        de cero: es que no está, y contra un vacío todo parece desviación."""
        return self.tiene(v, self._ms)

    def tiene(self, v, meses) -> bool:
        return any(abs(x["meses"][m - 1]) > .004 for x in self.pl.get(v) or [] for m in meses)

    _VAR = [("Var vs Budget", "fav"), ("%", "favp", 9), ("Var vs Forecast", "fav"), ("%", "favp", 9)]
    _FALTA = "El mes no tiene Pre-Cierre ni Actual: sin él no hay estado de resultados. Subí el Pre-Cierre."
    _PIE = "Abrí un renglón para ver sus cuentas. Celda amarilla = se pasó; rojo = negativo."

    def h_mes(self):
        cx, m = self.cx, self.m
        a = cx.i.anio
        fu = cx.i.fuente_estados or {}
        # Si el mes ya se pasó a final, manda el Actual; si no, el Pre-Cierre.
        # Owner, 2026-12-18: «si tuviera actual para noviembre entonces se toma el
        # actual y no el precierre».
        ver = lambda col, k: "Actual" if fu.get(col) else cx.ver_mes(k)   # noqa: E731
        H = Hoja("pl-mes", "P&L del mes", "Estados financieros",
                 f"Sólo {cx.nom_mes.lower()}: {ver('C', 'A')} contra Forecast, Budget, el mes pasado y los dos años anteriores. "
                 f"Si el mes ya está en el Actual se toma el Actual; si no, el Pre-Cierre. USD. "
                 f"Cada línea baja a la cuenta, al detalle o transaction code, a la factura y a cada artículo. Celda amarilla = se pasó; rojo = negativo.",
                 [("Línea / cuenta", "t", 50), (f"{cx.tA} {a - 2}", "usd"), (f"{cx.tA} {a - 1}", "usd"),
                  (f"{ver('P', 'P')} {cx.tP}", "usd", 14), (f"{ver('C', 'A')} {cx.tA}", "usd", 14),
                  (cx.i.version.get("F") or "Forecast", "usd", 14), (cx.i.version.get("B") or "Budget", "usd", 14),
                  *self._VAR, *COLS_MOV])
        H.niveles = ["Línea", "Cuenta GL", "Detalle o transaction code", "Factura y asiento", "Artículo"]
        if not self.hay:
            H.vacia = self._FALTA
            return H
        self._ms = [m]
        self._hay = self.con("F"), self.con("B")
        # El mes pasado de enero es del año anterior.
        pas = ("P", [12 if m == 1 else m - 1])
        self._mes = self._bloques(H, [("Y2", [m]), ("Y1", [m]), pas, ("C", [m]), ("F", [m]), ("B", [m])], self._comparado, mayor=2)
        return H

    def h_anio(self):
        """El año completo en el formato del mes: dos años anteriores, este año, Forecast y Budget.

        Owner, 2026-12-18: «mete YTD por mes y Full Year… Full year solo se le suma
        forecast al YTD», y «agrega otros tabs para esto, para que no se vea
        saturado». Este año = el acumulado (`C`) más lo que el Forecast proyecta de
        los meses que faltan.
        """
        cx, m = self.cx, self.m
        a, todo, quedan = cx.i.anio, list(range(1, 13)), list(range(m + 1, 13))
        # Owner, 2026-12-18: «donde dice Año 2026 es Current Forecast y donde dice
        # Forecast año, es Forecast Noviembre» — el rótulo de la versión elegida.
        fc = cx.i.version.get("F") or "Forecast"
        bu = cx.i.version.get("B") or "Budget"
        cur = (cx.i.fuente_estados or {}).get("FCUR") or fc
        # Owner, 2026-12-18: «dejá visible la versión de forecast que se está comparando».
        tcur = "Current Forecast" + (f" · {cur.removeprefix('Forecast ')}" if (cx.i.fuente_estados or {}).get("FCUR") else "")
        H = Hoja("pl-anio", "P&L Full Year", "Estados financieros",
                 f"Enero a diciembre {a}. Current Forecast = enero a {cx.nom_mes.lower()} real (Actual, o Pre-Cierre si el mes no se pasó a final) "
                 f"más lo que {cur} (el ★ Current) proyecta de los meses que faltan. Contra {fc} y {bu} del año completo y los dos años anteriores. USD. {self._PIE}",
                 [("Línea / cuenta", "t", 50), (f"Año {a - 2}", "usd"), (f"Año {a - 1}", "usd"), (tcur, "usd", 14),
                  (fc, "usd", 14), (bu, "usd", 14), *self._VAR])
        if not self.hay:
            H.vacia = self._FALTA
            return H
        H.niveles = ["Línea", "Cuenta GL"]
        # Sin Forecast de los meses que faltan, «el año» sería un año a medias.
        if quedan and not self.tiene("FCUR" if self.pl.get("FCUR") else "F", quedan):
            H.vacia = f"{cur} no tiene los meses que siguen a {cx.nom_mes.lower()}: el Current Forecast no se puede armar."
            return H
        self._ms = todo
        self._hay = self.con("F"), self.con("B")
        self._anio = self._bloques(H, [(v, todo) for v in ("Y2", "Y1", "CF", "F", "B")], self._comparado)
        for x in cx.i.meses_sin_cierre:
            H.nota(f"{MESES[x]} no está cerrado en FinPlan ni en Pre-Cierre: el Current Forecast no lo incluye.")
        return H

    def h_acumulado(self):
        cx, m = self.cx, self.m
        a, ms = cx.i.anio, list(range(1, m + 1))
        H = Hoja("pl-ytd", "P&L YTD", "Estados financieros",
                 f"Enero a {cx.nom_mes.lower()}. {a} = meses cerrados en FinPlan más {cx.nom_mes.lower()} "
                 f"(Actual si ya se pasó a final; si no, Pre-Cierre). "
                 f"El Forecast trae lo real hasta el mes pasado y lo proyectado de {cx.nom_mes.lower()}. USD. {self._PIE}",
                 [("Línea / cuenta", "t", 50), (f"YTD {a - 2}", "usd"), (f"YTD {a - 1}", "usd"), (f"YTD {a}", "usd", 14),
                  (f"{cx.i.version.get('F') or 'Forecast'} YTD", "usd", 14), (f"{cx.i.version.get('B') or 'Budget'} YTD", "usd", 14),
                  *self._VAR])
        if not self.hay:
            H.vacia = self._FALTA
            return H
        H.niveles = ["Línea", "Cuenta GL"]
        self._ms = ms
        self._hay = self.con("F"), self.con("B")
        self._ytd = self._bloques(H, [(v, ms) for v in ("Y2", "Y1", "C", "F", "B")], self._comparado)
        for x in cx.i.meses_sin_cierre:
            H.nota(f"{MESES[x]} no está cerrado en FinPlan ni en Pre-Cierre: el acumulado de {a} no lo incluye.")
        return H

    def h_meses(self):
        cx, m = self.cx, self.m
        a = cx.i.anio
        # Sin Forecast los meses que faltan quedan vacíos: no se inventa un cierre de año.
        cols = [("C", [k]) if k <= m else ("F", [k]) for k in range(1, 13)]
        rot = [f"{cx.ab((a, k))}{'' if k < m else ' PC' if k == m and cx.ver_mes('A') == 'Pre-Cierre' else '' if k == m else ' F'}" for k in range(1, 13)]
        H = Hoja("pl-meses", "P&L mes a mes", "Estados financieros",
                 f"{a}: real hasta {cx.nom_mes.lower()} y de ahí en adelante el Forecast (PC = Pre-Cierre, F = Forecast). "
                 f"El total del año contra el Forecast y el Budget completos. USD. {self._PIE}",
                 [("Línea / cuenta", "t", 50), *((r, "usd", 11) for r in rot), ("Total año", "usd", 14),
                  (f"{cx.i.version.get('F') or 'Forecast'} año", "usd", 14),
                  (f"{cx.i.version.get('B') or 'Budget'} año", "usd", 14), *self._VAR])
        if not self.hay:
            H.vacia = self._FALTA
            return H
        H.niveles = ["Línea", "Cuenta GL"]
        self._ms = list(range(m + 1, 13))
        faltan = bool(self._ms) and not self.con("F")
        self._ms = todo = list(range(1, 13))
        # Sin los meses que faltan, el «total del año» sería un año a medias: no se compara.
        self._hay = (False, False) if faltan else (self.con("F"), self.con("B"))
        if faltan:
            H.nota(f"No hay Forecast de los meses que siguen: el total llega hasta {cx.nom_mes.lower()} y no se compara con el año completo.")

        def fila(H, nombre, v, ganancia, **k):
            w = [None if faltan and x >= m else z for x, z in enumerate(v[:12])]
            self._comparado(H, nombre, [*w, sum(v[:12]), *v[12:]], ganancia, **k)
        self._bloques(H, [*cols, ("F", todo), ("B", todo)], fila)
        return H

    def hojas(self) -> list[Hoja]:
        return [self.h_mes(), self.h_acumulado(), self.h_anio(), self.h_meses()]

    def controles(self) -> list[tuple]:
        """El P&L por línea y por naturaleza tienen que dar la misma utilidad neta."""
        if not self.hay:
            return []
        fuera = []
        for t, r, j in ((f"P&L de {self.cx.tA}", self._mes, 3), ("P&L YTD", self._ytd, 2)):
            fuera.append((f"{t}: utilidad por línea contra la suma de las cuentas", r[1][j] - r[2][j], r[0][j],
                          "La diferencia son cuentas sin categoría ni línea en el mapeo."))
        return fuera
