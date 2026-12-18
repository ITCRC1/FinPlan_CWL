# -*- coding: utf-8 -*-
"""Actual vs Forecast por departamento: dónde varió el mes contra lo que se proyectó.

Owner, 2026-12-18: *«un ejercicio que yo hago es validar cómo estuvo el actual versus
el forecast para ver qué cosas debo mover a diciembre… por departamento, que desglose
ingreso, costo, planilla y opex y la varianza versus el forecast… ver rápido dónde
varió y si hubo ahorro o exceso; darle click a cada opex o costo y ver por GL qué
cuenta ahorró o sobregastó… en orden de importancia según USALI»*.

Arriba, un renglón por departamento con la variación de cada parte; abajo, cada
departamento abierto a sus cuentas, la que más varió primero, y cada cuenta al mayor.
"""
from __future__ import annotations

from app.revision_mes.base import Contexto, Hoja, div
from app.revision_mes.mayor import COLS_MOV, Mayor
from app.revision_mes.profit import _nombre

#: `clase, nombre`, en el orden del P&L.
PARTES = [("4", "Ingreso"), ("5", "Costo"), ("6", "Planilla"), ("7", "Opex"), ("R", "Reparto")]
_GASTO = {3: "var", 4: "varp"}          # en un gasto, de más es malo
_N = 11                                  # columnas entre el nombre y el mayor


def _resultado(dif: float, gasto: bool) -> str:
    """Las palabras que colorea la pantalla: «OK…» verde, «SE PASÓ» / «NO LLEGÓ» rojo."""
    if abs(dif) < .5:
        return "OK · igual"
    if gasto:
        return "SE PASÓ · exceso" if dif > 0 else "OK · ahorro"
    return "OK · mejor" if dif > 0 else "NO LLEGÓ"


