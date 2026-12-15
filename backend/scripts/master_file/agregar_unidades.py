# -*- coding: utf-8 -*-
"""BU1..BU7: Hotel, Villas y Consolidado como unidades de negocio, dentro del Master File.

Owner, 2026-12-15: «debemos cambiar este modelo para poder que muestre el hotel como
unidad de negocio y por otro lado villas y uno consolidado… que ambos queden
independiente y que ambos modelos por aparte se pueda validar» · «y que se pueda
ligar con varias versiones de Budget Working 2027, Budget draft1, draft2, draft3,
realista, optimista».

  Config       las versiones 2027 prendidas (Working, Draft1, Draft2, Draft3)
  P&L Units    tUnidades: consulta `unidades.m`, el P&L de cada unidad desde FinPlan
  BU1          el selector de versión y de período, y las tres unidades lado a lado
  BU2/3/4      el P&L mensual de Hotel, de Villas y Consolidado, con el mismo formato
  BU5          por departamento
  BU6          todas las versiones 2027 lado a lado, por unidad
  BU7          los controles, por unidad y por versión

**Un solo selector.** `BU_ver` (BU1!C4) alimenta también `ver_B27`: todas las hojas AM
y las del owner siguen la versión elegida sin tocarles una fórmula.

**Los controles no son una resta contra sí misma.** El Consolidado sale de tMotor y las
unidades de tUnidades: dos pedidos distintos. Cada unidad se amarra además, por su
cuenta, contra las estadísticas de habitaciones, el mayor y los checkbooks.

Antes de 2027 no había Villas: Forecast 2026 y Actual 2025 enteros son la unidad Hotel.

Uso:  python agregar_unidades.py <libro.xlsx> <salida.xlsx> [--sin-refrescar]
Necesita Excel y pywin32. Nunca escribe sobre <libro.xlsx>.
"""
import os
import shutil
import sys
import time

import win32com.client as w

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import ingreso_por_mes  # noqa: E402
from build_master import (FINANCIEROS, GASTOS_DEPTO, INGRESOS, MESES, NO_OPERATIVOS,  # noqa: E402
                          OVERHEAD, UTILIDAD_DEPTO, rotulo)

HOJAS = ["BU1 Business Units", "BU2 Hotel", "BU3 Villas", "BU4 Consolidated",
         "BU5 Departments", "BU6 Versions", "BU7 Controls"]
MC = "CDEFGHIJKLMN"
SLOTS = 6                                   # versiones 2027 que entran en BU6 y BU7
VERSIONES_2027 = [("SI", "Draft1-OPTIMISTA"), ("SI", "Draft2-REALISTA"), ("SI", "Draft3"),
                  ("NO", "Draft4"), ("NO", "Draft5")]

USD, NUM1 = '#,##0;(#,##0);"-"', '#,##0.0;(#,##0.0);"-"'
USD2, PCT = '#,##0.00;(#,##0.00);"-"', '0.0%;-0.0%;"-"'
OSCURO, SECCION, TOTAL, AMARILLO, GRIS = 0x3A2A1F, 0xE6D8C9, 0xF2EBE3, 0x99FFFF, 0x6E6E6E
VERDE, ROJO = 0x3C7A1E, 0x0000C0


# ── Fórmulas ─────────────────────────────────────────────────────────────────
def lista(cods):
    return "{" + ",".join(f'"{c}"' for c in cods) + "}"


def _suma(tabla, cols, cond, cods):
    f = f"SUMIFS({cols},{cond},{tabla}[Linea],"
    return f'{f}"{cods[0]}")' if len(cods) == 1 else f"SUM({f}{lista(cods)}))"


def unidad(u, cods, k, v="BU_ver"):
    return _suma("tUnidades", f"INDEX(tUnidades[[M01]:[Annual]],0,{k})",
                 f'tUnidades[Etiqueta],{v},tUnidades[Unidad],"{u}"', cods)


def motor(cods, k, v="BU_ver"):
    return _suma("tMotor", f"INDEX(tMotor[[M01]:[Annual]],0,{k})", f"tMotor[Etiqueta],{v}", cods)


def linea(u, cods, k, v="BU_ver"):
    """Una línea del P&L de la unidad. CONS = el consolidado, de su propia tabla."""
    return motor(cods, k, v) if u == "CONS" else unidad(u, cods, k, v)


INDIC = {"KPI_AVAILABLE": "Total rooms available", "KPI_OCCUPIED": "Rooms occupied",
         "KPI_GUESTS": "Huéspedes"}


def kpi(u, cod, k, v="BU_ver"):
    if u != "CONS":
        return unidad(u, [cod], k, v)
    return (f"SUMIFS(INDEX(tEstadisticas[[M01]:[Anio]],0,{k}),tEstadisticas[Etiqueta],{v},"
            f'tEstadisticas[Indicador],"{INDIC[cod]}")')


def mayor(u, cats, k, v="BU_ver", extra=""):
    """El mayor de una unidad. Villas es el 0115 y Hotel todo lo demás.

    ⚠️ Hotel se saca restando y NO con "<>0115": Excel lee ese criterio como el número
    115, no descarta el texto «0115», y el Hotel salía con el gasto de Villas adentro."""
    if u == "HOTEL":
        return f"({mayor('CONS', cats, k, v, extra)}-{mayor('VILLAS', cats, k, v, extra)})"
    d = ',tGL[Dept code],"0115"' if u == "VILLAS" else ""
    f = f"SUMIFS(INDEX(tGL[[M01]:[Annual]],0,{k}),tGL[Etiqueta],{v}{d}{extra},tGL[Category],"
    return f'{f}"{cats[0]}")' if len(cats) == 1 else f"SUM({f}{lista(cats)}))"


def div(a, b):
    return f'IF(ABS({b})<0.005,"",({a})/({b}))'


GASTO = ["COST_OF_SALES", "PAYROLL", "OPERATING_EXPENSES", "ALLOCATIONS"]


# ── Escritura ────────────────────────────────────────────────────────────────
class Libro:
    def __init__(self, xl, wb):
        self.xl, self.wb = xl, wb
        # Los formatos van en el idioma de ESTE Excel: ver agregar_crecimiento.py.
        self.dec, self.mil = xl.International[2], xl.International[3]

    def loc(self, fmt):
        return fmt.translate(str.maketrans({",": self.mil, ".": self.dec}))

    def hoja(self, nombre, anchos, despues):
        ws = self.wb.Worksheets.Add(None, self.wb.Worksheets(despues))
        ws.Name = nombre
        ws.Cells.Font.Name = "Calibri"
        ws.Cells.Font.Size = 10
        for i, a in enumerate(anchos):
            ws.Columns(i + 1).ColumnWidth = a
        ws.Activate()
        self.xl.ActiveWindow.DisplayGridlines = False
        return Pag(self, ws, len(anchos))


def letra(n):
    s = ""
    while n:
        n, m = divmod(n - 1, 26)
        s = chr(65 + m) + s
    return s


