# -*- coding: utf-8 -*-
"""Revisión del Mes: las piezas comunes.

Owner, 2026-12-16: *«quiero un modelo potente para hacer revisión rápida […] yo
subo el pre-cierre y audit, los reportes, y se aprieta botón y corre el reporte,
para que viva en FinPlan»* · *«que pregunte qué mes»*.

## Cómo está armado

Todo este paquete es **puro**: recibe `Insumos` y devuelve hojas. No abre la base
ni la red; eso lo hace `app/api/revision_mes_api.py`. La pantalla y el Excel
dibujan **las mismas hojas**, así que no pueden decir cosas distintas.

⚠️ **No entra a ningún total.** Es una lectura. La plata del mes sigue entrando
por Pre-Cierre → espejo → ACTUAL.

⚠️ **Un solo tipo de cambio por mes, el del Pre-Cierre.** El mayor trae uno por
asiento; convertir con ése da centavos (o cientos) de diferencia contra el
cierre. Con el del Pre-Cierre, noviembre 2026 calzó al centavo en las clases 4 a
8. Sólo si el mes no tiene Pre-Cierre se usa el de cada asiento, y se avisa.
"""
from __future__ import annotations

import collections
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta

AB = ["", "ENE", "FEB", "MAR", "ABR", "MAY", "JUN", "JUL", "AGO", "SET", "OCT", "NOV", "DIC"]
MESES = ["", "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto",
         "Setiembre", "Octubre", "Noviembre", "Diciembre"]

# ── Cómo se leen los departamentos y las cuentas ─────────────────────────────
#
# El presupuesto y el mayor llaman distinto a lo mismo. Sin esta tabla, el gasto
# de Transporte salía «sin presupuesto» en una fila y «sin gasto» en otra.
EQ_DEPTO = {"0130": "0140", "0151": "0165"}
EQ_CUENTA = {
    ("0152", "4400"): ("0152", "4500"), ("0152", "5350"): ("0152", "5360"),
    ("0220", "5700"): ("0220", "5420"), ("0162", "5603"): ("0162", "5501"),
    ("0165", "5208"): ("0165", "5201"), ("0230", "5700"): ("0230", "5400"),
    ("0230", "5702"): ("0230", "5401"), ("0230", "5704"): ("0230", "5401"),
    ("0161", "4700"): ("0162", "4700"), ("0161", "4900"): ("0161", "4999"),
    ("0220", "4901"): ("0220", "4999"),
}
#: Las contrapartidas del reparto de Cafetería y Lavandería. No son venta.
REPARTO = ("4900", "4901", "4999")

ORDEN_DEPTO = ["0110", "0120", "0121", "0140", "0150", "0152", "0155", "0165", "0162", "0161",
               "0220", "0180", "0190", "0200", "0210", "0230", "280", "0250"]
NOMBRE_DEPTO = {
    "0110": "Rooms", "0120": "Food & Beverage", "0121": "Private Bar", "0140": "Spa",
    "0150": "Tours", "0152": "Transportation", "0155": "Innoceana", "0165": "Gift Shop",
    "0162": "Laundry (ingreso)", "0161": "Lavandería (se reparte)",
    "0220": "Cafetería empleados (se reparte)", "0180": "Administration",
    "0190": "Sales & Marketing", "0200": "Maintenance", "0210": "Utilities",
    "0230": "Information System", "280": "Otros ingresos", "260": "Club Madresal", "270": "Área Recreativa", "0250": "Gastos de la propiedad"}
SUBDEPTO = {
    "0111": "Front Desk", "0112": "Reservations", "0113": "Housekeeping", "0114": "Concierge",
    "0120": "F&B", "0121": "F&B Management", "0122": "Kitchen", "0123": "Restaurant", "0126": "Beach",
    "0128": "Private Bar", "0131": "Spa Management", "0132": "Spa Therapists",
    "0181": "General Management", "0182": "Finance", "0183": "Purchasing",
    "0184": "Human Resources", "0186": "Security", "0190": "Sales & Marketing",
    "0200": "Maintenance", "0220": "Cafetería", "0230": "IT", "0150": "Tours",
    "0152": "Transportation", "0161": "Lavandería", "0156": "Crowther Lab"}
