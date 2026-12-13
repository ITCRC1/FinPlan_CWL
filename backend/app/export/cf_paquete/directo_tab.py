# Cash Flow MÉTODO DIRECTO (owner 14-dic-2026: «ahora que ya tenemos un conocimiento profundo del
# cash flow, armemos este tipo de cash flow… crea el excel con todos los tabs y supuestos necesarios»).
# exec dentro de libro_budget.py, después de Resumen/Ventana/P&L. Todo es fórmula sobre las MISMAS
# hojas que usa el indirecto (Supuestos → Ventana → P&L), así los dos métodos dan la misma caja.
from app.export.cf_paquete.formulas import _put as _dp, _hdr as _dh, TOT as _DTOT, HDR as _DHDR, YEL as _DYEL
from openpyxl.styles import PatternFill as _PF

_VW = "Ventana"
_PW = "'P&L 26-28 (cálculo)'"
_V = lambda r, m: f"{_VW}!{cols[12 + m]}{r}"            # Ventana, mes m de 2027
_Vp = lambda r, m: f"{_VW}!{cols[11 + m]}{r}"           # Ventana, mes anterior
_R = lambda r, m: f"Resumen!{RC[m]}{r}"
_MESD = [f"{x}-{str(SC['year'])[2:]}" for x in MES]
_STRONG = _PF("solid", fgColor="16234D")


def _hoja(nombre, titulo, sub):
    ws = wb.create_sheet(nombre)
    _dp(ws, "A1", titulo, "16234D", bold=True, size=14)
    _dp(ws, "A2", sub, "595959", size=9, italic=True)
    _dh(ws, 4, 1, ["", "Concepto"] + _MESD + [f"Total {SC['year']}"])
    ws.column_dimensions["A"].width = 3
    ws.column_dimensions["B"].width = 58
    for c in range(3, 16):
        ws.column_dimensions[L(c)].width = 12
    ws.freeze_panes = "C5"
    ws.sheet_view.showGridLines = False
    return ws


def _fila(ws, r, label, fn, kind="item", nota=None, total=True):
    """kind: item | sub | total | sec | memo"""
    if kind == "sec":
        _dp(ws, f"B{r}", label, "16234D", bold=True)
        return
    bold = kind in ("sub", "total")
    _dp(ws, f"B{r}", label, "595959" if kind == "memo" else BLACK, bold=bold, size=9 if kind == "memo" else 10)
    for m in range(12):
        v = fn(m)
        link = isinstance(v, str) and "!" in v and kind == "item"
        _dp(ws, f"{RC[m]}{r}", v, GREEN if link else (BLUE if not isinstance(v, str) else BLACK), NUM, bold=bold,
            size=9 if kind == "memo" else 10)
    if total:
        _dp(ws, f"O{r}", f"=SUM(C{r}:N{r})", fmt=NUM, bold=True)
    if kind == "sub":
        for col in range(2, 16):
            ws.cell(row=r, column=col).fill = _DTOT
    if kind == "total":
        for col in range(2, 16):
            ws.cell(row=r, column=col).fill = _STRONG
            ws.cell(row=r, column=col).font = F(bold=True, color="FFFFFF")
    if nota:
        ws[f"B{r}"].comment = Comment(nota, "FinPlan CWL")


# ═════════════ Directo · Cobros ═════════════
DC = _hoja("Directo · Cobros", f"Cobros a clientes {SC['year']} — de la venta del P&L al efectivo que entra",
           "Venta (hoja P&L) + IVA (tasa de Supuestos) + depósitos y crédito de agencias (Ventana) − retenciones de tarjeta = cobro. Todo fórmula.")
r = 6
_fila(DC, r - 1, "A. VENTA DEVENGADA (sin IVA) — hoja P&L", None, "sec")
_rev_rows = []
for code in [c for c in PLROW if c.startswith("REV_") and isinstance(PLROW[c], int)]:
    _lab = next((nm for cc, nm, _ in PLMETA if cc == code), code)
    _fila(DC, r, "   " + _lab, lambda m, c=code: "=" + PLREF(c, 12 + m))
    _rev_rows.append(r)
    r += 1
