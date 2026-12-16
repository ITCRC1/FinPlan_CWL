# -*- coding: utf-8 -*-
"""Revisión del Mes: costo, planilla, opex, propiedad y facturas rutinarias.

Owner, 2026-12-16: *«resumen por departamento por GL account para ver rápido cuál
se pasó»* · *«en costo quiero verlo por departamento y detalle de cada cosa»* ·
*«en opex por departamento y por detalle y facturas y movimientos»* · *«lista de
facturas rutinarias de todos los meses»*.

El Budget y el Forecast llegan hasta la cuenta. El detalle, la factura y el
puesto salen del mayor: por eso esas filas no llevan presupuesto.
"""
from __future__ import annotations

import collections
import re

from app.revision_mes.base import (AB, BASE_CCSS, BEV_COST, BEV_REV, CLASE, CONCEPTO5, FOOD_COST,
                                   FOOD_REV, SUBDEPTO, Contexto, Hoja, div, dnom, m0, norm)

# ── Facturas rutinarias ──────────────────────────────────────────────────────
ORDEN_GRUPO = ["Management fee", "Alquileres y rental cars", "Planilla facturada y outsourcing",
               "Oficina corporativa", "Honorarios y contratos", "Comisiones bancarias y tarjetas",
               "Sistemas e internet", "Seguros e impuestos", "Mercadeo, membresías y publicidad",
               "Servicios públicos y combustible", "Depreciación y reserva",
               "Otros proveedores recurrentes"]
_GRUPO = [("8005", 0), ("8000", 1), ("5360", 1), ("7185", 1), ("7465", 2), ("60", 2), ("7110", 3),
          ("7105", 4), ("7265", 4), ("7325", 4), ("7015", 4), ("7120", 5), ("7020", 5), ("8030", 5),
          ("54", 6), ("756", 6), ("757", 6), ("758", 6), ("759", 6), ("76", 6), ("8015", 7), ("8010", 7),
          ("7000", 8), ("7370", 8), ("7150", 8), ("7500", 8), ("7525", 8), ("7715", 8),
          ("7160", 9), ("7230", 9), ("7710", 9), ("7395", 9), ("8040", 10), ("8020", 10)]


def grupo_rutina(a: str) -> str:
    if a in ("7650", "7655", "7660", "7665", "7670", "7675", "7680", "7685"):
        return ORDEN_GRUPO[-1]
    return ORDEN_GRUPO[next((i for p, i in _GRUPO if a.startswith(p)), -1)]


def _llave_rutina(l) -> tuple[str, str]:
    """Lo que identifica a una factura que se repite: proveedor y detalle.

    Los cargos que no son factura (management fee, depreciación, comisión de
    tarjeta) cambian de texto cada mes: se juntan por cuenta.
    """
    if l.a == "8005":
        return "MANAGEMENT FEE", l.k
    if l.a == "8040":
        return "DEPRECIACIÓN MENSUAL DE ACTIVOS", l.k
    if l.a == "7120" and l.o != "CXP":
        return "COMISIONES DE TARJETA", f"{l.a}-{l.di}"
    p = norm(l.prov)
    if l.o != "CXP":
        p = re.sub(r"\s+", " ", re.sub(r"[\d/#-]+", "", p)).strip()
    return p, l.k