CLASE = {"4": "Ingreso", "5": "Costo", "6": "Planilla", "7": "Opex", "8": "Propiedad", "R": "Reparto"}
CONCEPTO6 = {
    "6000": "Salario bruto", "6001": "Horas extra", "6002": "Día libre", "6003": "Feriado laborado",
    "6004": "Incapacidades", "6010": "Comisiones", "6020": "CCSS patronal 26.83%",
    "6021": "Aguinaldo 1/12", "6022": "INS riesgos", "6023": "Provisión vacaciones",
    "6024": "Vacaciones disfrutadas", "6025": "Cafetería", "6026": "Preaviso y cesantía",
    "6027": "Bono", "6028": "Vivienda", "6029": "Transporte", "6030": "Otros beneficios"}
CONCEPTO5 = {
    "5101": "Food Cost", "5102": "Bar to Food", "5103": "Flete de comida", "5150": "Beverage Cost",
    "5161": "F&B Misc Cost", "5165": "Private Bar Cost", "5201": "Costo de tienda",
    "5350": "Tours: suministros", "5351": "Tours: servicios contratados",
    "5360": "Costo de transporte", "5420": "Comida de empleados", "5501": "Costo de lavandería"}
#: Lo que entra en la base de CCSS y aguinaldo (CLAUDE.md §12.3).
BASE_CCSS = ("6000", "6001", "6002", "6003", "6010", "6024", "6027")
FOOD_REV, FOOD_COST = ("4110",), ("5101", "5102", "5103")
BEV_REV, BEV_COST = ("4120", "4125", "4130", "4131"), ("5150", "5151", "5152", "5153", "5154")

#: Los límites de la revisión. La pantalla los cambia; éstos son los de arranque.
UMBRAL_USD, UMBRAL_PCT = 500.0, 0.10


def eq(d: str, c: str) -> tuple[str, str]:
    d = EQ_DEPTO.get(d, d)
    return EQ_CUENTA.get((d, c), (d, c))


def norm(s) -> str:
    """Proveedor comparable: sin tildes, sin S.A./S.R.L., sin puntuación."""
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().upper()
    s = re.sub(r"\b(S\.?\s?A\.?|S\.?\s?R\.?\s?L\.?|SRL|LTDA|LIMITADA)\b\.?", "", s)
    return re.sub(r"\s+", " ", re.sub(r"[.,]", "", s)).strip()


def limpio(s) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def m0(x: float) -> str:
    return ("-" if x < -0.5 else "") + f"${abs(x):,.0f}"


def div(a: float, b: float) -> float:
    return a / b if abs(b) > 1e-9 else 0.0


# ── Un movimiento del mayor ──────────────────────────────────────────────────

@dataclass(slots=True)
class Mov:
    m: tuple[int, int]      # (año, mes)
    cta: str                # la cuenta de siete segmentos
    a: str                  # cuenta base: 7065
    di: str                 # departamento de Integrity
    d: str                  # departamento de FinPlan
    s3: str
    k: str                  # 7065-0120-801
    as_: str
    f: str
    prov: str
    desc: str
    o: str
    ref: str
    nd: str
    crc: float
    usd: float

    @property
    def cl(self) -> str:
        return self.a[0]

    @property
    def seg(self) -> list[str]:
        return self.cta.split("-")

    @property
    def de(self) -> tuple[str, str]:
        return eq(self.d, self.a)


def _factura(x) -> str:
    """El número de factura. Excel guarda 15 cifras: las de 20 llegan como `1.80e+18`
    y el resto se perdió en el archivo. Se muestran las que hay, con «…»."""
    s = str(x or "").strip()
    if re.fullmatch(r"\d\.?\d*e\+\d+", s, re.I):
        return f"{float(s):.0f}"[:15] + "…"
    return s