class Pag:
    """Una hoja que se escribe de arriba hacia abajo, fila por fila."""

    def __init__(self, lib, ws, ncol):
        self.lib, self.ws, self.ncol, self.r = lib, ws, ncol, 0

    def fila(self, celdas, estilo="", fmt=None, fin=None):
        self.r += 1
        r, ws = self.r, self.ws
        if celdas:
            vals = [("" if c is None else str(c)) for c in celdas]
            ws.Range(f"A{r}:{letra(len(vals))}{r}").Formula2 = (tuple(vals),)
        rg = ws.Range(f"B{r}:{letra(fin or self.ncol)}{r}")
        if fmt:
            ws.Range(f"C{r}:{letra(fin or self.ncol)}{r}").NumberFormatLocal = self.lib.loc(fmt)
        b = ws.Range(f"B{r}")
        if estilo == "titulo":
            b.Font.Size, b.Font.Bold, b.Font.Color = 15, True, OSCURO
        elif estilo == "nota":
            b.Font.Italic, b.Font.Color = True, GRIS
        elif estilo == "encabezado":
            rg.Font.Bold, rg.Interior.Color, rg.Font.Color = True, OSCURO, 0xFFFFFF
            rg.HorizontalAlignment, rg.WrapText, rg.VerticalAlignment = -4152, True, -4108
            b.HorizontalAlignment = -4131
        elif estilo == "seccion":
            rg.Font.Bold, rg.Interior.Color = True, SECCION
        elif estilo == "subtotal":
            rg.Font.Bold = True
            rg.Borders(8).LineStyle = 1
        elif estilo == "total":
            rg.Font.Bold, rg.Interior.Color = True, TOTAL
            rg.Borders(8).LineStyle = 1
        elif estilo == "resto":
            rg.Font.Italic, rg.Font.Color = True, 0x808080
        elif estilo == "aux":
            ws.Rows(r).Hidden = True
        return r

    def saltar(self, n=1):
        self.r += n

    def desplegable(self, celda, origen):
        c = self.ws.Range(celda)
        c.Validation.Delete()
        c.Validation.Add(3, 1, 1, origen)
        c.Interior.Color = AMARILLO
        c.Font.Bold = True
        c.HorizontalAlignment = -4131
        c.Borders.LineStyle = 1

    def semaforo(self, rango):
        for cond, color in (('="OK"', VERDE), ('="CHECK"', ROJO)):
            fc = self.ws.Range(rango).FormatConditions.Add(1, 3, cond)
            fc.Font.Color, fc.Font.Bold = color, True
        self.ws.Range(rango).HorizontalAlignment = -4152

    def cerrar(self, congelar, horizontal=True):
        self.ws.Activate()
        win = self.lib.xl.ActiveWindow
        win.FreezePanes = False
        win.ScrollRow = win.ScrollColumn = 1
        self.ws.Range(congelar).Select()
        win.FreezePanes = True
        self.ws.Range("B1").Select()
        ps = self.ws.PageSetup
        ps.Orientation = 2 if horizontal else 1
        ps.Zoom = False
        ps.FitToPagesWide, ps.FitToPagesTall = 1, False
        ps.PrintArea = f"B1:{letra(self.ncol)}{self.r}"
        ps.CenterFooter = f"CWL · {self.ws.Name} · page &P of &N"


# ── BU2 / BU3 / BU4 · el P&L mensual de una unidad ───────────────────────────
UNIDADES = {
    "HOTEL": ("BU2 Hotel", "HOTEL", "Hotel business unit — monthly income statement",
              "Everything except Villas. Before 2027 there were no Villas, so Forecast 2026 and Actual 2025 "
              "are the whole hotel."),
    "VILLAS": ("BU3 Villas", "VILLAS", "Villas business unit — monthly income statement",
               "Revenue: the rooms revenue of the Villas plus what their guests buy (F&B, tours, transfers, "
               "sustainability fee). Expenses: payroll and operating expenses of department 0115. "
               "Villas start in 2027: there is no prior year."),
    "CONS": ("BU4 Consolidated", "CONSOLIDATED", "Consolidated (Hotel + Villas) — monthly income statement",
             "The full FinPlan income statement of the version. It is downloaded on its own, not added up here: "
             "the last block proves that Hotel + Villas gives the same figure every month."),
}


