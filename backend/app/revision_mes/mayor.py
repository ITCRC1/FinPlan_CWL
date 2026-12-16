# -*- coding: utf-8 -*-
"""De la cuenta para abajo: lo que hay en el mayor, hasta la factura y el asiento.

Owner, 2026-12-16: *«acá ocupo máximo detalle, porque es revisión»* · *«P&L desde
full picture hasta llegar al GL account, e inclusive transaction code»*.

Una sola lectura para el P&L, los reportes y las hojas de costo: si cada hoja
agrupara por su lado, la misma factura saldría distinta según dónde se la mire.

El segundo nivel depende de la clase:

* **ingreso** → el código de transacción de Opera (`3400 - Corcovado Hike Tour`);
* **planilla** → el puesto;
* **costo, opex y propiedad** → el detalle de la cuenta (`7065-0120-801`).

Abajo de cada uno, los movimientos: proveedor, fecha, asiento y factura.
"""
from __future__ import annotations

import collections
import re

from app.revision_mes.base import SUBDEPTO, Contexto, norm

#: Las columnas de texto que acompañan a un movimiento.
COLS_MOV = [("Artículo o concepto", "t", 36), ("Fecha", "t", 11), ("Asiento", "t", 9), ("Factura", "t", 24),
            ("Descripción del asiento", "t", 46)]


def transaccion(l) -> tuple[str, str]:
    """`(código, nombre)` de una línea de ingreso.

    La interfaz lo escribió de dos formas: desde noviembre de 2026 va pegado al
    nombre (`3400 - Corcovado Hike Tour`); antes iba aparte, en la referencia
    (`TCode: 3400`). Lo que registra contabilidad a mano no tiene código.
    """
    m = re.match(r"(\d{3,5})\b[\s-]*(.*)", l.prov)
    if m and l.o == "CON":
        return m[1], m[2].strip() or l.prov
    m = re.match(r"(?i)TCode:\s*(\d+)", l.ref)
    return (m[1], l.prov) if m else ("", l.prov)


class Mayor:
    def __init__(self, cx: Contexto):
        self.cx = cx
        self.por = collections.defaultdict(list)
        for ls in (cx.O, cx.N):
            for l in ls:
                if l.cl in "45678":
                    self.por[l.de].append(l)

    def _grupos(self, ls, cl):
        G = collections.defaultdict(list)
        for l in ls:
            if cl == "4":
                c, n = transaccion(l)
                G[(c, norm(n))].append(l)
            else:
                G[l.k].append(l)
        return G

    def _nombre(self, k, X, cl) -> tuple[str, str]:
        """`(rótulo, aclaración)` de un grupo."""
        if cl == "4":
            c, n = transaccion(X[-1])
            return (f"{c} · {n}" if c else n or "Sin descripción"), ("Transaction code" if c else "Registro de contabilidad")
        if cl == "6":
            return self.cx.pos(X[0].s3), f"{SUBDEPTO.get(X[0].di, X[0].di)} · {k}"
        return self.cx.detnom(k), k

    def abrir(self, d, c, sg=1) -> list[tuple]:
        """Las filas que cuelgan de una cuenta: `(baja, rótulo, mes pasado, mes, textos)`.

        `baja` es 0 en el detalle y 1 en el movimiento. `sg` = -1 para el ingreso,
        que en el mayor es crédito.
        """
        cx, cl, fuera = self.cx, c[:1], []
        s = lambda X, m: sg * sum(l.usd for l in X if l.m == m)   # noqa: E731
        grupos = self._grupos(self.por.get((d, c), ()), cl)
        orden = (lambda kx: (-abs(s(kx[1], cx.am)), -abs(s(kx[1], cx.ant)))) if cl in "46" else (lambda kx: kx[0])
        for k, X in sorted(grupos.items(), key=orden):
            nom, que = self._nombre(k, X, cl)
            fuera.append((0, nom, s(X, cx.ant), s(X, cx.am), [que]))
            fuera += [(1, *f) for f in self.movimientos(X, sg)]
        return fuera

    def movimientos(self, X, sg=1) -> list[tuple]:
        """Una fila por proveedor, asiento y factura; las líneas de una misma factura se juntan."""
        cx, G, peso = self.cx, {}, collections.Counter()
        for l in X:
            z = G.setdefault((l.prov, l.as_, l.nd, l.f, l.m), [0.0, 0, collections.Counter(), l.desc])
            z[0] += sg * l.usd
            z[1] += 1
            z[2][l.ref] += abs(l.usd) + 1e-6
            peso[l.prov] += abs(l.usd)
        fuera = []
        for (pv, as_, nd, f, m), z in sorted(G.items(), key=lambda x: (-peso[x[0][0]], x[0][0], x[0][4], x[0][3][3:5] + x[0][3][:2])):
            if abs(z[0]) >= .005:
                ref = z[2].most_common(1)[0][0] + ("" if z[1] == 1 else f" (+{z[1] - 1} {'línea' if z[1] == 2 else 'líneas'})")
                fuera.append((pv or "Sin descripción", z[0] if m == cx.ant else None, z[0] if m == cx.am else None, [ref, f, as_, nd, z[3]]))
        return fuera

    def diferencia(self, d, c, p, q, sg=1) -> tuple | None:
        """Lo que la cuenta tiene en FinPlan y no está en el mayor subido.

        Pasa cuando se volvió a cargar uno de los dos y el otro no. Se muestra
        en vez de callarse: abajo de la cuenta la suma tiene que dar.
        """
        cx = self.cx
        s = lambda m: sg * sum(l.usd for l in self.por.get((d, c), ()) if l.m == m)   # noqa: E731
        dp = p - s(cx.ant) if cx.O else 0.0
        dq = q - s(cx.am)
        if abs(dp) < 1 and abs(dq) < 1:
            return None
        return (0, "Diferencia con el mayor subido", dp, dq, ["Está en FinPlan y no en el Audit Report, o al revés"])