R_VENTA = r
_fila(DC, r, "TOTAL VENTA DEVENGADA", lambda m: f"=SUM({RC[m]}{_rev_rows[0]}:{RC[m]}{r - 1})" if _rev_rows else 0, "sub")
r += 1
_fila(DC, r, "   Control: = Revenue de la Ventana (debe ser 0)", lambda m: f"=ROUND({RC[m]}{R_VENTA}-{_V(7, m)},0)", "memo")
r += 2
_fila(DC, r - 1, "B. IVA COBRADO AL CLIENTE", None, "sec")
R_IVA = r
_fila(DC, r, "IVA de ventas (venta × tasa de IVA de Supuestos)", lambda m: "=" + _V(28, m),
      nota="Ventana fila 28 = Supuestos!C11 × revenue. Hotel: tasa general 13% sobre toda la venta.")
r += 2
_fila(DC, r - 1, "C. DE LA VENTA AL COBRO (calendario de cobro — matriz de Supuestos)", None, "sec")
R_DREC = r
_fila(DC, r, "(+) Depósitos recibidos por estadías futuras", lambda m: "=" + _V(15, m), nota="Ventana fila 15: anticipos de los próximos 4 meses según la matriz de cobro × factor bruto.")
r += 1
R_DAPL = r
_fila(DC, r, "(−) Depósitos aplicados a la estadía del mes", lambda m: "=" + _V(17, m))
r += 1
R_AR = r
_fila(DC, r, "(±) Crédito de agencias: cobro del mes anterior − crédito del mes", lambda m: "=" + _V(21, m))
r += 1
R_RETIVA = r
_fila(DC, r, "(−) Retención de IVA en pagos con tarjeta", lambda m: "=-" + _V(33, m), nota="Ventana fila 33 = % tarjeta × cobro operativo × retención IVA (Supuestos C8, C9).")
r += 1
R_RETREN = r
_fila(DC, r, "(−) Retención de renta en pagos con tarjeta", lambda m: "=" + _V(40, m))
r += 1
R_COBRO = r
_fila(DC, r, "▶ COBRO A CLIENTES (con IVA, neto de retenciones)", lambda m: f"={RC[m]}{R_VENTA}+{RC[m]}{R_IVA}+SUM({RC[m]}{R_DREC}:{RC[m]}{R_RETREN})", "total")
r += 2
_fila(DC, r - 1, "D. SERVICIO 10% A&B (se cobra al huésped y se paga a los empleados)", None, "sec")
R_SERV = r
_fila(DC, r, "Servicio 10% cobrado (alimentos + bebidas × 10%)", lambda m: "=" + _V(42, m))
r += 2
_fila(DC, r, "▶ TOTAL ENTRADAS DE CAJA", lambda m: f"={RC[m]}{R_COBRO}+{RC[m]}{R_SERV}", "total")
R_ENTR = r

# ═════════════ Directo · Planilla ═════════════
DN = _hoja("Directo · Planilla", f"Planilla {SC['year']} — del costo del P&L al pago",
           "La planilla se paga como factura del proveedor de planilla (Supuestos C13: % el mes siguiente). El aguinaldo y las vacaciones se provisionan y salen cuando se pagan.")