def hoja_pl(lib, u, despues, cuentas_villas):
    nombre, rot, titulo, nota = UNIDADES[u]
    comparar = u != "VILLAS"
    anchos = [2, 46] + [10.5] * 12 + [12.5, 9, 11] + ([13, 12, 9, 13] if comparar else [])
    p = lib.hoja(nombre, anchos, despues)
    p.fila(["", f"CWL · {titulo}"], "titulo")
    p.fila(["", nota + " USD, expenses shown positive."], "nota")
    estado = {"HOTEL": "BU_ok_hotel", "VILLAS": "BU_ok_villas", "CONS": "BU_ok_cons"}[u]
    p.fila(["", f'="Version: "&BU_ver&"   ·   Controls of this unit: "&{estado}'])
    p.ws.Range("B3").Font.Bold = True
    p.fila(["", "The version is chosen in BU1 Business Units."], "nota")
    aux = p.fila(["", "column # (helper)"] + list(range(1, 14)), "aux")
    cab = ["", f'=BU_ver&" — {rot}"'] + MESES + ["FY", "% of revenue", "Per occupied night"]
    if comparar:
        cab += ["=" + rotulo("F26"), "Variance $", "Variance %", "=" + rotulo("A25")]
    p.fila(cab, "encabezado")
    p.ws.Rows(p.r).RowHeight = 42
    R = {}

    def poner(clave, texto, estilo, f, fmt=USD, ratio=True, hist=True):
        """f((unidad, versión), k, col) arma la fórmula de UNA celda. Los años anteriores
        (columnas R y U) salen siempre del consolidado: no había Villas."""
        n = p.r + 1
        c = ["", texto] + [f"={f((u, 'BU_ver'), f'{x}${aux}', x)}" for x in MC + "O"]
        c += [f"={div(f'O{n}', 'O' + str(R['rev']))}" if ratio and "rev" in R else "",
              f"={div(f'O{n}', 'O' + str(R['occ']))}" if ratio and "occ" in R else ""]
        if comparar and hist:
            c += [f"={f(('CONS', 'ver_F26'), '13', 'R')}", f'=IF(R{n}="","",N(O{n})-R{n})',
                  "" if fmt == PCT else f"={div(f'O{n}-R{n}', f'ABS(R{n})')}",
                  f"={f(('CONS', 'ver_A25'), '13', 'U')}"]
        p.fila(c, estilo, fmt)
        if ratio:
            p.ws.Range(f"P{n}").NumberFormatLocal = lib.loc(PCT)
            p.ws.Range(f"Q{n}").NumberFormatLocal = lib.loc(USD2)
        if comparar:
            p.ws.Range(f"T{n}").NumberFormatLocal = lib.loc(PCT)
        R[clave] = n
        return n

    def pl(cods, cods_hist=None):
        return lambda s, k, c: linea(s[0], cods if s[1] == "BU_ver" else (cods_hist or cods), k, s[1])

    def razon(a, b):
        return lambda s, k, c: div(f"{c}{R[a]}", f"{c}{R[b]}")

    def resto(cod_total, ini, fin):
        return lambda s, k, c: f"{linea(s[0], [cod_total], k, s[1])}-SUM({c}{ini}:{c}{fin})"

    p.fila(["", "KEY INDICATORS"], "seccion")
    poner("ava", "Available room nights", "", lambda s, k, c: kpi(s[0], "KPI_AVAILABLE", k, s[1]), NUM1, False)
    poner("occ", "Occupied room nights", "", lambda s, k, c: kpi(s[0], "KPI_OCCUPIED", k, s[1]), NUM1, False)
    poner("pocc", "% Occupancy", "", razon("occ", "ava"), PCT, False)
    poner("pax", "Guests", "", lambda s, k, c: kpi(s[0], "KPI_GUESTS", k, s[1]), NUM1, False)
    # ADR y el ingreso por noche apuntan a filas que todavía no existen: se calculan.
    R["rooms"] = p.r + 4
    R["rev"] = R["rooms"] + len(INGRESOS) + 1
    poner("adr", "ADR (rooms revenue / occupied nights)", "", razon("rooms", "occ"), USD2, False)
    poner("trev", "Total revenue per occupied night", "", razon("rev", "occ"), USD2, False)

    def bloque(titulo_s, items, cod_total, texto_total, estilo):
        p.fila(["", titulo_s], "seccion")
        ini = p.r + 1
        for t, cods in items:
            poner(f"{cod_total}:{t}", t, "", pl(cods))
        poner(f"{cod_total}:otras", "Other lines (not listed)", "resto", resto(cod_total, ini, p.r))
        return poner(cod_total, texto_total, estilo, pl([cod_total]))

    esperado = R["rev"]
    total = bloque("REVENUE", INGRESOS, "TOTAL_REVENUES", "Total revenue", "total")
    assert total == esperado and R["TOTAL_REVENUES:Rooms"] == R["rooms"], "las filas de ingreso se corrieron"

    if u == "VILLAS":
        # Villas solo tiene SU departamento: abrirlo por línea daría un número y diez guiones.
        p.fila(["", "DEPARTMENTAL EXPENSES"], "seccion")
        ini = p.r + 1
        for t, cat in (("Payroll (department 0115)", "PAYROLL"),
                       ("Operating expenses (department 0115)", "OPERATING_EXPENSES")):
            poner(cat, t, "", lambda s, k, c, cat=cat: mayor("VILLAS", [cat], k))
        poner("gasto:otras", "Other lines (not listed)", "resto", resto("TOTAL_OPERATING_EXPENSES", ini, p.r))
        poner("TOTAL_OPERATING_EXPENSES", "Total departmental expenses", "subtotal", pl(["TOTAL_OPERATING_EXPENSES"]))
        poner("OPERATING_PROFIT", "DEPARTMENTAL PROFIT", "total", pl(["OPERATING_PROFIT"]))
        poner("TOTAL_OVERHEAD_EXPENSES", "Overhead", "", pl(["TOTAL_OVERHEAD_EXPENSES"]))
    else:
        bloque("DEPARTMENTAL EXPENSES (payroll + cost of sales + opex)", GASTOS_DEPTO,
               "TOTAL_OPERATING_EXPENSES", "Total departmental expenses", "subtotal")
        bloque("DEPARTMENTAL PROFIT", UTILIDAD_DEPTO, "OPERATING_PROFIT", "Total departmental profit", "total")
        bloque("UNDISTRIBUTED EXPENSES (overhead)", OVERHEAD, "TOTAL_OVERHEAD_EXPENSES", "Total overhead", "subtotal")

    p.fila(["", "RESULTS"], "seccion")
    if u != "CONS":
        poner("antes", "GOP before allocations", "subtotal", pl(["GOP_BEFORE_SHARED"], ["TOTAL_GOP"]))
        cr = "" if u == "VILLAS" else " (credit)"
        poner("al1", f"Operated departments charged to Villas{cr}", "", pl(["OPERATED_ALLOCATION"]))
        poner("al2", f"Shared services charged to Villas{cr}", "", pl(["SHARED_SERVICES"]))
    poner("TOTAL_GOP", "GOP (gross operating profit)", "total", pl(["TOTAL_GOP"]))
    poner("gop%", "   GOP margin", "resto", razon("TOTAL_GOP", "rev"), PCT, False)
    no_op = list(NO_OPERATIVOS) + ([] if u == "CONS" else [("Property insurance allocation", ["SHARED_INSURANCE"])])
    bloque("NON-OPERATING EXPENSES", no_op, "TOTAL_NON_OP_EXPENSES", "Total non-operating expenses", "subtotal")
    poner("EBITDA_BEFORE_CAPITAL", "EBITDA before capital", "total", pl(["EBITDA_BEFORE_CAPITAL"]))
    poner("CAPITAL_EXPENSE", "Capital reserve & capex", "", pl(["CAPITAL_EXPENSE"]))
    poner("EBITDA_AFTER_CAPITAL", "EBITDA after capital", "total", pl(["EBITDA_AFTER_CAPITAL"]))
    for t, cods in FINANCIEROS:
        poner(cods[0], t, "", pl(cods))
    poner("EBT", "Earnings before income taxes", "subtotal", pl(["EBT"]))
    poner("INCOME_TAXES", "Income taxes", "", pl(["INCOME_TAXES"]))
    poner("NET_PROFIT", "NET PROFIT", "total", pl(["NET_PROFIT"]))
    poner("net%", "   Net margin", "resto", razon("NET_PROFIT", "rev"), PCT, False)

    # El mismo gasto leído del mayor: lo que amarra la unidad por otro lado.
    p.saltar()
    if u == "VILLAS":
        p.fila(["", "EXPENSES BY ACCOUNT — general ledger, department 0115"], "seccion")
        ini = p.r + 1
        for cta, nom in cuentas_villas:
            poner(cta, f"{cta}  {nom}", "", lambda s, k, c, cta=cta:
                  mayor("VILLAS", GASTO, k, extra=f',tGL[Account],"{cta}"'))
        fin = p.r
        poner("ctas otras", "Other accounts (not listed)", "resto",
              lambda s, k, c: f"{mayor('VILLAS', GASTO, k)}-SUM({c}{ini}:{c}{fin})")
    else:
        p.fila(["", "EXPENSES BY NATURE — general ledger" +
                (", every department except 0115" if u == "HOTEL" else "")], "seccion")
        for t, cat in (("Cost of sales", "COST_OF_SALES"), ("Payroll", "PAYROLL"),
                       ("Operating expenses", "OPERATING_EXPENSES"),
                       ("Cafeteria & laundry credit (allocation)", "ALLOCATIONS")):
            poner("nat" + cat, t, "", lambda s, k, c, cat=cat: mayor(s[0], [cat], k, s[1]))
    poner("mayor", "Total expenses in the ledger", "subtotal", lambda s, k, c: mayor(s[0], GASTO, k, s[1]))
    poner("dif", "Check: P&L expenses − ledger (must be 0)", "resto", lambda s, k, c:
          f"ROUND({c}{R['TOTAL_OPERATING_EXPENSES']}+{c}{R['TOTAL_OVERHEAD_EXPENSES']}-{c}{R['mayor']},0)",
          ratio=False, hist=False)
    if u == "CONS":
        p.saltar()
        p.fila(["", "HOTEL + VILLAS − CONSOLIDATED (must be 0 every month)"], "seccion")
        R["suma_ini"] = p.r + 1
        for t, cod in (("Total revenue", "TOTAL_REVENUES"), ("Departmental profit", "OPERATING_PROFIT"),
                       ("GOP", "TOTAL_GOP"), ("EBITDA before capital", "EBITDA_BEFORE_CAPITAL"),
                       ("Income taxes", "INCOME_TAXES"), ("Net profit", "NET_PROFIT")):
            poner("s" + cod, t, "", lambda s, k, c, cod=cod:
                  f"ROUND({unidad('HOTEL', [cod], k)}+{unidad('VILLAS', [cod], k)}-{c}{R[cod]},2)",
                  USD2, False, False)
        poner("socc", "Occupied room nights", "", lambda s, k, c:
              f"ROUND({unidad('HOTEL', ['KPI_OCCUPIED'], k)}+{unidad('VILLAS', ['KPI_OCCUPIED'], k)}"
              f"-{c}{R['occ']},2)", USD2, False, False)
        R["suma_fin"] = p.r
    p.ws.Columns(1).Hidden = True
    p.cerrar("C7")
    return R