def movimientos(filas, mes: tuple[int, int], tc: float | None, puente: dict[str, str]) -> list[Mov]:
    """Del mayor (guardado, o recién leído del archivo) a `Mov`.

    Sirve para las dos cosas porque la tabla del mayor guardado y
    `balance_comprobacion.Linea` llaman igual a los mismos campos.
    """
    fuera = []
    for x in filas:
        monto = float(x.debito or 0) - float(x.credito or 0)
        t = float(x.tc or 0)
        if (x.moneda_archivo or "COL").upper().startswith("DOL"):
            usd, crc = monto, monto * (tc or t or 0)
        else:
            crc, usd = monto, (monto / (tc or t) if (tc or t) else 0.0)
        s1, s2, s3 = x.seg1 or "", x.seg2 or "", x.seg3 or ""
        fuera.append(Mov(mes, x.cuenta, s1, s2, puente.get(s2, s2), s3, f"{s1}-{s2}-{s3}",
                         str(x.asiento or ""), str(x.fecha or ""), limpio(x.descripcion),
                         limpio(x.desc_asiento), x.origen or "", limpio(x.referencia),
                         _factura(x.num_doc), crc, usd))
    return fuera


# ── Lo que entra ─────────────────────────────────────────────────────────────

@dataclass
class Insumos:
    anio: int
    mes: int
    #: `{(año, mes): [Mov]}`: el mes y los tres anteriores que estén subidos.
    mayor: dict[tuple[int, int], list[Mov]]
    #: Las cuentas de `consolidado/gl` por columna: P mes pasado, A actual,
    #: B Budget, F Forecast. P y A vienen del Pre-Cierre; vacías, salen del mayor.
    gl: dict[str, list[dict]] = field(default_factory=dict)
    #: Las cuentas de los estados financieros, con doce meses. Ver `estados.py`.
    pl: dict[str, list[dict]] = field(default_factory=dict)
    #: Los puestos de Budget y Forecast, sin nombres de personas. Ver `reportes.py`.
    plazas: dict[str, list[dict]] = field(default_factory=dict)
    orden_lineas: dict[str, int] = field(default_factory=dict)   # {'REV_ROOMS': 11}
    meses_sin_cierre: list[int] = field(default_factory=list)
    #: De dónde salió el mes («C») y el mes pasado («P») en los estados financieros:
    #: el rótulo del ACTUAL cuando lo trae; vacío = Pre-Cierre, como el resto de la revisión.
    fuente_estados: dict = field(default_factory=dict)
    #: Nombre de cada versión, para los encabezados y las fuentes.
    version: dict[str, str] = field(default_factory=dict)
    tc: dict[tuple[int, int], float] = field(default_factory=dict)
    #: `{'B'|'F'|(año, mes): {'noches':, 'pax':, 'disponibles':}}`
    noches: dict = field(default_factory=dict)
    #: Budget por tipo de villa: codigo, tipo, unidades, ocupadas, ingreso.
    tipos: list[dict] = field(default_factory=list)
    villas: dict[str, str] = field(default_factory=dict)         # {'01': nombre configurado}
    rack: dict[str, float] = field(default_factory=dict)         # {'01': 575}
    comision: dict[str, float] = field(default_factory=dict)     # {'TA': .28, 'OTA': .2}
    reservas: list = field(default_factory=list)                 # filas de Pacing
    historia: dict[str, dict] = field(default_factory=dict)      # {'rooms'|'total': {fecha: [...]}}
    cortes: list[dict] = field(default_factory=list)             # Deposit Ledger
    #: Saldo de cada ledger en Opera al empezar y al cerrar el mes, en positivo lo
    #: que se tiene o se debe cobrar: `{'deposito'|'guest'|'ar': (inicio, fin)}`.
    saldos: dict[str, tuple] = field(default_factory=dict)
    ajustes: list[dict] = field(default_factory=list)            # reporte de Opera con usuario
    posiciones: dict[str, str] = field(default_factory=dict)
    nombres_detalle: dict[tuple, str] = field(default_factory=dict)
    nombres_cuenta: dict[str, str] = field(default_factory=dict)
    #: Los hallazgos que ya sabe leer `engine/auditoria_gl.py` (artículo y proveedor).
    motor: list[dict] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)
    umbral_usd: float = UMBRAL_USD
    umbral_pct: float = UMBRAL_PCT
    hotel: str = ""


def mes_menos(am: tuple[int, int], n: int) -> tuple[int, int]:
    t = am[0] * 12 + am[1] - 1 - n
    return t // 12, t % 12 + 1


