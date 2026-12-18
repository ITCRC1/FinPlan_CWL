# -*- coding: utf-8 -*-
"""Revisión del Mes: los hallazgos, la hoja resumen y los controles.

Owner, 2026-12-16: *«que me dé un tab de findings, cosas que hay que revisar por
tipo de cuenta 5-6-7-8»* · *«y presentarlo como una hoja resumen»*.

⚠️ **Un hallazgo es una pregunta, no una corrección.** Nada de acá escribe. Cada
uno dice qué se vio, con qué monto, qué hacer y dónde está la evidencia.
"""
from __future__ import annotations

import collections
import re
from dataclasses import dataclass

from app.revision_mes.base import BASE_CCSS, Contexto, Hoja, Insumos, div, dnom, eq, m0, marcar_versiones, norm
from app.revision_mes.desvios import marcar
from app.revision_mes.estados import Estados
from app.revision_mes.gastos import Gastos
from app.revision_mes.profit import Profit
from app.revision_mes.repartos import Repartos
from app.revision_mes.reportes import Reportes
from app.revision_mes.vs_forecast import VsForecast
from app.revision_mes.ingresos import DEP, TARIFA_SUSTAINABILITY, Ingresos

TIPO = {"5": "5 · COSTO DE VENTAS", "6": "6 · PLANILLA", "7": "7 · OPEX", "8": "8 · GASTOS DE LA PROPIEDAD",
        "4": "4 · INGRESOS Y COBROS"}
PRIORIDAD = {"ALTA": 0, "MEDIA": 1, "BAJA": 2}
#: Cuentas que salen de otra (cargas y provisiones): se mueven solas con el
#: salario y ya se revisan contra su base. Listarlas repetiría el mismo caso.
DERIVADAS6 = ("6020", "6021", "6022", "6023", "6024", "6025", "6030")


@dataclass
class Hallazgo:
    cl: str
    pr: str
    tipo: str
    d: str
    c: str
    usd: float
    que: str
    hacer: str
    ev: str = ""


def prioridad(x: float) -> str:
    return "ALTA" if abs(x) >= 3000 else "MEDIA" if abs(x) >= 1000 else "BAJA"