r = 6
_fila(DN, r - 1, "A. COSTO DE PLANILLA DEL MES (P&L)", None, "sec")
R_PL = r
_fila(DN, r, "Planilla del mes (incluye provisión de aguinaldo)", lambda m: "=" + _V(46, m))
r += 1
R_AGP = r
_fila(DN, r, "(−) Provisión de aguinaldo del mes", lambda m: "=-" + _V(49, m))
r += 1
R_VAP = r
_fila(DN, r, "(−) Provisión de vacaciones del mes (1 día × salario ÷ 30; solo balance)", lambda m: "=-" + _V(55, m))
r += 1
R_FACT = r
_fila(DN, r, "→ Factura de planilla del mes (se paga)", lambda m: f"=MAX(0,SUM({RC[m]}{R_PL}:{RC[m]}{R_VAP}))", "sub")
r += 2
_fila(DN, r - 1, "B. DE LA FACTURA AL PAGO", None, "sec")
_fila(DN, r, "Pagado en el mismo mes", lambda m: f"={RC[m]}{R_FACT}-{_V(47, m)}")
r += 1
_fila(DN, r, "(+) Saldo del mes anterior que se paga ahora", lambda m: "=" + _Vp(47, m))
r += 1
R_PPAG = r
_fila(DN, r, "▶ PAGO DE PLANILLA", lambda m: f"={RC[m]}{r - 2}+{RC[m]}{r - 1}", "total")
r += 2
_fila(DN, r - 1, "C. AGUINALDO Y VACACIONES (salen cuando se pagan)", None, "sec")
R_AGPAG = r
_fila(DN, r, "Pago de aguinaldo (diciembre: dic año anterior → nov)", lambda m: "=" + _V(50, m))
r += 1
R_VAPAG = r
_fila(DN, r, "Pago de vacaciones disfrutadas (may–oct)", lambda m: "=" + _V(56, m))
r += 1
_fila(DN, r, "Saldo de la provisión de vacaciones (balance)", lambda m: "=" + _V(57, m), "memo", total=False)
r += 2
if DIR_NOM:
    _fila(DN, r - 1, "D. DE DÓNDE SALE LA PLANILLA — detalle de FinPlan (informativo)", None, "sec")
    for lab, vals in DIR_NOM:
        _fila(DN, r, "   " + lab.strip(), lambda m, v=vals: round(float(v[m] or 0), 2), "memo")
        r += 1
    _dp(DN, f"B{r}", "Detalle de la planilla de FinPlan (bruto, CCSS obrera y patronal, retención de renta, neta). La CCSS y la renta retenida se remiten "
        "dentro del pago de la factura de planilla.", "595959", size=9)

# ═════════════ Directo · Proveedores ═════════════
DP = _hoja("Directo · Proveedores", f"Proveedores, fees y gastos de propiedad {SC['year']} — del gasto al pago",
           "Gasto del P&L por departamento (hoja P&L) → calendario de pago (Supuestos C12: % el mismo mes; resto el siguiente). Fees de management y payroll processing: 100% el mes siguiente.")
r = 6
_fila(DP, r - 1, "A. GASTO DEVENGADO DEL MES (hoja P&L)", None, "sec")
_cost_rows = []
for pref, tit in (("OPEX_", "Departamentos operativos"), ("COS_", "Costo de ventas"), ("OH_", "Overhead"), ("COH_", "Costo de ventas overhead")):
    cs = [c for c in PLROW if c.startswith(pref) and isinstance(PLROW[c], int)]
    if not cs:
        continue
    _dp(DP, f"B{r}", tit, "595959", bold=True, size=9)
    r += 1
    for c in cs:
        _lab = next((nm for cc, nm, _ in PLMETA if cc == c), c)
        _fila(DP, r, "   " + _lab, lambda m, c=c: "=" + PLREF(c, 12 + m))
        _cost_rows.append(r)
        r += 1
_dp(DP, f"B{r}", "Gastos de propiedad (below-GOP)", "595959", bold=True, size=9)
r += 1
for c in ("RENT", "MGMT_FEE_3", "MGMT_FEE_5_ROYALTIES", "PROPERTY_INSURANCE", "OTHER_EXPENSES"):
    if c in PLROW:
        _lab = next((nm for cc, nm, _ in PLMETA if cc == c), c)
        _fila(DP, r, "   " + _lab.title(), lambda m, c=c: "=" + PLREF(c, 12 + m))
        _cost_rows.append(r)
        r += 1
R_GASTO = r
_fila(DP, r, "TOTAL GASTO DEVENGADO (incluye planilla dentro de cada departamento)",
      lambda m: "=" + "+".join(f"{RC[m]}{x}" for x in _cost_rows) if _cost_rows else 0, "sub")
