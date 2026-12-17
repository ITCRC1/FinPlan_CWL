# -*- coding: utf-8 -*-
"""Cafetería y Lavandería: que el reparto cierre en cero, una hoja para cada una.

Owner, 2026-12-17: *«agregá tabs para validar que los allocations están bien: Cafetería
empleado… ingreso, costo, payroll y opex, esto debe dar cero. Lavandería debe ser lo
mismo. Los ocupo como tabs cada uno para validar»* · *«y abajo cómo se repartió entre
los departamentos, versus Forecast y Budget»*.

Son dos preguntas distintas, y la segunda falla sola sin que la primera se entere:

1. **¿Queda en cero?** Lo que repartió (4999) contra lo que gastó.
2. **¿Llegó completo?** Lo que repartió contra lo que se les cargó a los departamentos.
   Si una parte no se le carga a nadie, el departamento da cero igual y lo que
   queda mal es el GOP.
"""
from __future__ import annotations

import collections

from app.revision_mes.base import Contexto, Hoja, div, dnom
from app.revision_mes.estados import Estados
from app.revision_mes.mayor import COLS_MOV, Mayor

GRUPO = "Repartos"
#: Hasta cuánto es redondeo.
TOLERANCIA = 1.0
#: `clave, título, departamento que reparte, dónde lo recibe cada quien, con qué base`.
#: Lo recibido se reconoce por la cuenta, salvo el servicio a huéspedes, que va
#: como costo del departamento 0162 (ver `engine/allocation_calculator.py`).
REPARTOS = [
    ("cafeteria", "Cafetería empleados", "0220", lambda d, c: c == "6025", "según el personal de cada uno"),
    ("lavanderia", "Lavandería", "0161", lambda d, c: c in ("7310", "7685") or (d == "0162" and c[:1] == "5"), "según los kilos lavados"),
]
BLOQUES = [("R", "Ingreso: lo que reparte (cuenta 4999)", -1), ("4", "Otros ingresos", -1), ("5", "Costo de ventas", 1), ("6", "Payroll", 1), ("7", "Opex", 1)]