def rutinarias(cx: Contexto) -> list[dict]:
    """Lo que se repite en al menos dos de los meses anteriores, y qué pasó este mes."""
    prev, am = cx.previos, cx.am
    if len(prev) < 2 or not cx.N:
        return []
    R = {}
    for m in cx.meses:
        for l in cx.i.mayor[m]:
            if (l.cl not in "5678" or l.o not in ("CXP", "FIJ", "BAN", "CON", "SAF")
                    or l.a in ("5101", "5150", "5420", "8020")
                    or re.match(r"(?i)(Asientos de Ajuste de Costo|Reclasif|REGISTRO DE AJUSTES)", l.desc)):
                continue
            r = R.setdefault(_llave_rutina(l), dict(u=collections.Counter(), o=collections.defaultdict(set),
                                                    ref=collections.defaultdict(set), txt=collections.Counter(),
                                                    as_=set(), l=l))
            r["u"][m] += l.usd
            r["o"][m].add(l.o)
            r["ref"][m == am].add(l.ref[:10].upper())
            r["txt"][l.ref] += 1
            if m == am:
                r["as_"].add(l.as_)
    nuevo = lambda r: not any(abs(r["u"][m]) > 20 for m in prev)
    fuera = []
    for (p, k), r in R.items():
        con = [m for m in prev if abs(r["u"][m]) > 20]
        v = r["u"][am]
        if len(con) < 2:
            continue
        pr = [r["u"][m] for m in con]
        prom = sum(pr) / len(pr)
        if abs(prom) < 60 or (len(con) < len(prev) and abs(v) <= 20 and max(map(abs, pr)) < 150):
            continue
        cv = (max(pr) - min(pr)) / abs(prom)
        est, nota = "OK", ""
        if abs(v) <= 20:
            # ¿Entró por otro detalle de la misma cuenta, o por otra cuenta?
            mismo = sum(x["u"][am] for (pp, kk), x in R.items() if pp == p and kk != k and kk[:9] == k[:9] and nuevo(x))
            if abs(mismo) > 20:
                v, nota = mismo, "Este mes usó otro detalle de la misma cuenta"
        a = r["l"].a
        if abs(v) <= 20:
            alt = [(kk, x["u"][am]) for (pp, kk), x in R.items() if pp == p and kk != k and nuevo(x)
                   and x["ref"][True] & r["ref"][False] and abs(x["u"][am] - prom) < .2 * abs(prom)]
            if alt:
                est, nota = "CAMBIÓ DE CUENTA", f"Este mes entró por {m0(alt[0][1])} en {alt[0][0]}"
            else:
                est = "NO LLEGÓ" if con[-1] == prev[-1] else f"SIN REGISTRO DESDE {AB[con[-1][1]]}"
                nota = "Estaba en " + ", ".join(AB[m[1]] for m in con) + " y este mes no hay registro"
        elif a == "8005" and r["o"][am] == {"CON"}:
            est, nota = "PROVISIÓN", "Este mes sólo hay provisión: confirmar contra la factura"
        elif (abs(v - prom) > max(100, .15 * abs(prom)) and cv < .15) or abs(v - prom) > max(500, .5 * abs(prom)):
            est, nota = "CAMBIÓ MONTO", (f"Era estable (promedio {m0(prom)})" if cv < .15 else f"Promedio previo {m0(prom)}")
        fuera.append(dict(grupo=grupo_rutina(a), p=r["l"].prov if r["l"].o == "CXP" else p.capitalize(), k=k, a=a, d=r["l"].de[0],
                          u={**{m: r["u"][m] for m in prev}, am: v}, prom=prom, est=est, nota=nota, tipo="Fija" if cv < .15 else "Variable",
                          txt="" if a in ("8005", "8040", "7120") else r["txt"].most_common(1)[0][0], as_=", ".join(sorted(r["as_"])[:4])))
    fuera.sort(key=lambda x: (ORDEN_GRUPO.index(x["grupo"]), -abs(x["prom"])))
    return fuera