r += 1
_fila(DP, r, "   Control: = base de costos de la Ventana (debe ser 0)", lambda m: f"=ROUND({RC[m]}{R_GASTO}-{_V(8, m)},0)", "memo")
r += 2
_fila(DP, r - 1, "B. SE SEPARA LO QUE SE PAGA POR OTRO CAMINO", None, "sec")
_fila(DP, r, "(−) Planilla del mes (ver 'Directo · Planilla')", lambda m: "=-" + _V(46, m))
r += 1
_fila(DP, r, "(−) Fees: management fee + payroll processing", lambda m: "=-" + _V(52, m))
r += 1
R_PROVG = r
_fila(DP, r, "→ Gasto con proveedores del mes", lambda m: f"=SUM({RC[m]}{R_GASTO}:{RC[m]}{r - 1})", "sub")
r += 2
_fila(DP, r - 1, "C. DEL GASTO AL PAGO", None, "sec")
_fila(DP, r, "Pagado en el mismo mes (% de Supuestos C12)", lambda m: f"=Supuestos!$C$12*{RC[m]}{R_PROVG}")
r += 1
_fila(DP, r, "(+) Saldo del mes anterior que se paga ahora", lambda m: "=" + _Vp(23, m))
r += 1
R_PROVPAG = r
_fila(DP, r, "▶ PAGO A PROVEEDORES (sin IVA)", lambda m: f"={RC[m]}{r - 2}+{RC[m]}{r - 1}", "total")
r += 2
_fila(DP, r - 1, "D. FEES (se pagan el mes siguiente)", None, "sec")
_fila(DP, r, "Fees del mes (management 3% mín. 5,000 + payroll processing)", lambda m: "=" + _V(52, m))
r += 1
R_FEEPAG = r
_fila(DP, r, "▶ PAGO DE FEES (lo del mes anterior + lo que se paga en el mes)",
      lambda m: f"={_Vp(53, m)}+{_V(52, m)}-{_V(53, m)}", "total")
r += 2
_fila(DP, r - 1, "E. IVA PAGADO EN LAS COMPRAS", None, "sec")
R_IVAC = r
_fila(DP, r, "IVA de compras (base de costos × tasa de IVA)", lambda m: "=" + _V(29, m),
      nota="Ventana fila 29 = Supuestos!C11 × base de costos (mismo criterio del motor de FinPlan).")

# ═════════════ Directo · Impuestos ═════════════
DI = _hoja("Directo · Impuestos", f"IVA y renta {SC['year']} — liquidación y remesa a Hacienda",
           "IVA del mes = ventas − compras − retención de tarjeta. Si da a favor, el crédito se arrastra; si da a pagar, se remite el mes siguiente. Renta: según Supuestos (owner: por ahora 0).")
r = 6
_fila(DI, r - 1, "A. IVA DEL MES", None, "sec")
_fila(DI, r, "IVA de ventas (+)", lambda m: "=" + _V(28, m))
r += 1
_fila(DI, r, "IVA de compras (−)", lambda m: "=-" + _V(29, m))
r += 1
_fila(DI, r, "Retención de IVA en tarjeta (−)", lambda m: "=-" + _V(33, m))
r += 1
R_OBL = r
_fila(DI, r, "→ Obligación de IVA del mes", lambda m: f"=SUM({RC[m]}{r - 3}:{RC[m]}{r - 1})", "sub")
r += 2
_fila(DI, r - 1, "B. CRÉDITO FISCAL Y LIQUIDACIÓN", None, "sec")
_fila(DI, r, "Crédito fiscal arrastrado del mes anterior", lambda m: "=" + _Vp(37, m), total=False)
r += 1
_fila(DI, r, "IVA a remitir (se paga el mes siguiente)", lambda m: "=" + _V(36, m))
r += 1
_fila(DI, r, "Crédito fiscal que se arrastra al mes siguiente", lambda m: "=" + _V(37, m), total=False)
r += 1
R_REM = r
_fila(DI, r, "▶ REMESA DE IVA A HACIENDA (lo declarado el mes anterior)", lambda m: "=" + _Vp(36, m), "total")
r += 2
_fila(DI, r - 1, "C. RENTA", None, "sec")
R_RENTA = r
_fila(DI, r, "▶ IMPUESTO DE RENTA PAGADO (Supuestos C19 / C20)", lambda m: "=-" + _R(32, m), "total")
r += 1
_fila(DI, r, "Retención de renta en tarjeta (va neta del cobro)", lambda m: "=-" + _V(40, m), "memo")