def buscar(cx: Contexto, I: Ingresos, G: Gastos) -> list[Hallazgo]:
    H: list[Hallazgo] = []
    h = lambda *a: H.append(Hallazgo(*a))
    N, mm = cx.N, f"{cx.i.mes:02d}"
    mes = cx.nom_mes.lower()

    # 1. Cuentas que se pasaron, sin presupuesto o que no llegaron
    chicas = collections.defaultdict(list)
    for (d, cl, c), t in sorted(cx.agg.items()):
        if cl not in "5678" or (cl == "6" and c in DERIVADAS6) or c in ("8020",):
            continue
        if c == "8060":       # el presupuesto puede ser negativo: «se pasó» no aplica
            if abs(t["A"]) < 1 and (abs(t["B"]) >= 1 or abs(t["P"]) >= 1):
                h("8", "BAJA", "Impuesto sin registrar", d, c, 0.0, f"Impuesto de renta: {m0(t['A'])}. Budget {m0(t['B'])}; mes pasado {m0(t['P'])}.", f"Confirmar si {mes} lleva provisión.")
            continue
        if d == "0120" and c in ("5101", "5150"):       # se miden por %: ver 2
            continue
        e = cx.estado(t)
        vf = t["A"] - t["F"]
        vb = t["A"] - t["B"] if cx.fuente.get("B") else vf
        cmp_ = "contra " + " y ".join(f"{n} {m0(t[x])}" for x, n in (("B", "Budget"), ("F", "Forecast")) if cx.fuente.get(x))
        if e in ("SE PASÓ", "REVISAR"):
            v = vb if e == "SE PASÓ" else max(vb, vf)
            pr = prioridad(v) if e == "SE PASÓ" else "MEDIA" if v >= 3000 else "BAJA"
            h(cl, pr, "Se pasó" if e == "SE PASÓ" else "Se pasó de uno de los dos", d, c, v,
              f"{cx.cnom(d, c)}: {m0(t['A'])} {cmp_}. Mes pasado: {m0(t['P'])}.", "Explicar o reclasificar.", "Principal: " + cx.motivo(d, c, 2))
        elif e == "SIN PRESUPUESTO":
            h(cl, prioridad(t["A"]), "Sin presupuesto", d, c, t["A"], f"{cx.cnom(d, c)}: {m0(t['A'])} y no hay Budget ni Forecast en esta cuenta. Mes pasado: {m0(t['P'])}.",
              "Confirmar que la cuenta es la correcta o contra qué línea del Budget se mide.", "Principal: " + cx.motivo(d, c, 2))
        elif e == "FALTA?":
            if cl == "5" and abs(cx.suma("A", "5", d)) < 1 and -cx.suma("A", "4", d) > 500:
                continue                                # es «Venta sin costo»: ver 8
            ref = min(t[x] for x in "BF" if cx.fuente.get(x))
            if ref < 1500:
                chicas[cl].append((d, c, ref - t["A"]))
            else:
                h(cl, "MEDIA", "Puede faltar registrar", d, c, vb, f"{cx.cnom(d, c)}: {m0(t['A'])} registrado, {cmp_}.",
                  "Confirmar si falta una factura o provisión, o si el gasto no se hizo.")
    for cl, v in chicas.items():
        h(cl, "BAJA", "Con presupuesto y casi sin gasto", "—", "varias", -sum(x for _, _, x in v), ("Una cuenta pequeña" if len(v) == 1 else f"{len(v)} cuentas pequeñas") + " con presupuesto y casi sin gasto.",
          "Confirmar si falta registrar.", "; ".join(f"{dnom(d)} {c} {cx.cnom(d, c)}" for d, c, _ in v))

    # 2. % de costo de alimentos y bebidas
    for nm, r, k, cta in (("Food cost", "fr", "fc", "5101"), ("Beverage cost", "br", "bc", "5150")):
        a, b = div(G.fb["A"][k], G.fb["A"][r]), div(G.fb["B"][k], G.fb["B"][r])
        if G.fb["A"][r] > 1000 and G.fb["B"][r] and a - b > .03:
            h("5", "ALTA", "% de costo alto", "0120", cta, (a - b) * G.fb["A"][r],
              f"{nm} {a:.1%} contra {b:.1%} del Budget. Al % del Budget, el costo de la venta real sería {m0(b * G.fb['A'][r])}; se gastó {m0(G.fb['A'][k])}.",
              "Revisar inventario final, requisas, cortesías y precios de compra.", "Principal: " + cx.motivo("0120", cta, 2))

    # 3. Asientos manuales grandes
    g = {}
    for l in N:
        if l.cl in "5678" and l.o in ("CON", "BAN") and l.a not in ("7120", "8045", "8020", "8005"):
            z = g.setdefault((l.as_, l.k), [0.0, l])
            z[0] += l.usd
    for (a, k), (v, l) in g.items():
        if abs(v) >= 1000:
            h(l.cl, prioridad(v), "Asiento manual", *l.de, v, f"Asiento {a}: «{l.desc[:90]}» por {m0(v)}.", "Pedir el respaldo del asiento.", f"Asiento {a}, {l.f}, {k}")

    # 4. Management fee y reserva de capital sobre el reparto interno
    bruto, rep = -sum(l.usd for l in N if l.cl == "4"), -sum(l.usd for l in N if l.a == "4999")
    if rep > 100 and bruto > 0:
        fee = sum(l.usd for l in N if l.a == "8005")
        for nm, v, cta in (("El management fee", fee, "8005"), ("La reserva de capital", max([l.usd for l in N if l.a == "8020"] or [0.0]), "8020")):
            pc = round(div(v, bruto), 3)
            if v > 0 and pc and abs(v / pc - bruto) < .004 * bruto and abs(v / pc - (bruto - rep)) > .02 * bruto:
                h("8", "ALTA", "Base de cálculo", "0250", cta, rep * pc,
                  f"{nm} ({m0(v)}) es {pc:.1%} de {m0(bruto)}. Esa base incluye {m0(rep)} de reparto interno de cafetería y lavandería (4999), que no es venta. Sin el reparto serían {m0((bruto - rep) * pc)}.",
                  "Confirmar la base en el contrato y ajustar si corresponde.", f"Cuenta {cta}")
    fc = [l for l in N if l.cl in "5678" and "FUERA DE CCSS" in (l.prov + " " + l.ref).upper()]
    if fc:
        v = sum(l.usd for l in fc)
        h(fc[0].cl, "MEDIA", "Pagos fuera de planilla", *fc[0].de, v, f"{len(fc)} pagos por {m0(v)} cuyo texto dice «fuera de CCSS».", "Revisar con Planilla y Legal.", "Asiento " + ", ".join(sorted({l.as_ for l in fc})))

    # 5. Corte: fechas o textos de otro mes
    g = collections.Counter()
    for l in N:
        if l.cl in "5678" and l.f[3:5] and l.f[3:5] != mm:
            g[(l.as_, l.f, l.cl, *l.de, l.desc[:70])] += l.usd
    for (a, f, cl, d, c, de), v in g.items():
        if abs(v) >= 100:
            h(cl, "MEDIA" if abs(v) >= 1000 else "BAJA", "Fecha fuera del mes", d, c, v, f"Asiento {a} con fecha {f}: «{de}» por {m0(v)}.", f"Confirmar que corresponde a {mes}.", f"Asiento {a}")
    NM = ["", "ENERO|ENE", "FEBRERO|FEB", "MARZO", "ABRIL|ABR", "MAYO", "JUNIO|JUN", "JULIO|JUL", "AGOSTO|AGO", "SETIEMBRE|SEPTIEMBRE|SET", "OCTUBRE|OCT", "NOVIEMBRE|NOV", "DICIEMBRE|DIC"]
    otro = re.compile(r"\b(" + "|".join(NM[m[1]] for m in (cx.ant, _antes(cx.ant))) + r")\b")
    for l in N:
        if l.cl in "5678" and l.o == "CXP" and abs(l.usd) >= 100 and otro.search(l.ref.upper()):
            h(l.cl, "BAJA", "Gasto de otro mes", *l.de, l.usd, f"{l.prov}: «{l.ref}» por {m0(l.usd)} registrado en {mes}.", "Confirmar el corte.", f"Asiento {l.as_}, doc. {l.nd}")

    # 6. Mismo proveedor y mismo monto
    fac = {}
    for l in N:
        if l.o == "CXP" and l.cl in "5678":
            z = fac.setdefault((norm(l.prov), l.nd, l.as_, l.f), [0.0, l, set()])
            z[0] += l.usd
            z[2].add(f"{l.k} {l.ref}")
    by = collections.defaultdict(list)
    for k, z in fac.items():
        if abs(z[0]) >= 250:
            by[(k[0], round(z[0], 1))].append((k, z))
    for (p, v), xs in by.items():
        if len(xs) > 1:
            l = xs[0][1][1]
            h(l.cl, "MEDIA", "Posible duplicado", *l.de, v * (len(xs) - 1), f"{l.prov}: {len(xs)} facturas por el mismo monto ({m0(v)}) en el mes.", "Comparar las facturas físicas antes de pagar.",
              " | ".join(f"as. {k[2]} {k[3]} {sorted(z[2])[0]}" for k, z in xs[:4]))

    # 7. Rutinarias
    for x in G.rut:
        dif = x["u"][cx.am] - x["prom"]
        if x["est"].startswith(("NO LLEGÓ", "CAMBIÓ DE", "SIN REG")) and abs(x["prom"]) >= 150 and x["grupo"] != "Otros proveedores recurrentes":
            h(x["a"][0], "BAJA" if abs(x["prom"]) < 500 or x["est"].startswith("SIN") else "MEDIA", "Factura rutinaria", x["d"], x["a"], x["prom"],
              f"{x['p']}: {x['nota'][:1].lower() + x['nota'][1:]}. Promedio {m0(x['prom'])} por mes.",
              "Confirmar la cuenta correcta." if x["est"].startswith("CAMBIÓ") else "Pedir la factura o provisionar.", x["k"])
        elif x["est"] == "CAMBIÓ MONTO" and x["tipo"] == "Fija" and abs(dif) >= 500:
            h(x["a"][0], "MEDIA", "Factura rutinaria cambió", x["d"], x["a"], dif, f"{x['p']}: {m0(x['u'][cx.am])} en {mes}; promedio anterior {m0(x['prom'])}.",
              "Confirmar si falta o sobra una parte de la factura.", x["k"])

    # 8. Venta sin costo
    for d in ("0120", "0150", "0152", "0165", "0140", "0155"):
        v, c = -cx.suma("A", "4", d), cx.suma("A", "5", d)
        b = cx.suma("B", "5", d)
        if v > 500 and abs(c) < 1 and b > 100:
            h("5", "MEDIA", "Venta sin costo", d, "5xxx", -b, f"{dnom(d)} vendió {m0(v)} y no tiene costo de venta. Budget de costo: {m0(b)}.", "Registrar el costo de lo vendido.")

    # 9. Planilla: cargas contra su base
    bs, cx_ = collections.Counter(), collections.defaultdict(lambda: [0.0, set()])
    for l in N:
        if l.cl == "6":
            bs[(l.de[0], l.a)] += l.usd
            if l.a in BASE_CCSS and l.o == "CXP":
                cx_[l.de[0]][0] += l.usd
                cx_[l.de[0]][1].add(l.prov)
    for d in sorted({k[0] for k in bs}):
        B, por_factura = sum(bs[(d, c)] for c in BASE_CCSS), cx_[d][0]
        propia, cc = B - por_factura, bs[(d, "6020")]
        if propia > 100 and abs(cc / propia - .2683) > .005:
            h("6", "ALTA", "CCSS no cuadra", d, "6020", cc - propia * .2683, f"La CCSS es {cc / propia:.2%} de la base; debería ser 26.83%.", "Revisar el asiento de cargas.")
        if por_factura > 500:
            h("6", "BAJA", "Planilla por factura", d, "6000", por_factura, f"{m0(por_factura)} de salarios entran por factura de proveedor, sin CCSS ni aguinaldo en el libro.",
              "Confirmar que el Budget de este departamento está armado igual.", "; ".join(sorted(cx_[d][1])))
    ot = {x: cx.suma(x, "6", None, ("6001",)) for x in "PABF"}
    if cx.fuente.get("B") and ot["A"] >= 1000 and ot["A"] > 1.1 * ot["B"]:
        dd = sorted(((d, v) for (d, c), v in bs.items() if c == "6001"), key=lambda x: -x[1])
        h("6", "ALTA", "Horas extra", "—", "6001", ot["A"], f"Horas extra del hotel: {m0(ot['A'])}. Budget {m0(ot['B'])}, Forecast {m0(ot['F'])}, mes pasado {m0(ot['P'])}.",
          "Pedir autorización por departamento.", " · ".join(f"{dnom(d)} {m0(v)}" for d, v in dd[:6] if v >= 1))
        # ya está dicho por departamento arriba: el total manda
        H[:] = [x for x in H if not (x.c == "6001" and x.d != "—")]

    # 10. Lo que ya sabe leer el motor del Audit (artículo y proveedor)
    for q in cx.i.motor:
        u, c = q["monto_usd"], q["cuenta"][:4]
        con = q["concepto"].strip()
        if abs(u) < 150 or re.match(r"(?i)^(R\.?\s?manual|[A-Z]{3}\b\.?\s?\d|CD|\d)", con):
            continue
        d, c = eq(q["d"], c)
        n = f"{q['n_lineas']} {'línea' if q['n_lineas'] == 1 else 'líneas'}"
        if q["regla"] == "PREMIUM_EN_COMIDA_DE_EMPLEADOS":
            h("5", "MEDIA", "Producto de carta en cafetería", d, c, u, f"«{con}» por {m0(u)} cargado a la comida de empleados.", "Si fue para el restaurante, pasarlo a 5101.", n)
        elif q["regla"] == "ARTICULO_CRUZA_CLASE":
            h(c[0], "BAJA", "Mismo artículo en costo y en gasto", d, c, u, f"«{con}» aparece como costo de ventas y como gasto. Aquí: {m0(u)}.", f"Unificar; lo habitual es {q['sugerencia']}.", n)
        elif q["regla"] == "PROVEEDOR_EN_CUENTA_INUSUAL":
            h(c[0], "BAJA", "Proveedor en cuenta inusual", d, c, u, f"{con}: {m0(u)} en esta cuenta; normalmente va en {q['sugerencia']}.", "Confirmar la cuenta.", n)
        elif q["regla"] == "CUENTA_GENERICA":
            h(c[0], "BAJA", "Cuenta «Misceláneos»", d, c, u, f"{m0(u)} en {c} ({n}).", "Reclasificar lo que tenga cuenta propia.", "Principal: " + cx.motivo(d, c, 2))

    _ingreso(cx, I, h)
    H.sort(key=lambda x: ("56784".index(x.cl), PRIORIDAD[x.pr], -abs(x.usd)))
    return H