# ── BU1 · selector y las tres unidades lado a lado ───────────────────────────
def hoja_resumen(lib, despues):
    p = lib.hoja(HOJAS[0], [2, 48, 30, 15, 15, 15, 11, 11, 13], despues)
    ws = p.ws
    p.fila(["", "CWL · Business units — Hotel, Villas and Consolidated"], "titulo")
    p.fila(["", "Choose the version and the period in the yellow cells: the BU sheets follow, and the AM sheets follow "
                "the version. Switching needs no refresh."], "nota")
    p.saltar()
    p.fila(["", "Budget 2027 version", "Budget 2027 Working"])
    p.fila(["", "Period", "Full year"])
    p.fila(["", "column # (helper)", '=IF(C5="Full year",13,MATCH(C5,' + lista(MESES) + ",0))"], "aux")
    for n, c in (("BU_ver", "$C$4"), ("BU_k", "$C$6")):
        lib.wb.Names.Add(n, f"='{HOJAS[0]}'!{c}")
    p.desplegable("C4", "=BU_lista")
    p.desplegable("C5", "=BU_periodos")
    ws.Range("B4:B5").Font.Bold = True
    ws.Range("D4").Formula2 = ('=IF(COUNTIFS(tUnidades[Etiqueta],BU_ver,tUnidades[Unidad],"VILLAS")>0,"",'
                               '"This version is not loaded, or FinPlan cannot split it. See BU7 Controls.")')
    ws.Range("D4").Font.Color = ROJO
    p.saltar()
    p.fila(["", "Controls of the chosen version", "Hotel", "Villas", "Consolidated"], "encabezado", fin=5)
    p.fila(["", "All the checks of the unit (detail in BU7 Controls)", "=BU_ok_hotel", "=BU_ok_villas", "=BU_ok_cons"])
    p.semaforo(f"C{p.r}:E{p.r}")
    p.saltar()
    p.fila(["", '=BU_ver&" — "&C5', "Hotel", "Villas", "Consolidated", "Hotel + Villas − Consolidated",
            "Hotel % of revenue", "Villas % of revenue", "Consolidated % of revenue"], "encabezado")
    ws.Rows(p.r).RowHeight = 42
    cab = p.r
    R = {}
    UN = (("C", "HOTEL"), ("D", "VILLAS"), ("E", "CONS"))

    def poner(cl, t, estilo, f, fmt=USD, control=True, ratio=True):
        r = p.r + 1
        c = ["", t] + [f"={f(u, x)}" for x, u in UN]
        c += [f"=ROUND(C{r}+D{r}-E{r},2)" if control else ""]
        c += [f"={div(f'{x}{r}', x + str(R['rev']))}" for x, _ in UN] if ratio else []
        p.fila(c, estilo, fmt)
        ws.Range(f"F{r}").NumberFormatLocal = lib.loc(USD2)
        ws.Range(f"G{r}:I{r}").NumberFormatLocal = lib.loc(PCT)
        R[cl] = r

    def pl(*cods):
        return lambda u, c: linea(u, list(cods), "BU_k")

    def razon(a, b):
        return lambda u, c: div(f"{c}{R[a]}", f"{c}{R[b]}")

    p.fila(["", "KEY INDICATORS"], "seccion")
    poner("ava", "Available room nights", "", lambda u, c: kpi(u, "KPI_AVAILABLE", "BU_k"), NUM1, ratio=False)
    poner("occ", "Occupied room nights", "", lambda u, c: kpi(u, "KPI_OCCUPIED", "BU_k"), NUM1, ratio=False)
    poner("pocc", "% Occupancy", "", razon("occ", "ava"), PCT, False, False)
    poner("pax", "Guests", "", lambda u, c: kpi(u, "KPI_GUESTS", "BU_k"), NUM1, ratio=False)
    R["rooms"] = p.r + 5
    R["rev"] = esperado = R["rooms"] + len(INGRESOS) + 1
    poner("adr", "ADR (rooms revenue / occupied nights)", "", razon("rooms", "occ"), USD2, False, False)
    poner("revpar", "Rooms RevPAR (rooms revenue / available nights)", "", razon("rooms", "ava"), USD2, False, False)
    poner("trev", "Total revenue per occupied night", "", razon("rev", "occ"), USD2, False, False)
    p.fila(["", "REVENUE"], "seccion")
    ini = p.r + 1
    assert ini == R["rooms"]
    for t, cods in INGRESOS:
        poner("r:" + t, t, "", pl(*cods))
    fin = p.r
    poner("otras", "Other lines (not listed)", "resto",
          lambda u, c: f"{linea(u, ['TOTAL_REVENUES'], 'BU_k')}-SUM({c}{ini}:{c}{fin})")
    poner("rev", "Total revenue", "total", pl("TOTAL_REVENUES"))
    assert R["rev"] == esperado
    p.fila(["", "RESULTS"], "seccion")
    poner("oe", "Departmental expenses", "", pl("TOTAL_OPERATING_EXPENSES"))
    poner("op", "Departmental profit", "subtotal", pl("OPERATING_PROFIT"))
    poner("oh", "Overhead", "", pl("TOTAL_OVERHEAD_EXPENSES"))
    poner("al", "Allocations charged to Villas (credit to Hotel)", "", lambda u, c:
          "0" if u == "CONS" else unidad(u, ["OPERATED_ALLOCATION", "SHARED_SERVICES"], "BU_k"))
    poner("gop", "GOP (gross operating profit)", "total", pl("TOTAL_GOP"))
    poner("no", "Non-operating expenses (rent, fees, insurance)", "", pl("TOTAL_NON_OP_EXPENSES"))
    poner("eb", "EBITDA before capital", "total", pl("EBITDA_BEFORE_CAPITAL"))
    poner("ca", "Capital reserve & capex", "", pl("CAPITAL_EXPENSE"))
    poner("ea", "EBITDA after capital", "total", pl("EBITDA_AFTER_CAPITAL"))
    poner("fi", "Financial expenses", "", pl("FINANCIAL_EXPENSES"))
    poner("de", "Depreciation", "", pl("TOTAL_DEPRECIATIONS"))
    poner("ebt", "Earnings before income taxes", "subtotal", pl("EBT"))
    poner("tx", "Income taxes", "", pl("INCOME_TAXES"))
    poner("net", "NET PROFIT", "total", pl("NET_PROFIT"))
    p.saltar()
    p.fila(["", "HOW EACH UNIT IS MEASURED"], "seccion")
    for t in ("Villas revenue: its rooms revenue plus what its guests buy at the hotel (F&B, tours, transfers, sustainability fee).",
              "Villas expenses: payroll and operating expenses of department 0115, management fee and capital reserve on its "
              "revenue, and income tax on its result.",
              "Hotel: everything else, including all overhead, rent, insurance, depreciation and the cost of sales of what Villas guests buy.",
              "Allocations from Hotel to Villas are set in FinPlan. While they are off, the Villas result is a contribution, "
              "not a fully loaded profit.",
              "The AM sheets always show the Consolidated of the version chosen above."):
        n = p.fila(["", t])
        rg = ws.Range(f"B{n}:I{n}")
        rg.Merge()
        rg.WrapText, rg.VerticalAlignment = True, -4160
        ws.Rows(n).RowHeight = 27
    p.cerrar(f"C{cab + 1}", horizontal=False)
    return R