# ═════════════ Cash Flow Directo (resumen) ═════════════
D = wb.create_sheet("Cash Flow Directo")
_dp(D, "A1", f"Corcovado Wilderness Lodge — Cash Flow {SC['year']} MÉTODO DIRECTO ({LABEL})", "16234D", bold=True, size=14)
_dp(D, "A2", "Entradas y salidas de efectivo. Cada línea es fórmula a las pestañas 'Directo · …', que a su vez salen de Supuestos, Ventana y P&L "
             "(las mismas del método indirecto). Al pie: conciliación con el indirecto (debe ser 0).", "595959", size=9, italic=True)
_dh(D, 4, 1, ["", "Concepto"] + _MESD + [f"Total {SC['year']}"])
D.column_dimensions["A"].width = 3
D.column_dimensions["B"].width = 58
for c in range(3, 16):
    D.column_dimensions[L(c)].width = 12
D.freeze_panes = "C5"
D.sheet_view.showGridLines = False
S_ = lambda sh, rr: (lambda m: f"='{sh}'!{RC[m]}{rr}")
r = 6
_fila(D, r - 1, "ENTRADAS DE EFECTIVO", None, "sec")
d_ent = []
for lab, fn in (("Cobro a clientes (con IVA, neto de retenciones de tarjeta)", S_("Directo · Cobros", R_COBRO)),
                ("Servicio 10% A&B cobrado al huésped", S_("Directo · Cobros", R_SERV))):
    _fila(D, r, lab, fn)
    d_ent.append(r)
    r += 1
R_TE = r
_fila(D, r, "TOTAL ENTRADAS", lambda m: f"=SUM({RC[m]}{d_ent[0]}:{RC[m]}{d_ent[-1]})", "sub")
r += 2
_fila(D, r - 1, "SALIDAS OPERATIVAS", None, "sec")
d_sal = []
for lab, fn in (("Pago de planilla (factura del proveedor de planilla)", S_("Directo · Planilla", R_PPAG)),
                ("Pago de aguinaldo", S_("Directo · Planilla", R_AGPAG)),
                ("Pago de vacaciones disfrutadas", S_("Directo · Planilla", R_VAPAG)),
                ("Pago a proveedores (sin IVA)", S_("Directo · Proveedores", R_PROVPAG)),
                ("Pago de fees (management + payroll processing)", S_("Directo · Proveedores", R_FEEPAG)),
                ("IVA pagado en las compras", S_("Directo · Proveedores", R_IVAC)),
                ("Servicio 10% pagado a empleados (mes siguiente)", lambda m: "=" + _V(43, m)),
                ("Remesa de IVA a Hacienda", S_("Directo · Impuestos", R_REM)),
                ("Impuesto de renta", S_("Directo · Impuestos", R_RENTA)),
                ("Seguro prepagado: pago semestral − gasto mensual (el gasto ya va en proveedores)", lambda m: "=-" + _R(34, m))):
    _fila(D, r, lab, fn)
    d_sal.append(r)
    r += 1