def _antes(am):
    return (am[0], am[1] - 1) if am[1] > 1 else (am[0] - 1, 12)


def _ingreso(cx, I, h):
    hab = "4000"
    if I.hay_reservas and abs(I.grupo_opera - I.grupo_mayor) > max(1000, .25 * I.grupo_opera):
        h("4", "ALTA", "Grupos mal clasificados", "0110", hab, I.grupo_opera - I.grupo_mayor,
          f"Opera tiene {m0(I.grupo_opera)} de habitaciones en grupos. El mayor pone {m0(I.grupo_mayor)} como grupo; el resto quedó en otro canal.",
          "Revisar el código de mercado de esas reservas en Opera.", "Cuentas 4000-0110-005 y 4000-0110-006")
    if I.AJ and abs(I.aj_total) >= 500:
        dia = collections.defaultdict(lambda: [0.0, 0])
        for l in I.AJ:
            z = dia[l.ref[:10] if l.ref[:2].isdigit() else l.f]
            z[0] += l.usd
            z[1] += 1
        f, (v, n) = max(dia.items(), key=lambda x: x[1][0])
        mx = I.AJ[0]
        h("4", prioridad(I.aj_total), "Ajustes de ingreso", "—", "4xxx", I.aj_total,
          f"{len(I.AJ)} líneas con código de ajuste de Opera bajan el ingreso {m0(-I.aj_total)}. La mayor es «{mx.prov.strip()}» por {m0(mx.usd)}. El {f} concentra {m0(v)} en {n} líneas.",
          "Ver en la hoja Quién ajustó quién los hizo y pedirle el motivo." if cx.i.ajustes else "Pedir a Opera el reporte de ajustes con usuario y motivo.",
          "Hoja Ajustes y reversos")
    rv = [l for l in I.RV if "SIN RESERVA" in l.prov or "PI - COM" in l.prov]
    if rv:
        v = sum(l.usd for l in rv)
        h("4", prioridad(v) if v < 3000 else "ALTA", "Reversos sin código de ajuste", "0110", hab, -v, f"{len(rv)} líneas negativas por {m0(v)} usan el código normal de venta y no el de ajuste.",
          "Ver en Opera quién las hizo y por qué.", "; ".join(f"{l.ref[:10]} {l.prov[:40]}" for l in rv[:4]))
    neg = [l for l in I.RV if l.a == hab and l not in rv]
    if neg:
        v = sum(l.usd for l in neg)
        h("4", "ALTA" if v >= 1000 else "MEDIA", "Habitación en negativo", "0110", hab, -v,
          f"{len(neg)} {'línea' if len(neg) == 1 else 'líneas'} de habitación en negativo por {m0(v)}. Suele ser una tarifa con comidas que no alcanza a pagarlas, o un reverso.",
          "Revisar la tarifa en Opera y en el canal de venta.", "; ".join(f"{l.ref[:10]} {l.prov[:34]} {m0(-l.usd)}" for l in neg[:5]))
    # Tarifas cuyo ingreso de habitación casi no existe: paquetes mal armados.
    g = {}
    for n in I.NO:
        if n["cond"] == "Paga" and (cx.i.rack.get(n["tipo"]) or 0):
            z = g.setdefault((n["rate"], n["seg"]), [0, 0.0, 0.0])
            z[0] += n["hab"]
            z[1] += n["rev"]
            z[2] += n["hab"] * cx.i.rack[n["tipo"]]
    for (rate, seg), (n, v, rk) in g.items():
        if n >= 2 and v < .25 * rk:
            h("4", "ALTA" if rk - v >= 3000 else "MEDIA", "Tarifa que casi no deja habitación", "0110", hab, v - rk,
              f"Tarifa {rate or '(sin código)'} ({seg}): {n} noches dejaron {m0(v)} de ingreso de habitación. A rack serían {m0(rk)}.",
              "Revisar cómo está armada esa tarifa y cuántas reservas futuras la tienen.", "Reservas de Opera")
    man = sum(x["v"] for x in I.BC if x["tp"] == "Adelanto registrado a mano" and x["led"] == DEP)
    if man >= 1000:
        a = ", ".join(sorted({x["as_"] for x in I.BC if x["tp"] == "Adelanto registrado a mano"}))
        h("4", prioridad(man), "Adelanto registrado a mano", "—", "2000", man, f"{m0(man)} de depósitos registrados a mano, no por la interfaz de Opera.", "Pedir el detalle por reserva y el estado de cuenta.", f"Asiento {a}")
    aj = I.hue["Ajuste manual del saldo"]
    if abs(aj) >= 500:
        a = ", ".join(sorted({x["as_"] for x in I.BC if x["co"] == "Ajuste manual del saldo"}))
        h("4", "ALTA", "Saldo ajustado a mano", "—", "1000", aj, f"La cuenta de huéspedes se movió {m0(aj)} con un asiento manual para que calce.", "Pedir el cuadre con el Guest Ledger de Opera del cierre.", f"Asiento {a}")
    if I.BC and abs(I.facturado - I.aplicado) >= 1:
        h("4", "ALTA", "Ingreso sin contrapartida", "—", "4xxx", I.facturado - I.aplicado, f"Lo facturado ({m0(I.facturado)}) y lo aplicado ({m0(I.aplicado)}) no son iguales.", "Buscar el asiento de ingreso descuadrado.")
    b = cx.suma("B", "7", "0110", ("7080", "7085"))
    if I.venta_agencias > 5000 and abs(I.com_agencias) < 1 and b > 0:
        h("7", "MEDIA", "Comisiones a agencias en cero", "0110", "7080", -b, f"La cuenta 7080 no tiene cargos y se vendieron {m0(I.venta_agencias)} de habitaciones por agencias y OTA. La agencia entra neta, pero Booking y Expedia pueden facturar aparte.",
          "Confirmar si faltan facturas de OTA.", f"Budget 7080 y 7085: {m0(b)}")
    p = I.pax[cx.am]
    sf = I.lin["Sustainability Fee"]["A"]
    if p and abs(sf - p * TARIFA_SUSTAINABILITY) > max(300, .03 * sf):
        h("4", "MEDIA", "Sustainability fee", "—", "4880", sf - p * TARIFA_SUSTAINABILITY, f"Se registraron {m0(sf)}; a ${TARIFA_SUSTAINABILITY:,.0f} por pax serían {m0(p * TARIFA_SUSTAINABILITY)}.", "Ver los días marcados REVISAR.", "Hoja Ingreso por noche y pax")
    if I.serv_cal > 500 and abs(I.serv_reg - I.serv_cal) > .03 * I.serv_cal:
        h("4", "MEDIA", "10% de servicio", "0120", "2000", I.serv_reg - I.serv_cal, f"El 10% registrado es {m0(I.serv_reg)} y el recalculado {m0(I.serv_cal)}.", "Ver los días con diferencia.", "Hoja Propinas")