# ── BU5 · por departamento ───────────────────────────────────────────────────
DEPTOS = [   # nombre, líneas de ingreso, departamentos del mayor
    ("Rooms (standard)", ["REV_ROOMS", "REV_ROOMS_OTHER"], ["0110", "0116"]),
    ("F&B", ["REV_FB", "REV_FB_BEV", "REV_FB_MISC", "REV_PRIVATE_BAR"], ["0120", "0121"]),
    ("Tours", ["REV_TOURS"], ["0150"]),
    ("Transportation", ["REV_TRANSPORTATION"], ["0152"]),
    ("Spa", ["REV_SPA"], ["0130", "0140"]),
    ("Gift Shop / Store", ["REV_RETAIL", "REV_TIENDA"], ["0151", "0165"]),
    ("Laundry", ["REV_LAUNDRY"], ["0161", "0162"]),
    ("Innoceana & Crowther Lab", ["REV_INNOCEANA", "REV_CROWTHER_LAB"], ["0155", "0156"]),
    ("Sustainability Fee", ["REV_SUSTAINABILITY"], ["280"]),
]
APOYO = [("Administrative & General", ["0180", "0181", "0184"]), ("Sales & Marketing", ["0190"]),
         ("Maintenance", ["0200"]), ("Utilities", ["0210"]), ("Information systems (IT)", ["0230"]),
         ("Claro del Bosque", ["0205"]), ("Staff cafeteria", ["0220"])]


def hoja_deptos(lib, despues):
    p = lib.hoja(HOJAS[4], [2, 46] + [14] * 7, despues)
    p.fila(["", "CWL · Business units by department"], "titulo")
    p.fila(["", "Revenue from the income statement of each unit; expenses from the general ledger by department. "
                "Version and period: BU1 Business Units."], "nota")
    p.saltar()
    p.fila(["", f"=BU_ver&\" — \"&'{HOJAS[0]}'!C5", "Revenue", "Cost of sales", "Payroll", "Operating expenses",
            "Cafeteria & laundry credit", "Total expenses", "Profit"], "encabezado")
    p.ws.Rows(p.r).RowHeight = 30

    def gasto(deptos, cat):
        d = f'"{deptos[0]}"' if len(deptos) == 1 else lista(deptos)
        return (f'=SUM(SUMIFS(INDEX(tGL[[M01]:[Annual]],0,BU_k),tGL[Etiqueta],BU_ver,'
                f'tGL[Category],"{cat}",tGL[Dept code],{d}))')

    def fila(t, rev, cols, estilo=""):
        r = p.r + 1
        return p.fila(["", t, rev] + cols + [f"=SUM(D{r}:G{r})", f"=C{r}-H{r}"], estilo, USD)

    p.fila(["", "HOTEL — operated departments"], "seccion")
    a = p.r + 1
    for t, cods, ds in DEPTOS:
        fila(t, "=" + unidad("HOTEL", cods, "BU_k"), [gasto(ds, c) for c in GASTO])
    b = p.r
    p.fila(["", "HOTEL — support departments"], "seccion")
    c0 = p.r + 1
    for t, ds in APOYO:
        fila(t, "", [gasto(ds, c) for c in GASTO])
    c1 = p.r
    otros = fila("Other departments (not listed)", f"={unidad('HOTEL', ['TOTAL_REVENUES'], 'BU_k')}-SUM(C{a}:C{b})",
                 [f"={mayor('HOTEL', [c], 'BU_k')}-SUM({x}{a}:{x}{b})-SUM({x}{c0}:{x}{c1})"
                  for x, c in zip("DEFG", GASTO)], "resto")
    ho = fila("HOTEL — before allocations", f"=SUM(C{a}:C{b})+C{otros}",
              [f"=SUM({x}{a}:{x}{b})+SUM({x}{c0}:{x}{otros})" for x in "DEFG"], "total")
    p.fila(["", "VILLAS"], "seccion")
    vi = fila("VILLAS (department 0115) — before allocations", "=" + unidad("VILLAS", ["TOTAL_REVENUES"], "BU_k"),
              [gasto(["0115"], c) for c in GASTO], "total")
    p.saltar()
    co = fila("CONSOLIDATED", f"=C{ho}+C{vi}", [f"={x}{ho}+{x}{vi}" for x in "DEFG"], "total")
    p.saltar()
    p.fila(["", "CHECKS against the income statement (must be 0)", "Revenue", "GOP"], "encabezado", fin=4)
    chk = p.r + 1
    for t, u, r in (("Hotel", "HOTEL", ho), ("Villas", "VILLAS", vi), ("Consolidated", "CONS", co)):
        g = ["TOTAL_GOP"] if u == "CONS" else ["GOP_BEFORE_SHARED"]
        p.fila(["", t, f"=ROUND(C{r}-{linea(u, ['TOTAL_REVENUES'], 'BU_k')},0)",
                f"=ROUND(I{r}-{linea(u, g, 'BU_k')},0)"], "", USD, fin=4)
    p.cerrar("C5")
    return chk