class Repartos:
    def __init__(self, cx: Contexto, estados: Estados, mayor: Mayor):
        self.cx, self.E, self.mayor = cx, estados, mayor
        self.hay = {x: x in "PA" or bool(cx.fuente.get(x)) for x in "PAFB"}
        #: Cómo cerró cada uno: `{clave: {"neto": {...}, "llego": {...}}}`, por versión.
        self.cierre: dict[str, dict] = {}

    def _estado(self, dif, sin=()) -> str:
        nom = {"P": self.cx.tP, "A": self.cx.tA, "F": "Forecast", "B": "Budget"}
        mal = [nom[x] for x in "APFB" if self.hay[x] and x not in sin and abs(dif[x]) > TOLERANCIA]
        return "VER " + ", ".join(mal) if mal else "OK"

    def _hoja(self, clave, titulo, de, recibe, base) -> Hoja:
        cx, hay = self.cx, self.hay
        H = Hoja(clave, titulo, GRUPO,
                 f"Tiene que quedar en cero: todo lo que gasta se reparte a los departamentos, {base}. USD. Abajo, cuánto le tocó a cada uno.",
                 [("", "t", 60), (f"{cx.ver_mes('P')} {cx.tP}", "usd", 14), (f"{cx.ver_mes('A')} {cx.tA}", "usd", 14), ("Forecast", "usd"), ("Budget", "usd"),
                  ("Var vs Budget", "var"), ("%", "varp", 9), ("Var vs Forecast", "var"), ("%", "varp", 9),
                  (f"Parte {cx.tA}", "pct", 9), ("Parte Forecast", "pct", 10), ("Parte Budget", "pct", 9), ("Estado", "est", 24), *COLS_MOV])
        H.niveles = ["Resumen", "Cuenta GL", "Detalle", "Factura y asiento", "Artículo"]
        suma = lambda ts: {x: sum(t[x] for t in ts) for x in "PAFB"}   # noqa: E731
        vivo = lambda t: any(abs(v) >= .5 for v in t.values())   # noqa: E731

        def fila(nombre, t, /, total=None, estado=None, variacion=True, **k):
            ver = lambda x: t[x] if hay[x] else None   # noqa: E731
            var = [y for x in "BF" for y in ((t["A"] - t[x], div(t["A"] - t[x], abs(t[x]))) if hay[x] and variacion else (None, None))]
            parte = [div(t[x], total[x]) if total and hay[x] else None for x in "AFB"]
            H.fila([nombre, t["P"], t["A"], ver("F"), ver("B"), *var, *parte, estado], **k)

        def cuenta(nombre, d, c, t, sg):
            fila(nombre, t, n=2, f={5: "usd", 6: "pct", 7: "usd", 8: "pct"} if sg < 0 else None)
            dif = self.mayor.diferencia(d, c, t["P"], t["A"], sg)
            for baja, nom, p, q, txt in [*self.mayor.abrir(d, c, sg), *([dif] if dif else [])]:
                H.fila([nom, p, q, *[None] * 10, *txt], t="n" if baja else "det", n=3 + baja)

        def cierre(nombre, dif, sin=()):
            """El renglón que tiene que decir 0. Los centavos de redondeo se muestran como cero."""
            t = {x: 0.0 if abs(v) < .5 else v for x, v in dif.items()}
            fila(nombre, t, estado=self._estado(dif, sin), variacion=False, t="tot", f={j: "cero" for j in range(1, 5)})

        mias = {k: t for k, t in cx.agg.items() if k[0] == de}
        recibido = {k: t for k, t in cx.agg.items() if k[1] in "567" and recibe(k[0], k[2]) and vivo(t)}
        if not any(vivo(t) for t in mias.values()):
            H.vacia = f"{titulo} no tiene movimientos en este mes."
            return H

        H.sec("1. ¿QUEDA EN CERO?")
        bloque = {}
        for cl, nom, sg in BLOQUES:
            cs = {c: {x: sg * v for x, v in t.items() if x in "PAFB"} for (d, k, c), t in mias.items() if k == cl}
            bloque[cl] = suma(cs.values())
            if cl == "4" and not vivo(bloque[cl]):
                continue
            fila(nom, bloque[cl], t="sub", n=1, f={5: "usd", 6: "pct", 7: "usd", 8: "pct"} if sg < 0 else None)
            for c, t in sorted(cs.items()):
                if vivo(t):
                    cuenta(f"{c} {cx.cnom(de, c)}", de, c, t, sg)
        reparte, gasto = bloque["R"], suma([bloque[x] for x in "567"])
        neto = {x: reparte[x] + bloque["4"][x] - gasto[x] for x in "PAFB"}
        fila("Total gasto", gasto, t="sub")
        cierre("QUEDA: ingreso menos gasto (debe dar 0)", neto)

        H.sec("2. ¿CÓMO SE REPARTIÓ ENTRE LOS DEPARTAMENTOS?")
        por = collections.defaultdict(dict)
        for (d, _, c), t in recibido.items():
            por[d][c] = {x: t[x] for x in "PAFB"}
        total = suma([t for cs in por.values() for t in cs.values()])
        orden = cx.deptos("567")
        for d in sorted(por, key=lambda d: orden.index(d) if d in orden else 99):
            fila("Servicio a huéspedes (Laundry)" if d == "0162" else dnom(d), suma(por[d].values()), total, n=1)
            for c, t in sorted(por[d].items()):
                cuenta(f"{c} {cx.cnom(d, c)}", d, c, t, 1)
        fila("Total cargado a los departamentos", total, total, t="sub")
        falta = {x: reparte[x] - total[x] for x in "PAFB"}
        # Los Actual viejos se cargaron sin el gasto de estos departamentos: ahí no hay qué comparar.
        sin = [x for x in "APFB" if hay[x] and abs(reparte[x]) < .5 and abs(gasto[x]) < .5 and abs(total[x]) >= .5]
        cierre("DIFERENCIA: lo repartido menos lo cargado (debe dar 0)", falta, sin)
        self.cierre[clave] = dict(titulo=titulo, neto=neto, llego=falta, gasto=gasto, reparte=reparte, cargado=total, sin=sin)

        nom = {"A": cx.tA, "P": cx.tP, "F": "Forecast", "B": "Budget"}
        if sin:
            H.nota(f"En {', '.join(nom[x] for x in sin)} FinPlan no tiene el gasto de {titulo}, sólo lo que se cargó a los departamentos: ahí no se puede validar.")
        for signo, txt in ((1, "una parte de lo repartido no aparece cargada a ningún departamento: el gasto del hotel queda más bajo por esa diferencia."),
                           (-1, "los departamentos tienen en estas cuentas más de lo que se repartió: hay un cargo que no viene del reparto.")):
            mal = [nom[x] for x in "APFB" if hay[x] and x not in sin and signo * falta[x] > TOLERANCIA]
            if mal:
                H.nota(f"En {', '.join(mal)}: {txt}")
        if clave == "lavanderia":
            v = -cx.suma("A", "4", "0162")
            if abs(v) >= .5:
                H.nota(f"Lo que pagan los huéspedes por lavandería (${v:,.0f} en {cx.nom_mes.lower()}) es ingreso del hotel y va en Laundry: no entra en este reparto.")
        return H

    def hojas(self) -> list[Hoja]:
        return [self._hoja(*x) for x in REPARTOS]

    def controles(self) -> list[tuple]:
        """`(qué, un lado, otro lado, nota)` del mes que se revisa y del mes pasado."""
        fuera = []
        for z in self.cierre.values():
            for x, t in (("A", self.cx.tA), ("P", self.cx.tP)):
                if self.cx.fuente.get(x) and x not in z["sin"]:
                    fuera.append((f"{z['titulo']} {t}: lo repartido contra su gasto", z["gasto"][x] + z["neto"][x], z["gasto"][x], "El departamento tiene que quedar en cero."))
                    fuera.append((f"{z['titulo']} {t}: lo repartido contra lo cargado a los departamentos", z["reparte"][x], z["cargado"][x], ""))
        return fuera

    def resumen(self) -> list[dict]:
        """Para la portada del Excel: cómo cerró cada reparto en el mes que se revisa."""
        fuera = []
        for k, z in self.cierre.items():
            neto, llego, sin = z["neto"]["A"], z["llego"]["A"], "A" in z["sin"]
            bien = not sin and abs(neto) <= TOLERANCIA and abs(llego) <= TOLERANCIA
            txt = ("No se puede validar: FinPlan no tiene el gasto de este departamento en el mes." if sin
                   else f"Bien: repartió ${z['reparte']['A']:,.0f}, queda en 0 y todo llegó a los departamentos." if bien
                   else "Revisar: " + " y ".join(x for x in (abs(neto) > TOLERANCIA and f"no queda en cero (${neto:,.0f})",
                                                    abs(llego) > TOLERANCIA and f"lo cargado a los departamentos no es lo que repartió (${llego:,.0f})") if x) + ".")
            otros = [n for x, n in (("F", "Forecast"), ("B", "Budget")) if self.hay[x] and x not in z["sin"] and max(abs(z["neto"][x]), abs(z["llego"][x])) > TOLERANCIA]
            fuera.append(dict(clave=k, titulo=z["titulo"], ok=bien, texto=txt + (f" En {' y '.join(otros)} no calza: ver la hoja." if otros else "")))
        return fuera