# ── Hojas ────────────────────────────────────────────────────────────────────

def h_hallazgos(cx, HH) -> Hoja:
    H = Hoja("hallazgos", "Hallazgos", "Resumen", "Cosas por revisar, por tipo de cuenta y prioridad. ALTA desde $3,000 y MEDIA desde $1,000, salvo errores de cálculo.",
             [("Qué es", "t", 30), ("Prioridad", "est", 10), ("Departamento", "t", 22), ("Cuenta", "t", 8), ("Monto USD", "usd"), ("Qué pasa", "t", 84), ("Qué hacer", "t", 46), ("Evidencia", "t", 60)])
    for cl in "56784":
        X = [x for x in HH if x.cl == cl]
        if X:
            H.sec(f"{TIPO[cl]}: {len(X)} {'hallazgo' if len(X) == 1 else 'hallazgos'}")
            for x in X:
                H.fila([x.tipo, x.pr, dnom(x.d), x.c, x.usd, x.que, x.hacer, x.ev])
    if not HH:
        H.vacia = "Sin hallazgos en el mes."
    return H


def controles(cx, I, G, E, *mas) -> list[dict]:
    """Lo que tiene que calzar para que el resto del reporte valga."""
    C = []

    def c(que, a, b, tol=1.0, nota=""):
        C.append(dict(que=que, a=a, b=b, dif=a - b, est="OK" if abs(a - b) <= tol else "VER", nota=nota))
    nom = {"4": "Ingreso", "5": "Costo", "6": "Planilla", "7": "Opex", "8": "Propiedad"}
    for col, m, t in (("A", cx.am, cx.tA), ("P", cx.ant, cx.tP)):
        if cx.fuente.get(col) == "gl" and cx.i.mayor.get(m):
            for cl in "45678":
                may = sum(v for (d, cc), v in cx.porcuenta[m].items() if cc[:1] == cl and cc != "4999")
                pre = sum(v[col] for (d, k, cc), v in cx.agg.items() if cc[:1] == cl and cc not in ("4900", "4901", "4999"))
                c(f"{nom[cl]} {t}: Pre-Cierre contra el mayor", pre, may)
    if I.BC:
        c("Ingreso facturado contra lo aplicado", I.facturado, I.aplicado)
        for n, ini, cambio, fin in I.cierre:
            if ini is not None and fin is not None:
                c(f"{n}: saldo del mayor contra Opera", ini + cambio, fin, nota="Saldo inicial de Opera más el cambio del mes en el mayor.")
    codigos = {l.prov.strip()[:4] for l in I.AJ if l.prov.strip()[:4].isdigit()}
    if cx.i.ajustes and codigos:
        c("Ajustes de ingreso: mayor contra el reporte de Opera", -sum(l.usd for l in I.AJ if l.prov.strip()[:4] in codigos),
          sum(x["m"] for x in cx.i.ajustes if x["c"] in codigos), nota="Sólo los códigos de ajuste que llegaron a una cuenta de ingreso.")
    for k, t, v in (("rooms", "Habitaciones", I.lin["Habitaciones"]["A"]), ("total", "Ingreso total", I.total["A"])):
        if cx.i.historia.get(k):
            o = I.opera(k, 1)
            c(f"{t}: mayor contra Opera", v, o, .01 * abs(o), "Tolerancia 1%: el mayor incluye ingresos que no pasan por Opera.")
    if I.hay_reservas and cx.i.historia.get("rooms"):
        c("Noches: reservas contra History & Forecast", I.noches("hab"), I.opera("rooms", 0) , 0.5, "Con cortesías y uso de casa.")
    if getattr(G, "res", None):
        for x, t in (("A", cx.tA), ("P", cx.tP)):
            c(f"Cuentas sin línea en el P&L, {t}", G.sin_linea[x], 0.0)
    for que, a, b, nota in [*E.controles(), *(x for z in mas for x in z.controles())]:
        c(que, a, b, nota=nota)
    return C