R_TS = r
_fila(D, r, "TOTAL SALIDAS OPERATIVAS", lambda m: f"=SUM({RC[m]}{d_sal[0]}:{RC[m]}{d_sal[-1]})", "sub")
r += 1
R_FO = r
_fila(D, r, "FLUJO OPERATIVO", lambda m: f"={RC[m]}{R_TE}-{RC[m]}{R_TS}", "total")
r += 2
_fila(D, r - 1, "INVERSIÓN", None, "sec")
R_CPX = r
_fila(D, r, "Capex (aprobado + nuevo + pequeños + reserva 4%) — ver Resumen / Supuestos", lambda m: "=" + _R(18, m))
r += 2
_fila(D, r - 1, "FINANCIAMIENTO Y OTROS", None, "sec")
d_fin = []
for lab, rr_ in (("Aportes / (distribuciones) de socios", 33), ("Diferencial cambiario", 35), ("House ledger", 36), ("Ajuste manual", 37)):
    _fila(D, r, lab, lambda m, rr_=rr_: "=" + _R(rr_, m))
    d_fin.append(r)
    r += 1
R_FIN = r
_fila(D, r, "Subtotal financiamiento y otros", lambda m: f"=SUM({RC[m]}{d_fin[0]}:{RC[m]}{d_fin[-1]})", "sub")
r += 2
R_NET = r
_fila(D, r, "FLUJO NETO DEL MES", lambda m: f"={RC[m]}{R_FO}-{RC[m]}{R_CPX}+{RC[m]}{R_FIN}", "total")
r += 1
R_INI = r
_fila(D, r, "Saldo inicial de caja", lambda m: f"=Supuestos!$C$4" if m == 0 else f"={RC[m - 1]}{r + 1}", total=False)
_dp(D, f"O{r}", f"=C{r}", fmt=NUM, bold=True)
r += 1
R_FIN_C = r
_fila(D, r, "SALDO FINAL DE CAJA", lambda m: f"={RC[m]}{R_INI}+{RC[m]}{R_NET}", "total", total=False)
_dp(D, f"O{r}", f"=N{r}", fmt=NUM, bold=True)
r += 2
_dp(D, f"B{r}", "CONCILIACIÓN CON EL MÉTODO INDIRECTO (hoja Resumen)", "FFFFFF", bold=True, fill=_DHDR)
for col in range(3, 16):
    D.cell(row=r, column=col).fill = _DHDR
r += 1
_fila(D, r, "Saldo final — método indirecto (Resumen fila 42)", lambda m: "=" + _R(42, m), total=False)
r += 1
R_DIFI = r
_fila(D, r, "Diferencia directo − indirecto (debe ser 0)", lambda m: f"=ROUND({RC[m]}{R_FIN_C}-{RC[m]}{r - 1},0)", total=False)
r += 1
_fila(D, r, "Saldo final según FinPlan (método directo de la app)", lambda m: round(float(DIR_END[m] or 0), 2) if DIR_END else 0, total=False)
r += 1
R_DIFF = r
_fila(D, r, "Diferencia directo Excel − FinPlan (debe ser 0)", lambda m: f"=ROUND({RC[m]}{R_FIN_C}-{RC[m]}{r - 1},0)" if DIR_END else 0, total=False)
r += 2
_dp(D, f"B{r}", "Puente: por qué el directo y el indirecto dan lo mismo", "16234D", bold=True)
r += 1
for t in ("• Cobro a clientes = venta + IVA + depósitos recibidos − aplicados ± crédito de agencias − retenciones = Revenue + (Δ depósitos, Δ A/R) + parte del Δ IVA del indirecto.",
          "• Pagos de planilla, proveedores y fees = gasto del P&L − Δ cuentas por pagar − provisiones de aguinaldo y vacaciones (que salen cuando se pagan).",
          "• IVA de ventas − IVA de compras − retención − remesa = Δ IVA del indirecto. Servicio cobrado − pagado = Δ servicio por pagar.",
          "• Capex, renta, seguro, aportes y ajustes son las mismas líneas del indirecto."):
    _dp(D, f"B{r}", t, "595959", size=9)
    r += 1