# ── BU6 · las versiones lado a lado ──────────────────────────────────────────
def hoja_versiones(lib, despues):
    p = lib.hoja(HOJAS[5], [2, 42, 15] + [16] * SLOTS, despues)
    p.fila(["", "CWL · Budget 2027 versions by business unit — full year"], "titulo")
    p.fila(["", "Every 2027 version switched on in Config (up to six) appears here by itself after Data → Refresh All."], "nota")
    p.saltar()
    cols = [letra(4 + i) for i in range(SLOTS)]
    cab = p.fila(["", "Full year, USD", "=" + rotulo("F26")]
                 + [f'=IFERROR(INDEX(BU_lista,{i + 1}),"")' for i in range(SLOTS)], "encabezado")
    p.ws.Rows(cab).RowHeight = 42
    for rot, u in (("HOTEL", "HOTEL"), ("VILLAS", "VILLAS"), ("CONSOLIDATED", "CONS")):
        p.fila(["", rot], "seccion")
        R = {}

        def poner(cl, t, estilo, f, fmt=USD):
            R[cl] = p.r + 1
            c26 = "" if u == "VILLAS" else f"={f('CONS', 'ver_F26', 'C')}"
            p.fila(["", t, c26] + [f'=IF({x}${cab}="","",{f(u, f"{x}${cab}", x)})' for x in cols], estilo, fmt)

        def razon(a, b):
            return lambda un, v, c: div(f"{c}{R[a]}", f"{c}{R[b]}")

        def ln(*cods):
            return lambda un, v, c: linea(un, list(cods), "13", v)

        poner("ava", "Available room nights", "", lambda un, v, c: kpi(un, "KPI_AVAILABLE", "13", v))
        poner("occ", "Occupied room nights", "", lambda un, v, c: kpi(un, "KPI_OCCUPIED", "13", v))
        poner("pocc", "% Occupancy", "", razon("occ", "ava"), PCT)
        poner("rooms", "Rooms revenue", "", ln("REV_ROOMS", "REV_ROOMS_OTHER"))
        poner("adr", "ADR", "", razon("rooms", "occ"), USD2)
        poner("rev", "Total revenue", "total", ln("TOTAL_REVENUES"))
        poner("oe", "Departmental expenses", "", ln("TOTAL_OPERATING_EXPENSES"))
        poner("oh", "Overhead", "", ln("TOTAL_OVERHEAD_EXPENSES"))
        poner("gop", "GOP", "total", ln("TOTAL_GOP"))
        poner("gop%", "   GOP margin", "resto", razon("gop", "rev"), PCT)
        poner("eb", "EBITDA before capital", "subtotal", ln("EBITDA_BEFORE_CAPITAL"))
        poner("net", "NET PROFIT", "total", ln("NET_PROFIT"))
        p.saltar()
    p.r -= 1
    p.cerrar(f"C{cab + 1}")


# ── BU7 · los controles ──────────────────────────────────────────────────────
def hoja_controles(lib, despues, sumas, chk5, con_ingreso):
    p = lib.hoja(HOJAS[6], [2, 78] + [15] * SLOTS + [10], despues)
    ws = p.ws
    p.fila(["", "CWL · Controls by business unit (everything must be 0)"], "titulo")
    p.fila(["", "Each unit is validated on its own and for every 2027 version. USD, full year, rounded to the dollar. "
                "If a check is not 0: Data → Refresh All and look again."], "nota")
    p.saltar()
    cols = [letra(3 + i) for i in range(SLOTS)]
    st = letra(3 + SLOTS)
    cab = p.fila(["", "Check"] + [f'=IFERROR(INDEX(BU_lista,{i + 1}),"")' for i in range(SLOTS)] + ["Status"], "encabezado")
    ws.Rows(cab).RowHeight = 42

    def check(t, f):
        r = p.r + 1
        p.fila(["", t] + [f'=IF({x}${cab}="","",ABS(ROUND({f(f"{x}${cab}")},0)))' for x in cols]
               + [f'=IF(SUM({cols[0]}{r}:{cols[-1]}{r})=0,"OK","CHECK")'], "", USD)

    for rot, u, dep, nombre in (("HOTEL", "HOTEL", "0110", "BU_ok_hotel"), ("VILLAS", "VILLAS", "0115", "BU_ok_villas"),
                                ("CONSOLIDATED", "CONS", None, "BU_ok_cons")):
        cons = u == "CONS"
        p.fila(["", rot], "seccion")
        a = p.r + 1

        def L(v, *cods, u=u):
            return linea(u, list(cods), "13", v)

        if cons:
            check("Version loaded for this unit (0 = loaded)", lambda v:
                  f'IF(COUNTIFS(tMotor[Etiqueta],{v},tMotor[Linea],"TOTAL_GOP")=1,0,1)')
        else:
            check("Version loaded for this unit (0 = loaded)", lambda v, u=u:
                  f'IF(COUNTIFS(tUnidades[Etiqueta],{v},tUnidades[Unidad],"{u}",tUnidades[Linea],"TOTAL_GOP")=1,0,1)')
        check("Revenue lines add up to total revenue", lambda v: f"{L(v, 'REV_*')}-{L(v, 'TOTAL_REVENUES')}")
        check("Departmental profit = revenue − departmental expenses", lambda v:
              f"{L(v, 'OPERATING_PROFIT')}-{L(v, 'TOTAL_REVENUES')}+{L(v, 'TOTAL_OPERATING_EXPENSES')}")
        check("GOP = departmental profit − overhead" + ("" if cons else " − allocations"), lambda v:
              f"{L(v, 'TOTAL_GOP')}-{L(v, 'OPERATING_PROFIT')}+{L(v, 'TOTAL_OVERHEAD_EXPENSES')}"
              + ("" if cons else f"+{L(v, 'OPERATED_ALLOCATION', 'SHARED_SERVICES')}"))
        check("EBITDA before capital = GOP − non-operating expenses", lambda v:
              f"{L(v, 'EBITDA_BEFORE_CAPITAL')}-{L(v, 'TOTAL_GOP')}+{L(v, 'TOTAL_NON_OP_EXPENSES')}")
        check("Net profit = EBITDA − capital − financial − depreciation − income taxes", lambda v:
              f"{L(v, 'NET_PROFIT')}-{L(v, 'EBITDA_BEFORE_CAPITAL')}"
              f"+{L(v, 'CAPITAL_EXPENSE', 'FINANCIAL_EXPENSES', 'TOTAL_DEPRECIATIONS', 'INCOME_TAXES')}")

        # De acá para abajo, contra OTRA fuente.
        def hab(v, campo, dep=dep):
            nivel = '"Hotel"' if dep is None else f'"Set",tHabitaciones[Depto],"{dep}"'
            return f"SUMIFS(tHabitaciones[{campo}],tHabitaciones[Etiqueta],{v},tHabitaciones[Nivel],{nivel})"

        cual = "" if cons else f" (rooms of department {dep})"
        check("Rooms revenue in the P&L − room statistics" + cual, lambda v:
              f"{L(v, 'REV_ROOMS')}-{hab(v, 'Ingreso habitaciones')}")
        check("Occupied nights − room statistics" + cual, lambda v: f"{kpi(u, 'KPI_OCCUPIED', '13', v)}-{hab(v, 'Ocupadas')}")

        def gasto(v):
            return L(v, "TOTAL_OPERATING_EXPENSES", "TOTAL_OVERHEAD_EXPENSES")

        check("Expenses in the P&L − general ledger"
              + {"HOTEL": " (every department except 0115)", "VILLAS": " (department 0115)", "CONS": ""}[u],
              lambda v: f"{gasto(v)}-{mayor(u, GASTO, '13', v)}")

        def libretas(v):
            def suma(de_villas):
                return "+".join(f"SUMIFS({t}[Annual],{t}[Etiqueta],{v}" + (f',{t}[{c}],"0115")' if de_villas else ")")
                                for t, c in (("tPlanilla", "Dept GL"), ("tOpex", "Dept code"), ("tCostos", "Dept code")))
            # La comida del personal de Villas y su lavandería: las paga el Hotel y se las pasa.
            villas = (f'({suma(True)}+SUMIFS(tRepartos[Annual],tRepartos[Etiqueta],{v},tRepartos[Rol],"cargo",'
                      f'tRepartos[Depto GL],"0115"))')
            return {"HOTEL": f"-({suma(False)})+{villas}", "VILLAS": f"-{villas}", "CONS": f"-({suma(False)})"}[u]

        check("Expenses in the P&L − checkbooks (payroll + opex + cost of sales"
              + {"HOTEL": ", less staff meals and laundry passed to Villas)",
                 "VILLAS": ", plus staff meals and laundry received)", "CONS": ")"}[u],
              lambda v: gasto(v) + libretas(v))
        if cons:
            for t, cod in (("revenue", "TOTAL_REVENUES"), ("GOP", "TOTAL_GOP"),
                           ("EBITDA before capital", "EBITDA_BEFORE_CAPITAL"), ("net profit", "NET_PROFIT")):
                check(f"Hotel + Villas − Consolidated: {t}", lambda v, cod=cod:
                      f"{unidad('HOTEL', [cod], '13', v)}+{unidad('VILLAS', [cod], '13', v)}-{motor([cod], '13', v)}")

            def mayor_hueco(v):
                cods = f"FILTER(tMotor[Linea],tMotor[Etiqueta]={v})"
                return (f"IFERROR(MAX(ABS(SUMIFS(tUnidades[Annual],tUnidades[Etiqueta],{v},tUnidades[Linea],{cods})"
                        f"-SUMIFS(tMotor[Annual],tMotor[Etiqueta],{v},tMotor[Linea],{cods}))),1)")
            check("Hotel + Villas − Consolidated: largest gap in any P&L line", mayor_hueco)
        z = p.r
        p.fila(["", f"{rot} — result for the version chosen in BU1"] + [""] * SLOTS
               + [f'=IFERROR(IF(SUM(INDEX({cols[0]}{a}:{cols[-1]}{z},0,MATCH(BU_ver,{cols[0]}{cab}:{cols[-1]}{cab},0)))=0,'
                  f'"OK","CHECK"),"CHECK")'], "total")
        lib.wb.Names.Add(nombre, f"='{HOJAS[6]}'!${st}${p.r}")
        p.saltar()

    p.fila(["", "CHOSEN VERSION — other checks"], "seccion")

    def uno(t, f):
        r = p.r + 1
        p.fila(["", t, f"=ROUND({f},0)"] + [""] * (SLOTS - 1) + [f'=IF(C{r}=0,"OK","CHECK")'], "", USD)
    uno("Hotel + Villas − Consolidated, month by month (sum of every gap in BU4)",
        f"SUMPRODUCT(ABS('{HOJAS[3]}'!C{sumas[0]}:O{sumas[1]}))")
    uno("Departments add up to the income statement (BU5, chosen period)",
        f"SUMPRODUCT(ABS('{HOJAS[4]}'!C{chk5}:D{chk5 + 2}))")
    uno("Checkbook Consolidado shows the opex of the chosen version — if not 0: Data → Refresh All",
        'SUMPRODUCT((tDatos[Serie]="MES")*(LEFT(tDatos[Cuenta],1)="7")*(tDatos[Detalle]="")*tDatos[Anual])'
        "-SUMIFS(tOpex[Annual],tOpex[Etiqueta],BU_ver)")
    if con_ingreso:
        uno("Revenue rebuild (RV3 Inputs, Resumen, R1–R8) was read for the chosen version — if not 0: Data → Refresh All",
            """IF(IFERROR(INDEX('RV Data'!$C:$C,MATCH("INFO|version|0",'RV Data'!$A:$A,0)),"")='RV3 Inputs'!$B$7,0,1)""")
        uno("Revenue rebuild: total calculated in Resumen − total revenue of the P&L (Consolidated)",
            f"Resumen!$E$17-{motor(['TOTAL_REVENUES'], '13')}")
        uno("Revenue rebuild: Villas (rooms and package) − Villas revenue in its P&L",
            f"Resumen!$C$17-{unidad('VILLAS', ['TOTAL_REVENUES'], '13')}")
    p.semaforo(f"{st}{cab + 1}:{st}{p.r}")
    p.cerrar(f"C{cab + 1}")


