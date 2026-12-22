"""Libro auditable del cash flow (Budget 2027, cualquier versión) — paquete para el dueño.
Se ejecuta con exec() desde cf_paquete/__init__.py con los datos ya en el namespace
(OUT = BytesIO). Generado a partir del libro validado contra FinPlan (Control C32 = 0)."""
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter as L
from openpyxl.comments import Comment

wb = Workbook()
AR = "Arial"
def F(**k):
    return Font(name=AR, size=k.pop("size", 10), **k)
BLUE, GREEN, BLACK = "0000FF", "008000", "000000"
NUM = '#,##0;(#,##0);"-"'
NUM2 = '#,##0.00;(#,##0.00);"-"'
PCT = '0.0%;(0.0%);"-"'
HDR = PatternFill("solid", fgColor="16234D")
SUB = PatternFill("solid", fgColor="E8EDF7")
TOT = PatternFill("solid", fgColor="DCE6F1")
YEL = PatternFill("solid", fgColor="FFFF00")
G27 = PatternFill("solid", fgColor="C6E0B4")
MES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]
NOTE = dict(size=9, color="595959")
# Ancla de 2026 (owner 2026-12-21: «debe trabajar con el forecast de diciembre CF»). Antes fijo
# «November CF», real ene–oct; ahora se lee del escenario anclado y de su último mes real.
_mes = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
_mon = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
ANC_TXT = f"Forecast 2026 · {ANC_V}"
REAL_TXT = f"ene–{_mes[ANC_THR - 1]}"                                   # meses reales del ancla
FC_TXT = "dic" if ANC_THR == 11 else f"{_mes[ANC_THR]}–dic"              # meses de forecast
REAL_EN, FC_EN = f"Jan–{_mon[ANC_THR - 1]}", ("Dec" if ANC_THR == 11 else f"{_mon[ANC_THR]}–Dec")
# Meses de la hoja «Real 2026» que salen del Cash Flow Summary del owner-dashboard (contabilidad).
# Owner 2026-12-21: «debe tomar balance y cash flow de noviembre como real». Nov-26 = CF_SUMMARY
# 2026-11 (subido 21-dic 09:53); su caja final 351,109.61 = balance real de nov-26 en FinPlan.
_NOV_REAL = {"Net Operating Income": -187777.34, "Capex (aprobado + nuevo + reserva 4%)": -348270.38,
             "Deposits Received": 529919.55, "Deposits Applied": -375783.30, "Accounts Payable": 96885.67,
             "Accounts Receivable": -63855.39, "Inventory": -7445.36, "Tax credits/debits": -58705.98,
             "Deferred expense (prepagos)": -4526.85, "Depreciation (no caja, se suma)": 27398.61,
             "Provisions and reserves": -13689.13, "Contributions (Distributions)": 361775.00,
             "Exchange rate variations": -20833.91, "House Ledger": -1173.13}
_NOV_NET, _NOV_BANK = -66081.94, 351109.61
_REAL_CONT = 11 if ANC_THR >= 11 else 10


def title(ws, t, sub=None):
    ws["A1"] = t
    ws["A1"].font = F(bold=True, size=14, color="16234D")
    if sub:
        ws["A2"] = sub
        ws["A2"].font = F(italic=True, size=9, color="595959")


def put(ws, ref, v, color=BLACK, fmt=None, bold=False, fill=None, comment=None, size=10):
    c = ws[ref]
    c.value = v
    c.font = F(color=color, bold=bold, size=size)
    if fmt:
        c.number_format = fmt
    if fill:
        c.fill = fill
    if comment:
        c.comment = Comment(comment, "FinPlan CWL")
    return c


def note(ws, ref, text):
    c = ws[ref]
    c.value = text
    c.font = F(**NOTE)
    return c


def hdr_row(ws, row, labels, start_col=1):
    for i, t in enumerate(labels):
        c = ws.cell(row=row, column=start_col + i, value=t)
        c.font = F(bold=True, color="FFFFFF")
        c.fill = HDR
        c.alignment = Alignment(horizontal="center", wrap_text=True)


# ═════════════════════════ Supuestos ═════════════════════════
S = wb.active
S.title = "Supuestos"
title(S, "Supuestos del modelo de caja 2027 — CWL",
      "Celdas AZULES = datos de entrada (editables). Todo lo demás del libro es fórmula. Fuente: FinPlan · Budget 2027 · Working (12-dic-2026).")
params = [
    ("Caja inicial 1-ene-2027", OPENING, NUM2, f"Cierre dic-2026 de '{ANC_TXT}' (real {REAL_TXT} 2026 + forecast {FC_TXT}). El forecast 2026 usa los mismos criterios de 2027 (cobros, depósitos, tarjeta, planilla 100% mes siguiente), para que los saldos de dic-26 cuadren con lo que paga/cobra enero 27. Sale del saldo de banco real a {_mes[ANC_THR - 1]}-26 + forecast {FC_TXT}."),
    ("Factor bruto del depósito", float(P.get("dep_gross_factor", 1.11)), "0.00", "Depósito bruto / revenue neto. Medido en Opera (deposit ledger 2026): el depósito incluye impuestos y servicio."),
    ("Depósito del mismo mes (% revenue)", float(P.get("dep_same_month", 0.11)), PCT, "Reservas que pagan en el mismo mes de la estadía (Opera 2026). NO mueve la caja: se recibe y se aplica en el mismo mes (auditoría externa 13-dic-2026: 0% y 20% dan la misma caja). Solo cambia el bruto de Deposits Received / Applied."),
    ("Retención de depósitos", float(P.get("retention", 0.0)), PCT, "Se retiene y se libera al mes siguiente. 0% desde el estudio de Opera."),
    ("% del cobro con tarjeta", float(P.get("card_pct", 0.45)), PCT, "Opera 2026: tarjetas (incl. BAC Compra Click) / cobros totales."),
    ("Retención IVA sobre tarjeta", float(P.get("card_iva_ret", 0.05)), PCT, "Retención de IVA del adquirente; crédito contra el IVA del mes."),
    ("Retención Renta sobre tarjeta", float(P.get("card_renta_ret", 0.0)), PCT, "Auditoría externa 13-dic-2026: 1.67% medido en el mayor (cuenta 1000-0002-020-002-001-01 BAC, ago–oct 2026). Anticipo de renta: sale de caja y reduce la renta a pagar en mar-2028. Pendiente: tasa legal y base con las liquidaciones de BAC (Tesorería)."),
    ("Tasa de IVA", float(P.get("iva_rate", 0.13)), PCT, "IVA Costa Rica."),
    ("% proveedores pagado el mismo mes", float(P.get("ap_same_pct", 0.60)), PCT, "El 40% restante se paga el mes siguiente (criterio del modelo 2026 del owner). No aplica a la planilla."),
    ("Factura de planilla: % pagado el mes siguiente", float(P.get("payroll_next_pct", 1.0)), PCT, "Owner 12-dic-2026: la factura de payroll se paga 100% el mes siguiente. Owner 13-dic-2026: la factura mensual NO trae aguinaldo ni vacaciones (se provisionan en el hotel y se cobran cuando se dan)."),
    ("Management fee + payroll processing: % pagado el mes siguiente", 1.0, PCT, "Owner 13-dic-2026: se pagan 100% el mes siguiente porque hay que cerrar el mes para saber cuánto es. Fee = máx(3% del revenue, 5,000); payroll processing = cuenta 7465 (Administración). Ambos llevan IVA 13%."),
    ("Servicio 10% (A&B)", float(P.get("service_rate", 0.10)), PCT, "Cargo de servicio de ley; se cobra con A&B y se paga a empleados."),
    ("Rezago pago del servicio (meses)", int(P.get("service_lag", 1)), "0", "Meses entre el cobro del servicio y su pago a empleados. Ventana fila 43 lee este valor (conectado en la auditoría externa 13-dic-2026; antes era fijo en 1)."),
    ("Mes de pago del aguinaldo", 12, "0", "Diciembre. Paga el período de diciembre del año anterior a noviembre del año (ley CR)."),
    ("Vacaciones: días provisionados por persona por mes", VDIAS, "0.0", "Owner 14-dic-2026: 1 día por persona por mes según su salario total (salario cotizable ÷ 30). Solo balance: NO afecta el P&L (el salario ya incluye las vacaciones). No viene en la factura mensual; se paga cuando se disfruta (columna L, may–oct). 0 = apagado."),
    ("Impuesto de renta pagado en 2027", RENTA_PAGO, NUM, "Sale de FinPlan (fila 'Impuesto de renta' del cash flow del Budget). Owner 13-dic-2026: 0. El año 2026 cierra en pérdida (YTD oct −441k) y el balance trae pérdidas fiscales diferidas (3.7M). El impuesto sobre la utilidad 2027 (120,912) se paga en marzo 2028; pendiente confirmar con contabilidad si las pérdidas lo reducen."),
    ("Mes de pago de renta", RENTA_MES, "0", "Mes en que FinPlan paga la renta (marzo por defecto)."),
    ("Seguro: se paga cada N meses (6 = semestral, 3 = trimestral)", SEGURO_MESES, "0", "Owner 13-dic-2026: prepago semestral; cambiar a 3 para trimestral. Vacío = usar la fila manual 'Otros' de abajo. El P&L lo gasta por mes (Property insurance)."),
    ("Seguro: mes del primer pago", SEGURO_INICIO, "0", "1 = enero → semestral: ene y jul; trimestral: ene, abr, jul, oct."),
]
hdr_row(S, 3, ["", "Parámetro", "Valor", "Fuente / criterio"])
P_ROW = {}
for i, (lab, v, fmt, src) in enumerate(params):
    r = 4 + i
    P_ROW[lab] = r
    put(S, f"B{r}", lab)
    put(S, f"C{r}", v, BLUE, fmt)
    note(S, f"D{r}", src)


def pref(lab):
    return f"Supuestos!$C${P_ROW[lab]}"


GF = pref("Factor bruto del depósito")
DSM = pref("Depósito del mismo mes (% revenue)")
RET = pref("Retención de depósitos")
CARD = pref("% del cobro con tarjeta")
CIVA = pref("Retención IVA sobre tarjeta")
CREN = pref("Retención Renta sobre tarjeta")
IVA = pref("Tasa de IVA")
APS = pref("% proveedores pagado el mismo mes")
PNX = pref("Factura de planilla: % pagado el mes siguiente")
FNX = pref("Management fee + payroll processing: % pagado el mes siguiente")
SR = pref("Servicio 10% (A&B)")
SLAG = pref("Rezago pago del servicio (meses)")
PAYM = pref("Mes de pago del aguinaldo")
VDI = pref("Vacaciones: días provisionados por persona por mes")
SGC = pref("Seguro: se paga cada N meses (6 = semestral, 3 = trimestral)")
SGI = pref("Seguro: mes del primer pago")
from openpyxl.worksheet.datavalidation import DataValidation
_dv = DataValidation(type="list", formula1='"3,6"', allow_blank=True, showDropDown=False)
S.add_data_validation(_dv)
_dv.add(SGC.replace("Supuestos!", "").replace("$", ""))
RENTA = pref("Impuesto de renta pagado en 2027")
RMES = pref("Mes de pago de renta")
OPEN = pref("Caja inicial 1-ene-2027")

r0 = 4 + len(params) + 3
MATRIZ_R0 = r0   # fila del encabezado de la matriz de cobro (r0 se reusa más abajo)
put(S, f"B{r0-2}", "Matriz de cobro: % del revenue de cada MES DE ESTADÍA según cuándo se cobra", bold=True)
note(S, f"B{r0-1}", "Fuente: estudio de depósitos Opera 2026 + reglas del owner (20–31 dic al 100% dos meses antes; agencias a 8 días: 28% pasa al mes siguiente). Detalle en 'Modelos corridos'.")
hdr_row(S, r0, ["", "Mes de estadía", "4 meses antes", "3 meses antes", "2 meses antes", "1 mes antes", "Mismo mes",
                "Mes siguiente (crédito)", "Suma (=100%)", "", "Aguinaldo provisión mes", "Vacaciones: peso del mes de disfrute"])