put(K, "B64", "Cash Flow Directo: Σ |directo − indirecto| (12 meses) — debe ser 0", bold=True)
put(K, "C64", f"=SUMPRODUCT(ABS('Cash Flow Directo'!C{R_DIFI}:N{R_DIFI}))", fmt=NUM, bold=True, fill=YEL)
if DIR_END:
    put(K, "B65", "Cash Flow Directo: Σ |Excel − FinPlan (método directo de la app)| — debe ser 0", bold=True)
    put(K, "C65", f"=SUMPRODUCT(ABS('Cash Flow Directo'!C{R_DIFF}:N{R_DIFF}))", fmt=NUM, bold=True, fill=YEL)
DIRECTO_TABS = ["Cash Flow Directo", "Directo · Cobros", "Directo · Planilla", "Directo · Proveedores", "Directo · Impuestos"]

# ═════════════ Puente utilidad → caja (owner 14-dic-2026) ═════════════
BR = _hoja("Puente utilidad → caja", f"Puente {SC['year']}: de la utilidad neta del P&L a la variación de caja",
           "Utilidad neta + lo que no es caja = EBITDA; ± cambios de balance; − capex; ± otros = variación de caja. Concilia con el indirecto (Resumen) y con el directo.")
_PLc = lambda c: (lambda m: "=" + PLREF(c, 12 + m))
r = 6
_fila(BR, r - 1, "A. DE LA UTILIDAD NETA AL EBITDA (lo que no es caja se suma de vuelta) — hoja P&L", None, "sec")
b0 = r
_fila(BR, r, "Utilidad neta (Net Profit)", _PLc("NET_PROFIT")); r += 1
_fila(BR, r, "(+) Impuesto de renta devengado (se paga cuando se liquida)", _PLc("INCOME_TAXES")); r += 1
_fila(BR, r, "(+) Depreciación y gastos financieros (EBITDA after capital − EBT)",
      lambda m: f"={PLREF('EBITDA_AFTER_CAPITAL', 12 + m)}-{PLREF('EBT', 12 + m)}"); r += 1
_fila(BR, r, "(+) Reserva de capital 4% (sale de caja como capex, abajo)",
      lambda m: f"={PLREF('EBITDA_BEFORE_CAPITAL', 12 + m)}-{PLREF('EBITDA_AFTER_CAPITAL', 12 + m)}"); r += 1
B_EB = r
_fila(BR, r, "→ EBITDA antes de capital (Net Operating Income)", lambda m: f"=SUM({RC[m]}{b0}:{RC[m]}{r - 1})", "sub"); r += 1
_fila(BR, r, "   Control: vs Resumen fila 11 (debe ser 0)", lambda m: f"=ROUND({RC[m]}{B_EB}-{_R(11, m)},0)", "memo"); r += 2
_fila(BR, r - 1, "B. CAMBIOS DE BALANCE (capital de trabajo) — hoja Resumen", None, "sec")
w0 = r
for rr_ in range(21, 29):
    _fila(BR, r, "", lambda m, rr_=rr_: "=" + _R(rr_, m))
    _dp(BR, f"B{r}", f"=Resumen!B{rr_}", BLACK)
    r += 1
B_WC = r
_fila(BR, r, "→ Subtotal cambios de balance", lambda m: f"=SUM({RC[m]}{w0}:{RC[m]}{r - 1})", "sub"); r += 2
_fila(BR, r - 1, "C. INVERSIÓN Y OTROS MOVIMIENTOS", None, "sec")
B_CX = r
_fila(BR, r, "(−) Capex (ver 'Capex y financiamiento')", lambda m: "=-" + _R(18, m)); r += 1
o0 = r
for rr_ in range(32, 38):
    _fila(BR, r, "", lambda m, rr_=rr_: "=" + _R(rr_, m))
    _dp(BR, f"B{r}", f"=Resumen!B{rr_}", BLACK)
    r += 1
B_NET = r
_fila(BR, r, "▶ VARIACIÓN DE CAJA DEL MES",
      lambda m: f"={RC[m]}{B_EB}+{RC[m]}{B_WC}+{RC[m]}{B_CX}+SUM({RC[m]}{o0}:{RC[m]}{r - 1})", "total"); r += 2