def h_controles(cx, C) -> Hoja:
    H = Hoja("controles", "Controles", "Resumen", "Lo que tiene que calzar. VER = hay una diferencia por explicar.",
             [("Control", "t", 58), ("Un lado", "usd2", 16), ("Otro lado", "usd2", 16), ("Diferencia", "usd2", 14), ("Estado", "est", 10), ("Nota", "t", 70)])
    H.sec("CONTROLES")
    for x in C:
        H.fila([x["que"], x["a"], x["b"], x["dif"], x["est"], x["nota"]])
    H.sec("DE DÓNDE SALE CADA COSA")
    f = cx.fuente
    org = lambda x: {"gl": cx.i.version.get(x, ""), "mayor": "Audit Report (no hay Pre-Cierre)"}.get(f.get(x), "Sin datos para el mes")
    for n, v in ((cx.tA, org("A")), (cx.tP, org("P")), ("Budget", org("B")), ("Forecast", org("F")),
                 ("Audit Report", ", ".join(f"{m[1]:02d}/{m[0]}" for m in cx.meses) or "ninguno"),
                 ("Tipo de cambio", " · ".join(f"{m[1]:02d}/{m[0]}: {cx.i.tc[m]:,.2f}" if cx.i.tc.get(m) else f"{m[1]:02d}/{m[0]}: el de cada asiento" for m in cx.meses))):
        H.fila([n, None, None, None, None, v])
    for a in cx.i.avisos:
        H.nota(a)
    return H