# ── Config, consulta y hojas existentes ──────────────────────────────────────
def preparar_config(wb):
    c = wb.Worksheets("Config")
    lo = c.ListObjects("tVersiones")
    ini, fin = lo.DataBodyRange.Row, lo.DataBodyRange.Row + lo.ListRows.Count - 1
    # Los Draft cambian de nombre en FinPlan (Draft1 → Draft1-OPTIMISTA): la fila vieja
    # bajaría «no existe». Se reescriben las de borradores 2027 y se respeta el resto.
    quedan = [r for r in range(ini, fin + 1) if not str(c.Cells(r, 2).Value or "").startswith("Budget 2027 Draft")]
    assert quedan == list(range(ini, quedan[-1] + 1)), "hay filas después de los Draft: revisar Config a mano"
    n = quedan[-1]
    lo.Resize(c.Range(f"A{ini - 1}:E{max(fin, n + len(VERSIONES_2027))}"))
    for i, (usar, v) in enumerate(VERSIONES_2027):
        c.Range(f"A{n}:E{n}").Copy()
        c.Range(f"A{n + 1 + i}:E{n + 1 + i}").PasteSpecial(-4122)
        for j, x in enumerate((usar, f"Budget 2027 {v}", "2027", "BUDGET", v)):
            c.Cells(n + 1 + i, 1 + j).Formula = x
    wb.Application.CutCopyMode = False


def preparar_consulta(wb):
    for q in list(wb.Queries):
        if q.Name == "Unidades":
            q.Delete()
    for s in list(wb.Worksheets):
        if s.Name == "P&L Units":
            s.Delete()
    wb.Queries.FastCombine = True
    wb.Queries.Add("Unidades", open(os.path.join(AQUI, "unidades.m"), encoding="utf-8").read(),
                   "P&L of each business unit (Hotel / Villas), 2027 versions switched on, from FinPlan")
    ws = wb.Worksheets.Add(None, wb.Worksheets("P&L Motor"))
    ws.Name = "P&L Units"
    lo = ws.ListObjects.Add(0, "OLEDB;Provider=Microsoft.Mashup.OleDb.1;Data Source=$Workbook$;Location=Unidades;"
                               'Extended Properties=""', None, 1, ws.Range("A1"))
    lo.Name = "tUnidades"
    q = lo.QueryTable
    q.CommandType, q.CommandText, q.RefreshStyle = 2, "SELECT * FROM [Unidades]", 0
    q.BackgroundQuery, q.PreserveColumnInfo, q.AdjustColumnWidth = False, True, True


def refrescar(wb):
    for s in wb.Worksheets:
        for lo in s.ListObjects:
            try:
                q = lo.QueryTable
            except Exception:      # tabla escrita a mano (tVersiones)
                continue
            t, antes = time.time(), q.BackgroundQuery
            q.BackgroundQuery = False
            q.Refresh(False)
            q.BackgroundQuery = antes
            print(f"  {s.Name:24s} {lo.ListRows.Count:6d} filas  {time.time() - t:5.1f}s", flush=True)