for i in range(12):
    r = r0 + 1 + i
    put(S, f"B{r}", MES[i])
    for j in range(6):
        put(S, f"{L(3 + j)}{r}", TM[i][j], BLUE, PCT)
    put(S, f"I{r}", f"=SUM(C{r}:H{r})", fmt=PCT)
    put(S, f"K{r}", AGUI[i], BLUE, NUM2,
        comment="Aguinaldo provisionado por mes según la planilla del escenario (FinPlan)." if i == 0 else None)
    put(S, f"L{r}", VUSO[i], BLUE, "0.0",
        comment="Peso de cada mes en el pago de vacaciones (1 = se disfrutan, 0 = no). En cada mes de disfrute se paga el saldo × peso / pesos que quedan del año, así la provisión queda en 0 al cerrar octubre." if i == 0 else None)
TMR = f"Supuestos!$C${r0 + 1}:$H${r0 + 12}"
AGR = f"Supuestos!$K${r0 + 1}:$K${r0 + 12}"
VUR = f"Supuestos!$L${r0 + 1}:$L${r0 + 12}"

rm = r0 + 16
put(S, f"B{rm - 1}", "Movimientos manuales 2027 (no salen del modelo) — editar aquí", bold=True)
hdr_row(S, rm, ["", "Partida"] + [f"{m}-27" for m in MES] + ["Nota"])
MAN = {}
manual = [
    ("CAPEX_PREV", "Capex previamente aprobado", [0] * 12, "Sin proyectos cargados para 2027."),
    ("CAPEX_NEW", "Capex nuevo", [0] * 12, "Sin proyectos cargados para 2027 (pendiente confirmar con el owner)."),
    ("CAPEX_SMALL", "Capex proyectos pequeños", [0] * 12, ""),
    ("OTH_CONTRIB", "Aportes / (distribuciones) de socios", [0] * 12, "Pendiente confirmar con el owner."),
    ("OTH_OTHER", "Otros (solo si el seguro se deja vacío arriba)", list(FP.get("OTH_OTHER") or [0] * 12), "Se usa únicamente si 'Seguro: se paga cada N meses' está vacío."),
    ("OTH_FX", "Diferencial cambiario", [0] * 12, "En 2026 osciló ±60k/mes con neto casi 0: se presupuesta 0."),
    ("OTH_HOUSE", "House ledger", [0] * 12, ""),
    ("OTH_ADJUST", "Ajuste manual", list(FP.get("OTH_ADJUST") or [0] * 12), "Fila 'Ajuste manual' de FinPlan. Auditoría externa 13-dic-2026: (a) depósitos cobrados hasta el 31-oct-2026 que la matriz volvía a cobrar en 2027, medido por reserva en Opera: neto −12,786; (b) CxP real de oct-26 que el modelo no pagaba: −8,462.95 en enero. Total −21,248.95."),
]
for i, (k, lab, vals, nt) in enumerate(manual):
    r = rm + 1 + i
    MAN[k] = r
    put(S, f"B{r}", lab)
    for m in range(12):
        put(S, f"{L(3 + m)}{r}", vals[m], BLUE, NUM)
    note(S, f"O{r}", nt)
    if k.startswith("CAPEX_"):
        for m in range(12):
            S[f"{L(3 + m)}{r}"].fill = YEL
# Capex adicional como % del revenue (opción equivalente al modo "% de ventas" de FinPlan)
cp0 = rm + 1 + len(manual) + 2
put(S, f"B{cp0 - 1}", "Capex ADICIONAL al 4% — opción B: % del revenue del mes (se suma a los montos de arriba)", bold=True)
hdr_row(S, cp0, ["", "Partida", "% revenue", "Nota"])
CPX_PCT = {}
for i, (k, lab) in enumerate([("CAPEX_PREV", "Capex previamente aprobado"), ("CAPEX_NEW", "Capex nuevo"), ("CAPEX_SMALL", "Capex proyectos pequeños")]):
    rr = cp0 + 1 + i
    CPX_PCT[k] = rr
    put(S, f"B{rr}", lab)
    put(S, f"C{rr}", 0, BLUE, PCT, fill=YEL)
    note(S, f"D{rr}", "Ej.: 2% = 0.02 → 2% del revenue de cada mes. En FinPlan: misma fila, modo '% de ventas'.")
note(S, f"B{cp0 + 5}", "Opción A: teclear montos por mes en las filas amarillas de 'Movimientos manuales' (modo 'Manual' en FinPlan). Opción B: % del revenue. Se pueden combinar; valores positivos = salida de caja.")
S.column_dimensions["A"].width = 2
S.column_dimensions["B"].width = 38
for c in range(3, 15):
    S.column_dimensions[L(c)].width = 12
S.column_dimensions["O"].width = 70

# ═════════════════════════ P&L (ventana 36 meses) ═════════════════════════
Pw = wb.create_sheet("P&L")
title(Pw, "P&L que alimenta la caja — ventana 2026 ↔ 2028",
      f"2026 = {ANC_TXT} (real {REAL_TXT} + forecast {FC_TXT}) · 2027 = Budget 2027 · Working · 2028 = Budget 2028 · Working. Valores de FinPlan al 12-dic-2026.")