def h_resumen(cx, I, G, HH, C) -> Hoja:
    """La hoja que se lee primero: resultado, departamentos, lo que se pasó, ingresos y hallazgos."""
    fc = cx.fuente.get("F")
    H = Hoja("resumen", f"Resumen de {cx.nom_mes} {cx.i.anio}", "Resumen", "Lo que hay que saber del mes en una hoja. USD.",
             [("", "t", 46), (cx.tP, "usd"), (cx.tA, "usd"), ("Budget", "usd"), ("Var vs Budget", "usd"), ("%", "pct", 9), ("Forecast", "usd"), ("Var vs Forecast", "usd"), ("%", "pct", 9), ("Estado", "est", 17), ("Nota", "t", 80)])
    S = lambda cl: {x: cx.suma(x, cl) for x in "PABF"}
    v = lambda t, e=None, nota="", s=1: [s * t["P"], s * t["A"], s * t["B"], s * (t["A"] - t["B"]), div(s * (t["A"] - t["B"]), abs(t["B"])), s * t["F"], s * (t["A"] - t["F"]), div(s * (t["A"] - t["F"]), abs(t["F"])), e, nota]
    H.sec("1. EL MES")
    ing = {x: I.total[x] for x in "PABF"}
    # Sin Budget no hay contra qué decir que el mes quedó por debajo.
    bajo = lambda a, b: None if not cx.fuente.get("B") else "OK" if a >= b else "POR DEBAJO"
    est_i = bajo(ing["A"], .9 * ing["B"])
    H.fila(["Ingresos", *v(ing, est_i)], t="sub")
    T = []
    GF = {4: "var", 5: "varp", 7: "var", 8: "varp"}
    # El crédito de reparto NO va en un renglón propio. Owner, 2026-12-17/18: *«por
    # ninguna razón deben aparecer solos en los detalles y reportes»*. Se reparte
    # dentro del costo, la planilla y el opex del departamento que lo origina, en
    # la proporción de su propio gasto, para que ese departamento quede en cero
    # dentro de cada renglón y no en uno aparte.
    rep = {cl: {x: 0.0 for x in "PABF"} for cl in "567"}
    for d in {k[0] for k in cx.agg if k[1] == "R"}:
        for x in "PABF":
            r = cx.suma(x, "R", d=d)
            if abs(r) < .005:
                continue
            base = {cl: cx.suma(x, cl, d=d) for cl in "567"}
            tot = sum(base.values())
            if abs(tot) < .005:
                rep["7"][x] += r          # sin gasto propio ese mes: va al opex
                continue
            for cl in "567":
                rep[cl][x] += r * base[cl] / tot
    for cl, n in (("5", "Costo de ventas"), ("6", "Planilla"), ("7", "Opex")):
        t = {x: S(cl)[x] + rep[cl][x] for x in "PABF"}
        T.append(t)
        H.fila([n, *v(t, cx.estado(t) or None)], n=1, f=GF)
    gop = {x: ing[x] - sum(t[x] for t in T) for x in "PABF"}
    H.fila(["GOP", *v(gop, bajo(gop["A"], gop["B"]))], t="tot")
    pr = S("8")
    H.fila(["Gastos de la propiedad", *v(pr, cx.estado(pr))], n=1, f=GF)
    net = {x: gop[x] - pr[x] for x in "PABF"}
    H.fila(["RESULTADO NETO", *v(net, bajo(net["A"], net["B"]))], t="tot")
    if not cx.fuente.get("B"):
        H.nota("El Budget elegido está en cero para este mes: " + ("el estado se mide sólo contra Forecast." if fc else "sin Budget ni Forecast no hay estado."))
    elif not fc:
        H.nota("El Forecast elegido está en cero para este mes: el estado se mide sólo contra Budget. Elija otra versión arriba.")

    H.sec("2. POR DEPARTAMENTO: gasto total, sin ingreso")
    for d in cx.deptos("5678R"):
        ks = [k for k in cx.agg if k[0] == d and k[1] != "4"]
        t = {x: sum(cx.agg[k][x] for k in ks) for x in "PABF"}
        if any(abs(y) >= .5 for y in t.values()):
            n = collections.Counter(cx.estado(cx.agg[k]) for k in ks if k[1] != "R")
            s = lambda e, uno, mas: f"{n[e]} {uno if n[e] == 1 else mas}"
            nota = ", ".join(x for x in (n["SE PASÓ"] and s("SE PASÓ", "cuenta pasada", "cuentas pasadas"), n["SIN PRESUPUESTO"] and f"{n['SIN PRESUPUESTO']} sin presupuesto",
                                         n["REVISAR"] and f"{n['REVISAR']} por revisar", n["FALTA?"] and f"{n['FALTA?']} que pueden faltar") if x)
            H.fila([dnom(d), *v(t, cx.estado(t), nota)], n=1, f=GF)

    H.sec("3. LAS 15 CUENTAS QUE MÁS SE PASARON")
    X = sorted(((k, t) for k, t in cx.agg.items() if k[1] in "5678" and cx.estado(t) in ("SE PASÓ", "SIN PRESUPUESTO")), key=lambda x: -(x[1]["A"] - x[1]["B"]))[:15]
    for (d, cl, c), t in X:
        H.fila([f"{dnom(d)} · {c} {cx.cnom(d, c)}", *v(t, cx.estado(t), cx.motivo(d, c, 2))], n=1, f=GF)

    H.sec("4. INGRESOS Y COBROS")
    am = cx.am
    P = {"A": am, "B": "B", "F": "F"}
    noc, pax = I.noc, I.pax

    def ind(nm, fn, fm, nota=""):
        a, b, f = (fn(x) for x in "ABF")
        u = {j: fm for j in (1, 2, 3, 4, 6, 7)}
        H.fila([nm, None, a, b, a - b if b else None, None if fm == "pct" else div(a - b, abs(b)) if b else None, f, a - f if f else None, None if fm == "pct" else div(a - f, abs(f)) if f else None, None, nota], n=1, f=u)
    ind("Noches que pagan", lambda x: noc[P[x]], "n1", "" if I.hay_reservas else "De FinPlan: no hay reservas de Opera para el mes.")
    ind("% de ocupación pagada", lambda x: div(noc[P[x]], I.disp[P[x]]), "pct", f"Aparte: {I.noches('hab', ('Cortesía',)):,.0f} noches de cortesía y {I.noches('hab', ('Uso de casa',)):,.0f} de uso de casa." if I.hay_reservas else "")
    ind("ADR (habitaciones por noche)", lambda x: div(I.lin["Habitaciones"][x], noc[P[x]]), "usd2")
    ind("Ingreso total por noche ocupada", lambda x: div(I.total[x], noc[P[x]]), "usd2")
    ind("Ingreso total por pax", lambda x: div(I.total[x], pax[P[x]]), "usd2")
    ind("F&B por pax", lambda x: div(I.lin["Food"][x] + I.lin["Beverage"][x], pax[P[x]]), "usd2")
    ind("Beverage ÷ Food", lambda x: div(I.lin["Beverage"][x], I.lin["Food"][x]), "pct")
    ind("Sustainability fee por pax", lambda x: div(I.lin["Sustainability Fee"][x], pax[P[x]]), "usd2", f"Tarifa: ${TARIFA_SUSTAINABILITY:,.0f} por pax por noche.")
    ind("Food cost %", lambda x: div(G.fb[x]["fc"], G.fb[x]["fr"]), "pct")
    ind("Beverage cost %", lambda x: div(G.fb[x]["bc"], G.fb[x]["br"]), "pct")
    for nm, w, nota in (
            ("Comisiones de tarjeta", I.com_tarjeta, f"{div(I.com_tarjeta, I.total['A']):.2%} del ingreso."),
            ("Comisiones a agencias registradas", I.com_agencias, f"{div(I.com_agencias, I.total['A']):.2%} del ingreso. " + (f"Implícita en la tarifa neta: {m0(I.comision_implicita)}." if I.hay_reservas else "")),
            ("10% de servicio registrado", I.serv_reg, f"Recalculado: {m0(I.serv_cal)}. Propinas extra: {m0(I.extra)}."),
            ("Cobrado en el mes", I.cobrado, f"Depósitos recibidos {m0(I.dep['Recibido'])}, aplicados {m0(-I.dep['Aplicado a estadías'])}, cambio del mes {m0(I.dep_cambio)}."),
            ("Facturado a huéspedes", I.facturado, f"Aplicado: {m0(I.aplicado)}. Diferencia: {m0(I.facturado - I.aplicado)}."),
            ("Ajustes de ingreso en Opera", I.aj_total, f"{len(I.AJ)} líneas. Quién los hizo: " + ("hoja Quién ajustó." if cx.i.ajustes else "falta el reporte de ajustes de Opera."))):
        H.fila([nm, None, w, *[None] * 7, nota], n=1)

    alta = [x for x in HH if x.pr == "ALTA"]
    H.sec(f"5. HALLAZGOS DE PRIORIDAD ALTA: {len(alta)} de {len(HH)}")
    for x in alta:
        H.fila([f"{x.tipo} · {dnom(x.d)} {x.c}", None, x.usd, *[None] * 6, x.pr, x.que], n=1)

    ver = [x for x in C if x["est"] != "OK"]
    H.sec(f"6. CONTROLES: {len(C) - len(ver)} de {len(C)} calzan")
    for x in ver:
        H.fila([x["que"], None, x["dif"], *[None] * 6, "VER", x["nota"]], n=1, f={2: "usd2"})
    return H