class VsForecast:
    def __init__(self, cx: Contexto, mayor: Mayor):
        self.cx, self.mayor = cx, mayor
        self.gop: dict[str, float] = {}

    def hoja(self) -> Hoja:
        cx = self.cx
        fc = cx.i.version.get("F") or "Forecast"
        H = Hoja("pl-vs-forecast", "Actual vs Forecast", "Estados financieros",
                 f"{cx.nom_mes} contra lo que proyectó {fc}, departamento por departamento en el orden USALI. "
                 f"Arriba, cuánto varió cada parte; abajo, cada parte abre sus cuentas GL —la que más varió primero— y cada cuenta baja al asiento. "
                 f"Var = real − forecast: en un gasto, positivo es exceso; en ingreso o profit, es mejor. USD.",
                 [("Departamento / cuenta", "t", 50), (f"{cx.ver_mes('A')} {cx.tA}", "usd", 14), (fc, "usd", 14),
                  ("Var vs Forecast", "fav"), ("%", "favp", 9), ("Resultado", "est", 18),
                  ("Var ingreso", "fav"), ("Var costo", "var"), ("Var planilla", "var"), ("Var opex", "var"),
                  ("Var reparto", "var"), ("Pasar al forecast", "pase", 24), *COLS_MOV])
        H.niveles = ["Departamento", "Parte", "Cuenta GL", "Detalle o transaction code", "Factura y asiento", "Artículo"]
        if not cx.fuente.get("F"):
            H.vacia = "No hay Forecast para comparar: elegí uno arriba."
            return H

        vivo = lambda t: any(abs(t[x]) >= .5 for x in "AF")   # noqa: E731
        cero = dict.fromkeys("AF", 0.0)
        # {departamento: {clase: {A, F}}}, con el ingreso en positivo.
        de: dict[str, dict[str, dict[str, float]]] = {}
        for (d, cl, _), t in cx.agg.items():
            if cl in "4567R":
                z = de.setdefault(d, {}).setdefault(cl, dict(cero))
                for x in "AF":
                    z[x] += -t[x] if cl == "4" else t[x]
        orden = [d for d in cx.deptos("4567R") if d in de and any(vivo(t) for t in de[d].values())]
        if not orden:
            H.vacia = "El mes no tiene ingresos ni gastos."
            return H

        parte = lambda d, cl: de[d].get(cl, cero)   # noqa: E731
        gasto = lambda d: {x: sum(parte(d, cl)[x] for cl in "567R") for x in "AF"}   # noqa: E731
        vende = lambda d: vivo(parte(d, "4"))   # noqa: E731

        def fila(nombre, v, es_gasto, partes=None, /, **k):
            t = v
            dif = t["A"] - t["F"]
            difs = [parte_[0]["A"] - parte_[0]["F"] if vivo(parte_[0]) else None for parte_ in (partes or [])]
            return H.fila([nombre, t["A"], t["F"], dif, div(dif, abs(t["F"])), _resultado(dif, es_gasto), *difs],
                          f=dict(_GASTO) if es_gasto else None, **k)

        def resumen(d):
            """Un departamento en un renglón: su profit si vende, su gasto si no."""
            g = gasto(d)
            ps = [(parte(d, cl),) for cl, _ in PARTES]
            if vende(d):
                i = parte(d, "4")
                fila(_nombre(d), {x: i[x] - g[x] for x in "AF"}, False, ps, n=1, k=d)
            else:
                fila(_nombre(d), g, True, ps, n=1, k=d)

        H.sec("DÓNDE VARIÓ: UN RENGLÓN POR DEPARTAMENTO")
        venden = [d for d in orden if vende(d)]
        otros = [d for d in orden if d not in venden]
        for d in venden:
            resumen(d)
        prof = {x: sum(parte(d, "4")[x] - gasto(d)[x] for d in venden) for x in "AF"}
        fila("Profit de los departamentos", prof, False, t="tot")
        for d in otros:
            resumen(d)
        gen = {x: sum(gasto(d)[x] for d in otros) for x in "AF"}
        fila("Gastos generales", gen, True, t="sub")
        self.gop = {x: prof[x] - gen[x] for x in "AF"}
        fila("GOP", self.gop, False, t="tot")

        for d in orden:
            H.sec(_nombre(d).upper())
            for cl, nom in PARTES:
                t = parte(d, cl)
                if not vivo(t):
                    continue
                es_gasto = cl != "4"
                fila(nom, t, es_gasto, t="sub", n=1)
                sg = -1 if cl == "4" else 1
                cuentas = [(c, {x: sg * t_[x] for x in "PAF"}) for (dd, k, c), t_ in cx.agg.items() if dd == d and k == cl]
                cuentas = [(c, t_) for c, t_ in cuentas if vivo(t_)]
                for c, t_ in sorted(cuentas, key=lambda z: -abs(z[1]["A"] - z[1]["F"])):
                    r = fila(f"{c} {cx.cnom(d, c)}", t_, es_gasto, n=2)
                    # El recuadro para correr la diferencia al mes que sigue. `sug`:
                    # lo que no se gastó (o no entró) y quedaría para después.
                    if cl in "4567":
                        r["p"] = dict(d=d, c=c, nom=cx.cnom(d, c), sug=round(t_["F"] - t_["A"], 2))
                    dif = self.mayor.diferencia(d, c, t_["P"], t_["A"], sg)
                    for baja, nom_, _p, q, txt in [*self.mayor.abrir(d, c, sg), *([dif] if dif else [])]:
                        H.fila([nom_, q, *[None] * (_N - 1), *txt], t="n" if baja else "det", n=3 + baja)
            if vende(d):
                g, i = gasto(d), parte(d, "4")
                fila("PROFIT", {x: i[x] - g[x] for x in "AF"}, False, t="tot")
            else:
                fila("Total gasto", gasto(d), True, t="tot")
        H.nota("Cada cuenta va en el departamento de su código, igual que en Profit por departamento; el GOP es el mismo del P&L.")
        return H

    def controles(self) -> list[tuple]:
        """Los departamentos tienen que llegar al GOP del P&L, en el real y en el forecast."""
        cx = self.cx
        return [(f"Actual vs Forecast, {t}: llega al GOP", self.gop[x], -cx.suma(x, "4567R"), "Ningún departamento puede quedar afuera.")
                for x, t in (("A", cx.tA), ("F", "Forecast")) if self.gop and cx.fuente.get(x)]
