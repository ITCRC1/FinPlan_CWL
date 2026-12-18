# -*- coding: utf-8 -*-
"""Profit por departamento: qué deja cada uno después de su costo, su planilla y su opex.

Owner, 2026-12-17: *«meté en el tab de P&L como sub-tab profit por departamento, poniendo
revenue, cost, payroll y opex y total, y % entre total cost e ingreso, e incremento versus
Forecast y Budget, y % versus ingreso»*.

Arriba, un renglón por departamento hasta llegar al GOP; abajo, cada uno con su cuenta
completa. El % es siempre contra el ingreso: el propio si el departamento vende, y el
del hotel si no (Administración, Mantenimiento…), porque el suyo es cero.
"""
from __future__ import annotations

import re

from app.revision_mes.base import Contexto, Hoja, div, dnom
from app.revision_mes.mayor import COLS_MOV, Mayor

#: `clase, nombre`. El orden en que lo pidió el owner.
GASTO = [("5", "Cost"), ("6", "Payroll"), ("7", "Opex"), ("R", "Reparto a otros departamentos")]
_GASTO_F = {5: "var", 6: "varp", 7: "var", 8: "varp"}      # la columna es de ingreso; en un gasto, de más es malo


def _nombre(d: str) -> str:
    """«Rooms (0110)», como en los reportes del menú."""
    return re.sub(r" \(.*\)$", "", dnom(d)) + f" ({d})"


class Profit:
    def __init__(self, cx: Contexto, mayor: Mayor):
        self.cx, self.mayor = cx, mayor
        self.gop: dict[str, float] = {}

    def hoja(self) -> Hoja:
        cx = self.cx
        hay = {x: x in "PA" or bool(cx.fuente.get(x)) for x in "PAFB"}
        H = Hoja("pl-profit", "Profit por departamento", "Estados financieros",
                 "Revenue menos cost, payroll y opex de cada departamento. USD. El % es contra el ingreso del departamento; si no vende, contra el del hotel.",
                 [("Departamento", "t", 46), (f"{cx.ver_mes('P')} {cx.tP}", "usd", 14), (f"{cx.ver_mes('A')} {cx.tA}", "usd", 14), (cx.i.version.get("F") or "Forecast", "usd", 14), (cx.i.version.get("B") or "Budget", "usd", 14),
                  ("Var vs Budget", "fav"), ("%", "favp", 9), ("Var vs Forecast", "fav"), ("%", "favp", 9),
                  (f"% ingreso {cx.tA}", "pct", 10), ("% ingreso Forecast", "pct", 10), ("% ingreso Budget", "pct", 10), *COLS_MOV])
        H.niveles = ["Resumen", "Cuenta GL", "Detalle o transaction code", "Factura y asiento", "Artículo"]
        suma = lambda ts: {x: sum(t[x] for t in ts) for x in "PAFB"}   # noqa: E731
        menos = lambda a, b: {x: a[x] - b[x] for x in "PAFB"}   # noqa: E731
        vivo = lambda t: any(abs(v) >= .5 for v in t.values())   # noqa: E731

        def fila(nombre, t, ingreso, gasto=False, /, **k):
            var = [y for x in "BF" for y in ((t["A"] - t[x], div(t["A"] - t[x], abs(t[x]))) if hay[x] else (None, None))]
            parte = [div(t[x], ingreso[x]) if hay[x] and abs(ingreso[x]) >= .5 else None for x in "AFB"]
            H.fila([nombre, t["P"], t["A"], *(t[x] if hay[x] else None for x in "FB"), *var, *parte], f=dict(_GASTO_F) if gasto else None, **k)

        def cuentas(d, cl, sg, ingreso):
            for c, t in sorted((c, t) for (dd, k, c), t in cx.agg.items() if dd == d and k == cl):
                t = {x: sg * t[x] for x in "PAFB"}
                if not vivo(t):
                    continue
                fila(f"{c} {cx.cnom(d, c)}", t, ingreso, sg > 0, n=2)
                dif = self.mayor.diferencia(d, c, t["P"], t["A"], sg)
                for baja, nom, p, q, txt in [*self.mayor.abrir(d, c, sg), *([dif] if dif else [])]:
                    H.fila([nom, p, q, *[None] * 9, *txt], t="n" if baja else "det", n=3 + baja)

        de = {}                          # {departamento: {clase: {P, A, F, B}}}, con el ingreso en positivo
        for (d, cl, _), t in cx.agg.items():
            if cl in "4567R":
                z = de.setdefault(d, {}).setdefault(cl, dict.fromkeys("PAFB", 0.0))
                for x in "PAFB":
                    z[x] += -t[x] if cl == "4" else t[x]
        cero = dict.fromkeys("PAFB", 0.0)
        ing = {d: z.get("4", cero) for d, z in de.items()}
        gas = {d: suma([z[cl] for cl, _ in GASTO if cl in z]) for d, z in de.items()}
        orden = [d for d in cx.deptos("4567R") if d in de]
        venden = [d for d in orden if vivo(ing[d])]
        reparten = [d for d in orden if d not in venden and vivo(de[d].get("R", cero))]
        otros = [d for d in orden if d not in venden and d not in reparten]
        hotel = suma(ing.values())
        if not orden:
            H.vacia = "El mes no tiene ingresos ni gastos."
            return H

        H.sec("PROFIT DE CADA DEPARTAMENTO")
        for d in venden:
            fila(_nombre(d), menos(ing[d], gas[d]), ing[d], n=1)
        deptos = menos(suma([ing[d] for d in venden]), suma([gas[d] for d in venden]))
        fila("Profit de los departamentos", deptos, hotel, t="tot")
        for d in otros:
            fila(_nombre(d), gas[d], hotel, True, n=1)
        resto = suma([gas[d] for d in reparten])
        if vivo(resto):                  # en cero no se dibuja: se repartió completo
            fila("Cafetería y Lavandería sin repartir", resto, hotel, True, n=1)
        generales = suma([gas[d] for d in [*otros, *reparten]])
        fila("Gastos generales", generales, hotel, True, t="sub")
        self.gop = menos(deptos, generales)
        fila("GOP", self.gop, hotel, t="tot")

        for d in [*venden, *otros]:
            vende = d in venden
            base = ing[d] if vende else hotel
            H.sec(_nombre(d).upper())
            if vende:
                fila("Revenue", ing[d], base, t="sub", n=1)
                cuentas(d, "4", -1, base)
            for cl, nom in GASTO:
                t = de[d].get(cl, cero)
                if vivo(t):
                    fila(nom, t, base, True, n=1)
                    cuentas(d, cl, 1, base)
            if vivo(gas[d]):
                fila("Total cost", gas[d], base, True, t="sub")
            if vende:
                fila("PROFIT", menos(ing[d], gas[d]), base, t="tot")
        H.nota("Cada cuenta va en el departamento de su código. El P&L del mes puede ubicar alguna en la línea de otro; el GOP es el mismo.")
        return H

    def controles(self) -> list[tuple]:
        """`(qué, un lado, otro lado, nota)`: los departamentos tienen que sumar el GOP del P&L."""
        cx = self.cx
        return [(f"Profit por departamento, {t}: llega al GOP", self.gop[x], -cx.suma(x, "4567R"), "Ningún departamento puede quedar afuera.")
                for x, t in (("A", cx.tA), ("P", cx.tP)) if self.gop and cx.fuente.get(x)]