def listas(lib):
    """Al pie de AM98: lo que alimenta los dos desplegables de BU1."""
    ws = lib.wb.Worksheets("AM98 Versions")
    ws.Range("B12:D30").ClearContents()
    ws.Range("B12").Value, ws.Range("D12").Value = "Budget 2027 versions switched on in Config", "Periods"
    ws.Range("B12:D12").Font.Bold = True
    ws.Range("B13").Formula2 = ('=FILTER(tVersiones[Etiqueta],(tVersiones[Anio]=2027)*(tVersiones[Tipo]="BUDGET")'
                                '*(UPPER(tVersiones[Usar])<>"NO"),"—")')
    ws.Range("D13:D25").Value = tuple((x,) for x in ["Full year"] + MESES)
    ws.Calculate()
    lib.wb.Names.Add("BU_lista", "='AM98 Versions'!$B$13#")
    lib.wb.Names.Add("BU_periodos", "='AM98 Versions'!$D$13:$D$25")


VERSION_ELEGIDA = 'IFERROR(INDEX(tMotor[Version],MATCH(BU_ver,tMotor[Etiqueta],0)),"Working")'


def ligar_ingreso(wb):
    """RV3 Inputs / Resumen / R1–R8 (v14 en adelante): leen UNA versión, la del selector.

    Va antes de refrescar, porque su consulta lee pRV_ver. Devuelve False si el libro
    es anterior y no trae esas hojas."""
    if "RV3 Inputs" not in [s.Name for s in wb.Worksheets]:
        return False
    rv = wb.Worksheets("RV3 Inputs")
    rv.Range("B7").NumberFormat = "General"
    rv.Range("B7").Formula2 = "=" + VERSION_ELEGIDA
    ingreso_por_mes.aplicar(wb)
    return True


def ligar_existentes(lib):
    wb = lib.wb
    ws = wb.Worksheets("AM98 Versions")
    ws.Range("B8").Formula2 = "=BU_ver"
    ws.Range("E8").Value = "Budget 2027: the version chosen in BU1 Business Units"
    # La celda venía con formato Texto: así, la fórmula quedaba escrita y no calculaba.
    wb.Worksheets("Config Checkbook").Range("E5").NumberFormat = "General"
    wb.Worksheets("Config Checkbook").Range("E5").Formula2 = "=" + VERSION_ELEGIDA
    for s in wb.Worksheets:     # el único rótulo escrito a mano con el nombre de la versión
        if s.Name == "AM16 Payroll by Dept" and s.Range("B231").Formula == "POSITIONS BY DEPARTMENT — Budget 2027 Working":
            s.Range("B231").Formula2 = '="POSITIONS BY DEPARTMENT — "&ver_B27'
    ix = wb.Worksheets("00 Index")
    ult = ix.Cells(ix.Rows.Count, 2).End(-4162).Row
    ya = {str(ix.Cells(r, 2).Value) for r in range(5, ult + 1)}
    num = int(ix.Cells(ult, 1).Value or 0)
    for nombre, que in zip(HOJAS, (
            "START HERE: choose the Budget 2027 version and the period; Hotel, Villas and Consolidated side by side",
            "Hotel as its own business unit: monthly income statement, vs Forecast 2026 and Actual 2025",
            "Villas as its own business unit: monthly income statement and expenses by account",
            "Consolidated monthly income statement, same layout, with Hotel + Villas = Consolidated month by month",
            "Revenue, cost, payroll, opex and profit by department, Hotel and Villas",
            "Every Budget 2027 version side by side, by business unit",
            "Checks of each business unit on its own, for every version (everything must be 0)")):
        if nombre in ya:
            continue
        ult, num = ult + 1, num + 1
        ix.Range(f"A{ult - 1}:C{ult - 1}").Copy()
        ix.Range(f"A{ult}:C{ult}").PasteSpecial(-4122)
        ix.Cells(ult, 1).Formula, ix.Cells(ult, 2).Formula, ix.Cells(ult, 3).Formula = str(num), nombre, que
    lib.xl.CutCopyMode = False


def main():
    origen, salida = (os.path.abspath(x) for x in sys.argv[1:3])
    sin_refrescar = "--sin-refrescar" in sys.argv
    assert origen.lower() != salida.lower(), "la salida no puede ser el libro de origen"
    shutil.copyfile(origen, salida)
    xl = w.DispatchEx("Excel.Application")
    xl.Visible = xl.DisplayAlerts = xl.AskToUpdateLinks = False
    wb = None
    try:
        wb = xl.Workbooks.Open(salida, 0)
        xl.Calculation = -4135
        for s in list(wb.Worksheets):
            if s.Name in HOJAS:
                s.Delete()
        if not sin_refrescar:
            preparar_config(wb)
            preparar_consulta(wb)
        lib = Libro(xl, wb)
        listas(lib)
        # Provisorios: las hojas se citan entre ellas antes de existir todas.
        for n in ("BU_ver", "BU_k", "BU_ok_hotel", "BU_ok_villas", "BU_ok_cons"):
            wb.Names.Add(n, '="—"')
        # El selector, aunque todavía no exista su hoja: las consultas de una sola versión
        # (Checkbook Consolidado, ingreso) lo leen al refrescar.
        wb.Names("BU_ver").RefersTo = '="Budget 2027 Working"'
        con_ingreso = ligar_ingreso(wb)
        if not sin_refrescar:
            refrescar(wb)
        if "--filas-ingreso" in sys.argv:      # {versión: filas}, del servicio corrido en local
            import json
            with open(sys.argv[sys.argv.index("--filas-ingreso") + 1], encoding="utf-8") as f:
                ingreso_por_mes.poner_filas(wb, json.load(f)["Working"])
        gl = wb.Worksheets("GL").ListObjects("tGL")
        i = {c.Name: n for n, c in enumerate(gl.ListColumns)}
        villas = sorted({(str(f[i["Account"]]), str(f[i["Account name"]])) for f in gl.DataBodyRange.Value
                         if f[i["Dept code"]] == "0115" and f[i["Category"]] in GASTO
                         and "2027" in str(f[i["Etiqueta"]]) and abs(f[i["Annual"]] or 0) > 0.005})
        hoja_resumen(lib, "00 Index")
        hoja_pl(lib, "HOTEL", HOJAS[0], villas)
        hoja_pl(lib, "VILLAS", HOJAS[1], villas)
        cons = hoja_pl(lib, "CONS", HOJAS[2], villas)
        chk5 = hoja_deptos(lib, HOJAS[3])
        hoja_versiones(lib, HOJAS[4])
        hoja_controles(lib, HOJAS[5], (cons["suma_ini"], cons["suma_fin"]), chk5, con_ingreso)
        ligar_existentes(lib)
        for n in HOJAS:
            wb.Worksheets(n).Tab.Color = 0x7F3F1F
        xl.Calculation = -4105
        xl.CalculateFull()
        wb.Worksheets(HOJAS[0]).Activate()
        wb.Save()
        print("controles:", [wb.Worksheets(HOJAS[0]).Range(c).Text for c in ("C9", "D9", "E9")])
        print("listo:", salida)
    finally:
        if wb is not None:
            wb.Close(False)
        xl.Quit()


if __name__ == "__main__":
    main()