class Gastos:
    def __init__(self, cx: Contexto):
        self.cx = cx
        self.rut = rutinarias(cx)
        # % de costo de F&B, por columna.
        rv = lambda cs, x: -cx.suma(x, "4", "0120", cs)
        co = lambda cs, x: cx.suma(x, "5", "0120", cs)
        self.fb = {x: dict(fr=rv(FOOD_REV, x), fc=co(FOOD_COST, x), br=rv(BEV_REV, x), bc=co(BEV_COST, x),
                           mr=rv(("4132",), x), mc=co(("5161",), x), pr=-cx.suma(x, "4", "0121"), pk=cx.suma(x, "5", "0121")) for x in "PABF"}

    def hojas_depto(self):
        return [self.h_resultados(), self.h_depto()]

    def hojas(self):
        return [self.h_fb(), self.detalle("costo-tours", "Costo de tours y transporte", "Costo", "5", ["0150", "0152"], ratio=True),
                self.detalle("costo", "Costo por departamento", "Costo", "5", None), self.h_planilla_cuenta(), self.h_planilla(), self.h_puesto(),
                self.detalle("opex", "Opex: cuenta, detalle y factura", "Opex y propiedad", "7", None),
                self.detalle("propiedad", "Gastos de la propiedad", "Opex y propiedad", "8", None), self.h_rutinarias()]

    # -- columnas comunes -----------------------------------------------------
    def cols(self, primera=40, extra=()):
        cx = self.cx
        return [("", "t", primera), (cx.tP, "usd"), (cx.tA, "usd"), ("Budget", "usd"), ("Var vs Budget", "var"), ("%", "varp", 9),
                ("Forecast", "usd"), ("Var vs Forecast", "var"), ("%", "varp", 9), (f"{cx.tA} − {cx.tP}", "var"), ("Estado", "est", 17), *extra]

    def vals(self, t, estado=True):
        return [t["P"], t["A"], t["B"], t["A"] - t["B"], div(t["A"] - t["B"], abs(t["B"])), t["F"], t["A"] - t["F"], div(t["A"] - t["F"], abs(t["F"])),
                t["A"] - t["P"], self.cx.estado(t) if estado else None]

    @staticmethod
    def mas(*ts):
        return {x: sum(t[x] for t in ts) for x in "PABF"}

    # -- estado de resultados -------------------------------------------------
    SECCION = [("REVENUES", "INGRESOS", -1), ("COST OF SALES", "COSTO DE VENTAS", 1), ("OPERATING EXPENSES", "GASTO OPERATIVO", 1),
               ("=UTILIDAD DEPARTAMENTAL", 0, 0), ("OVERHEAD COST OF SALES", "COSTO DE OVERHEAD", 1), ("OVERHEAD EXPENSES", "OVERHEAD", 1),
               ("=GOP", 0, 0), ("OWNER / NON-OP EXPENSES", "GASTOS DE LA PROPIEDAD", 1), ("=EBITDA ANTES DE CAPITAL", 0, 0), ("CAPITAL", "CAPITAL", 1),
               ("=EBITDA DESPUÉS DE CAPITAL", 0, 0), ("FINANCIAL EXPENSES", "GASTO FINANCIERO", 1), ("DEPRECIATION", "DEPRECIACIÓN", 1),
               ("=UTILIDAD ANTES DE IMPUESTO", 0, 0), ("TAX / NET PROFIT", "IMPUESTO", 1), ("=UTILIDAD NETA", 0, 0)]

    def h_resultados(self):
        cx = self.cx
        H = Hoja("resultados", "Estado de resultados", "Resumen", "Las mismas líneas del P&L de FinPlan, sólo el mes. USD.",
                 [("Línea", "t", 44), (cx.tP, "usd"), (cx.tA, "usd"), ("Forecast", "usd"), ("Budget", "usd"), ("Var vs Budget", "usd"), ("%", "pct", 9),
                  ("Var vs Forecast", "usd"), ("%", "pct", 9), (f"{cx.tA} − {cx.tP}", "usd")])
        self.res = {}
        if cx.fuente.get("A") != "gl":
            H.vacia = "El mes no tiene Pre-Cierre: sin él no hay líneas de P&L para el mes. Suba el Pre-Cierre."
            return H
        ac = dict(P=0.0, A=0.0, B=0.0, F=0.0)

        def fila(nm, t, /, **k):
            H.fila([nm, t["P"], t["A"], t["F"], t["B"], t["A"] - t["B"], div(t["A"] - t["B"], abs(t["B"])), t["A"] - t["F"],
                    div(t["A"] - t["F"], abs(t["F"])), t["A"] - t["P"]], **k)
        visto = set()
        for s, nom, sg in self.SECCION:
            if s[0] == "=":
                self.res[s[1:]] = dict(ac)
                fila(s[1:], ac, t="tot")
                continue
            ls = [(k, v) for k, v in cx.lineas.items() if k[0].strip().upper() == s]
            visto |= {k for k, _ in ls}
            if not any(abs(x) >= .5 for _, v in ls for x in v.values()):
                continue
            H.sec(nom)
            T = dict(P=0.0, A=0.0, B=0.0, F=0.0)
            for k, v in ls:
                w = {x: v[x] * (-1 if s == "REVENUES" else 1) for x in "PABF"}
                T = self.mas(T, w)
                if any(abs(x) >= .5 for x in w.values()):
                    fila(k[2] or k[1], w, n=1)
            fila("Total " + nom.lower(), T, t="sub")
            ac = {x: ac[x] + T[x] * (1 if s == "REVENUES" else -1) for x in "PABF"}
        resto = self.mas(*[v for k, v in cx.lineas.items() if k not in visto]) if set(cx.lineas) - visto else None
        if resto and any(abs(x) >= .01 for x in resto.values()):
            H.sec("CUENTAS SIN LÍNEA EN EL P&L")
            fila("No entran en la utilidad neta de arriba", resto, n=1)
        self.sin_linea = resto or dict(P=0.0, A=0.0, B=0.0, F=0.0)
        return H

    # -- departamento por cuenta ----------------------------------------------
    def h_depto(self):
        cx = self.cx
        H = Hoja("depto-cuenta", "Departamento por cuenta", "Resumen",
                 f"¿Qué se pasó? Se pasó = más de {m0(cx.i.umbral_usd)} y más de {cx.i.umbral_pct:.0%} sobre Budget y Forecast. Revisar = sólo sobre uno de los dos.",
                 self.cols(46, [("Qué lo movió en el mes", "t", 90)]))
        tot = []
        for d in cx.deptos("5678R"):
            ks = sorted((k for k in cx.agg if k[0] == d and k[1] != "4" and cx.vivo(k)), key=lambda k: ("5678R".index(k[1]), k[2]))
            if not ks:
                continue
            t = self.mas(*[cx.agg[k] for k in ks])
            tot.append(t)
            H.fila([dnom(d), *self.vals(t, False)], t="dep")
            for cl in "5678R":
                kk = [k for k in ks if k[1] == cl]
                if not kk:
                    continue
                H.fila([CLASE[cl], *self.vals(self.mas(*[cx.agg[k] for k in kk]), False)], t="sub", n=1)
                for k in kk:
                    H.fila([f"{k[2]} {cx.cnom(d, k[2])}", *self.vals(cx.agg[k], cl != "R"), cx.motivo(d, k[2])], n=2)
        if tot:
            H.fila(["GASTO TOTAL DEL HOTEL", *self.vals(self.mas(*tot), False)], t="tot")
        return H

    # -- F&B ------------------------------------------------------------------
    def h_fb(self):
        cx, fb = self.cx, self.fb
        H = Hoja("costo-fb", "Food y beverage cost", "Costo", "Costo ÷ ingreso de la misma línea. Incluye los ajustes de inventario del cierre.",
                 [("Concepto", "t", 46), (cx.tP, "usd"), (cx.tA, "usd"), ("Budget", "usd"), ("Forecast", "usd"), ("Var vs Budget", "usd"), ("Var vs Forecast", "usd"), ("Nota", "t", 60)])
        linea = lambda nm, f, /, **k: H.fila([nm, *[f(fb[x]) for x in "PABF"], f(fb["A"]) - f(fb["B"]), f(fb["A"]) - f(fb["F"])], **k)
        for tit, r, c, rn, cn in (("FOOD", "fr", "fc", "Food revenue (4110)", "Food cost (5101-5103)"),
                                  ("BEVERAGE", "br", "bc", "Beverage revenue (4120-4131)", "Beverage cost (5150-5154)"),
                                  ("PRIVATE BAR", "pr", "pk", "Private Bar revenue", "Private Bar cost (5165)"),
                                  ("F&B MISCELÁNEOS", "mr", "mc", "F&B misc revenue (4132)", "F&B misc cost (5161)")):
            if not any(abs(fb[x][r]) + abs(fb[x][c]) >= .5 for x in "PABF"):
                continue
            H.sec(tit)
            linea(rn, lambda t: t[r], n=1)
            linea(cn, lambda t: t[c], n=1)
            # Con el hotel cerrado la venta es de unos dólares y el % no dice nada.
            linea(f"{tit} COST %", lambda t: div(t[c], t[r]) if abs(t[r]) >= 100 else 0.0, t="tot", f={j: "pct" for j in range(1, 7)})
            if tit in ("FOOD", "BEVERAGE") and fb["B"][r]:
                ex = (div(fb["A"][c], fb["A"][r]) - div(fb["B"][c], fb["B"][r])) * fb["A"][r]
                H.fila(["Costo por encima del % de Budget", None, ex, None, None, None, None, "Diferencia de % por la venta real del mes"], n=1)
        H.sec("F&B TOTAL")
        R, C = (lambda t: t["fr"] + t["br"] + t["pr"] + t["mr"]), (lambda t: t["fc"] + t["bc"] + t["pk"] + t["mc"])
        linea("Ingreso total F&B", R, n=1)
        linea("Costo total F&B", C, n=1)
        linea("COSTO TOTAL F&B %", lambda t: div(C(t), R(t)) if abs(R(t)) >= 100 else 0.0, t="tot", f={j: "pct" for j in range(1, 7)})
        CS = FOOD_COST + BEV_COST + ("5161", "5165")
        G = collections.defaultdict(lambda: [0.0, 0.0])
        for j, ls in enumerate((cx.O, cx.N)):
            for l in ls:
                if l.a in CS:
                    G[(l.a, l.prov)][j] += l.usd
        if G:
            H.sec("QUÉ COMPONE EL COSTO, por proveedor", cx.tP, cx.tA, "", "", f"{cx.tA} − {cx.tP}")
            for a in CS:
                xs = sorted([(k[1], v) for k, v in G.items() if k[0] == a and max(map(abs, v)) >= .5], key=lambda x: -abs(x[1][1]))
                if xs:
                    p, q = (sum(v[j] for _, v in xs) for j in (0, 1))
                    H.fila([f"{a} {CONCEPTO5.get(a, '')}", p, q, None, None, q - p], t="sub")
                    for n, v in xs:
                        H.fila([n, *v, None, None, v[1] - v[0]], n=1)
        for a, t, n in (("5101", "FOOD: los 25 artículos de mayor costo del mes", 25), ("5150", "BEVERAGE: los 15 artículos de mayor costo del mes", 15)):
            G = {}
            for l in cx.N:
                if l.a == a and l.o == "CXP":
                    z = G.setdefault(l.ref.upper(), [0.0, 0, set()])
                    z[0] += l.usd
                    z[1] += 1
                    z[2].add(l.prov[:34])
            if G:
                H.sec(t)
                for k, z in sorted(G.items(), key=lambda x: -x[1][0])[:n]:
                    H.fila([k, None, z[0], None, None, None, None, f"{z[1]} {'compra' if z[1] == 1 else 'compras'} · {', '.join(sorted(z[2]))}"], n=1)
        return H

    # -- detalle por factura --------------------------------------------------
    def detalle(self, clave, titulo, grupo, cl, deptos, ratio=False):
        """Departamento → cuenta → detalle → factura."""
        cx = self.cx
        H = Hoja(clave, titulo, grupo, "Se abre por departamento, cuenta, detalle y factura. Budget y Forecast llegan hasta la cuenta.",
                 self.cols(48, [("Artículo o concepto", "t", 36), ("Fecha", "t", 11), ("Asiento", "t", 9), ("Factura", "t", 24), ("Descripción del asiento", "t", 46)]))
        por = collections.defaultdict(list)
        for ls in (cx.O, cx.N):
            for l in ls:
                if l.cl == cl:
                    por[l.de].append(l)
        tot = []
        for d in (deptos or cx.deptos(cl)):
            ks = sorted(k for k in cx.agg if k[0] == d and k[1] == cl and cx.vivo(k))
            if not ks:
                continue
            t = self.mas(*[cx.agg[k] for k in ks])
            tot.append(t)
            H.fila([dnom(d), *self.vals(t, False)], t="dep")
            for k in ks:
                c = k[2]
                H.fila([f"{c} {cx.cnom(d, c)}", *self.vals(cx.agg[k])], t="sub", n=1)
                ls = por[(d, c)]
                for kk in sorted({l.k for l in ls}):
                    X = [l for l in ls if l.k == kk]
                    u = lambda Y, m: sum(l.usd for l in Y if l.m == m)
                    p, q = u(X, cx.ant), u(X, cx.am)
                    H.fila([cx.detnom(kk), p, q, *[None] * 6, q - p, None, kk], t="det", n=2)
                    G, pp = {}, collections.Counter()
                    for l in X:
                        z = G.setdefault((l.prov, l.as_, l.nd, l.f, l.m), [0.0, 0, collections.Counter(), l.desc])
                        z[0] += l.usd
                        z[1] += 1
                        z[2][l.ref] += abs(l.usd) + 1e-6
                        pp[l.prov] += abs(l.usd)
                    for (pv, as_, nd, f, m), z in sorted(G.items(), key=lambda x: (-pp[x[0][0]], x[0][0], x[0][4], x[0][3][3:5] + x[0][3][:2])):
                        if abs(z[0]) >= .005:
                            rf = z[2].most_common(1)[0][0] + ("" if z[1] == 1 else f" (+{z[1] - 1} {'línea' if z[1] == 2 else 'líneas'})")
                            H.fila([pv, z[0] if m == cx.ant else None, z[0] if m == cx.am else None, *[None] * 8, rf, f, as_, nd, z[3]], n=3)
            if ratio:
                R = {x: -cx.suma(x, "4", d) for x in "PABF"}
                H.fila([f"{dnom(d)}: ingreso", *self.vals(R, False)], n=1, f={4: "usd", 5: "pct", 7: "usd", 8: "pct", 9: "usd"})
                g = lambda x: div(t[x], R[x]) if abs(R[x]) >= 100 else 0.0
                H.fila([f"{dnom(d)}: costo ÷ ingreso", g("P"), g("A"), g("B"), g("A") - g("B"), None, g("F"), g("A") - g("F")], t="sub", n=1, f={j: "pct" for j in range(1, 8)})
        if tot:
            H.fila(["TOTAL", *self.vals(self.mas(*tot), False)], t="tot")
        else:
            H.vacia = "No hay gasto de este tipo en el mes."
        return H

    # -- planilla -------------------------------------------------------------
    def h_planilla_cuenta(self):
        cx, ms = self.cx, self.cx.meses
        n = len(ms)
        H = Hoja("planilla-cuenta", "Planilla por cuenta", "Planilla", "Todas las cuentas 6 comparadas, y dentro de cada una los departamentos. % del ingreso = cuenta ÷ ingreso total del mes.",
                 [("Cuenta / departamento", "t", 40)] + [(AB[m[1]], "usd") for m in ms] + [("Budget", "usd"), ("Var vs Budget", "var"), ("%", "varp", 9), ("Forecast", "usd"),
                  ("Var vs Forecast", "var"), ("%", "varp", 9), ("% de la planilla", "pct", 10), ("% del ingreso", "pct", 10), ("% del ingreso Budget", "pct", 10), ("Estado", "est", 17)])
        T = {x: cx.suma(x, "6") for x in "PABF"}
        hist = lambda f: [T_A(f) if m == cx.am else sum(v for (d, c), v in cx.porcuenta[m].items() if c[:1] == "6" and f(d, c)) for m in ms]
        T_A = lambda f: sum(t["A"] for (d, cl, c), t in cx.agg.items() if cl == "6" and f(d, c))
        iA, iB = cx.ingreso("A"), cx.ingreso("B")

        def fila(nm, f, /, **k):
            t = {x: sum(v[x] for (d, cl, c), v in cx.agg.items() if cl == "6" and f(d, c)) for x in "PABF"}
            h = hist(f)
            if not any(abs(v) >= .5 for v in (*h, *t.values())):
                return
            H.fila([nm, *h, t["B"], t["A"] - t["B"], div(t["A"] - t["B"], abs(t["B"])), t["F"], t["A"] - t["F"], div(t["A"] - t["F"], abs(t["F"])),
                    div(t["A"], T["A"]), div(t["A"], iA), div(t["B"], iB), cx.estado(t)], **k)
        cs = sorted({k[2] for k in cx.agg if k[1] == "6"} | {c for m in ms for (_, c) in cx.porcuenta[m] if c[:1] == "6"})
        for c in cs:
            fila(f"{c} {cx.cnom('', c)}", lambda d, cc: cc == c, t="sub")
            ds = {k[0] for k in cx.agg if k[1] == "6" and k[2] == c} | {d for m in ms for (d, cc) in cx.porcuenta[m] if cc == c}
            for d in [x for x in cx.deptos("6") if x in ds]:
                fila(dnom(d), lambda dd, cc: cc == c and dd == d, n=1)
        fila("TOTAL PLANILLA", lambda d, c: True, t="tot")
        for nm, c, nota in (("CCSS ÷ base (debe ser 26.83%)", "6020", ""), ("Aguinaldo ÷ base (debe ser 8.33%)", "6021", "")):
            base = hist(lambda d, cc: cc in BASE_CCSS)
            cg = hist(lambda d, cc: cc == c)
            r = lambda x: div(cx.suma(x, "6", None, (c,)), cx.suma(x, "6", None, BASE_CCSS))
            H.fila([nm, *[div(a, b) for a, b in zip(cg, base)], r("B"), None, None, r("F")], t="sub", f={j: "pct2" for j in range(1, n + 5)})
        H.nota("La CCSS puede dar menos de 26.83% cuando parte de los salarios entra por factura de proveedor, sin cargas. Ver Hallazgos.")
        return H

    def h_planilla(self):
        cx = self.cx
        H = Hoja("planilla", "Planilla por puesto y cuenta", "Planilla", "Departamento, cuenta y puesto. El mayor trae el puesto; Budget y Forecast se comparan por cuenta.",
                 self.cols(50, [("Subdepartamento", "t", 20), ("Llave", "t", 15)]))
        por = collections.defaultdict(lambda: collections.defaultdict(lambda: [0.0, 0.0]))
        for j, ls in enumerate((cx.O, cx.N)):
            for l in ls:
                if l.cl == "6":
                    por[l.de][l.k][j] += l.usd
        tot = []
        for d in cx.deptos("6"):
            ks = sorted(k for k in cx.agg if k[0] == d and k[1] == "6" and cx.vivo(k))
            if not ks:
                continue
            t = self.mas(*[cx.agg[k] for k in ks])
            tot.append(t)
            H.fila([dnom(d), *self.vals(t, False)], t="dep")
            for k in ks:
                H.fila([f"{k[2]} {cx.cnom(d, k[2])}", *self.vals(cx.agg[k])], t="sub", n=1)
                for kk, (p, q) in sorted(por[(d, k[2])].items(), key=lambda x: (x[0].split("-")[1], -abs(x[1][1]))):
                    if max(abs(p), abs(q)) >= .5:
                        _, di, s3 = kk.split("-")
                        H.fila([cx.pos(s3), p, q, *[None] * 6, q - p, None, SUBDEPTO.get(di, di), kk], n=2)
        if tot:
            H.fila(["TOTAL PLANILLA", *self.vals(self.mas(*tot), False)], t="tot")
        return H

    def h_puesto(self):
        cx = self.cx
        H = Hoja("puesto", "Costo total por puesto", "Planilla", "Suma todas las cuentas 6 de cada puesto, en orden de departamento. USD.",
                 [("Puesto", "t", 42), ("Subdepartamento", "t", 20), ("Código", "t", 8), ("Salario bruto", "usd"), ("Horas extra", "usd"), ("Comisiones", "usd"), ("Cargas y provisiones", "usd"),
                  ("Cafetería", "usd"), ("Otros", "usd"), (f"Total {cx.tA}", "usd"), (f"Total {cx.tP}", "usd"), (f"{cx.tA} − {cx.tP}", "var")])
        B = {"6000": 0, "6001": 1, "6010": 2, "6020": 3, "6021": 3, "6022": 3, "6023": 3, "6025": 4}
        G = collections.defaultdict(lambda: [0.0] * 7)
        for j, ls in enumerate((cx.N, cx.O)):
            for l in ls:
                if l.cl == "6":
                    G[(l.de[0], l.di, l.s3)][6 if j else B.get(l.a, 5)] += l.usd
        S = [0.0] * 7
        for d in cx.deptos("6"):
            X = sorted(((k, v) for k, v in G.items() if k[0] == d), key=lambda x: (x[0][1], -sum(x[1][:6])))
            if not X:
                continue
            s = [sum(v[j] for _, v in X) for j in range(7)]
            S = [a + b for a, b in zip(S, s)]
            H.fila([dnom(d), None, None, *s[:6], sum(s[:6]), s[6], sum(s[:6]) - s[6]], t="dep")
            for (_, di, s3), v in X:
                H.fila([cx.pos(s3), SUBDEPTO.get(di, di), s3, *v[:6], sum(v[:6]), v[6], sum(v[:6]) - v[6]], n=1)
        H.fila(["TOTAL", None, None, *S[:6], sum(S[:6]), S[6], sum(S[:6]) - S[6]], t="tot")
        return H

    # -- rutinarias -----------------------------------------------------------
    def h_rutinarias(self):
        cx = self.cx
        ms = cx.previos + [cx.am]
        H = Hoja("rutinarias", "Facturas rutinarias", "Opex y propiedad", "¿Llegaron todas? Proveedores y cargos que se repiten en al menos 2 de los meses anteriores. No incluye compras de comida y bebida.",
                 [("Proveedor o cargo", "t", 46)] + [(AB[m[1]], "usd") for m in ms] + [("Promedio previo", "usd"), ("Este mes − promedio", "var"), ("Estado", "est", 24), ("Cuenta", "t", 15),
                  ("Nombre de la cuenta", "t", 32), ("Concepto", "t", 28), ("Tipo", "t", 10), ("Nota", "t", 56), ("Asiento", "t", 18)])
        if not self.rut:
            H.vacia = "Hacen falta al menos dos meses anteriores en el mayor para saber qué se repite."
            return H
        st = lambda X: [sum(x["u"][m] for x in X) for m in ms] + [sum(x["prom"] for x in X), sum(x["u"][cx.am] - x["prom"] for x in X)]
        for g in ORDEN_GRUPO:
            X = [x for x in self.rut if x["grupo"] == g]
            if X:
                H.fila([g, *st(X)], t="dep")
                for x in X:
                    H.fila([x["p"], *[x["u"][m] for m in ms], x["prom"], x["u"][cx.am] - x["prom"], x["est"], x["k"], cx.cnom(x["d"], x["a"]), x["txt"], x["tipo"], x["nota"], x["as_"]], n=1)
        H.fila(["TOTAL RUTINARIO", *st(self.rut)], t="tot")
        return H