# ── Una hoja ─────────────────────────────────────────────────────────────────

class Hoja:
    """Una pestaña: encabezado, columnas y filas. La pantalla y el Excel la dibujan igual.

    Formatos: `t` texto · `usd` · `usd2` · `pct` · `pct2` · `n` entero · `n1` ·
    `var` (gasto: de más es malo) · `varp` (% de gasto) · `fav` y `favp` (ingreso o
    utilidad: de más es bueno) · `est` (estado, con color) ·
    `cero` (tiene que dar cero: si no, rojo).
    Tipos de fila: `sec` sección · `tot` total · `sub` subtotal · `n` normal · `nota`.
    """

    def __init__(self, clave, titulo, grupo, sub, cols):
        self.clave, self.titulo, self.grupo, self.sub = clave, titulo, grupo, sub
        self.cols = [dict(t=c[0], f=c[1], w=c[2] if len(c) > 2 else 13) for c in cols]
        self.filas: list[dict] = []
        self.vacia = ""
        #: Cómo se llama cada nivel que se abre: `["Línea", "Cuenta GL", …]`.
        self.niveles: list[str] = []

    def fila(self, v, t="n", n=0, f=None, k=None, h=None) -> dict:
        """`f`: formatos que cambian en esta fila, `{columna: formato}` o uno para todas.

        `h`: con qué botón de nivel aparece, cuando no es el de su sangría: si una
        cuenta tiene el departamento en el medio y otra no, la factura de las dos
        sale con el mismo botón.
        """
        w = len(self.cols)
        v = list(v)[:w] + [None] * (w - len(v))
        r = dict(t=t, n=n, v=[round(x, 6) if isinstance(x, float) else x for x in v])
        if isinstance(f, str):
            f = {i: f for i in range(1, w) if not isinstance(v[i], str)}
        if f:
            r["f"] = f
        if k:
            r["k"] = k
        if h is not None and h != n:
            r["h"] = h
        self.filas.append(r)
        return r

    def sec(self, titulo, *enc):
        return self.fila([titulo, *enc], t="sec")

    def nota(self, texto):
        return self.fila([texto], t="nota")

    def aire(self):
        return self.fila([None], t="aire")

    def json(self) -> dict:
        # Las celdas vacías del final no viajan: con el detalle abierto son la mitad.
        for r in self.filas:
            while r["v"] and r["v"][-1] is None:
                r["v"].pop()
        return dict(clave=self.clave, titulo=self.titulo, grupo=self.grupo, sub=self.sub,
                    cols=self.cols, filas=self.filas, vacia=self.vacia, niveles=self.niveles)


def marcar_versiones(hoja: dict, mes: str, anio: int) -> dict:
    """Dice qué columnas son el mes que se revisa («A»), el Forecast y el Budget.

    Owner, 2026-12-17: «en esta sección siempre coloreá noviembre Pre-Cierre, Forecast
    y Budget». Se decide acá, una vez, para que la pantalla y el Excel pinten lo mismo
    y una hoja nueva salga pintada sin que nadie se acuerde. Qué celda del mes
    se pasó lo decide `desvios.marcar`.
    """
    del_mes = {mes, f"Pre-Cierre {mes}", f"Actual {mes}", f"Total {mes}", f"{mes} PC", f"YTD {anio}", "Current Forecast",
               f"{mes} USD", f"{mes} por noche", f"{mes} por pax"}
    for c in hoja["cols"]:
        v = "A" if c["t"] in del_mes or c["t"].startswith("Current Forecast") else "F" if c["t"].startswith("Forecast") else "B" if c["t"].startswith(("Budget", "% Budget")) else None
        if v:
            c["v"] = v
    return hoja


# ── El contexto: todo lo que varias hojas necesitan, calculado una vez ───────