_fila(BR, r - 1, "D. CONCILIACIÓN", None, "sec")
_fila(BR, r, "Variación de caja — método indirecto (Resumen fila 40)", lambda m: "=" + _R(40, m)); r += 1
_fila(BR, r, "Variación de caja — método directo ('Cash Flow Directo')", lambda m: f"='Cash Flow Directo'!{RC[m]}{R_NET}"); r += 1
B_D1 = r
_fila(BR, r, "Diferencia puente − indirecto (debe ser 0)", lambda m: f"=ROUND({RC[m]}{B_NET}-{RC[m]}{r - 2},0)"); r += 1
B_D2 = r
_fila(BR, r, "Diferencia puente − directo (debe ser 0)", lambda m: f"=ROUND({RC[m]}{B_NET}-{RC[m]}{r - 2},0)")

# ═════════════ Capex y financiamiento ═════════════
CX = _hoja("Capex y financiamiento", f"Capex, financiamiento y otros movimientos {SC['year']}",
           "Capex por tipo (Resumen 14–17, que salen de Supuestos y de la reserva de capital del P&L), aportes/distribuciones y ajustes (Supuestos filas 43–50).")
r = 6
_fila(CX, r - 1, "A. CAPEX", None, "sec")
c0 = r
for rr_ in range(14, 18):
    _fila(CX, r, "", lambda m, rr_=rr_: "=" + _R(rr_, m))
    _dp(CX, f"B{r}", f"=Resumen!B{rr_}", BLACK)
    r += 1
C_TOT = r
_fila(CX, r, "→ Total capex", lambda m: f"=SUM({RC[m]}{c0}:{RC[m]}{r - 1})", "sub"); r += 1
_fila(CX, r, "   Referencia: reserva de capital en el P&L (Total Capital Expense)",
      lambda m: f"={PLREF('EBITDA_BEFORE_CAPITAL', 12 + m)}-{PLREF('EBITDA_AFTER_CAPITAL', 12 + m)}", "memo"); r += 2
_fila(CX, r - 1, "B. FINANCIAMIENTO Y OTROS MOVIMIENTOS (Supuestos filas 43–50; se editan ahí)", None, "sec")
f0 = r
for rr_ in range(32, 38):
    _fila(CX, r, "", lambda m, rr_=rr_: "=" + _R(rr_, m))
    _dp(CX, f"B{r}", f"=Resumen!B{rr_}", BLACK)
    r += 1
C_OTH = r
_fila(CX, r, "→ Subtotal financiamiento y otros", lambda m: f"=SUM({RC[m]}{f0}:{RC[m]}{r - 1})", "sub"); r += 1
_fila(CX, r, "▶ TOTAL INVERSIÓN, FINANCIAMIENTO Y OTROS (efecto en caja)", lambda m: f"=-{RC[m]}{C_TOT}+{RC[m]}{C_OTH}", "total"); r += 2
_fila(CX, r - 1, "C. POSICIÓN DE CAJA", None, "sec")
_fila(CX, r, "Saldo inicial de caja", lambda m: "=" + _R(41, m), total=False)
_dp(CX, f"O{r}", f"=C{r}", fmt=NUM, bold=True); r += 1
_fila(CX, r, "Saldo final de caja", lambda m: "=" + _R(42, m), "total", total=False)
_dp(CX, f"O{r}", f"=N{r}", fmt=NUM, bold=True)

put(K, "B66", "Puente utilidad → caja: Σ |puente − indirecto| + Σ |puente − directo| — debe ser 0", bold=True)
put(K, "C66", f"=SUMPRODUCT(ABS('Puente utilidad → caja'!C{B_D1}:N{B_D1}))+SUMPRODUCT(ABS('Puente utilidad → caja'!C{B_D2}:N{B_D2}))", fmt=NUM, bold=True, fill=YEL)
DIRECTO_TABS += ["Capex y financiamiento", "Puente utilidad → caja"]
