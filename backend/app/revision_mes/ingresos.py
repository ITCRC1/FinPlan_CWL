# -*- coding: utf-8 -*-
"""Revisión del Mes: ingresos, habitaciones, cobros, propinas y ajustes.

Owner, 2026-12-16: *«valida los ingresos, cuánto se cobró por habitación ocupada,
por pax»* · *«las cortesías e inhouse que vengan separadas de las pagadas»* ·
*«que todo el ingreso del mes de alguna manera pegue con lo que se aplicó»*.

⚠️ **Los promedios van sobre noches que PAGAN**, igual que el resto de FinPlan.

⚠️ **Sin nombres de huéspedes.** Las reservas de Pacing los traen; de acá no sale
ninguno. Sólo salen agencias y bloques de grupo.
"""
from __future__ import annotations

import collections
import re
from datetime import date, timedelta

from app.revision_mes.base import AB, REPARTO, Contexto, Hoja, div, dnom, fechas_del_mes, norm

GRUPOS_INGRESO = [
    ("Habitaciones", "4000", "4099"), ("Food", "4110", "4110"), ("Beverage", "4120", "4131"),
    ("F&B misceláneos", "4132", "4132"), ("Spa", "4200", "4299"), ("Gift Shop", "4300", "4399"),
    ("Tours", "4400", "4499"), ("Transporte", "4500", "4599"), ("Innoceana", "4600", "4699"),
    ("Lavandería", "4700", "4799"), ("Sustainability Fee", "4880", "4880"),
    ("Cancelaciones y otros", "4800", "4998")]
NOMBRES_INGRESO = [g for g, _, _ in GRUPOS_INGRESO]


def grupo(c: str, d: str = "") -> str:
    if c in REPARTO:
        return "Reparto interno"
    # El Budget carga transporte en 4400-0152: manda el departamento.
    if d == "0152":
        return "Transporte"
    if d == "0155":
        return "Innoceana"
    return next((g for g, a, b in GRUPOS_INGRESO if a <= c <= b), "Cancelaciones y otros")


# ── Habitaciones ─────────────────────────────────────────────────────────────
#: Tipo de Opera → los dos dígitos con que FinPlan y el mayor lo llaman.
TIPO_OPERA = {"CCDVK": "01", "CDVDB": "02", "AV2QB": "03", "SSQBC": "04", "THKB": "05", "5ETHKB": "06"}
TIPOS = sorted(TIPO_OPERA.values())
#: Tercer segmento de la 4000.
CANAL_MAYOR = {"002": "Directo", "003": "Página web", "004": "OTA (Booking, Expedia)",
               "005": "Agencia grupos", "006": "Agencia individual", "020": "Agencia individual"}
OTA = "OTA (Booking, Expedia)"
SEGMENTOS = ["Directo", "Página web", OTA, "Agencia individual", "Agencia grupos"]
SIN_SEGMENTO = ["No show y upsell", "Ajustes de tarifa"]
#: La empresa del grupo: el mayor la trata como agencia y no cobra comisión.
#: ⚠️ Recortado a propósito: Opera entrega la agencia en 18 letras
#: (`C_T_S_NAME`), y con el nombre completo no calzaba ninguna reserva.
CASA = "THE COSTA RICA COL"
#: Un bloque de Opera es «grupo» desde esta cantidad de habitaciones. Con menos
#: suele ser una familia repartida en dos o tres villas.
GRUPO_DESDE = 5
TARIFA_SUSTAINABILITY = 28.0
CONDICION = {"": "Paga", "C": "Cortesía", "H": "Uso de casa"}


def _agencia(ch: str) -> str:
    return re.sub(r"^[CTS]\s*-\s*", "", (ch or "").strip()).upper()


def noches_de_reservas(reservas, anio: int, mes: int) -> list[dict]:
    """Una fila por reserva y noche del mes. Sin canceladas, no show ni pseudo-habitaciones."""
    dias = {d.isoformat() for d in fechas_del_mes(anio, mes)}
    bloque = collections.Counter()
    vivas = [r for r in reservas if r.st == "A" and (r.room_type or "").upper() != "PI"]
    for r in vivas:
        if r.grupo:
            bloque[r.grupo] += r.rms or 1
    fuera = []
    for r in vivas:
        try:
            a = date.fromisoformat(r.arr)
        except (TypeError, ValueError):
            continue
        ag, fl = _agencia(r.ch), (r.fl or "").strip()[:1].upper()
        es_g = bool(r.grupo) and bloque[r.grupo] >= GRUPO_DESDE
        if es_g:
            seg = "Agencia grupos"
        elif ag == "SYX" or "SYNXIS" in ag:
            seg = "Página web"
        elif ag == "BDC" or re.search(r"EXPEDIA|BOOKING\.?COM|HOTELBEDS|AIRBNB", ag):
            seg = OTA
        elif ag in ("", "DIRECTO", "DIRECT") or ag.startswith("STAFF") or (ag.startswith(CASA) and fl):
            seg = "Directo"
        else:
            seg = "Agencia individual"
        for i in range(r.nts or 0):
            f = (a + timedelta(days=i)).isoformat()
            if f in dias:
                fuera.append(dict(dia=int(f[8:]), tipo=TIPO_OPERA.get((r.room_type or "").upper(), "??"),
                                  hab=r.rms or 1, pax=r.pax or 0, rev=float(r.tarifa_noche or 0),
                                  rate=r.rate or "", grupo=r.grupo if es_g else "",
                                  cond=CONDICION.get(fl, "Paga"), seg=seg,
                                  casa=ag.startswith(CASA) and not fl))
    return fuera


# ── Cobros: las cuentas del balance ──────────────────────────────────────────
DEPOSITOS, HUESPEDES, CXC = "2000-0001-003-161", "1000-0001-004-200", "1000-0001-004-203"
IVA, SERVICIO, EXTRAS = "2000-0001-005-001-207", "2000-0001-003-188-001", "2000-0001-003-188-003"
CAJAS = ("1000-0001-001", "1000-0001-002")
BANCO = [("1000-0001-001-024-001", "Caja en dólares"),
         ("1000-0001-002-001-006-01", "Tarjetas BCR"), ("1000-0001-002-001-006-02", "Tarjetas BAC"),
         ("1000-0001-002-001-006-03", "Tarjetas BNCR"), ("1000-0001-002-001-006-04", "Tarjetas LAFISE"),
         ("1000-0001-002-001-001", "BCR dólares (transferencias)"), ("1000-0001-002-001-002", "BNCR dólares"),
         ("1000-0001-002-001-003", "BAC dólares")]
PAGO = {"3701": "Efectivo", "3717": "Tarjeta Amex", "3748": "Tarjeta Amex", "3721": "Tarjeta MasterCard",
        "3737": "Tarjeta MasterCard", "3752": "Tarjeta MasterCard", "3722": "Tarjeta Visa",
        "3738": "Tarjeta Visa", "3753": "Tarjeta Visa", "3768": "Tarjeta Visa", "3740": "Transferencia",
        "3726": "Compra en línea", "3775": "Compra en línea"}
ORDEN_PAGO = ["Tarjeta Visa", "Tarjeta MasterCard", "Tarjeta Amex", "Compra en línea", "Prepago en línea",
              "Transferencia", "Efectivo", "Adelanto registrado a mano", "Otro código Opera",
              "Devoluciones y otros"]
TARJETAS = (("Tarjetas BAC", "7120-0180-804"), ("Tarjetas BNCR", "7120-0180-801"),
            ("Tarjetas LAFISE", "7120-0180-803"), ("Tarjetas BCR", "7120-0180-802"))
DEP, HUE, COB = "Depósitos anticipados", "Cuenta de huéspedes", "Cuentas por cobrar"


def banco(cta: str) -> str:
    return next((n for c, n in BANCO if cta.startswith(c)), "Otra cuenta " + cta[:21])