class Contexto:
    def __init__(self, ins: Insumos):
        self.i = ins
        self.am = (ins.anio, ins.mes)
        self.ant = mes_menos(self.am, 1)
        #: Los meses con mayor, del más viejo al actual.
        self.meses = [x for x in (mes_menos(self.am, n) for n in (3, 2, 1, 0)) if ins.mayor.get(x)]
        self.previos = [x for x in self.meses if x != self.am]
        self.N = ins.mayor.get(self.am, [])
        self.O = ins.mayor.get(self.ant, [])
        self.ab = lambda am: AB[am[1]]
        self.tA, self.tP = AB[ins.mes], AB[self.ant[1]]
        self.nom_mes = MESES[ins.mes]
        self.dias = (date(ins.anio + ins.mes // 12, ins.mes % 12 + 1, 1) - date(ins.anio, ins.mes, 1)).days
        self.tc = ins.tc.get(self.am) or 0.0
        self._base()
        self._hist()
        self._posiciones()

    # -- cuentas --------------------------------------------------------------
    def _base(self):
        """`agg[(depto, clase, cuenta)] = {P, A, B, F}` y `ing` para la clase 4."""
        cero = lambda: dict(P=0.0, A=0.0, B=0.0, F=0.0)
        self.agg = collections.defaultdict(cero)
        self.lineas: dict[tuple, dict] = {}
        self.nom: dict[tuple, str] = {}
        self.fuente = {}
        mes_de = {"P": self.ant[1], "A": self.i.mes, "B": self.i.mes, "F": self.i.mes}
        for col in "PABF":
            filas = self.i.gl.get(col) or []
            vivas = [(x, float((x["meses"][mes_de[col] - 1]) or 0)) for x in filas]
            if any(abs(v) > .004 for _, v in vivas):
                self.fuente[col] = "gl"
                for x, v in vivas:
                    d, c = str(x["dept"]), str(x["cuenta"])
                    self._suma(d, c, col, v, x)
            elif col in "PA":
                self.fuente[col] = "mayor"
                for l in (self.O if col == "P" else self.N):
                    if l.a[:1] in "45678":
                        self._suma(l.d, l.a, col, l.usd, None)
            else:
                self.fuente[col] = ""

    def _suma(self, d, c, col, v, x):
        if not v and not x:
            return
        e = eq(d, c)
        cl = "R" if c in REPARTO or (x and x.get("categoria") == "ALLOCATIONS") else c[:1]
        self.agg[(e[0], cl, e[1])][col] += v
        if x:
            if x.get("nombre") and (col == "A" or e not in self.nom):
                self.nom[e] = x["nombre"]
            if v:
                k = (x.get("seccion") or "", x.get("linea") or "", x.get("renglon") or "")
                self.lineas.setdefault(k, dict(P=0.0, A=0.0, B=0.0, F=0.0))[col] += v

    def ver_mes(self, col) -> str:
        """«Pre-Cierre» o «Actual»: de dónde salió la columna del mes (A) o del mes pasado (P)."""
        return "Pre-Cierre" if (self.i.version.get(col) or "").startswith("Pre-Cierre") else "Actual"

    def suma(self, col, cl=None, d=None, c=None) -> float:
        return sum(t[col] for (dd, k, cc), t in self.agg.items()
                   if (cl is None or k in cl) and (d is None or dd == d) and (c is None or cc in c))

    def ingreso(self, col) -> float:
        return -self.suma(col, "4")

    def cnom(self, d, c) -> str:
        if c in REPARTO:
            return "Reparto a departamentos"
        if c in CONCEPTO6 or c in CONCEPTO5:
            return CONCEPTO6.get(c) or CONCEPTO5[c]
        s = self.nom.get((d, c)) or self.i.nombres_cuenta.get(c) or f"Cuenta {c}"
        s = re.sub(r"(?i)^(A&G|S&M|PO&M|P&M|I&T|IT|PROPERTY EXPENSES?|NOT TAX DEDUCTIBLE) - ", "",
                   re.sub(r"^[^/]+ / ", "", s))
        s = re.sub(r"(\D)1$", r"\1", s).strip()
        return s.capitalize() if s.isupper() else s

    # -- historia -------------------------------------------------------------
    def _hist(self):
        """`h[(mes)][llave] = usd` del mayor, para los meses subidos."""
        self.porllave = {m: collections.Counter() for m in self.meses}
        self.porcuenta = {m: collections.Counter() for m in self.meses}
        self.depto_de_llave: dict[str, str] = {}
        self._quien = collections.defaultdict(collections.Counter)
        for m in self.meses:
            for l in self.i.mayor[m]:
                if l.a[:1] not in "45678":
                    continue
                self.porllave[m][l.k] += l.usd
                self.depto_de_llave[l.k] = l.de[0]
                self._quien[l.k][l.prov] += abs(l.usd)
                self.porcuenta[m][l.de] += l.usd

    def llave(self, m, *prefijos) -> float:
        if m not in self.porllave:
            return 0.0
        return sum(v for k, v in self.porllave[m].items() if k.startswith(prefijos))

    # -- nombres --------------------------------------------------------------
    def _posiciones(self):
        pm = collections.defaultdict(collections.Counter)
        for m in self.meses:
            for l in self.i.mayor[m]:
                if l.o == "PLA" and l.a == "6000" and l.ref:
                    pm[l.s3][l.ref] += 1
        self._pm = pm

    def pos(self, s3) -> str:
        p = self.i.posiciones.get(str(s3)) or (self._pm[s3].most_common(1)[0][0] if self._pm.get(s3) else "")
        return re.sub(r"(?i)^salary and wages ", "", p or f"Puesto {s3}").title()

    def detnom(self, k) -> str:
        """Cómo se llama un detalle (`7065-0120-801`).

        Primero el nombre del checkbook o del catálogo; si nadie lo nombró, el
        proveedor que más pesa ahí. «Detalle 801» a secas no le dice nada a quien
        revisa.
        """
        c, di, s3 = k.split("-")[:3]
        if c[:1] == "6":
            return self.pos(s3)
        n = self.i.nombres_detalle
        nom = next((n[x] for x in ((di, c, s3), (self.depto_de_llave.get(k, di), c, s3)) if n.get(x)), "")
        if not nom and self._quien.get(k):
            nom = self._quien[k].most_common(1)[0][0][:40] + (" y otros" if len(self._quien[k]) > 1 else "")
        return f"{s3} · {nom}" if nom else f"Detalle {s3}"

    def motivo(self, d, c, n=3) -> str:
        g = collections.Counter()
        for l in self.N:
            if l.de == (d, c):
                g[self.pos(l.s3) if c[:1] == "6" else l.prov] += l.usd
        return " · ".join(f"{k[:38]} {m0(v)}" for k, v in sorted(g.items(), key=lambda x: -abs(x[1]))[:n] if abs(v) >= 1)

    # -- semáforo -------------------------------------------------------------
    def estado(self, t, es_gasto=True) -> str:
        u, p = self.i.umbral_usd, self.i.umbral_pct
        a, b, f = t["A"], t["B"], t["F"]
        pasa = lambda x: a - x >= u and a - x > p * abs(x)
        hay_b, hay_f = self.fuente.get("B"), self.fuente.get("F")
        # Una versión en cero no es un presupuesto de cero: sin Budget se mide sólo
        # contra Forecast, sin Forecast sólo contra Budget, y sin ninguno no se
        # opina. Si no, todo saldría «pasado» contra un cero que nadie presupuestó.
        if not hay_b and not hay_f:
            return ""
        if abs(b) < 1 and abs(f) < 1:
            return "SIN PRESUPUESTO" if a >= u else "OK"
        if not hay_b:
            b = f
        if not hay_b or not hay_f:
            return "SE PASÓ" if pasa(b) else "FALTA?" if b >= u and a < .25 * b else "OK"
        if pasa(b) and pasa(f):
            return "SE PASÓ"
        if pasa(b) or pasa(f):
            return "REVISAR"
        if b >= u and f >= u and a < .25 * min(b, f):
            return "FALTA?"
        return "OK"

    def vivo(self, k) -> bool:
        return any(abs(self.agg[k][x]) >= .5 for x in "PABF")

    def deptos(self, cl=None) -> list[str]:
        hay = {k[0] for k in self.agg if (cl is None or k[1] in cl) and self.vivo(k)}
        return [d for d in ORDEN_DEPTO if d in hay] + sorted(hay - set(ORDEN_DEPTO))


def fechas_del_mes(anio, mes):
    d = date(anio, mes, 1)
    while d.month == mes:
        yield d
        d += timedelta(days=1)


def dnom(d) -> str:
    return NOMBRE_DEPTO.get(d, d)