C0 = 4
cols = [L(C0 + j) for j in range(36)]
put(Pw, "A4", "Año")
put(Pw, "A5", "Mes")
for j in range(36):
    put(Pw, f"{cols[j]}4", str(2026 + j // 12), bold=True, fill=G27 if 12 <= j < 24 else SUB)
    put(Pw, f"{cols[j]}5", MES[j % 12], bold=True, fill=G27 if 12 <= j < 24 else SUB)
series = [(6, "Revenue total", R26 + R27 + R28), (7, "Operating expenses", OPX26 + OPX27 + OPX28),
          (8, "Overhead expenses", OVH26 + OVH27 + OVH28), (9, "Non-allocated (rent, fees, seguro, otros)", NOP26 + NOP27 + NOP28)]
for r, lab, vals in series:
    put(Pw, f"A{r}", lab)
    for j in range(36):
        put(Pw, f"{cols[j]}{r}", vals[j], BLUE, NUM)
put(Pw, "A10", "Base de costos (proveedores e IVA crédito)", bold=True)
for j in range(36):
    put(Pw, f"{cols[j]}10", f"=SUM({cols[j]}7:{cols[j]}9)", fmt=NUM, bold=True)
put(Pw, "A11", "Revenue A&B: comida + bebida + misc (base del 10% servicio)")
for j in range(36):
    put(Pw, f"{cols[j]}11", (FB26 + FB27 + FB28)[j], BLUE, NUM)
put(Pw, "A13", "Planilla (factura del proveedor de planilla, incluida en la base)")
for j in range(36):
    put(Pw, f"{cols[j]}13", (PAY26 + PAY27 + PAY28)[j], BLUE, NUM)
put(Pw, "A14", "Provisión de aguinaldo por año (planilla de cada escenario)")
for j in range(36):
    put(Pw, f"{cols[j]}14", (AGU26 + AGUI + AGU28)[j], BLUE, NUM)
Pw["A14"].comment = Comment(f"2026: Forecast {ANC_V}; 2027: Budget 2027 (= Supuestos col. K); 2028: Budget 2028. El pago de dic-27 = dic-26 + ene..nov-27.", "FinPlan CWL")
Pw["A13"].comment = Comment("Planilla mensual de FinPlan (desglose de A/P). 2026: solo nov–dic; ene–oct y 2028 en 0 porque no mueven la caja de 2027.", "FinPlan CWL")
put(Pw, "A29", "Fees pagados el mes siguiente: management fee (3%, mín. 5,000) + payroll processing (7465)")
for j in range(36):
    put(Pw, f"{cols[j]}29", (FEE26 + FEE27 + FEE28)[j], BLUE, NUM)
Pw["A29"].comment = Comment("FinPlan: líneas MGMT_FEE_3 + royalties del P&L + cuenta 7465 Payroll Processing, por escenario. Ya están dentro de la base de costos (fila 10); acá se separan porque se pagan 100% el mes siguiente.", "FinPlan CWL")
put(Pw, "A30", "Vacaciones: valor de 1 día de toda la planilla (salario cotizable ÷ 30)")
for j in range(36):
    put(Pw, f"{cols[j]}30", (VAC26 + VAC27 + VAC28)[j], BLUE, NUM)
Pw["A30"].comment = Comment("Suma por mes de (salario + extras + feriados + comisiones…) ÷ 30 de cada persona, de la planilla de cada escenario (FinPlan). × días de Supuestos = provisión del mes. No es gasto adicional: ya está dentro del salario del P&L.", "FinPlan CWL")
put(Pw, "A12", "Escenario fuente")
for j in range(36):
    put(Pw, f"{cols[j]}12", [f"Fcst {ANC_V}"[:16], SC["version"][:12], "Budget 28 W"][j // 12], size=8, color="595959")

put(Pw, "A15", "Detalle P&L 2027 (Budget 2027 · Working)", bold=True)
pl_rows = [("Room revenue", PL27["REV_ROOMS"]), ("GOP", PL27["GOP"]), ("Rent + management fees", PL27["RENT_FEES"]),
           ("Property insurance", PL27["INSURANCE"]), ("Other expenses", PL27["OTHER"]),
           ("EBITDA antes de capital", PL27["EBITDA"]), ("Capital reserve 4%", PL27["CAPRES"]),
           ("Depreciación (no es caja)", PL27["DEPREC"]), ("EBT", PL27["EBT"]),
           ("Impuesto de renta devengado", PL27["TAX"]), ("Utilidad neta", PL27["NET"])]
PLR = {}
TOTC = L(C0 + 36)
put(Pw, f"{TOTC}15", "Total 2027", bold=True)
for i, (lab, vals) in enumerate(pl_rows):
    r = 16 + i
    PLR[lab] = r
    put(Pw, f"A{r}", lab)
    for m in range(12):
        put(Pw, f"{cols[12 + m]}{r}", vals[m], BLUE, NUM)
    put(Pw, f"{TOTC}{r}", f"=SUM({cols[12]}{r}:{cols[23]}{r})", fmt=NUM, bold=True)
put(Pw, "A28", "Chequeo: EBITDA = Revenue − base de costos (debe dar 0)")
for m in range(12):
    c = cols[12 + m]
    put(Pw, f"{c}28", f"=ROUND({c}6-{c}10-{c}{PLR['EBITDA antes de capital']},0)", fmt=NUM)
Pw.column_dimensions["A"].width = 44
Pw.column_dimensions["B"].width = 2
Pw.column_dimensions["C"].width = 2
for j in range(37):
    Pw.column_dimensions[L(C0 + j)].width = 11
Pw.freeze_panes = "D6"

# ── P&L en el formato del owner (14-dic-2026): «P&L 2027» = el del año, 12 meses, cierra con
#    GOP, EBITDA y Net Profit. 2026 y 2028 = hojas de apoyo (la ventana de 36 meses las necesita).
from app.export.cf_paquete.formulas import pl_estado as _ple
_Y = SC["year"]
_todas = [LINES26, LINES27, LINES28]
PLN = [f"P&L {_Y - 1} (apoyo)", f"P&L {_Y}", f"P&L {_Y + 1} (apoyo)"]
_, _r27 = _ple(wb, PLN[1], f"P&L {_Y} — {LABEL}",
               "Formato del P&L de la app. Detalle de FinPlan (azul); subtotales = fórmula. El cash flow toma de aquí el revenue y los gastos.",
               PLMETA, LINES27, _todas)
_, _r26 = _ple(wb, PLN[0], f"P&L {_Y - 1} — {ANC_TXT} (apoyo)",
               f"Real {REAL_TXT} + forecast {FC_TXT}. Solo se usa para el cruce de año (depósitos, proveedores y aguinaldo de 2026 que se pagan en 2027).",
               PLMETA, LINES26, _todas)
_, _r28 = _ple(wb, PLN[2], f"P&L {_Y + 1} — Budget 2028 · Working (apoyo)",
               "Solo se usa para los depósitos de 2028 que se cobran en 2027.", PLMETA, LINES28, _todas)
_RMAP = [_r26, _r27, _r28]
PLROW = _r27


def PLREF(code, j):
    """Celda del P&L del mes j de la ventana (0..35), sin el '='."""
    return f"'{PLN[j // 12]}'!{L(3 + j % 12)}{_RMAP[j // 12][code]}"


for _r, _code in ((6, "TOTAL_REVENUES"), (7, "TOTAL_OPEXP"), (8, "TOTAL_OVERHEAD"), (9, "TOTAL_NON_OP")):
    for j in range(36):
        put(Pw, f"{cols[j]}{_r}", "=" + PLREF(_code, j), GREEN, NUM)
_fb = [c for c in ("REV_FB", "REV_FB_BEV", "REV_FB_MISC") if c in _r27]
for j in range(36):
    put(Pw, f"{cols[j]}11", ("=" + "+".join(PLREF(c, j) for c in _fb)) if _fb else 0, GREEN, NUM)
_det = {"Room revenue": "REV_ROOMS", "GOP": "TOTAL_GOP", "Rent + management fees": None,
        "Property insurance": "PROPERTY_INSURANCE", "Other expenses": "OTHER_EXPENSES",
        "EBITDA antes de capital": "EBITDA_BEFORE_CAPITAL", "Capital reserve 4%": "CAPITAL_RESERVE",
        "Depreciación (no es caja)": "DEPRECIATION", "EBT": "EBT", "Impuesto de renta devengado": "INCOME_TAXES",
        "Utilidad neta": "NET_PROFIT"}
for _lab, _code in _det.items():
    for m in range(12):
        if _code is None:
            _f = "=" + "+".join(PLREF(c, 12 + m) for c in ("RENT", "MGMT_FEE_3", "MGMT_FEE_5_ROYALTIES") if c in _r27)
        elif _code in _r27:
            _f = "=" + PLREF(_code, 12 + m)
        else:
            _f = 0
        put(Pw, f"{cols[12 + m]}{PLR[_lab]}", _f, GREEN, NUM)
Pw["A1"].value = "P&L 2026 ↔ 2028 para el cálculo de la caja (36 meses)"
Pw["A2"].value = (f"Enlazado a las hojas '{PLN[1]}', '{PLN[0]}' y '{PLN[2]}' (verde). "
                  "Filas 13, 14, 29 y 30 = planilla de FinPlan (dato). El P&L del año para leer está en la hoja '" + PLN[1] + "'.")

# ═════════════════════════ Ventana (modelo corrido, fórmulas) ═════════════════════════
V = wb.create_sheet("Ventana")
title(V, "Modelo de capital de trabajo corrido mes a mes — 36 meses (2026–2028)",
      "Réplica exacta del motor de FinPlan (wc_schedule). Cada celda es fórmula; 2027 = columnas P:AA (verde). Los años vecinos dan continuidad: depósitos de ene-27 cobrados en oct-26, proveedores de dic-26 pagados en ene-27, etc.")
put(V, "A4", "Año")
put(V, "A5", "Mes")
put(V, "A6", "Nº de mes (fila de la matriz)")
for j in range(36):
    c = cols[j]
    fill = G27 if 12 <= j < 24 else SUB
    put(V, f"{c}4", f"='P&L'!{c}4", GREEN, bold=True, fill=fill)
    put(V, f"{c}5", f"='P&L'!{c}5", GREEN, bold=True, fill=fill)
    put(V, f"{c}6", (j % 12) + 1, fmt="0", fill=fill)
lab = {
    7: "Revenue (P&L)", 8: "Base de costos (P&L)", 9: "Revenue de alimentos (P&L)",
    10: "DEPÓSITOS",
    11: "Anticipos recibidos por estadías de los próximos 4 meses (bruto)", 12: "(−) Retención del mes",
    13: "(+) Retención liberada del mes anterior", 14: "Depósito del mismo mes de estadía",
    15: "► DEPÓSITOS RECIBIDOS", 16: "% del revenue del mes cobrado por anticipado",
    17: "► DEPÓSITOS APLICADOS (salida del pasivo)",
    18: "CUENTAS POR COBRAR (AGENCIAS)",
    19: "Crédito del mes (se cobra el mes siguiente)", 20: "Cobro del crédito del mes anterior",
    21: "► Δ CUENTAS POR COBRAR",
    22: "PROVEEDORES",
    23: "Proveedores (sin planilla ni fees): saldo a pagar el mes siguiente", 24: "► Δ PROVEEDORES Y PLANILLA",
    25: "PROVISIONES",
    26: "► PROVISIONES: aguinaldo (provisión − pago de dic) + vacaciones (provisión − pago)",
    27: "IVA",
    28: "IVA de ventas", 29: "IVA de compras", 30: "Cobro de la estadía en el mismo mes",
    31: "Cobro operativo del mes", 32: "Base cobrada con tarjeta", 33: "Retención de IVA en tarjeta",
    34: "Obligación de IVA del mes", 35: "Neto contra el crédito arrastrado",
    36: "IVA a remitir (se paga el mes siguiente)", 37: "Crédito fiscal que se arrastra",
    38: "► Δ IVA (efecto de caja)",
    39: "RENTA", 40: "► Retención de renta en tarjeta",
    41: "SERVICIO 10%", 42: "Servicio cobrado con A&B", 43: "Servicio pagado a empleados (mes siguiente)",
    44: "► Δ SERVICIO POR PAGAR",
    45: "PLANILLA (FACTURA)", 46: "Planilla del mes (P&L)", 47: "Factura de planilla a pagar el mes siguiente (sin aguinaldo)",
    48: "AGUINALDO", 49: "Aguinaldo provisionado del mes", 50: "Pago de aguinaldo (suma dic año anterior → nov del año)",
    51: "FEES (MANAGEMENT + PAYROLL PROCESSING)", 52: "Fees del mes (P&L)", 53: "Fees a pagar el mes siguiente",
    54: "VACACIONES (SOLO BALANCE)", 55: "Provisión de vacaciones del mes (1 día × salario ÷ 30)",
    56: "Pago de vacaciones disfrutadas (saldo × peso del mes / pesos restantes)", 57: "Saldo de la provisión de vacaciones",
}
for r, t in lab.items():
    sec = t.isupper() and not t.startswith("►")
    put(V, f"A{r}", t, color="16234D" if sec else BLACK, bold=sec or t.startswith("►"), fill=SUB if sec else None)
for j in range(36):
    c = cols[j]
    p = cols[j - 1] if j else None
    m6 = f"{c}$6"
    put(V, f"{c}7", f"='P&L'!{c}6", GREEN, NUM)
    put(V, f"{c}8", f"='P&L'!{c}10", GREEN, NUM)
    put(V, f"{c}9", f"='P&L'!{c}11", GREEN, NUM)
    terms = [f"{cols[j + k]}$7*INDEX({TMR},{cols[j + k]}$6,{5 - k})" for k in range(1, 5) if j + k < 36]
    put(V, f"{c}11", (f"={GF}*(" + "+".join(terms) + ")") if terms else 0, fmt=NUM)
    put(V, f"{c}12", f"={RET}*{c}11", fmt=NUM)
    put(V, f"{c}13", f"={p}12" if p else 0, fmt=NUM)
    put(V, f"{c}14", f"=MIN({DSM},INDEX({TMR},{m6},5))*{c}7*{GF}", fmt=NUM)
    put(V, f"{c}15", f"={c}11-{c}12+{c}13+{c}14", fmt=NUM, bold=True)
    put(V, f"{c}16", "=" + "+".join(f"INDEX({TMR},{m6},{k})" for k in range(1, 5)), fmt=PCT)
    put(V, f"{c}17", f"=-({c}16*{c}7*{GF}+{c}14)", fmt=NUM, bold=True)
    put(V, f"{c}19", f"=INDEX({TMR},{m6},6)*{c}7", fmt=NUM)
    put(V, f"{c}20", f"={p}19" if p else 0, fmt=NUM)
    put(V, f"{c}21", f"={c}20-{c}19", fmt=NUM, bold=True)
    put(V, f"{c}46", f"=MIN(MAX('P&L'!{c}13,0),MAX({c}8,0))", GREEN, NUM)
    put(V, f"{c}47", f"={PNX}*MAX(0,{c}46-{c}49-{c}55)", fmt=NUM)
    put(V, f"{c}55", f"='P&L'!{c}30*{VDI}", fmt=NUM)
    put(V, f"{c}56", f"=IF(INDEX({VUR},{m6})>0,({p}57+{c}55)*INDEX({VUR},{m6})/SUM(INDEX({VUR},{m6}):INDEX({VUR},12)),0)" if p
        else f"=IF(INDEX({VUR},{m6})>0,{c}55*INDEX({VUR},{m6})/SUM(INDEX({VUR},{m6}):INDEX({VUR},12)),0)", fmt=NUM)
    put(V, f"{c}57", f"={p}57+{c}55-{c}56" if p else f"={c}55-{c}56", fmt=NUM)
    put(V, f"{c}52", f"=MIN(MAX('P&L'!{c}29,0),MAX({c}8-{c}46,0))", GREEN, NUM)
    put(V, f"{c}53", f"={FNX}*{c}52", fmt=NUM)
    put(V, f"{c}23", f"=(1-{APS})*({c}8-{c}46-{c}52)", fmt=NUM)
    put(V, f"{c}24", f"=({c}23+{c}47+{c}53)-({p}23+{p}47+{p}53)" if p else 0, fmt=NUM, bold=True)
    put(V, f"{c}49", f"=INDEX({AGR},{m6})" if 12 <= j < 24 else f"='P&L'!{c}14", fmt=NUM)
    first = cols[max(0, j - 12)]
    put(V, f"{c}50", f"=IF({m6}={PAYM},SUM({first}49:{p}49),0)" if j >= 1 else 0, fmt=NUM)
    put(V, f"{c}26", f"={c}49-{c}50+{c}55-{c}56", fmt=NUM, bold=True)
    put(V, f"{c}28", f"={IVA}*{c}7", fmt=NUM)
    put(V, f"{c}29", f"={IVA}*{c}8", fmt=NUM)
    put(V, f"{c}30", f"=INDEX({TMR},{m6},5)*{c}7", fmt=NUM)
    put(V, f"{c}31", f"={c}15-{c}14+{c}30+{c}20", fmt=NUM)
    put(V, f"{c}32", f"={CARD}*{c}31", fmt=NUM)
    put(V, f"{c}33", f"={CIVA}*{c}32", fmt=NUM)
    put(V, f"{c}34", f"={c}28-{c}29-{c}33", fmt=NUM)
    put(V, f"{c}35", f"={c}34-{p}37" if p else f"={c}34", fmt=NUM)
    put(V, f"{c}36", f"=MAX({c}35,0)", fmt=NUM)
    put(V, f"{c}37", f"=MAX(-{c}35,0)", fmt=NUM)
    put(V, f"{c}38", f"={c}34-{p}36" if p else f"={c}34", fmt=NUM, bold=True)
    put(V, f"{c}40", f"=-{CREN}*{c}32", fmt=NUM, bold=True)
    put(V, f"{c}42", f"={SR}*{c}9", fmt=NUM)
    # Rezago del servicio: lo manda Supuestos (antes fijo en «mes anterior»; con 1 da lo mismo).
    put(V, f"{c}43", f"=IF({SLAG}<=0,{c}42,IF(COLUMN({c}42)-COLUMN($D$42)+1-{SLAG}<1,0,INDEX($D$42:$AM$42,1,COLUMN({c}42)-COLUMN($D$42)+1-{SLAG})))" if p else 0, fmt=NUM)
    put(V, f"{c}44", f"={c}42-{c}43", fmt=NUM, bold=True)
V.column_dimensions["A"].width = 58
V.column_dimensions["B"].width = 2
V.column_dimensions["C"].width = 2
for j in range(36):
    V.column_dimensions[cols[j]].width = 11
V.freeze_panes = "D7"

# ═════════════════════════ Resumen ═════════════════════════
R = wb.create_sheet("Resumen", 0)
title(R, "Corcovado Wilderness Lodge — Cash Flow 2027 (Budget 2027 · Working)",
      "Formato del Cash Flow del owner. Todo es fórmula: P&L → hojas 'P&L 2027' y 'P&L 26-28 (cálculo)', capital de trabajo → 'Ventana', supuestos y partidas manuales → 'Supuestos'. Control contra FinPlan al pie.")
hdr_row(R, 4, ["", "Concepto"] + [f"{m}-27" for m in MES] + ["Total 2027"])
RC = [L(3 + m) for m in range(12)]
VC = [cols[12 + m] for m in range(12)]


def line(r, label, fn, kind="item", src=None):
    put(R, f"B{r}", label, bold=kind != "item")
    for m in range(12):
        v = fn(m)
        link = isinstance(v, str) and "!" in v and kind == "item"
        put(R, f"{RC[m]}{r}", v, GREEN if link else BLACK, NUM, bold=kind != "item")
    if kind != "balance":
        put(R, f"O{r}", f"=SUM(C{r}:N{r})", fmt=NUM, bold=True)
    if kind in ("sub", "total"):
        for col in range(2, 16):
            cell = R.cell(row=r, column=col)
            if kind == "sub":
                cell.fill = TOT
            else:
                cell.fill = HDR
                cell.font = F(bold=True, color="FFFFFF")
    if src:
        R[f"B{r}"].comment = Comment(src, "FinPlan CWL")


put(R, "A5", "1", bold=True)
put(R, "B5", "OPERATING PERFORMANCE", bold=True)
line(6, "Revenue", lambda m: f"='P&L'!{VC[m]}6", src="P&L 2027, revenue total (Budget 2027 · Working).")
line(7, "Operating Expenses", lambda m: f"=-'P&L'!{VC[m]}7")
line(8, "Overhead Expenses", lambda m: f"=-'P&L'!{VC[m]}8")
line(9, "Non Allocated Expenses (rent, fees, seguro, otros)", lambda m: f"=-'P&L'!{VC[m]}9")
line(10, "Total Expenses", lambda m: f"=SUM({RC[m]}7:{RC[m]}9)", "sub")
line(11, "Subtotal #1 Net Operating Income", lambda m: f"={RC[m]}6+{RC[m]}10", "total")
put(R, "A13", "2", bold=True)
put(R, "B13", "PROJECTS / CAPEX", bold=True)
line(14, "Capital Expenditures – Previously Approved", lambda m: f"=Supuestos!{L(3 + m)}{MAN['CAPEX_PREV']}+Supuestos!$C${CPX_PCT['CAPEX_PREV']}*{RC[m]}6")
line(15, "Capital Expenditures – New", lambda m: f"=Supuestos!{L(3 + m)}{MAN['CAPEX_NEW']}+Supuestos!$C${CPX_PCT['CAPEX_NEW']}*{RC[m]}6")
line(16, "Capital – Small Projects", lambda m: f"=Supuestos!{L(3 + m)}{MAN['CAPEX_SMALL']}+Supuestos!$C${CPX_PCT['CAPEX_SMALL']}*{RC[m]}6")
line(17, "Large Improvement Budget 4%", lambda m: f"='P&L'!{VC[m]}{PLR['Capital reserve 4%']}", src="Capital reserve 4% del P&L 2027.")
line(18, "Subtotal #2 Projects", lambda m: f"=SUM({RC[m]}14:{RC[m]}17)", "total")
put(R, "A20", "3", bold=True)
put(R, "B20", "BALANCE SHEET CHANGES", bold=True)
wc = [(21, "Deposits Received", 15), (22, "Deposits Applied", 17), (23, "(Decrease) Increase in Accounts Payable", 24),
      (24, "(Increase) Decrease in Accounts Receivable", 21), (25, "Tax credits/debits (IVA)", 38),
      (26, "Provisions (aguinaldo + vacaciones)", 26), (27, "Rent taxes not paid (retención renta tarjeta)", 40),
      (28, "Servicio 10% por pagar", 44)]
for r, t, vr in wc:
    line(r, t, lambda m, vr=vr: f"=Ventana!{VC[m]}{vr}")
line(29, "Subtotal #3 Balance Sheet Changes", lambda m: f"=SUM({RC[m]}21:{RC[m]}28)", "total")
put(R, "A31", "4", bold=True)
put(R, "B31", "OTHER CASH MOVEMENTS", bold=True)
line(32, "Impuesto de renta (liquidación anual)", lambda m: f"=-IF({m + 1}={RMES},{RENTA},0)")
line(33, "Contributions / (Distributions)", lambda m: f"=Supuestos!{L(3 + m)}{MAN['OTH_CONTRIB']}")
def _seguro(m):
    ins = f"'P&L'!${cols[12]}${PLR['Property insurance']}:${cols[23]}${PLR['Property insurance']}"
    me = f"'P&L'!{cols[12 + m]}{PLR['Property insurance']}"
    cov = f"SUMPRODUCT({ins}*(MOD(COLUMN({ins})-COLUMN('P&L'!${cols[12]}$1)-{m},12)<{SGC}))"
    return (f"=IF({SGC}=\"\",Supuestos!{L(3 + m)}{MAN['OTH_OTHER']},"
            f"{me}-IF(MOD({m + 1}-{SGI},{SGC})=0,{cov},0))")


line(34, "Other (seguro prepagado: + gasto del mes − pago)", _seguro)
line(35, "Exchange rate variations", lambda m: f"=Supuestos!{L(3 + m)}{MAN['OTH_FX']}")
line(36, "House Ledger", lambda m: f"=Supuestos!{L(3 + m)}{MAN['OTH_HOUSE']}")
line(37, "Ajuste manual", lambda m: f"=Supuestos!{L(3 + m)}{MAN['OTH_ADJUST']}")
line(38, "Subtotal #4 Other", lambda m: f"=SUM({RC[m]}32:{RC[m]}37)", "total")
line(40, "Net Change in Cash", lambda m: f"={RC[m]}11-{RC[m]}18+{RC[m]}29+{RC[m]}38", "sub")
line(41, "Beginning Cash", lambda m: f"={OPEN}" if m == 0 else f"={RC[m - 1]}42", "balance")
line(42, "Ending Cash", lambda m: f"={RC[m]}41+{RC[m]}40", "total")
put(R, "O41", "=C41", fmt=NUM, bold=True)
R["O42"].value = "=N42"
put(R, "B44", "Control: caja final según FinPlan", bold=True)
for m in range(12):
    put(R, f"{RC[m]}44", f"=Control!{L(3 + m)}30", GREEN, NUM)
put(R, "B45", "Diferencia Excel − FinPlan (debe ser 0)", bold=True)
for m in range(12):
    put(R, f"{RC[m]}45", f"=ROUND({RC[m]}42-{RC[m]}44,0)", fmt=NUM, bold=True)
put(R, "B47", "Caja mínima del año")
put(R, "C47", "=MIN(C42:N42)", fmt=NUM, bold=True)
put(R, "B48", "Mes de la caja mínima")
put(R, "C48", "=INDEX($C$4:$N$4,MATCH(C47,C42:N42,0))", bold=True)
put(R, "B52", "PAGOS A PROVEEDORES (memo)", bold=True)
line(53, "Pago de la factura de planilla (sin aguinaldo ni vacaciones)", lambda m: f"=Ventana!{cols[11 + m]}47+MAX(0,Ventana!{VC[m]}46-Ventana!{VC[m]}49-Ventana!{VC[m]}55)-Ventana!{VC[m]}47")
line(54, "Provisión de aguinaldo y vacaciones en la planilla (no sale; se paga en dic / may–oct)", lambda m: f"=Ventana!{VC[m]}46-MAX(0,Ventana!{VC[m]}46-Ventana!{VC[m]}49-Ventana!{VC[m]}55)")
line(55, "Pago de fees del mes anterior (management + payroll processing)", lambda m: f"=Ventana!{cols[11 + m]}53+Ventana!{VC[m]}52-Ventana!{VC[m]}53")
line(56, "Pago al resto de proveedores (60% del mes + 40% del anterior)", lambda m: f"={APS}*(Ventana!{VC[m]}8-Ventana!{VC[m]}46-Ventana!{VC[m]}52)+Ventana!{cols[11 + m]}23")
line(57, "Total pagado a proveedores, planilla y fees", lambda m: f"=SUM({RC[m]}53:{RC[m]}56)", "sub")
line(58, "Chequeo: gastos − Δ proveedores (debe ser igual)", lambda m: f"=-{RC[m]}10-{RC[m]}23")
note(R, "B50", "Se edita solo la hoja 'Supuestos' (celdas azules). Años vecinos (2026, 2028) en 'P&L'. Corridas y estudios en 'Modelos corridos'.")
R.column_dimensions["A"].width = 3
R.column_dimensions["B"].width = 46
for c in range(3, 16):
    R.column_dimensions[L(c)].width = 12
R.freeze_panes = "C5"

# ═════════════════════════ Control ═════════════════════════
K = wb.create_sheet("Control")
title(K, "Control: Excel vs FinPlan (Budget 2027 · Working, 12-dic-2026)",
      "Valores de FinPlan copiados tal cual (azul). Diferencia = Excel − FinPlan. Si se cambia un supuesto en el Excel, aquí se ve cuánto se aparta de lo cargado en FinPlan.")
hdr_row(K, 4, ["", "Partida (FinPlan)"] + [f"{m}-27" for m in MES] + ["Total FinPlan", "Total Excel", "Diferencia"])
ctrl = [("REVENUE", "Revenue", 6), ("OPEX", "Operating Expenses", 7), ("OVERHEAD", "Overhead", 8),
        ("NONALLOC", "Non Allocated", 9), ("CAPEX_LARGE", "Large Improvement 4%", 17),
        ("WC_DEP_RECV", "Deposits Received", 21), ("WC_DEP_APPL", "Deposits Applied", 22),
        ("WC_AP", "Accounts Payable", 23), ("WC_AR", "Accounts Receivable", 24), ("WC_TAX", "Tax credits/debits", 25),
        ("WC_PROV", "Provisions", 26), ("WC_RENTTAX", "Rent taxes", 27), ("WC_SERVICE", "Servicio 10%", 28),
        ("OTH_RENTA", "Impuesto de renta", 32), ("OTH_OTHER", "Other", 34), ("NET_CHANGE", "Net Change in Cash", 40)]
for i, (k, t, rr) in enumerate(ctrl):
    r = 5 + i
    put(K, f"B{r}", t)
    for m in range(12):
        put(K, f"{L(3 + m)}{r}", FP[k][m], BLUE, NUM)
    put(K, f"O{r}", f"=SUM(C{r}:N{r})", fmt=NUM, bold=True)
    put(K, f"P{r}", f"=Resumen!O{rr}", GREEN, NUM)
    put(K, f"Q{r}", f"=ROUND(P{r}-O{r},0)", fmt=NUM, bold=True)
put(K, "B30", "Ending Cash (FinPlan)", bold=True)
for m in range(12):
    put(K, f"{L(3 + m)}30", FP["ENDING_CASH"][m], BLUE, NUM)
put(K, "B34", "Diferencia MES A MES (Excel − FinPlan) — cada celda debe dar 0", bold=True)
hdr_row(K, 35, ["", "Partida"] + [f"{m}-27" for m in MES] + ["Σ |dif|"])
for i, (k, t, rr) in enumerate(ctrl):
    r = 36 + i
    put(K, f"B{r}", t)
    for m in range(12):
        col = L(3 + m)
        put(K, f"{col}{r}", f"=ROUND(Resumen!{col}{rr}-{col}{5 + i},0)", fmt=NUM)
    put(K, f"O{r}", f"=SUMPRODUCT(ABS(C{r}:N{r}))", fmt=NUM, bold=True)
r_end = 36 + len(ctrl)
put(K, f"B{r_end}", "Ending Cash")
for m in range(12):
    col = L(3 + m)
    put(K, f"{col}{r_end}", f"=ROUND(Resumen!{col}42-{col}30,0)", fmt=NUM)
put(K, f"O{r_end}", f"=SUMPRODUCT(ABS(C{r_end}:N{r_end}))", fmt=NUM, bold=True)
put(K, "B32", "Suma de diferencias absolutas, anual + mes a mes (debe ser 0)", bold=True)
put(K, "C32", f"=SUMPRODUCT(ABS(Q5:Q20))+SUM(O36:O{r_end})+SUMPRODUCT(ABS(Resumen!C45:N45))", fmt=NUM, bold=True, fill=YEL)
K.column_dimensions["A"].width = 3
K.column_dimensions["B"].width = 30
for c in range(3, 18):
    K.column_dimensions[L(c)].width = 12

# ═════════════════════════ Real 2026 ═════════════════════════
A = wb.create_sheet("Real 2026")
_RC_TXT = f"ene–{_mes[_REAL_CONT - 1]}"
title(A, f"2026: caja real {REAL_TXT} + forecast {FC_TXT} → caja inicial 2027",
      f"Real {_RC_TXT}: Cash Flow Summary del owner-dashboard (Balance Sheet & Cash Flow {MES[_REAL_CONT - 1]} 2026). "
      f"Forecast {FC_TXT}: FinPlan '{ANC_TXT}'. Las columnas de forecast van en amarillo.")
hdr_row(A, 4, ["", "Concepto"] + [f"{m}-26" + (" fcst" if i >= _REAL_CONT else "") for i, m in enumerate(MES)] + ["Total 2026"])
act = [
    ("Net Operating Income", [195973, 181706, 243696, 52031, -127273, -139768, -94247, -96333, -358427, -298585, -118966, 172251]),
    ("Capex (aprobado + nuevo + reserva 4%)", [-19299, -27430, -6121, -42260, -9077, 8930, -4855, -169359, -205250, -396625, -68481, -94449]),
    ("Deposits Received", [539360, 511903, 507668, 221966, 183965, 181513, 219287, 149982, 238717, 635370, 358417, 399802]),
    ("Deposits Applied", [-493749, -420028, -835387, -537943, -160286, -121084, -221034, -217170, -84267, -64858, -195692, -554610]),
    ("Accounts Payable", [-22000, 2905, -227366, 67407, -62449, -51845, 38421, 53684, 243939, -209195, 78496, 21020]),
    ("Accounts Receivable", [-152685, -90799, 182958, 10698, 3303, 32283, -19, -52887, 60384, 0, -16483, -14711]),
    ("Inventory", [-5491, -303, -26531, -885, 1697, 1703, -3602, -1142, -3417, -7324, 0, 0]),
    ("Tax credits/debits", [70015, 76528, 86947, 43878, -30351, -77528, -52909, -37284, -74503, -99794, -25427, 11466]),
    ("Deferred expense (prepagos)", [-13977, 6827, -6596, 5693, 34879, 3509, 14666, -66299, -21554, -6909, 0, 0]),
    ("Depreciation (no caja, se suma)", [135110, 23396, 24824, 25161, 26091, 26118, 13841, 26479, 24037, 26232, 0, 0]),
    ("Provisions and reserves", [26809, 18407, 12858, 29612, 9427, 2292, 63030, -9823, 37242, -77152, 10100, -116869]),
    ("Servicio 10% por pagar", [0] * 10 + [5501, 6355]),
    ("Contributions (Distributions)", [0, 0, 0, 0, 0, 0, 0, 249790, 499687, 401850, 0, 0]),
    ("Exchange rate variations", [63463, -59202, 59675, 48566, 5394, -59605, -53189, 6480, -62050, 34277, 0, 0]),
    ("House Ledger", [-68869, -4841, 49791, -38525, 14403, -4655, 20015, -8937, 10751, 13303, 0, 0]),
]
# nov–dic salen del cash flow del escenario anclado (antes, cifras tecleadas del November CF que ya no
# cuadraban con su propio Net Change). «Otros» = Net Change − partidas, así la fila de diferencia da 0.
_CFK = {"Net Operating Income": ["NET_OPERATING_INCOME"], "Deposits Received": ["WC_DEP_RECV"],
        "Deposits Applied": ["WC_DEP_APPL"], "Accounts Payable": ["WC_AP"], "Accounts Receivable": ["WC_AR"],
        "Tax credits/debits": ["WC_TAX", "WC_RENTTAX"], "Provisions and reserves": ["WC_PROV"],
        "Servicio 10% por pagar": ["WC_SERVICE"], "Contributions (Distributions)": ["OTH_CONTRIB"],
        "Exchange rate variations": ["OTH_FX"], "House Ledger": ["OTH_HOUSE"]}
_cfv = lambda k, m: float((CF26.get(k) or [0] * 12)[m] or 0)
act = [(t, list(v)) for t, v in act] + [("Otros (ajustes, conciliación)", [0] * 12)]
if _REAL_CONT == 11:
    for t, v in act:
        v[10] = _NOV_REAL.get(t, 0)
for m in range(_REAL_CONT, 12):
    for t, v in act:
        if t.startswith("Capex"):
            v[m] = -round(_cfv("SUBTOTAL_CAPEX", m), 2)
        elif t in _CFK:
            v[m] = round(sum(_cfv(k, m) for k in _CFK[t]), 2)
        elif not t.startswith("Otros"):
            v[m] = 0
    act[-1][1][m] = round(_cfv("NET_CHANGE", m) - sum(v[m] for _, v in act[:-1]), 2)
_FCF = PatternFill("solid", fgColor="FFF2CC")       # meses de forecast; los reales sin relleno
for i, (t, v) in enumerate(act):
    r = 5 + i
    put(A, f"B{r}", t)
    for m in range(12):
        put(A, f"{L(3 + m)}{r}", v[m], BLUE, NUM, fill=_FCF if m >= _REAL_CONT else None)
    put(A, f"O{r}", f"=SUM(C{r}:N{r})", fmt=NUM, bold=True)
last = 5 + len(act) - 1
put(A, f"B{last + 1}", "Net Change (suma de partidas)", bold=True)
for m in range(12):
    put(A, f"{L(3 + m)}{last + 1}", f"=SUM({L(3 + m)}5:{L(3 + m)}{last})", fmt=NUM, bold=True)
put(A, f"B{last + 2}", "Net Change reportado (contabilidad / FinPlan)", bold=True)
rep = [254660, 219070, 66415, -114602, -110278, -198138, -60594, -172820, 305288, -49410] + [round(x, 2) for x in NOVCF_NET[10:12]]   # nov–dic: FinPlan, escenario anclado
if _REAL_CONT == 11:
    rep[10] = _NOV_NET
for m in range(12):
    put(A, f"{L(3 + m)}{last + 2}", rep[m], BLUE, NUM)
put(A, f"B{last + 3}", "Diferencia (Integrity: 'tiene que ser cero')")
for m in range(12):
    put(A, f"{L(3 + m)}{last + 3}", f"={L(3 + m)}{last + 1}-{L(3 + m)}{last + 2}", fmt=NUM)
put(A, f"B{last + 5}", "Beginning Cash", bold=True)
put(A, f"C{last + 5}", 267905, BLUE, NUM)
for m in range(1, 12):
    # noviembre arranca del BANCO real de octubre (el resumen contable no encadena). El
    # banco de oct está en dólares enteros: se toma el de nov − el movimiento de nov, así
    # nov cierra exacto en el banco real y dic en la caja de FinPlan (sin centavos sueltos).
    if m == 10 and _REAL_CONT == 11:
        put(A, f"{L(3 + m)}{last + 5}", f"={L(3 + m)}{last + 7}-{L(3 + m)}{last + 2}", fmt=NUM)
    else:
        put(A, f"{L(3 + m)}{last + 5}", f"={L(2 + m)}{last + 7}" if m == 10 else f"={L(2 + m)}{last + 6}", fmt=NUM)
put(A, f"B{last + 6}", "Ending Cash", bold=True)
for m in range(12):
    put(A, f"{L(3 + m)}{last + 6}", f"={L(3 + m)}{last + 5}+{L(3 + m)}{last + 2}", fmt=NUM, bold=True)
put(A, f"B{last + 7}", "Ending Cash según banco / contabilidad")
bank = [522564, 741634, 808049, 693447, 583169, 385031, 324437, 154369, 466601, 417192]
bank += [_NOV_BANK] * (_REAL_CONT - 10)            # nov real: owner-dashboard = balance real de FinPlan
for m in range(len(bank)):
    put(A, f"{L(3 + m)}{last + 7}", bank[m], BLUE, NUM)
_REAL_END = last + 6
put(A, f"B{last + 9}", "Caja inicial 2027 (= cierre dic-2026)", bold=True)
put(A, f"C{last + 9}", f"=N{last + 6}", fmt=NUM, bold=True, fill=YEL)
put(A, f"B{last + 10}", "Caja inicial usada en 'Supuestos'")
put(A, f"C{last + 10}", f"={OPEN}", GREEN, NUM)
put(A, f"D{last + 10}", f"=ROUND(C{last + 9}-C{last + 10},0)", fmt=NUM, bold=True)
put(A, f"E{last + 10}", "← diferencia (debe ser 0; ±1 por redondeo del saldo de banco)")
note(A, f"B{last + 12}", f"Notas: en jun–sep la fila de diferencia de Integrity no da cero (2.4k, −2.8k, −6.9k, −14.8k), y el resumen de contabilidad no encadena ago→sep. Noviembre arranca del saldo de banco real a oct-26 (417,192). Real {_RC_TXT}: owner-dashboard (CF_SUMMARY). Forecast {FC_TXT}: cash flow de FinPlan '{ANC_TXT}'; 'Otros' = conciliación, ajuste manual y otros movimientos de ese cash flow; depreciación/inventario/prepagos en 0 porque FinPlan no los modela.")
A.column_dimensions["A"].width = 3
A.column_dimensions["B"].width = 44
for c in range(3, 16):
    A.column_dimensions[L(c)].width = 12

# ═════════════════════════ Modelos corridos ═════════════════════════
Mc = wb.create_sheet("Modelos corridos")
title(Mc, "Modelos corridos y estudios que sostienen los supuestos",
      "Registro de cada corrida (qué se cambió, con qué dato, y cómo movió la caja 2027). Valores al momento de cada corrida en FinPlan.")
r = 4
put(Mc, f"B{r}", "A. Evolución de la caja final 2027 en FinPlan (cada corrida)", bold=True)
r += 1
hdr_row(Mc, r, ["", "#", "Corrida / cambio", "Dato que la sostiene", "Caja final dic-2027", "Cambio vs corrida anterior"])
runs = [
    ("Base inicial (caja de apertura 250,000 tecleada; matriz genérica)", "Modelo original de FinPlan", None),
    ("Criterios del estudio de depósitos (factor 1.11, mismo mes 11%, tarjeta 45%, matriz Opera)", "Opera deposit ledger 2026 + journal oct-2025→nov-2026", 1091216),
    ("Diciembre 20–31 al 100% dos meses antes", "Regla del owner 12-dic-2026; peso 53.7% de dic (Opera dic-2025)", 1100874),
    ("Agencias a 8 días de crédito", "Regla del owner; 27.9% de lo facturado a agencias cae en los últimos 8 días (Opera)", 1189909),
    ("Caja inicial anclada al forecast con reales ene–oct 2026 (Forecast Dec)", "Owner-dashboard: caja oct-26 417,192; aportes 1.15M; capex 776k", 1467955),
    ("Nov–dic 2026 tomados de Forecast November (copia 'November CF')", "Instrucción del owner; caja dic-26 298,719", 1038397),
    ("Cruce de año lee el escenario anclado; se quita el ajuste manual −200,232", "Proveedores de dic-26 pagados por el modelo (−174,119)", 1086247),
    ("Factura de planilla pagada 100% el mes siguiente (resto de proveedores 60/40)", "Regla del owner 12-dic-2026", 1107424),
    ("Forecast 2026 con criterios 2027 (cruce de año sin doble pago) + seguro semestral", "Auditoría multi-agente 13-dic-2026; caja dic-26 274,668", 1083372),
    ("Renta de marzo 2027 en 0 (2026 en pérdida, pérdidas fiscales diferidas)", "Decisión del owner 13-dic-2026", 1093372),
    ("Aguinaldo de cada año con su planilla + servicio 10% sobre todo A&B; re-anclaje (caja dic-26 274,910)", "Auditoría 13-dic-2026, correcciones 1 y 2", 1095683),
    ("Fee 3% mín. 5,000 + fees y planilla al mes siguiente; caja real oct (incl. moneda local)", "Owner 13/14-dic-2026; balance real oct-26", 1100533),
    ("Provisión de vacaciones 1 día/persona/mes (solo balance) + forecasts con criterios del Working (caja dic-26 297,526)", "Owner 14-dic-2026", 1118296),
    ("Auditoría externa: retención de renta en tarjeta 1.67%, fila Nov de la matriz, ajuste manual de apertura (depósitos −12,786; CxP −8,463) y re-anclaje (caja dic-26 290,549)", "Auditoría externa 13-dic-2026 — ver hoja 'Auditoría externa'", FP["ENDING_CASH"][11] if ANC_V == "November CF" else None),
]
if ANC_V != "November CF":
    runs.append((f"Ancla 2026 = '{ANC_TXT}' (real {REAL_TXT} + forecast {FC_TXT})", "Owner 21-dic-2026: «debe trabajar con el forecast de diciembre CF»", FP["ENDING_CASH"][11]))
first = r + 1
for i, (t, src, v) in enumerate(runs):
    rr = r + 1 + i
    put(Mc, f"B{rr}", i + 1, fmt="0")
    put(Mc, f"C{rr}", t)
    note(Mc, f"D{rr}", src)
    put(Mc, f"E{rr}", v if v is not None else "n/d", BLUE, NUM)
    if i >= 2:
        put(Mc, f"F{rr}", f'=IF(AND(ISNUMBER(E{rr}),ISNUMBER(E{rr - 1})),E{rr}-E{rr - 1},"")', fmt=NUM)
r = r + 1 + len(runs)
note(Mc, f"C{r}", "La última corrida es la vigente y coincide con el Resumen (celda N42).")
put(Mc, f"E{r}", "=Resumen!N42", GREEN, NUM)
put(Mc, f"F{r}", f'=IF(ISNUMBER(E{r - 1}),ROUND(E{r}-E{r - 1},0),"")', fmt=NUM)

r += 3
put(Mc, f"B{r}", "B. Estudio de depósitos en Opera (oct-2025 → nov-2026)", bold=True)
r += 1
hdr_row(Mc, r, ["", "", "Medición", "Resultado", "Uso en el modelo"])
study = [
    ("Factor bruto: depósito / revenue neto", "1.11", "Supuestos C5"),
    ("Depósito pagado el mismo mes de la estadía", "11% del revenue", "Supuestos C6"),
    ("Cobros con tarjeta (incl. BAC Compra Click)", "45%", "Supuestos C8"),
    ("Retención IVA de tarjeta", "5% de la base tarjeta", "Supuestos C9"),
    ("Llegadas 20–31 dic 2026: cuándo entró el depósito", "≈12% antes de sep · 36% sep · 39% oct · 11% nov · 2% dic", "Fila Dic de la matriz"),
    ("Peso de 20–31 dic en el revenue de diciembre", "53.7% (346,374 / 644,707, dic-2025)", "Fila Dic de la matriz"),
    ("Agencias (AR 3773): % facturado en los últimos 8 días del mes", "27.9% (432k de 1,550k)", "Columna 'Mes siguiente' (28%)"),
    ("Agencias: cobro real ajustado 2026", "10% mismo mes / 90% mes siguiente (~30 días)", "NO usado: el owner fijó 8 días"),
    ("Validación del motor", "Simulación local = FinPlan (oct–dic 376,122 / 326,725 / 343,759; año +13,744 vs +13,745)", "Hoja Ventana replica el motor al centavo"),
]
for i, (a, b, c) in enumerate(study):
    rr = r + 1 + i
    put(Mc, f"C{rr}", a)
    put(Mc, f"D{rr}", b, BLUE)
    note(Mc, f"E{rr}", c)
r = r + 1 + len(study) + 2

put(Mc, f"B{r}", "C. Matrices de cobro corridas (% del revenue del mes de estadía)", bold=True)
r += 1
mats = [
    ("C1 · Matriz genérica original (antes del estudio)",
     [[0, 0.1, 0.3, 0.3, 0.3, 0.1], [0, 0, 0.1, 0.4, 0.4, 0.1], [0, 0, 0.1, 0.3, 0.5, 0.1], [0, 0, 0.1, 0.3, 0.5, 0.1],
      [0, 0, 0.1, 0.2, 0.6, 0.1], [0, 0, 0.1, 0.3, 0.5, 0.1], [0, 0, 0.1, 0.3, 0.5, 0.1], [0, 0, 0.1, 0.2, 0.6, 0.1],
      [0, 0, 0.1, 0.3, 0.5, 0.1], [0, 0, 0.1, 0.3, 0.5, 0.1], [0, 0, 0.1, 0.2, 0.6, 0.1], [0, 0, 0.3, 0.1, 0.5, 0.1]]),
    ("C2 · Matriz vigente (Opera + dic 20–31 + agencias 8 días) = la de Supuestos", TM),
]
for name, mat in mats:
    put(Mc, f"C{r}", name, bold=True)
    r += 1
    hdr_row(Mc, r, ["", "", "Mes de estadía", "4m antes", "3m antes", "2m antes", "1m antes", "Mismo mes", "Mes siguiente", "Suma"])
    for i in range(12):
        rr = r + 1 + i
        put(Mc, f"C{rr}", MES[i])
        for j in range(6):
            put(Mc, f"{L(4 + j)}{rr}", mat[i][j], BLUE, PCT)
        put(Mc, f"J{rr}", f"=SUM(D{rr}:I{rr})", fmt=PCT)
    r += 14

put(Mc, f"B{r}", "D. Sensibilidad corrida: agencias a 30 días (cobro real 2026) en vez de 8", bold=True)
r += 1
note(Mc, f"C{r}", "Si las agencias pagan como en 2026 (~30 días), el 72% que la regla de 8 días cobra el mismo mes pasa al mes siguiente: la caja final 2027 baja ≈ 89k (corrida 4 vs 3) y cada mes de temporada ~25–30k.")
r += 1
put(Mc, f"C{r}", "Impacto en caja final 2027 (corrida 3 − corrida 4)")
put(Mc, f"E{r}", f"=E{first + 2}-E{first + 3}", fmt=NUM, bold=True)

Mc.column_dimensions["A"].width = 2
Mc.column_dimensions["B"].width = 4
Mc.column_dimensions["C"].width = 70
Mc.column_dimensions["D"].width = 60
Mc.column_dimensions["E"].width = 22
Mc.column_dimensions["F"].width = 18
for c in "GHIJ":
    Mc.column_dimensions[c].width = 12

# ═════════════════════════ Criterios / Mejoras / Pendientes ═════════════════════════
Cr = wb.create_sheet("Criterios")
title(Cr, "Criterios del modelo y de dónde salen")
crit = [
    ("Ingresos y gastos", "P&L de Budget 2027 · Working (FinPlan). Se pagan igual que se devengan, salvo lo que mueven las líneas de capital de trabajo."),
    ("Depósitos recibidos", "Cada mes de estadía se cobra según la matriz (Supuestos): hasta 4 meses antes, el mismo mes o el mes siguiente. Monto bruto = revenue × 1.11."),
    ("Diciembre 20–31", "Regla del owner (12-dic-2026): 100% dos meses antes; reservas dentro de esos 2 meses pagan al reservar. Pesa 53.7% del revenue de diciembre."),
    ("Agencias", "Pagan 8 días después de la salida (owner, 12-dic-2026): solo lo facturado en los últimos 8 días (28%) pasa al mes siguiente. En 2026 el cobro real fue ~30 días."),
    ("Depósitos aplicados", "Al hospedarse, el anticipo deja el pasivo por el monto bruto depositado."),
    ("Proveedores", "60% en el mes, 40% el mes siguiente, sobre la base de costos SIN planilla (sin volver a sumar IVA)."),
    ("Factura de planilla", "Owner 12/13-dic-2026: se paga 100% el mes siguiente y trae solo lo que se paga ese mes (salario, comisiones, extras, CCSS, contract labour). El aguinaldo se provisiona en el hotel y se paga en diciembre. La factura de dic-2026 sin aguinaldo (181,403.33) sale en enero 2027."),
    ("Management fee y payroll processing", "Owner 13-dic-2026: 100% el mes siguiente (hay que cerrar para saber cuánto es). Fee = máx(3% del revenue, 5,000) — sin incentive fee; empresa en Costa Rica (sin retención); llevan IVA 13% (crédito)."),
    ("IVA", "Entra con ventas, sale con compras y la retención de tarjeta; se remite el mes siguiente. El crédito fiscal NO entra como caja: se arrastra."),
    ("Aguinaldo", "Provisión mensual según planilla 2027. En diciembre se paga el período dic del año anterior → nov del año (ej.: dic-2025 a nov-2026 se paga en dic-2026). La provisión de diciembre queda como pasivo y se paga el diciembre siguiente."),
    ("Impuesto de renta", "En marzo se paga la liquidación del año anterior. 2026 cierra con pérdida (EBT −567,353) → 0 (owner 13-dic-2026). Los 120,912 de 2027 van a marzo 2028 (Budget 2028 · Working)."),
    ("Caja inicial", f"No se teclea: cierre dic-2026 de '{ANC_TXT}' con reales {REAL_TXT} (hoja Real 2026)."),
    ("Caja mínima", "No se descuenta de la caja (en 2026 la reserva de 140k rompía el saldo). Se reporta la mínima del año en el Resumen."),
    ("Cruce de año", "Depósitos de ene–abr 2027 cobrados en 2026 ya están en la caja inicial; los de 2028 cobrados en oct–dic 2027 sí entran. Por eso la Ventana corre 36 meses."),
]
hdr_row(Cr, 3, ["", "Partida", "Criterio y fuente"])
for i, (a, b) in enumerate(crit):
    rr = 4 + i
    put(Cr, f"B{rr}", a, bold=True)
    put(Cr, f"C{rr}", b).alignment = Alignment(wrap_text=True, vertical="top")
    Cr.row_dimensions[rr].height = 30
Cr.column_dimensions["A"].width = 3
Cr.column_dimensions["B"].width = 22
Cr.column_dimensions["C"].width = 120

M6 = wb.create_sheet("Mejoras vs 2026")
title(M6, "Qué se corrigió del Excel 'CASH FLOW Budget 2026 First Draft'")
mej = [
    ("IVA con signo invertido y nunca pagado", "+78.5k de caja ficticia en 2026", "IVA remitido el mes siguiente; el crédito se arrastra."),
    ("Reserva de caja de 140k restada del saldo", "Cada mes posterior 140k abajo (dic 550,222 vs total 690,222)", "No se resta; se reporta la caja mínima."),
    ("Impuesto de renta omitido", "Faltaba la salida de marzo", "Fila propia con la liquidación del año anterior."),
    ("Rótulos NRR/Crédito distintos a la fórmula", "El texto decía −1 mes y la fórmula cobraba 2 meses antes", "Matriz explícita por mes de estadía."),
    ("Proveedores × 1.13 sobre gastos netos", "IVA contado dos veces", "Base de costos sin recargo; el IVA va en su fila."),
    ("Depósitos fijos 40% sin estacionalidad", "Mismo % todo el año", "Matriz medida en Opera, distinta por mes."),
    ("Totales #REF! y vínculos a archivos externos", "Libro frágil", "Un solo libro con fórmulas y control contra FinPlan."),
    ("Caja inicial tecleada", "157,934 fijo", "Anclada al cierre real/forecast de 2026."),
]
hdr_row(M6, 3, ["", "Problema en 2026", "Efecto", "Cómo queda en 2027"])
for i, row in enumerate(mej):
    for j, t in enumerate(row):
        put(M6, f"{L(2 + j)}{4 + i}", t).alignment = Alignment(wrap_text=True, vertical="top")
    M6.row_dimensions[4 + i].height = 30
M6.column_dimensions["A"].width = 3
for c, w in zip("BCD", (42, 48, 55)):
    M6.column_dimensions[c].width = w

Pe = wb.create_sheet("Pendientes")
title(Pe, "Pendientes y riesgos del modelo")
pend = [
    ("DECIDIDO · Capex 2027", "Owner 13-dic-2026: solo la reserva 4% (253k) por ahora. Si aparece un proyecto, cargarlo en las filas amarillas o como % de ventas (Supuestos)."),
    ("DECIDIDO · Aportes / distribuciones", "Owner 13-dic-2026: ninguno en nov–dic 2026 ni en 2027 (fila en 0)."),
    ("Depósitos: contabilidad vs Opera", "Ene–oct 2026 recibidos 3.39M (contab.) vs 2.92M (Opera); aplicados −3.18M vs −2.43M; saldo oct 958k vs 888k. Conciliar con contabilidad."),
    ("DECIDIDO · Cobro de agencias", "Owner 13-dic-2026: se mantiene 8 días. La sensibilidad a 30 días (cobro medido en 2026) queda en Modelos corridos, D."),
    ("Noviembre 2026 real", "Al 13-dic-2026 el owner-dashboard aún no publica noviembre. Cuando salga: cargar el real al forecast, re-anclar 2027 (y luego 2028) y comparar el Control."),
    ("Integrity", "Cuando esté completo: cargar balances mensuales para calibrar cada partida con historia y medir el error mes a mes."),
    ("Provisión de vacaciones y balance", "Owner 14-dic-2026: se revisa con contabilidad la cuenta del aguinaldo en el balance de oct-26 (Payroll provisions queda negativo en diciembre), si hay provisión de vacaciones existente y si el IVA a favor va como activo. Por ahora el balance queda como está."),
    ("Rutina mensual", "Al cierre: cargar el mes real al forecast, mover el corte, re-anclar 2027, comparar el Control y ajustar criterios si el error se repite."),
    ("DECIDIDO · Tipo de cambio", "Owner 14-dic-2026: el Budget se queda en 460. La sensibilidad a ≈445 (−111,947 en la caja de dic-27) se muestra aparte."),
    ("DECIDIDO · Presentación a los dueños", "Owner 14-dic-2026: después del cierre de noviembre, con la caja inicial re-anclada a banco real y CxP real."),
    ("Auditoría externa (13-dic-2026)", "Cambios cargados, evidencia, efecto y documentos que faltan: hoja 'Auditoría externa'. El más grande: la CxP del mayor subió ~450k en noviembre."),
]
hdr_row(Pe, 3, ["", "Tema", "Detalle"])
for i, (a, b) in enumerate(pend):
    put(Pe, f"B{4 + i}", a, bold=True)
    put(Pe, f"C{4 + i}", b).alignment = Alignment(wrap_text=True, vertical="top")
    Pe.row_dimensions[4 + i].height = 30
Pe.column_dimensions["A"].width = 3
Pe.column_dimensions["B"].width = 34
Pe.column_dimensions["C"].width = 110

# ── Preguntas abiertas para contabilidad (el modelo asume "no se paga nada por ahora") ──
q0 = 4 + len(pend) + 2
put(Pe, f"B{q0 - 1}", "PREGUNTAS PARA CONTABILIDAD — supuesto vigente: no se paga impuesto por ahora (owner 13-dic-2026)", bold=True)
hdr_row(Pe, q0, ["", "Pregunta", "Supuesto actual del modelo", "Respuesta de contabilidad", "Impacto si la respuesta cambia el supuesto"])
preguntas = [
    ("1. IVA: ¿cuánto es el saldo a favor acumulado de IVA (de los 3 años de operación) a nov/dic-2026 y en qué cuenta del balance está?",
     "No se remite IVA en 2027: el saldo a favor absorbe todo el IVA de las ventas (ver Ventana, IVA). En el balance de oct-26 'Tax Provisions – Payable' muestra solo −71,128 (a favor) y en sep-26 +15,643 (por pagar).",
     "Si el saldo a favor real fuera solo ~71k, se empezaría a pagar IVA en el primer trimestre 2027 (hasta ~60k en ene–mar)."),
    ("2. Renta 2026: ¿hay algún pago de renta en marzo 2027 por el período 2026?",
     f"FinPlan paga {RENTA_PAGO:,.0f} en {MES[RENTA_MES - 1].lower()}-2027 (Supuestos: 'Impuesto de renta pagado en 2027'). El 13-dic-2026 el owner lo dejó en 0 (2026 en pérdida, YTD oct −441k).",
     "Cada 10,000 de pago reduce la caja desde marzo 2027 en adelante."),
    ("3. Renta 2027: ¿se pueden aplicar las pérdidas fiscales acumuladas ('Deferred Taxes' 3,706,400 en el balance) contra la utilidad 2027?",
     "No se paga en marzo 2028 (Budget 2028 en 0). El P&L devenga 120,912 de renta sobre la utilidad 2027 (no es caja en 2027).",
     "Si no se pueden aplicar: salida de 120,912 en marzo 2028 (no afecta la caja 2027)."),
    ("4. Factura del proveedor de planilla: ¿lleva IVA? ¿incluye aguinaldo, vacaciones y cesantía cada mes?",
     "La planilla lleva IVA (entra a la base de IVA crédito) y el aguinaldo se paga aparte en diciembre.",
     "Auditoría externa 13-dic-2026: el mayor ago–nov confirma que la factura lleva IVA (cerrado). Si el aguinaldo viene dentro de la factura mensual: cambia el calendario (hasta ~109k en nov)."),
]
for i, (q, sup, imp) in enumerate(preguntas):
    r = q0 + 1 + i
    put(Pe, f"B{r}", q).alignment = Alignment(wrap_text=True, vertical="top")
    put(Pe, f"C{r}", sup).alignment = Alignment(wrap_text=True, vertical="top")
    c = put(Pe, f"D{r}", "")
    c.fill = PatternFill("solid", fgColor="FFFF00")
    put(Pe, f"E{r}", imp).alignment = Alignment(wrap_text=True, vertical="top")
    Pe.row_dimensions[r].height = 75
Pe.column_dimensions["B"].width = 48
Pe.column_dimensions["C"].width = 60
Pe.column_dimensions["D"].width = 40
Pe.column_dimensions["E"].width = 50
note(Pe, f"B{q0 + 2 + len(preguntas)}", "Celdas amarillas: anotar la respuesta. Si cambia un supuesto, avisar para ajustarlo en FinPlan y en Supuestos.")

# ═════════════════════════ Assumptions (EN) ═════════════════════════
X = wb.create_sheet("Assumptions (EN)")
title(X, "Budget 2027 · Cash Flow — Assumptions and Methodology",
      "Corcovado Wilderness Lodge (CWL) · USD · Source model: FinPlan 'Budget 2027 · Working'. Values in column C are live links to the 'Supuestos' tab and the model; edit them there.")
X.column_dimensions["A"].width = 3
X.column_dimensions["B"].width = 44
X.column_dimensions["C"].width = 16
X.column_dimensions["D"].width = 110
xr = [4]


def xsec(t):
    xr[0] += 1
    put(X, f"B{xr[0]}", t, bold=True, size=11)
    xr[0] += 1


def xrow(item, val, basis, fmt=NUM):
    r = xr[0]
    put(X, f"B{r}", item).alignment = Alignment(wrap_text=True, vertical="top")
    if val is not None:
        put(X, f"C{r}", val, GREEN if isinstance(val, str) and val.startswith("=") else BLACK, fmt)
    put(X, f"D{r}", basis).alignment = Alignment(wrap_text=True, vertical="top")
    X.row_dimensions[r].height = max(15, 15 * (1 + len(basis) // 120))
    xr[0] += 1


xsec("1. Scope and method")
xrow("Purpose", None, "Monthly cash flow for 2027 built from the approved P&L (Budget 2027 · Working) plus working-capital timing rules. Indirect method: Net Operating Income − Capex ± Working-capital changes ± Other cash movements = Net change in cash.")
xrow("Calculation engine", None, "FinPlan (production) computes the cash flow; this workbook re-performs every line with formulas (tab 'Ventana', 36-month window Jan-26 → Dec-28) and the 'Control' tab proves Excel = FinPlan line by line and month by month.")
xrow("Year-boundary window", None, f"Each line is computed over 2026–2027–2028 so that January collects/pays what December 2026 left pending and Sep–Dec 2027 receive the advance deposits of 2028 stays. 2026 = Forecast 2026 '{ANC_V}' (actuals {REAL_EN} + forecast {FC_EN}); 2028 = Budget 2028 · Working.")
xrow("Consistency rule", None, "The 2026 forecast uses the SAME working-capital criteria as 2027 (timing matrix, deposit factor, card share, payroll invoice rule). Otherwise the December 2026 balances would be computed twice with different rules (detected and fixed in the 13-Dec-2026 multi-agent audit).")

xsec("2. Opening cash")
xrow("Opening cash 1-Jan-2027", f"={pref('Caja inicial 1-ene-2027')}", f"December 2026 closing cash of Forecast 2026 '{ANC_V}': actual cash {REAL_EN} 2026 + forecast {FC_EN} 2026.", NUM)

xsec("3. Operating performance (from the P&L, cash = accrual)")
xrow("Revenue 2027", "=Resumen!O6", "Total revenues of the Budget 2027 P&L, month by month. Collected through the deposit / card / agency rules in section 5.")
xrow("Operating + overhead + non-allocated expenses 2027", "=-(Resumen!O7+Resumen!O8+Resumen!O9)", "Totals of the Budget 2027 P&L (includes payroll invoice, rent, 3% management fee, insurance expense). Paid through the supplier / payroll rules in section 6.")
xrow("Net Operating Income 2027", "=Resumen!O11", "Equals P&L 'EBITDA before capital' every month (verified: difference 0).")
xrow("Non-cash items excluded", None, "Depreciation (360,000/yr) and the income-tax accrual (120,912 on 2027 profit) are P&L-only and do not enter the cash flow.")

xsec("4. Capital expenditure")
xrow("Large Improvement Budget (4% of revenue)", "=Resumen!O17", "Capital reserve of the P&L, assumed spent in cash in the same month it is reserved.")
xrow("Additional capex on top of the 4% (approved / new / small projects)", "=Resumen!O14+Resumen!O15+Resumen!O16", "0: only the 4% reserve for now (owner decision, 13-Dec-2026). Two input options, in both FinPlan and this workbook: (A) monthly amounts (yellow manual rows in 'Supuestos'; 'Manual' mode in FinPlan) or (B) a % of each month's revenue ('Capex ADICIONAL' table in 'Supuestos'; '% de ventas' mode in FinPlan). Both can be combined. Open question for the owner.")

xsec("5. Collections: guest deposits and agency receivables")
xrow("Deposit timing matrix", None, "Share of each stay month's revenue collected 4, 3, 2 and 1 months before, in the month, and 1 month after (agency credit). Calibrated with 2026 actual deposits; see 'Supuestos' / 'Ventana'.")
xrow("Gross deposit factor", f"={pref('Factor bruto del depósito')}", "Guests deposit the final price (with taxes/service); deposits received are grossed up by this factor and applied at the same gross amount when the stay happens.", "0.00")
xrow("Same-month deposit (% of revenue)", f"={pref('Depósito del mismo mes (% revenue)')}", "Portion received and applied in the stay month.", PCT)
xrow("Share of collections by card", f"={pref('% del cobro con tarjeta')}", "Basis for card withholdings.", PCT)
xrow("IVA withheld by card processors", f"={pref('Retención IVA sobre tarjeta')}", "Withheld on card collections; becomes IVA credit (not recovered in cash).", PCT)
xrow("Agency receivables", None, "The +1 month column of the matrix: revenue invoiced to travel agencies and collected the following month. Agencies pay 8 days after check-out (owner rule, confirmed 13-Dec-2026); 2026 actual collection was ~30 days (sensitivity in 'Modelos corridos').")

xsec("6. Payments: suppliers, payroll, service, aguinaldo")
xrow("Suppliers paid in the same month", f"={pref('% proveedores pagado el mismo mes')}", "Applies to the cost base excluding payroll; the remainder is paid the following month.", PCT)
xrow("Payroll invoice paid the following month", f"={pref('Factura de planilla: % pagado el mes siguiente')}", "Owner rule (12/13-Dec-2026): the payroll provider's monthly invoice carries only what is paid that month (salary, commissions, overtime, social security, contract labour) and is paid 100% the month after. Aguinaldo is accrued at the hotel and paid in December.", PCT)
xrow("Management fee and payroll processing paid the following month", f"={pref('Management fee + payroll processing: % pagado el mes siguiente')}", "Owner rule (13-Dec-2026): paid 100% the month after, because the month must close to know the amount. Management fee = greater of 3% of revenue and 5,000 per month (no incentive fee; Costa Rican company, no withholding). Payroll processing = account 7465 (Administration). Both carry 13% IVA (input credit).", PCT)
xrow("Service charge (10% of F&B)", f"={pref('Servicio 10% (A&B)')}", "Collected with food, beverage and misc F&B sales (pass-through, not revenue) and paid to employees the following month.", PCT)
xrow("Aguinaldo (13th month)", f"={pref('Mes de pago del aguinaldo')}", "Accrued monthly from payroll; paid in December for the period December of the prior year → November (Costa Rica law). The December 2027 accrual is paid in December 2028.", "0")

xsec("7. Taxes")
xrow("IVA rate", f"={pref('Tasa de IVA')}", "IVA on sales is collected; IVA on purchases is paid inside supplier invoices.", PCT)
xrow("IVA paid to the tax authority in 2027", 0, "Assumed 0: the hotel (3 years in operation, losses to date) carries an IVA credit balance that absorbs the monthly IVA position. Open question 1 for accounting (amount and account of the credit).")
xrow("Income tax paid in 2027 (2026 return)", f"={pref('Impuesto de renta pagado en 2027')}", f"{RENTA_PAGO:,.0f}, as in FinPlan's cash flow (13-Dec-2026 it was 0: 2026 closing with a loss). Open question 2.")
xrow("Income tax on 2027 profit", 120912, "Accrued in the P&L (not cash in 2027). Payment in March 2028 currently set to 0 in Budget 2028 because the balance sheet carries 3.7M of deferred tax losses; open question 3.")

xsec("8. Other cash movements")
xrow("Insurance: payment frequency (months)", f"={pref('Seguro: se paga cada N meses (6 = semestral, 3 = trimestral)')}", "Prepaid and expensed monthly. 6 = semiannual (default), 3 = quarterly (dropdown in 'Supuestos'). The monthly P&L expense is added back and the payment deducted in payment months; net 0 per year.", "0")
xrow("Insurance: first payment month", f"={pref('Seguro: mes del primer pago')}", "1 = January (semiannual: Jan and Jul).", "0")
xrow("Owner contributions / distributions", "=Resumen!O33", "None in Nov–Dec 2026 or 2027 (owner decision, 13-Dec-2026).")
xrow("FX variations, house ledger, manual adjustments", "=Resumen!O35+Resumen!O36+Resumen!O37", "Budgeted at 0 (2026 FX oscillated ±60k/month with near-zero net).")

xsec("9. Result")
xrow("Net change in cash 2027", "=Resumen!O40", "Sum of sections 3–8.")
xrow("Ending cash 31-Dec-2027", "=Resumen!N42", "Opening cash + net change. Must equal FinPlan (see 'Control', cell C32 = 0).")
xrow("Lowest month-end cash 2027", "=MIN(Resumen!C42:N42)", "Liquidity floor of the year.")

xsec("10. Open questions (assumption in force: no tax payments for now)")
xrow("1. IVA credit balance", None, "How much is the accumulated IVA credit at Nov/Dec-2026 and in which balance-sheet account? The Oct-26 balance sheet shows 'Tax Provisions – Payable' −71,128 only. If that were the whole credit, IVA payments would start in Q1 2027 (up to ~60k Jan–Mar).")
xrow("2. Income tax 2026", None, "Is any income-tax payment due in March 2027 for 2026?")
xrow("3. Tax losses", None, "Can the accumulated tax losses (deferred tax asset 3,706,400) offset 2027 profit? If not, 120,912 is paid in March 2028.")
xrow("4. Payroll provider invoice", None, "ANSWERED 13-Dec-2026: carries IVA; the monthly invoice does NOT include aguinaldo or vacations (billed when given). Management fee: 3% with a 5,000 monthly minimum, no incentive fee, Costa Rican company (no withholding), carries IVA.")
xrow("5. Budget 2028", None, "Is Budget 2028 final? About 789k of 2028 advance deposits received in Sep–Dec 2027 depend on it. (Capex beyond 4%, contributions and agency terms were decided by the owner on 13-Dec-2026: none, none, 8 days.)")

xsec("11. Budget 2028 alignment")
xrow("Budget 2028 · Working", None, "Uses the same working-capital criteria as 2027 (timing matrix, deposit factor, card share, payroll invoice next month, semiannual insurance) and its opening cash is anchored to the December 2027 close, so the Dec-27 → Jan-28 balances match (payroll 231,780; suppliers 100,269; agency credit 35,404). Income-tax payment in March 2028 = 0 (open question 3).")

xsec("12. Monthly update routine")
xrow("Each month-end", None, "1) Load the month's actuals into the current forecast; 2) move the cut-off; 3) re-anchor Budget 2027 opening cash; 4) compare the 'Control' tab; 5) adjust criteria if the same error repeats.")

import os as _os
exec(open(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "tabs_gen.py"), encoding="utf-8").read())
# Sin Villas también: el balance real de nov-26 es todo del Hotel (owner 2026-12-21).
if BS:
    exec(open(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "balance_tab.py"), encoding="utf-8").read())
else:
    put(K, "B60", "Balance Sheet", bold=True)
    put(K, "C60", "No aplica: este libro es SIN Villas y el balance real es de toda la empresa (no se parte por unidad). El balance va en el paquete con Villas.", color="595959")
exec(open(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "directo_tab.py"), encoding="utf-8").read())
exec(open(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "auditoria_tab.py"), encoding="utf-8").read())
# ── Hoja «Cómo auditar» ──
from app.export.cf_paquete.formulas import guia as _guia
_guia(wb, f"Cómo auditar este libro — {LABEL}", [
    ("sec", "Cadena de cálculo", "De dónde sale cada número"),
    ("row", f"1. {PLN[1]}", "P&L del año en el formato de la app. Detalle por línea = dato de FinPlan (azul); Total Revenues, Operating Profit, GOP, EBITDA, EBT y Net Profit = fórmula. Al pie, control contra FinPlan."),
    ("row", "2. P&L 26-28 (cálculo)", f"Los 36 meses (2026 · {SC['year']} · 2028) que necesita el capital de trabajo. Revenue y gastos = enlace a las hojas P&L. Planilla, aguinaldo, fees y vacaciones = dato de la planilla de FinPlan."),
    ("row", "3. Supuestos", "Los criterios de caja (celdas azules): matriz de cobro, % tarjeta, IVA, proveedores, planilla, seguro, vacaciones, capex y partidas manuales. Es la única hoja que se edita."),
    ("row", "4. Ventana", "El modelo de capital de trabajo mes a mes (36 meses), todo en fórmula: depósitos, cuentas por cobrar, proveedores, planilla, fees, IVA, aguinaldo, vacaciones y servicio."),
    ("row", "5. Resumen", "El Cash Flow del año. Cada línea es un enlace (verde) a P&L, Ventana o Supuestos; subtotales y caja = fórmula."),
    ("row", "6. Balance Sheet", f"{_mes[ANC_THR - 1].title()}-26 real + cada mes = mes anterior + movimientos del Resumen + P&L (abajo en la misma hoja se ve el bloque de movimientos). Al pie, el balance de FinPlan para comparar."),
    ("row", "7. Pestañas en inglés", "Revenue & collections, Suppliers & payroll, Payroll invoice, Management fees, IVA & income tax, Aguinaldo & service, Capex, Other (insurance), Result: el mismo cálculo explicado paso a paso; cada una cierra con ✓ contra el Resumen."),
    ("row", "8. Cash Flow Directo", "El mismo año por MÉTODO DIRECTO (entradas y salidas de efectivo). Sale de 'Directo · Cobros', 'Directo · Planilla', 'Directo · Proveedores' y 'Directo · Impuestos', que usan las mismas hojas Supuestos, Ventana y P&L. Al pie concilia con el indirecto (debe dar 0)."),
    ("row", "9. Auditoría externa", "Solo Budget 2027 · Working: los cambios de la revisión externa de 13-dic-2026 (antes, después, evidencia, efecto), el estado de los 11 puntos y lo que falta. Cada cambio tiene además su nota en Supuestos."),
    ("sec", "Línea del Cash Flow Directo", "Origen"),
    ("row", "Cobro a clientes", "'Directo · Cobros': venta (P&L) + IVA (Ventana 28) + depósitos recibidos/aplicados (Ventana 15/17) ± crédito de agencias (Ventana 21) − retenciones de tarjeta (Ventana 33/40)"),
    ("row", "Pago de planilla / aguinaldo / vacaciones", "'Directo · Planilla': factura de planilla (Ventana 46−49−55, % mes siguiente de Supuestos C13); aguinaldo Ventana 50; vacaciones Ventana 56"),
    ("row", "Pago a proveedores / fees / IVA de compras", "'Directo · Proveedores': gasto del P&L por departamento − planilla − fees, 60% el mes + saldo anterior (Supuestos C12); fees el mes siguiente; IVA de compras Ventana 29"),
    ("row", "Remesa de IVA / renta", "'Directo · Impuestos': IVA ventas − compras − retención; se remite el mes siguiente si da a pagar (Ventana 34−37); renta de Supuestos"),
    ("row", "Control directo", "Control!C64 = directo vs indirecto; C65 = directo vs FinPlan (método directo de la app)"),
    ("row", "Puente utilidad → caja", "Utilidad neta (P&L) + renta + depreciación/financieros + reserva de capital = EBITDA; ± cambios de balance (Resumen 21–28); − capex; ± otros = variación de caja. Control!C66 la compara con el indirecto y el directo (debe ser 0)."),
    ("row", "Capex y financiamiento", "Capex por tipo (Resumen 14–17) vs reserva de capital del P&L; aportes, diferencial, house ledger y ajustes (Supuestos 43–50); caja inicial y final."),
    ("sec", "Línea del Cash Flow (Resumen)", "Origen"),
    ("row", "Revenue", f"'{PLN[1]}' → TOTAL REVENUES (vía 'P&L 26-28 (cálculo)' fila 6)"),
    ("row", "Operating / Overhead / Non Allocated", f"'{PLN[1]}' → Total Operating Expenses / Total Overhead Expenses / Total Non-Op Expenses (vía filas 7, 8, 9)"),
    ("row", "Capex aprobado / nuevo / pequeños", "Supuestos (montos manuales + % del revenue)"),
    ("row", "Large Improvement 4%", f"'{PLN[1]}' → Capital Reserve"),
    ("row", "Deposits Received / Applied", "Ventana filas 15 y 17 (matriz de cobro × revenue × factor bruto)"),
    ("row", "Accounts Payable", "Ventana fila 24 (proveedores 60/40, planilla y fees el mes siguiente)"),
    ("row", "Accounts Receivable", "Ventana fila 21 (crédito de agencias)"),
    ("row", "Tax credits/debits (IVA)", "Ventana fila 38"),
    ("row", "Provisions (aguinaldo + vacaciones)", "Ventana fila 26 (aguinaldo 49−50, vacaciones 55−56)"),
    ("row", "Rent taxes / Servicio 10%", "Ventana filas 40 y 44"),
    ("row", "Impuesto de renta / aportes / otros", "Supuestos (renta = 0 por decisión del owner); seguro = P&L − pago semestral"),
    ("sec", "Controles (todos deben dar 0)", "Dónde"),
    ("row", "Cash flow vs FinPlan", "Control!C32 (anual y mes a mes) y Resumen fila 45"),
    ("row", "Balance Sheet", "Control!C60 (vs FinPlan), C61 (activos = pasivos + capital), C62 (caja del balance = caja del cash flow), C63 (conciliación cuenta por cuenta)"),
    ("row", "Conciliación balance ↔ cash flow", "En la pestaña Balance Sheet, debajo del balance: para cada cuenta, Δ del saldo en el mes = línea(s) del cash flow o del P&L que la mueven, y la diferencia (0)."),
    ("row", "P&L", f"'{PLN[1]}' al pie: Total revenues, GOP, EBITDA y Net profit contra FinPlan"),
    ("row", "Pestañas de cálculo", "Fila final de cada una: ✓ si coincide con el Resumen"),
    ("txt", f"Las hojas '{PLN[0]}' y '{PLN[2]}' están ocultas (clic derecho en las pestañas → Mostrar): solo dan los meses vecinos para el cruce de año.", None),
], posicion=None)
order = ["Resumen", "Cash Flow Directo", PLN[1], "Directo · Cobros", "Directo · Planilla", "Directo · Proveedores", "Directo · Impuestos", "Capex y financiamiento", "Puente utilidad → caja", "Assumptions (EN)", "Supuestos", "Modelos corridos", "Ventana", "P&L", "Real 2026", "Control", "Cómo auditar", "Criterios", "Mejoras vs 2026", "Pendientes", "Balance Sheet", PLN[0], PLN[2]]
if KEY != "W":
    for _n in ("Modelos corridos", "Mejoras vs 2026"):
        del wb[_n]
        order.remove(_n)
exec(open(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "textos.py"), encoding="utf-8").read())
order[9:9] = TABS_ORDER
if AUD_ACTIVA:
    order.insert(order.index("Supuestos") + 1, "Auditoría externa")
import os
order = [n for n in order if n in wb.sheetnames]
if not os.environ.get("NOREORDER"): wb._sheets = [wb[n] for n in order] + [w for w in wb.worksheets if w.title not in order]
_NEWPW = "P&L 26-28 (cálculo)"
for _ws in wb.worksheets:
    for _row in _ws.iter_rows():
        for _c in _row:
            if isinstance(_c.value, str) and "'P&L'!" in _c.value:
                _c.value = _c.value.replace("'P&L'!", f"'{_NEWPW}'!")
Pw.title = _NEWPW
# Owner 14-dic-2026: «que solo genere el año que se pide» → 2026 y 2028 quedan ocultas (el cálculo las usa).
for _n in (PLN[0], PLN[2]):
    wb[_n].sheet_state = "hidden"
for ws in wb.worksheets:
    ws.sheet_view.showGridLines = False
from app.export.cf_paquete.formulas import formato_dolares as _fd
_fd(wb)
wb.active = 0
# Owner 2026-12-21: «este excel interno debe estar en inglés». Se traduce el libro ya
# armado (pestañas, fórmulas que las nombran, textos y notas) con un solo diccionario;
# los números y las fórmulas no cambian (ingles.py, tests/test_paquete_en_ingles.py).
from app.export.cf_paquete.ingles import traducir
traducir(wb)
wb.save(OUT)