#: Hasta octubre 2026 la interfaz escribía el medio de pago con palabras («PAYMENT
#: BNCR USD VISA»); desde noviembre, con el código de Opera («3722»).
PAGO_TEXTO = [(r"VISA", "Tarjeta Visa"), (r"AMEX", "Tarjeta Amex"), (r"\bMC\b|MASTER", "Tarjeta MasterCard"),
              (r"WIRE|TRANSF", "Transferencia"), (r"COMPRAC|COMMERCE|SMARTB", "Compra en línea"),
              (r"CASH|EFECTIVO", "Efectivo")]


def tipo_de_pago(texto: str) -> str:
    u = norm(texto)
    if "PREPAGO NO" in u:
        return "Prepago en línea"
    if "REGISTRO MANUAL" in u:
        return "Adelanto registrado a mano"
    m = re.search(r"(37\d\d)\D*$", texto) or re.search(r"\b(37\d\d)\b", texto)
    if m:
        return PAGO.get(m[1], "Otro código Opera")
    if "PAYMENT" in u:
        return next((n for r, n in PAGO_TEXTO if re.search(r, u)), "Otro código Opera")
    return "Devoluciones y otros"


def codigo_propina(texto: str) -> str:
    """1053 = 10% de servicio · 1054 = extra de F&B · 1055 = extra de operación.

    Hasta octubre 2026 la línea venía con el nombre y sin el código.
    """
    u = norm(texto)
    return (u[:4] if u[:4].isdigit() else "1053" if u.startswith("F&B SERVICE CHARGE")
            else "1054" if u.startswith("F&B EXTRA TIPS") else "1055" if u.startswith("EXTRA TIPS-OPERATION")
            else "otro")


def de_opera(N) -> set[str]:
    """Los asientos que escribe la interfaz de Opera: «OPL - Ingresos Opera/Simphony
    30/09/2026» hasta octubre 2026, «COWLCR - Ingresos 27/11/2026» desde noviembre.

    Uno por día. El resto de los asientos que tocan ingreso (intereses, ajustes,
    traslados, repartos) los hace contabilidad y no se le facturan a nadie.
    """
    return {l.as_ for l in N if l.o == "CON" and re.search(r"- Ingresos\b.*\d\d/\d\d/\d{4}", l.desc)}


def base_de_cobros(N) -> list[dict]:
    """Cada línea de depósitos, huéspedes, cuentas por cobrar, IVA y propinas, con su concepto.

    `v` es crédito − débito, en USD.

    ⚠️ **La interfaz registró de dos formas.** Hasta octubre 2026 los pagos iban
    DENTRO del asiento del ingreso (líneas «PAYMENT»); desde noviembre van aparte,
    desde bancos. Sin separarlos, un depósito cobrado se leería como un depósito
    aplicado, que es lo contrario.
    """
    por_asiento = collections.defaultdict(list)
    for l in N:
        por_asiento[l.as_].append(l)
    opera = de_opera(N)
    es_pago = lambda l: "PAYMENT" in l.prov.upper()
    fuera = []

    def poner(l, led, co, v, bk="", tp=""):
        fuera.append(dict(led=led, co=co, f=l.f, as_=l.as_, bk=bk, tp=tp, v=v))

    for l in N:
        if l.cl not in "123":
            continue
        op, c, t = l.as_ in opera, l.cta, l.desc
        pago = es_pago(l)
        if c.startswith(DEPOSITOS):
            led = DEP
        elif c.startswith(HUESPEDES):
            led = HUE
        elif c.startswith(CXC):
            led = COB
        elif not op or (pago and c.startswith(CAJAS)):
            continue
        else:
            led = ("IVA" if c.startswith(IVA) else "10% de servicio" if c.startswith(SERVICIO)
                   else "Propinas extra" if c.startswith(EXTRAS) else "Otras cuentas")
        v = -l.usd
        if led == DEP:
            co = ("Recibido" if v > 0 else "Devuelto o reversado") if pago or l.o != "CON" \
                else "Aplicado a estadías" if op else "Asientos contables"
        elif led == HUE:
            co = ("Cobrado en el hotel" if pago or l.o == "BAN" else "Cargos de estadía" if op and v < 0
                  else "Créditos de Opera" if op else "Pasado a cuentas por cobrar" if "CxC" in t
                  else "Ajuste manual del saldo" if "INHOUSE" in t.upper() else "Otros")
        elif led == COB:
            co = ("Facturado a agencias" if op or "CxC" in t else "Cobrado" if "Cobros" in t
                  else "Diferencial y otros")
        else:
            co = "Ingresos de Opera"
        bk = tp = ""
        if co in ("Recibido", "Devuelto o reversado", "Cobrado en el hotel", "Cobrado"):
            bs = [x for x in por_asiento[l.as_] if x.cta.startswith(CAJAS)]
            ig = [x for x in bs if x.prov == l.prov and abs(x.usd - v) < .01] or bs
            bk = banco(ig[0].cta) if ig else "Sin banco"
            tp = "Transferencia" if led == COB else tipo_de_pago(l.prov)
        poner(l, led, co, v, bk, tp)

    # Lo que el huésped pagó en el hotel, en el formato viejo: el banco entra en
    # el asiento del día y la cuenta de huéspedes ya sale neta de ese pago. Se
    # separa, para que el pago se vea como cobro y no como un crédito cualquiera.
    for a in opera:
        ya = collections.Counter(round(-l.usd, 2) for l in por_asiento[a]
                                 if es_pago(l) and l.cta.startswith((DEPOSITOS, HUESPEDES, CXC)))
        for l in por_asiento[a]:
            if es_pago(l) and l.cta.startswith(CAJAS):
                k = round(l.usd, 2)
                if ya[k] > 0:
                    ya[k] -= 1
                    continue
                poner(l, HUE, "Cobrado en el hotel", l.usd, banco(l.cta), tipo_de_pago(l.prov))
                poner(l, HUE, "Créditos de Opera", -l.usd)
        # El pago que Opera juntó con otro en una sola línea de banco: ya está en
        # su ledger, así que se descuenta de lo del hotel para no contarlo dos veces.
        for l in por_asiento[a]:
            if es_pago(l) and l.cta.startswith((DEPOSITOS, HUESPEDES, CXC)) and ya[round(-l.usd, 2)] > 0:
                ya[round(-l.usd, 2)] -= 1
                bs = [x for x in por_asiento[a] if x.cta.startswith(CAJAS) and x.prov == l.prov]
                poner(l, HUE, "Cobrado en el hotel", l.usd, banco(bs[0].cta) if bs else "Sin banco",
                      tipo_de_pago(l.prov))
                poner(l, HUE, "Créditos de Opera", -l.usd)
    return fuera


# ── El cálculo ───────────────────────────────────────────────────────────────