def armar(ins: Insumos) -> dict:
    """El reporte completo. La pantalla y el Excel reciben esto mismo."""
    cx = Contexto(ins)
    I, G = Ingresos(cx), Gastos(cx)
    dep = G.hojas_depto()
    HH = buscar(cx, I, G)
    E = Estados(cx, G.mayor)
    est = E.hojas()
    R = Repartos(cx, E, G.mayor)
    rep = R.hojas()
    Pf = Profit(cx, G.mayor)
    est.insert(1, Pf.hoja())         # al lado del P&L del mes
    Vf = VsForecast(cx, G.mayor)
    est.insert(2, Vf.hoja())         # y a su lado, contra el Forecast
    C = controles(cx, I, G, E, R, Pf, Vf)
    hojas = [h_resumen(cx, I, G, HH, C), h_hallazgos(cx, HH), *dep, *est, *Reportes(cx, E, G.mayor).hojas(), *rep, *I.hojas(), *G.hojas(), h_controles(cx, C)]
    tres = lambda g: (g("A"), *(g(x) if cx.fuente.get(x) else None for x in "BF"))
    tarjeta = lambda t, g, f="usd", gasto=False: dict(zip(("t", "a", "b", "fc", "f", "gasto"), (t, *tres(g), f, gasto)))
    gas = lambda cl: lambda x: cx.suma(x, cl)
    col = {"A": cx.am, "B": "B", "F": "F"}
    hay = {x: bool(cx.fuente.get(x)) for x in "FB"}
    return dict(
        anio=ins.anio, mes=ins.mes, nombre_mes=cx.nom_mes, hotel=ins.hotel,
        tarjetas=[tarjeta("Ingresos", lambda x: I.total[x]), tarjeta("Costo", gas("5"), gasto=True),
                  tarjeta("Planilla", gas("6"), gasto=True), tarjeta("Opex", gas("7"), gasto=True),
                  tarjeta("GOP", lambda x: I.total[x] - cx.suma(x, "567R")),
                  tarjeta("Ocupación pagada", lambda x: None if x == "A" and not ins.reservas and not I.noc[cx.am]
                          else div(I.noc[col[x]], I.disp[col[x]]), "pct")],
        hallazgos=dict(total=len(HH), alta=sum(x.pr == "ALTA" for x in HH), media=sum(x.pr == "MEDIA" for x in HH)),
        repartos=R.resumen(),
        controles=dict(total=len(C), ver=sum(x["est"] != "OK" for x in C)),
        umbral=dict(usd=ins.umbral_usd, pct=ins.umbral_pct), version=ins.version, avisos=ins.avisos,
        hojas=[marcar(marcar_versiones(h.json(), cx.tA, ins.anio), cx.tP, hay, ins.umbral_usd) for h in hojas],
        # Sólo para el Excel: la API no lo manda a la pantalla, que ya lo tiene adentro de cada cuenta.
        movimientos=G.mayor.planos())