class Ingresos:
    """Todo lo de ingresos, calculado una vez. Las hojas y los hallazgos leen de acá."""

    def __init__(self, cx: Contexto):
        self.cx = cx
        i = cx.i
        self.NO = noches_de_reservas(i.reservas, i.anio, i.mes)
        self.hay_reservas = bool(self.NO)
        self.lin = {g: dict(P=0.0, A=0.0, B=0.0, F=0.0) for g in NOMBRES_INGRESO}
        for (d, cl, c), t in cx.agg.items():
            if cl == "4":
                for x in "PABF":
                    self.lin[grupo(c, d)][x] -= t[x]
        self.linm = {m: collections.Counter() for m in cx.meses}
        for m in cx.meses:
            for l in i.mayor[m]:
                if l.cl == "4" and l.a not in REPARTO:
                    self.linm[m][grupo(l.a, l.d)] -= l.usd
        self.total = {x: sum(v[x] for v in self.lin.values()) for x in "PABF"}
        self.totalm = {m: sum(self.linm[m].values()) for m in cx.meses}
        self._noches()
        self._habitaciones()
        self._cobros()
        self._propinas()
        self._ajustes()
        self._comisiones()
        self.seg = self._por_segmento() if self.hay_reservas else []
        self.comision_implicita = sum(s["com"] for s in self.seg)
        self.grupo_opera = sum(n["rev"] for n in self.NO if n["grupo"])
        self.grupo_mayor = self.h(seg="Agencia grupos")
        self.sf_por_pax = div(self.lin["Sustainability Fee"]["A"], self.pax[cx.am])

    # -- insumos --------------------------------------------------------------
    def noches(self, que, cond=None, **k):
        return sum(n[que] for n in self.NO if (cond is None or n["cond"] in cond)
                   and all(n[a] == b for a, b in k.items()))

    def _noches(self):
        cx, i = self.cx, self.cx.i
        self.noc, self.pax, self.disp = {}, {}, {}
        for k in [*cx.meses, cx.am, "B", "F"]:
            e = i.noches.get(k) or {}
            self.noc[k], self.pax[k] = float(e.get("noches") or 0), float(e.get("pax") or 0)
            self.disp[k] = float(e.get("disponibles") or 0)
        if self.hay_reservas:
            self.noc[cx.am] = self.noches("hab", ("Paga",))
            self.pax[cx.am] = self.noches("pax", ("Paga",))
        un = sum(t.get("unidades") or 0 for t in i.tipos)
        self.disp[cx.am] = (un * cx.dias) or self.disp[cx.am] or self.disp["B"]

    def _habitaciones(self):
        """Ingreso de la 4000 por (mes, segmento, tipo)."""
        cx = self.cx
        self.hab = collections.Counter()
        visto = collections.defaultdict(set)
        for n in self.NO:
            if n["cond"] == "Paga":
                visto[(n["dia"], n["tipo"])].add(n["seg"])
        for m in cx.meses:
            for l in cx.i.mayor[m]:
                if l.a != "4000":
                    continue
                s = (l.seg + ["00"] * 7)[:7]
                if s[2] == "001":
                    seg = tip = "Ajustes de tarifa"
                elif s[2] in CANAL_MAYOR:
                    seg, tip = CANAL_MAYOR[s[2]], s[6]
                    # Una línea «web» de un día y tipo donde Opera sólo tuvo
                    # reservas de OTA es de la OTA: el mayor las confunde.
                    z = visto.get((int(s[5]) if s[5].isdigit() else 0, tip), set())
                    if m == cx.am and seg == "Página web" and OTA in z and seg not in z:
                        seg = OTA
                else:
                    seg = tip = "No show y upsell"
                self.hab[(m, seg, tip)] -= l.usd

    def h(self, m=None, seg=None, tip=None) -> float:
        m = m or self.cx.am
        return sum(v for (mm, s, t), v in self.hab.items()
                   if mm == m and (seg is None or s == seg) and (tip is None or t == tip))

    def c(self, led, co=None, **k) -> float:
        """Crédito − débito de un ledger."""
        return sum(x["v"] for x in self.BC if x["led"] == led and (co is None or x["co"] == co)
                   and all(x[a] == b for a, b in k.items()))

    def opera(self, kind, idx) -> float:
        return sum(float(v[idx] or 0) for v in (self.cx.i.historia.get(kind) or {}).values())

    def _tipos(self):
        """(código, nombre, Budget) de cada villa. El nombre es el que FinPlan tiene configurado."""
        bt = {str(t["codigo"])[-2:]: t for t in self.cx.i.tipos}
        nombre = lambda s: self.cx.i.villas.get(s) or (bt.get(s) or {}).get("tipo") or f"Tipo {s}"
        return [(s, nombre(s), bt.get(s) or {}) for s in TIPOS]

    def _por_segmento(self):
        """Directo · la casa · web · OTA · agencias. La casa sale de «agencias» con lo de sus reservas."""
        rack, cm = self.cx.i.rack, self.cx.i.comision
        casa = [n for n in self.NO if n["casa"]]
        cn, cu = sum(n["hab"] for n in casa), sum(n["rev"] for n in casa)
        rk = lambda X: sum(n["hab"] * (rack.get(n["tipo"]) or 0) for n in X)
        pg = [n for n in self.NO if n["cond"] == "Paga" and not n["casa"]]
        fuera = []
        for nm, segs, pc in (("Directo", ["Directo"], 0.0), ("The Costa Rica Collection", None, 0.0),
                             ("Página web", ["Página web"], 0.0), (OTA, [OTA], cm.get("OTA") or 0.0),
                             ("Agencias (individual y grupos)", ["Agencia individual", "Agencia grupos"],
                              cm.get("TA") or 0.0)):
            if segs is None:
                noc, usd, rr = cn, cu, rk(casa)
            else:
                X = [n for n in pg if n["seg"] in segs]
                noc, rr = sum(n["hab"] for n in X), rk(X)
                usd = sum(self.h(seg=s) for s in segs) - (cu if "Agencia individual" in segs else 0)
            fuera.append(dict(nm=nm, n=noc, usd=usd, rack=rr, pc=pc,
                              com=div(usd, 1 - pc) - usd if noc else 0.0))
        return fuera

    def _cobros(self):
        self.BC = base_de_cobros(self.cx.N)
        c = self.c
        op = de_opera(self.cx.N)
        #: Ingreso que no pasó por Opera: intereses, ajustes y traslados de contabilidad.
        self.contable = collections.Counter()
        for l in self.cx.N:
            if l.cl == "4" and l.a not in REPARTO and l.as_ not in op:
                self.contable[l.desc] -= l.usd
        self.factura = [("Ingreso del mes según el mayor", self.totalm.get(self.cx.am, self.total["A"])),
                        ("− Registrado por contabilidad, fuera de Opera", -sum(self.contable.values())),
                        ("+ IVA", c("IVA")), ("+ 10% de servicio", c("10% de servicio")),
                        ("+ Propinas extra", c("Propinas extra"))]
        self.aplica = [("Depósitos anticipados aplicados", -c(DEP, "Aplicado a estadías")),
                       ("Cuenta de huéspedes (se paga en el hotel o pasa a cuentas por cobrar)",
                        -c(HUE, "Cargos de estadía") - c(HUE, "Créditos de Opera")),
                       ("Facturado a agencias ese mismo día", -sum(x["v"] for x in self.BC if x["led"] == COB and x["as_"] in op)),
                       ("Otras cuentas", -c("Otras cuentas"))]
        self.facturado, self.aplicado = (sum(v for _, v in x) for x in (self.factura, self.aplica))
        self.dep = {k: c(DEP, k) for k in ("Recibido", "Devuelto o reversado", "Aplicado a estadías", "Asientos contables")}
        self.dep_cambio = sum(self.dep.values())
        self.hue = {k: -c(HUE, k) for k in ("Cargos de estadía", "Créditos de Opera", "Cobrado en el hotel",
                                            "Pasado a cuentas por cobrar", "Ajuste manual del saldo", "Otros")}
        self.cxc = {k: -c(COB, k) for k in ("Facturado a agencias", "Cobrado", "Diferencial y otros")}
        self.cxc_cambio = sum(self.cxc.values())
        s = lambda k: tuple(self.cx.i.saldos.get(k) or (None, None))   # noqa: E731
        self.cierre = [(n, s(k)[0], cambio, s(k)[1]) for n, k, cambio in (
            (DEP, "deposito", self.dep_cambio), (HUE, "guest", sum(self.hue.values())), (COB, "ar", self.cxc_cambio))]
        self.cobrado = sum(self._cob())
        self.por_banco = {b: sum(self._cob(bk=b)) for b in {x["bk"] for x in self.BC if x["bk"]}}

    def _cob(self, **k):
        c = self.c
        return [c(DEP, "Recibido", **k) + c(DEP, "Devuelto o reversado", **k),
                c(HUE, "Cobrado en el hotel", **k), c(COB, "Cobrado", **k)]

    def _propinas(self):
        cx = self.cx
        fd = collections.Counter()
        for l in cx.N:
            fecha = (l.desc[-10:] if "Ingresos" in l.desc and re.match(r"\d\d/\d\d/\d{4}$", l.desc[-10:])
                     else None)
            if l.cl == "4" and l.a[:2] == "41":
                fd[(fecha or "Ajuste manual", "f" if l.a == "4110" else "b")] -= l.usd
            elif l.cta.startswith("2000-0001-003-188-00") and fecha:
                fd[(fecha, codigo_propina(l.prov))] -= l.usd
        dias = sorted({k[0] for k in fd if k[0][0].isdigit()}, key=lambda x: (x[6:], x[3:5], x[:2]))
        if any(k[0] == "Ajuste manual" for k in fd):
            dias.append("Ajuste manual")
        self.prop = []
        for d in dias:
            fo, bv, reg, e1, e2 = (fd[(d, k)] for k in ("f", "b", "1053", "1054", "1055"))
            cal = (fo + bv) * .1 if d[0].isdigit() else 0.0
            aj = sum(v for (dd, k), v in fd.items() if dd == d and k not in ("f", "b", "1053", "1054", "1055"))
            self.prop.append([d, fo, bv, fo + bv, cal, reg, reg - cal, div(reg, fo + bv), e1, e2, aj, e1 + e2 + aj])
        self.prop_t = [sum(f[j] for f in self.prop) for j in range(1, 12)]
        self.prop_t[6] = div(self.prop_t[4], self.prop_t[2])
        self.serv_cal, self.serv_reg, self.extra = self.prop_t[3], self.prop_t[4], self.prop_t[10]

    @staticmethod
    def es_ajuste(l) -> bool:
        """Código 6000-6999 de Opera en una línea de ingreso: es un ajuste.

        Hasta octubre 2026 venía sin código: «Adjusment Room Charge», «AdjustRest. …».
        """
        return l.cl == "4" and l.a not in REPARTO and bool(re.match(r"^\s*(6\d{3}\b|adjus)", l.prov, re.I))

    def _ajustes(self):
        N = self.cx.N
        self.autores = collections.defaultdict(set)
        for x in self.cx.i.ajustes:
            self.autores[(f"{x['f'][8:]}/{x['f'][5:7]}", x["c"])].add(x["u"])
        self.AJ = sorted([l for l in N if self.es_ajuste(l)], key=lambda l: -l.usd)
        self.aj_total = -sum(l.usd for l in self.AJ)
        self.RV = sorted([l for l in N if l.cl == "4" and l.a not in REPARTO and l.usd >= 20
                          and not self.es_ajuste(l)], key=lambda l: -l.usd)
        self.manuales = {}
        for l in N:
            if l.o == "CON" and not re.match(r"(COWLCR|OPL) - ", l.desc):
                z = self.manuales.setdefault(l.as_, [0.0, l.f, l.desc])
                z[0] += max(l.usd, 0)

    COMISION = [("COMISIONES A AGENCIAS", ("7080", "7085"), "0110", True),
                ("COMISIONES DE TARJETA", ("7120",), "0180", True),
                ("TRANSFERENCIAS Y BANCOS", ("7020",), "0180", False),
                ("REPRESENTACIÓN (agency fees)", ("7000",), "0190", False),
                ("COMISIONES AL PERSONAL (6010)", ("6010",), None, False)]

    def _comisiones(self):
        cx, ms = self.cx, self.cx.meses
        self.com = []
        for nm, cs, d, suma in self.COMISION:
            det = collections.defaultdict(lambda: [0.0] * len(ms))
            for j, m in enumerate(ms):
                for k, v in cx.porllave[m].items():
                    if k[:4] in cs:
                        det[dnom(cx.depto_de_llave[k]) if cs == ("6010",) else k][j] += v
            self.com.append(dict(nm=nm, det=det, suma=suma, v=[sum(x[j] for x in det.values()) for j in range(len(ms))],
                                 b=cx.suma("B", None, d, cs), f=cx.suma("F", None, d, cs)))
        ult = lambda x: x["v"][-1] if x["v"] and ms and ms[-1] == cx.am else 0.0
        self.com_agencias, self.com_tarjeta = ult(self.com[0]), ult(self.com[1])
        self.venta_agencias = sum(self.h(seg=s) for s in SEGMENTOS[2:])

    # ── hojas ────────────────────────────────────────────────────────────────
    def hojas(self) -> list[Hoja]:
        return [self.h_ingresos(), self.h_noche(), self.h_ocupacion(), self.h_habitaciones(),
                self.h_segmento(), self.h_restaurantes(), self.h_comisiones(), self.h_cobros(),
                self.h_propinas(), self.h_ajustes(), self.h_quien()]

    def h_ingresos(self):
        cx = self.cx
        H = Hoja("ingresos", "Ingresos", "Ingresos",
                 "Por línea y cuenta, sin el reparto interno de Cafetería y Lavandería. USD.",
                 [("Línea / cuenta", "t", 40), (cx.tP, "usd"), (cx.tA, "usd"), ("Budget", "usd"),
                  ("Var vs Budget", "usd"), ("%", "pct", 9), ("Forecast", "usd"), ("Var vs Forecast", "usd"),
                  ("%", "pct", 9), ("% del total", "pct", 10)])
        T = self.total["A"]

        def fila(nm, t, /, **k):
            H.fila([nm, t["P"], t["A"], t["B"], t["A"] - t["B"], div(t["A"] - t["B"], t["B"]), t["F"],
                    t["A"] - t["F"], div(t["A"] - t["F"], t["F"]), div(t["A"], T)], **k)
        for g in NOMBRES_INGRESO:
            if not any(abs(v) >= .5 for v in self.lin[g].values()):
                continue
            fila(g, self.lin[g], t="sub")
            for (d, cl, c), x in sorted(cx.agg.items()):
                if cl == "4" and grupo(c, d) == g and any(abs(v) >= .5 for v in x.values()):
                    fila(f"{c} {cx.cnom(d, c)}", {k: -v for k, v in x.items()}, n=1)
        fila("INGRESO TOTAL", self.total, t="tot")
        return H

    def h_noche(self):
        cx = self.cx
        ks = [m for m in cx.previos if self.noc.get(m)] + [cx.am] + [x for x in "BF" if self.total[x]]
        rot = {**{m: AB[m[1]] for m in [*cx.meses, cx.am]}, "B": "Budget", "F": "Forecast"}
        n = len(ks)
        H = Hoja("noche-pax", "Ingreso por noche y pax", "Ingresos",
                 "Cuánto se cobró por habitación ocupada y por huésped. Noches y pax que pagan, sin cortesías ni "
                 "uso de casa. Los meses sin noches pagadas no salen.",
                 [("", "t", 42)] + [(f"{rot[k]} USD", "usd") for k in ks]
                 + [(f"{rot[k]} por noche", "usd2", 12) for k in ks] + [(f"{rot[k]} por pax", "usd2", 12) for k in ks])
        propio = lambda k: isinstance(k, tuple) and k != cx.am
        val = lambda g, k: self.linm[k][g] if propio(k) else self.lin[g]["A" if k == cx.am else k]
        totk = lambda k: self.totalm[k] if propio(k) else self.total["A" if k == cx.am else k]
        todas = lambda fm: {j: fm for j in range(1, n + 1)}
        por = lambda v: [div(x, self.noc[k]) for x, k in zip(v, ks)] + [div(x, self.pax[k]) for x, k in zip(v, ks)]
        H.sec("BASE")
        H.fila(["Noches que pagan"] + [self.noc[k] for k in ks], f=todas("n1"))
        H.fila(["Pax que pagan (por noche)"] + [self.pax[k] for k in ks], f=todas("n1"))
        if self.hay_reservas:
            for t, co in (("Noches de cortesía", "Cortesía"), ("Noches de uso de casa", "Uso de casa")):
                H.fila([t] + [self.noches("hab", (co,)) if k == cx.am else None for k in ks], f=todas("n1"))
        H.fila(["Noches disponibles"] + [self.disp[k] for k in ks], f=todas("n1"))
        H.fila(["% Ocupación"] + [div(self.noc[k], self.disp[k]) for k in ks], t="sub", f=todas("pct"))
        H.fila(["Pax por habitación"] + [div(self.pax[k], self.noc[k]) for k in ks], f=todas("usd2"))
        H.sec("INGRESO POR LÍNEA")
        for g in NOMBRES_INGRESO:
            v = [val(g, k) for k in ks]
            if any(abs(x) >= .5 for x in v):
                H.fila([g] + v + por(v))
        v = [totk(k) for k in ks]
        H.fila(["INGRESO TOTAL"] + v + por(v), t="tot")
        H.sec(f"SUSTAINABILITY FEE, recalculado a ${TARIFA_SUSTAINABILITY:,.0f} por pax por noche")
        sf = [val("Sustainability Fee", k) for k in ks]
        deb = [self.pax[k] * TARIFA_SUSTAINABILITY for k in ks]
        H.fila(["Debió cobrarse (pax × tarifa)"] + deb)
        H.fila(["Registrado (4880)"] + sf)
        H.fila(["Diferencia"] + [a - b for a, b in zip(sf, deb)])
        H.fila(["Cobrado por pax"] + [div(a, self.pax[k]) for a, k in zip(sf, ks)], t="sub", f=todas("usd2"))
        H.fila(["Cobrado por noche ocupada"] + [div(a, self.noc[k]) for a, k in zip(sf, ks)], t="sub", f=todas("usd2"))
        if cx.i.historia:
            H.sec("¿EL MAYOR CALZA CON OPERA?", "Mayor", "Opera", "Diferencia")
            for t, k, v in (("Habitaciones", "rooms", self.lin["Habitaciones"]["A"]),
                            ("Ingreso total", "total", self.total["A"])):
                if cx.i.historia.get(k):
                    o = self.opera(k, 1)
                    H.fila([t, v, o, v - o], f={1: "usd2", 2: "usd2", 3: "usd2"})
        fe, pp = collections.Counter(), collections.Counter()
        for l in cx.N:
            if l.a == "4880":
                fe[int(l.ref[:2]) if l.ref[:2].isdigit() else 0] -= l.usd
        for x in self.NO:
            if x["cond"] == "Paga":
                pp[x["dia"]] += x["pax"]
        if self.hay_reservas and sum(abs(v) for v in fe.values()) > 1:
            H.sec("Sustainability fee, día por día", "Pax que pagan", "Debió cobrarse", "Registrado", "Diferencia", "Estado")
            for d in range(0, cx.dias + 1):
                if d or abs(fe[0]) > .5:
                    q = fe[d] - pp[d] * TARIFA_SUSTAINABILITY
                    H.fila([f"{d:02d}/{cx.i.mes:02d}/{cx.i.anio}" if d else "Sin fecha de Opera", pp[d],
                            pp[d] * TARIFA_SUSTAINABILITY, fe[d], q, "REVISAR" if abs(q) >= 100 else "OK"],
                           n=1, f={1: "n", 2: "usd2", 3: "usd2", 4: "usd2", 5: "est"})
        return H

    @staticmethod
    def _falta(H):
        H.vacia = "Falta subir las reservas de Opera (Entered On, XML) con las estadías del mes."
        return H

    def h_ocupacion(self):
        cx = self.cx
        H = Hoja("ocupacion", "Ocupación", "Ingresos",
                 f"Por tipo de villa. Pagadas, cortesías y uso de casa por separado. Disponibles = unidades × {cx.dias} días.",
                 [("Tipo de villa", "t", 30), ("Unidades", "n", 9), ("Disponibles", "n", 11), ("Pagadas", "n", 10),
                  ("Cortesía", "n", 10), ("Uso de casa", "n", 10), ("Total ocupadas", "n", 11), ("% pagada", "pct", 10),
                  ("% cortesía", "pct", 10), ("% uso de casa", "pct", 10), ("% total", "pct", 10), ("% Budget", "pct", 10),
                  ("Pagada vs Budget", "pct", 10), ("Pax pagan", "n", 10), ("Pax cortesía", "n", 10), ("Pax casa", "n", 10),
                  ("Pax total", "n", 10)])
        if not self.hay_reservas:
            return self._falta(H)
        C3 = ("Paga", "Cortesía", "Uso de casa")
        tot = collections.Counter()

        def fila(n, x, t="n"):
            hh, pp = [x["h", c] for c in C3], [x["p", c] for c in C3]
            d = x["d"]
            H.fila([n, x["u"], d, *hh, sum(hh), *[div(y, d) for y in (*hh, sum(hh))], div(x["b"], d),
                    div(hh[0] - x["b"], d), *pp, sum(pp)], t=t)
        for s, n, b in self._tipos():
            x = collections.Counter({"u": b.get("unidades") or 0, "d": (b.get("unidades") or 0) * cx.dias, "b": b.get("ocupadas") or 0})
            for co in C3:
                x["h", co], x["p", co] = self.noches("hab", (co,), tipo=s), self.noches("pax", (co,), tipo=s)
            fila(n, x)
            for k, v in x.items():
                tot[k] += v
        fila("TOTAL", tot, "tot")
        if self.opera("rooms", 3):
            H.nota(f"Opera reporta {self.opera('rooms', 2):,.0f} noches en inventario y {self.opera('rooms', 3):,.0f} fuera de servicio. No se restan arriba.")
        otros = self.noches("hab", tipo="??")
        if otros:
            H.nota(f"{otros:,.0f} noches tienen un tipo de habitación de Opera que no está en la tabla de villas.")
        return H

    def h_habitaciones(self):
        cx = self.cx
        H = Hoja("habitaciones", "Habitaciones", "Ingresos",
                 "Ingreso: mayor, cuenta 4000. Noches y pax: reservas de Opera. Budget: FinPlan por tipo de villa.",
                 [("", "t", 38), ("Noches que pagan", "n", 10), ("Cortesía y casa", "n", 10), ("Pax que pagan", "n", 10),
                  ("Ingreso", "usd"), ("% del total", "pct", 9), ("ADR", "usd2", 11), ("Por pax", "usd2", 11),
                  ("Noches Budget", "n1", 11), ("Ingreso Budget", "usd"), ("ADR Budget", "usd2", 11),
                  ("ADR vs Budget", "usd2", 11), ("Ingreso vs Budget", "usd")])
        T = self.h()
        N3 = lambda **k: (self.noches("hab", ("Paga",), **k), self.noches("hab", ("Cortesía", "Uso de casa"), **k),
                          self.noches("pax", ("Paga",), **k))
        H.sec("1. POR TIPO DE VILLA")
        bn = bi = 0.0
        for s, n, b in self._tipos():
            (a, co, p), v = N3(tipo=s), self.h(tip=s)
            on, oi = b.get("ocupadas") or 0, b.get("ingreso") or 0
            bn, bi = bn + on, bi + oi
            H.fila([n, a, co, p, v, div(v, T), div(v, a), div(v, p), on, oi, div(oi, on), div(v, a) - div(oi, on) if a else None, v - oi])
        for t in SIN_SEGMENTO:
            v = self.h(tip=t)
            if abs(v) >= .5:
                H.fila([t, None, None, None, v, div(v, T), *[None] * 6, v])
        a, co, p = N3()
        H.fila(["TOTAL", a, co, p, T, div(T, T), div(T, a), div(T, p), bn, bi, div(bi, bn), div(T, a) - div(bi, bn) if a else None, T - bi], t="tot")
        if self.hay_reservas:
            H.sec("2. GRUPO O INDIVIDUAL (FIT), según las reservas de Opera")
            tr = sum(n["rev"] for n in self.NO)

            def bloque(nm, X, **k):
                pg = [n for n in X if n["cond"] == "Paga"]
                a, p, v = sum(n["hab"] for n in pg), sum(n["pax"] for n in pg), sum(n["rev"] for n in X)
                H.fila([nm, a, sum(n["hab"] for n in X) - a, p, v, div(v, tr), div(v, a), div(v, p)], **k)
            bloque("Individual (FIT)", [n for n in self.NO if not n["grupo"]], t="sub")
            G = [n for n in self.NO if n["grupo"]]
            bloque("Grupo", G, t="sub")
            cta = collections.Counter()
            for n in G:
                cta[n["grupo"]] += n["hab"]
            for g, _ in cta.most_common():
                bloque(g, [n for n in G if n["grupo"] == g], n=1)
            H.fila(["Grupos según el mayor (4000-0110-005)", None, None, None, self.grupo_mayor])
            H.fila(["Diferencia contra Opera", None, None, None, self.grupo_mayor - self.grupo_opera], t="sub")
            H.nota(f"Grupo = bloque de Opera de {GRUPO_DESDE} habitaciones o más. El ingreso es el de la reserva.")
        prev = [m for m in cx.previos if abs(self.totalm[m]) > 5000][-2:]
        H.sec("3. POR SEGMENTO (canal de venta)", "Noches", "Cortesía y casa", "Pax", "Ingreso", "% del total", "ADR", "Por pax",
              *[AB[m[1]] + " USD" for m in prev])
        f = {8: "usd", 9: "usd"}
        for s in SEGMENTOS + SIN_SEGMENTO:
            v, op = self.h(seg=s), s in SEGMENTOS
            a, co, p = N3(seg=s) if op else (None, None, None)
            if abs(v) >= .5 or a or any(abs(self.h(m, seg=s)) >= .5 for m in prev):
                H.fila([s, a, co, p, v, div(v, T), div(v, a) if a else None, div(v, p) if p else None, *[self.h(m, seg=s) for m in prev]], f=f)
        H.fila(["TOTAL", a := self.noches("hab", ("Paga",)), self.noches("hab", ("Cortesía", "Uso de casa")), p := self.noches("pax", ("Paga",)),
                T, div(T, T), div(T, a), div(T, p), *[self.h(m) for m in prev]], t="tot", f=f)
        H.sec("4. TIPO DE VILLA POR SEGMENTO, ingreso del mes", *SEGMENTOS, "Total")
        fu = {j: "usd" for j in range(1, 7)}
        for s, n, _ in self._tipos():
            v = [self.h(seg=g, tip=s) for g in SEGMENTOS]
            H.fila([n, *v, sum(v)], f=fu)
        v = [sum(self.h(seg=g, tip=s) for s in TIPOS) for g in SEGMENTOS]
        H.fila(["TOTAL", *v, sum(v)], t="tot", f=fu)
        return H

    def h_segmento(self):
        cx = self.cx
        H = Hoja("segmento", "Costo por segmento", "Ingresos",
                 "Qué deja neto cada canal. La venta por agencia entra ya neta de comisión: aquí se recalcula la comisión "
                 "escondida en la tarifa, con el % del Budget.",
                 [("Segmento", "t", 32), ("Noches que pagan", "n", 10), ("Ingreso registrado", "usd"), ("% del ingreso", "pct", 9),
                  ("ADR registrado", "usd2", 11), ("ADR a rack", "usd2", 11), ("Registrado ÷ rack", "pct", 10),
                  ("Rebaja contra rack", "usd"), ("% comisión", "pct", 10), ("Comisión implícita", "usd"),
                  ("Comisión registrada (7080)", "usd"), ("Costo del segmento", "usd"), ("Costo ÷ venta bruta", "pct", 10),
                  ("Costo por noche", "usd2", 11), ("ADR contra directo", "usd2", 11)])
        if not self.hay_reservas:
            return self._falta(H)
        S = self.seg
        reg = cx.suma("A", "7", "0110", ("7080",))
        T, dr = sum(s["usd"] for s in S), div(S[0]["usd"], S[0]["n"])

        def fila(s, r80, t="n"):
            adr, rk, cst = div(s["usd"], s["n"]), div(s["rack"], s["n"]), s["com"] + r80
            H.fila([s["nm"], s["n"], s["usd"], div(s["usd"], T), adr, rk, div(adr, rk), s["rack"] - s["usd"] if rk else 0, s["pc"],
                    s["com"], r80, cst, div(cst, s["usd"] + s["com"]), div(cst, s["n"]), adr - dr if s["n"] else None], t=t)
        for s in S:
            fila(s, reg if s["nm"] == OTA else 0.0)
        com = self.comision_implicita
        fila(dict(nm="TOTAL", n=sum(s["n"] for s in S), usd=T, rack=sum(s["rack"] for s in S), pc=div(com, T + com), com=com), reg, "tot")
        H.nota("La rebaja contra rack incluye comisión, descuentos y promociones. La comisión implícita es sólo la parte de comisión.")
        H.nota("No incluye no show, upsell ni ajustes de tarifa. The Costa Rica Collection es empresa del grupo: el mayor la pone como agencia; aquí va aparte.")
        H.sec("POR CÓDIGO DE TARIFA DE OPERA", "Noches", "Ingreso de la reserva", "% del ingreso", "ADR reserva", "ADR a rack", "Reserva ÷ rack", "Rebaja contra rack")
        G = {}
        for n in self.NO:
            if n["cond"] == "Paga":
                z = G.setdefault(n["rate"] or "(sin código)", [0, 0.0, 0.0])
                z[0] += n["hab"]
                z[1] += n["rev"]
                z[2] += n["hab"] * (cx.i.rack.get(n["tipo"]) or 0)
        tr = sum(z[1] for z in G.values())
        for k, z in sorted(G.items(), key=lambda x: -x[1][0]):
            H.fila([k, z[0], z[1], div(z[1], tr), div(z[1], z[0]), div(z[2], z[0]), div(z[1], z[2]), z[2] - z[1]], n=1)
        return H

    RESTAURANTE = [("0123", "Restaurant Vitrales"), ("0130", "Restaurant Terra Kitchen"), ("0124", "Restaurant Sueño del Bosque"),
                   ("0125", "Pool"), ("0126", "Beach"), ("0127", "Room Service"), ("0128", "Private Bar"), ("0129", "Eventos"),
                   ("0120", "F&B sin restaurante")]
    TIEMPO = [("120", "Desayuno"), ("121", "Almuerzo"), ("122", "Cena"), ("125", "Todo el día (piscina y private bar)")]

    def h_restaurantes(self):
        cx = self.cx
        CB = ("4110", "4120", "4125", "4130", "4131")
        H = Hoja("restaurantes", "Restaurantes", "Ingresos",
                 "Ingreso por huésped y beverage como % de food. Por pax = ingreso ÷ pax que pagan. El mayor no trae covers.",
                 [("", "t", 36), ("Food", "usd"), ("Sin alcohol", "usd"), ("Cerveza", "usd"), ("Licores", "usd"), ("Vino", "usd"),
                  ("Beverage total", "usd"), ("F&B total", "usd"), ("Beverage ÷ Food", "pct", 10), ("Food por pax", "usd2", 11),
                  ("Beverage por pax", "usd2", 11), ("F&B por pax", "usd2", 11), ("% del F&B", "pct", 10)])
        px = self.pax[cx.am]
        pl = cx.porllave.get(cx.am) or {}

        def tabla(tit, filas):
            vs = [(n, v) for n, v in filas if any(abs(x) >= .5 for x in v)]
            if not vs:
                return
            H.sec(tit)
            T = sum(sum(v) for _, v in vs)
            for n, v in vs + [("TOTAL", [sum(v[j] for _, v in vs) for j in range(5)])]:
                bv = sum(v[1:])
                H.fila([n, *v, bv, v[0] + bv, div(bv, v[0]), div(v[0], px), div(bv, px), div(v[0] + bv, px), div(v[0] + bv, T)],
                       t="tot" if n == "TOTAL" else "n")
        tabla("1. POR RESTAURANTE", [(n, [-cx.llave(cx.am, f"{a}-{o}-") for a in CB]) for o, n in self.RESTAURANTE])
        tabla("2. POR TIEMPO DE COMIDA", [(n, [-sum(v for k, v in pl.items() if k[:4] == a and k.endswith("-" + t)) for a in CB]) for t, n in self.TIEMPO])
        H.sec("3. TODO EL F&B POR MES", "Food", "Beverage", "F&B total", "Beverage ÷ Food", "Food por pax", "Beverage por pax", "F&B por pax")
        f = {4: "pct", 5: "usd2", 6: "usd2", 7: "usd2"}

        def mes(nm, fo, bv, p, t="n"):
            H.fila([nm, fo, bv, fo + bv, div(bv, fo), div(fo, p), div(bv, p), div(fo + bv, p)], f=f, t=t)
        for m in cx.previos:
            if self.linm[m]["Food"] > 1:
                mes(AB[m[1]], self.linm[m]["Food"], self.linm[m]["Beverage"], self.pax[m])
        for x, n in (("A", cx.tA), ("B", "Budget"), ("F", "Forecast")):
            if self.total[x]:
                mes(n, self.lin["Food"][x], self.lin["Beverage"][x], self.pax[cx.am if x == "A" else x], "sub" if x == "A" else "n")
        return H

    def h_comisiones(self):
        cx, ms = self.cx, self.cx.meses
        n = len(ms)
        H = Hoja("comisiones", "Comisiones", "Ingresos",
                 "Agencias y tarjetas, y qué % son del ingreso total del mes. Un mes cerrado, sin venta, no lleva %.",
                 [("", "t", 44)] + [(AB[m[1]], "usd") for m in ms]
                 + [("Acumulado", "usd"), ("Budget", "usd"), ("Var vs Budget", "var"), ("Forecast", "usd"), ("Var vs Forecast", "var")]
                 + [(f"% {AB[m[1]]}", "pct2", 9) for m in ms] + [("% acumulado", "pct2", 10), ("% Budget", "pct2", 9), ("% Forecast", "pct2", 9)])
        ing = [self.total["A"] if m == cx.am else self.totalm[m] for m in ms]
        # Un mes cerrado deja unos dólares de intereses: no es base para un %.
        pc = lambda v, t: div(v, t) if t > 5000 else None
        ti = sum(ing)
        H.fila(["Ingreso total del mes", *ing, ti, self.total["B"], None, self.total["F"]], t="tot")

        def fila(nm, v, b=None, f=None, /, **k):
            s = sum(v)
            H.fila([nm, *v, s, b, None if b is None else v[-1] - b, f, None if f is None else v[-1] - f,
                    *[pc(x, t) for x, t in zip(v, ing)], pc(s, ti), None if b is None else pc(b, self.total["B"]),
                    None if f is None else pc(f, self.total["F"])], **k)
        for x in self.com:
            if any(abs(y) >= .5 for y in (*x["v"], x["b"], x["f"])) and n:
                fila(x["nm"], x["v"], x["b"], x["f"], t="sub")
                for k, v in sorted(x["det"].items(), key=lambda z: -sum(map(abs, z[1]))):
                    if any(abs(y) >= .5 for y in v):
                        fila(cx.detnom(k) if re.match(r"\d{4}-", k) else k, v, n=1)
        s = [x for x in self.com if x["suma"]]
        if n:
            fila("AGENCIAS + TARJETAS", [sum(x["v"][j] for x in s) for j in range(n)], sum(x["b"] for x in s), sum(x["f"] for x in s), t="tot")
            va = [sum(self.h(m, seg=g) for g in SEGMENTOS[2:]) for m in ms]
            H.fila(["Venta de habitaciones por agencia y OTA", *va, sum(va)])
        return H

    def h_cobros(self):
        cx = self.cx
        H = Hoja("cobros", "Cobros y ledgers", "Ingresos",
                 "Contra qué se aplicó el ingreso, qué se movió en cada ledger y cuánto se cobró por cuenta y por tipo de pago. USD.",
                 [("", "t", 62), ("USD", "usd"), ("%", "pct", 9), ("", "usd"), ("", "usd", 16), ("", "usd", 20)])
        if not self.BC:
            H.vacia = "El mayor guardado no trae las cuentas de balance (clases 1 y 2)."
            return H
        tf, ta = self.facturado, self.aplicado
        H.sec("1. EL INGRESO DEL MES, ¿CONTRA QUÉ SE APLICÓ?", "USD", "%")
        for n, v in self.factura:
            if abs(v) >= .5:
                H.fila([n, v], n=1)
            if n.startswith("−"):
                for q, w in sorted(self.contable.items(), key=lambda y: -abs(y[1])):
                    H.fila([q, -w], n=2)
        H.fila(["TOTAL FACTURADO A HUÉSPEDES", tf], t="sub")
        for n, v in self.aplica:
            if abs(v) >= .5:
                H.fila([n, v, div(v, tf)], n=1)
        H.fila(["TOTAL APLICADO", ta, div(ta, tf)], t="sub")
        H.fila(["DIFERENCIA (debe ser cero)", tf - ta], t="tot", f={1: "usd2"})
        H.sec("2. MOVIMIENTO DE CADA LEDGER", "Entró", "", "Salió", "Cambio del mes")
        d = self.dep
        H.fila([DEP, d["Recibido"], None, d["Recibido"] - self.dep_cambio, self.dep_cambio], t="sub")
        for n, v in d.items():
            if abs(v) >= .5:
                H.fila([n, v], n=1)
        g = self.hue
        H.fila([HUE, g["Cargos de estadía"], None, g["Cargos de estadía"] - sum(g.values()), sum(g.values())], t="sub")
        for n, v in g.items():
            if abs(v) >= .5:
                H.fila([n, v], n=1)
        x = self.cxc
        H.fila([COB, x["Facturado a agencias"], None, x["Facturado a agencias"] - self.cxc_cambio, self.cxc_cambio], t="sub")
        for tit, campo, orden in (("3. COBRADO EN EL MES, POR CUENTA", "bk", [n for _, n in BANCO]),
                                  ("4. COBRADO EN EL MES, POR TIPO DE PAGO", "tp", ORDEN_PAGO)):
            H.sec(tit, "Total", "%", "Depósitos", "En el hotel", "Cuentas por cobrar")
            hay = {b[campo] for b in self.BC if b[campo]}
            for b in [o for o in orden if o in hay] + sorted(hay - set(orden)):
                v = self._cob(**{campo: b})
                if any(abs(y) >= .5 for y in v):
                    H.fila([b, sum(v), div(sum(v), self.cobrado), *v], n=1)
            H.fila(["TOTAL COBRADO (neto de devoluciones)", self.cobrado, div(self.cobrado, self.cobrado), *self._cob()], t="tot")
        tj = [(b, self.por_banco.get(b, 0.0), cx.llave(cx.am, k)) for b, k in TARJETAS if self.por_banco.get(b) or cx.llave(cx.am, k)]
        if tj:
            H.sec("5. COMISIÓN REAL DE CADA BANCO", "Cobrado", "% real", "Comisión (7120)")
            for b, v, k in tj + [("TOTAL", sum(t[1] for t in tj), sum(t[2] for t in tj))]:
                H.fila([b, v, div(k, v), k], n=0 if b == "TOTAL" else 1, t="tot" if b == "TOTAL" else "n", f={2: "pct2"})
        H.sec("6. ¿EL SALDO DE OPERA CALZA CON EL MAYOR?", "Saldo inicial", "", "Cambio en el mayor", "Debe quedar", "Saldo en Opera")
        for n, ini, cambio, fin in self.cierre:
            H.fila([n, ini, None, cambio, None if ini is None else ini + cambio, fin], t="sub", f={i: "usd2" for i in (1, 3, 4, 5)})
            if ini is not None and fin is not None:
                H.fila(["Diferencia", None, None, None, None, fin - ini - cambio], n=1, f={5: "usd2"})
        if any(None in (c[1], c[3]) for c in self.cierre):
            H.nota("Un saldo vacío es un Trial Balance que falta: se necesitan el del último día del mes pasado y el del último día de éste.")
        if cx.i.cortes:
            H.sec("7. DEPOSIT LEDGER DE OPERA, CORTES SUBIDOS CERCA DEL MES", "Saldo")
            for k in cx.i.cortes:
                H.fila([f"Al {k['as_of'][8:10]}/{k['as_of'][5:7]}/{k['as_of'][:4]}", k["total"]], n=1, f={1: "usd2"})
        return H

    def h_propinas(self):
        cx = self.cx
        H = Hoja("propinas", "Propinas", "Ingresos",
                 "10% de servicio recalculado sobre el ingreso de F&B, día por día, y propinas extra. USD.",
                 [("Fecha", "t", 30), ("Food", "usd2"), ("Beverage", "usd2"), ("F&B total", "usd2"), ("10% recalculado", "usd2"),
                  ("10% registrado", "usd2"), ("Diferencia", "usd2"), ("% registrado", "pct", 10), ("Extra F&B (1054)", "usd2"),
                  ("Extra operación (1055)", "usd2"), ("Ajustes y pagos", "usd2"), ("Extra neto", "usd2")])
        if not self.prop:
            H.vacia = "No hay ingreso de F&B ni propinas en el mayor del mes."
            return H
        H.fila([f"TOTAL {cx.nom_mes.upper()}", *self.prop_t], t="tot")
        for f in self.prop:
            H.fila(f, n=1)
        H.sec("POR HUÉSPED Y POR REPARTIR")
        p = self.pax[cx.am]
        for n, v in (("10% de servicio por pax", div(self.serv_reg, p)), ("Propinas extra por pax", div(self.extra, p)),
                     ("Total por repartir al personal", self.serv_reg + self.extra)):
            H.fila([n, v], t="sub")
        return H

    def h_ajustes(self):
        cx = self.cx
        H = Hoja("ajustes", "Ajustes y reversos", "Ingresos",
                 "Qué se ajustó y qué se reversó. Quién lo hizo no viene en el mayor: sale del reporte de ajustes de Opera.",
                 [("Fecha", "t", 14), ("Código", "t", 9), ("Qué se ajustó", "t", 54), ("Área", "t", 20), ("Monto USD", "usd2"),
                  ("Asiento", "t", 10), ("Quién", "t", 26), ("Nota", "t", 60)])
        fe = lambda l: l.ref[:10] if l.ref[:2].isdigit() else l.f
        pal = lambda p: re.sub(r"^\d+\s*-?\s*", "", p).replace("Adjusment", "Ajuste").replace("Adjustment", "Ajuste").replace("Adjust", "Ajuste ").strip()

        def bloque(tit, filas):
            H.fila([tit, None, None, f"{len(filas)} líneas", sum(f[4] for f in filas)], t="sec")
            for f in filas:
                H.fila(f)
        bloque("1. CÓDIGOS DE AJUSTE DE OPERA (6000 a 6999) EN INGRESO", [[fe(l), l.prov.strip()[:4], pal(l.prov), grupo(l.a, l.d), -l.usd, l.as_, self.quien(fe(l), l.prov)] for l in self.AJ])
        bloque("2. AJUSTES DE PROPINAS", [[l.f, l.prov[:4], pal(l.prov), "Propinas", -l.usd, l.as_, self.quien(fe(l), l.prov)] for l in cx.N if l.cta.startswith(EXTRAS) and l.usd > 0])
        sin = "Usa el código normal de venta, no el de ajuste: no sale en un reporte de ajustes."
        bloque("3. LÍNEAS NEGATIVAS SIN CÓDIGO DE AJUSTE", [[fe(l), l.prov.split(" ")[0][:8], pal(l.prov).title(), grupo(l.a, l.d), -l.usd, l.as_, self.quien(fe(l), l.prov),
                                                          sin if "SIN RESERVA" in l.prov or "PI - COM" in l.prov else ""] for l in self.RV])
        bloque("4. DEPÓSITOS DEVUELTOS O REVERSADOS", [[x["f"], "", f"{x['tp']} · {x['bk']}", "Depósitos", x["v"], x["as_"]]
                                                     for x in sorted(self.BC, key=lambda x: x["v"]) if x["co"] == "Devuelto o reversado"])
        mm = f"{cx.i.mes:02d}"
        bloque("5. ASIENTOS MANUALES DE CONTABILIDAD (monto del asiento)", [[z[1], "Contab.", z[2][:90], "Contabilidad", z[0], a, "", "Fecha fuera del mes." if z[1][3:5] != mm else ""]
                                                                         for a, z in sorted(self.manuales.items(), key=lambda x: -x[1][0])])
        if cx.i.ajustes:
            bloque("6. REPORTE DE AJUSTES DE OPERA, LÍNEA POR LÍNEA", [
                [f"{x['f'][8:]}/{x['f'][5:7]}/{x['f'][:4]}", x["c"], pal(x["d"]), x["t"], x["m"], "", x["u"],
                 " · ".join(y for y in (f"Hab. {x['r']}" if x["r"] else "", x["h"], x["q"]) if y)] for x in cx.i.ajustes])
        return H

    def quien(self, f: str, prov: str) -> str:
        """Quién hizo ese código ese día, según Opera. El mayor suma el día: pueden ser varios."""
        m = re.match(r"\s*(\d{4})\b", prov)
        return ", ".join(sorted(self.autores.get((f[:5], m[1]), ()))) if m else ""

    def h_quien(self):
        """Owner, 2026-12-16: «quién es el que resuelve todo, haciendo ajustes»."""
        H = Hoja("quien", "Quién ajustó", "Ingresos",
                 "Ajustes, reversos y pagos devueltos por usuario de Opera. Que una persona haga muchos puede ser su trabajo: sirve para saber a quién preguntarle.",
                 [("Usuario", "t", 44), ("Líneas", "n", 9), ("Días", "n", 8), ("Ajustes", "usd2", 15), ("Reversos", "usd2", 15),
                  ("Pagos devueltos", "usd2", 16), ("% de las líneas", "pct", 14), ("Mayor línea", "usd2", 14), ("Cuál fue", "t", 50)])
        A = self.cx.i.ajustes
        if not A:
            H.vacia = "Falta el reporte de ajustes de Opera con usuario. Subilo arriba, en «Reportes», y volvé a correr."
            return H

        def linea(quien, xs, **k):
            s = lambda t: sum(x["m"] for x in xs if x["t"] == t)   # noqa: E731
            mx = max(xs, key=lambda x: abs(x["m"]))
            H.fila([quien, len(xs), len({x["f"] for x in xs}), s("Ajuste"), s("Reverso"), s("Pago devuelto"), div(len(xs), len(A)),
                    mx["m"], f"{mx['f'][8:]}/{mx['f'][5:7]} {mx['c']} {mx['d']}"], **k)
        linea("TOTAL", A, t="tot")
        por = collections.defaultdict(list)
        for x in A:
            por[x["u"]].append(x)
        for u, xs in sorted(por.items(), key=lambda y: -len(y[1])):
            linea(u, xs, t="sub")
            cod = collections.defaultdict(list)
            for x in xs:
                cod[(x["c"], x["d"])].append(x)
            for (c, d), ys in sorted(cod.items(), key=lambda y: -abs(sum(z["m"] for z in y[1]))):
                linea(f"{c} {d}", ys, n=1)
        return H
