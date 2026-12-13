# Pestañas de cálculo por área — mismas que en la app (Cash Flow Budget → pestañas).
# Se ejecuta dentro de build.py / build28.py (exec), así que usa sus nombres:
# wb, put, cols, RC, PLR, MES, constantes de Supuestos (GF, IVA, APS, PNX, FNX, ...).
# Columnas: A = concepto · B = dic del año anterior · C..N = 12 meses · O = total.
# Todo es fórmula enlazada a 'Ventana' / 'P&L' / 'Resumen' salvo el detalle de
# planilla y honorarios (azul, viene de FinPlan).
from openpyxl.styles import Alignment as _Al

GOLD = "B8860B"
SEC = PatternFill("solid", fgColor="FFF4D6")
RES = PatternFill("solid", fgColor="F2EDE1")
TABS_ORDER = []
YC = [cols[12 + m] for m in range(12)]   # columnas del año en Ventana / P&L
PC = cols[11]                            # dic del año anterior


def Vr(row, j):
    """Celda de Ventana: j = -1 (dic anterior) … 11."""
    return f"Ventana!{cols[12 + j]}{row}"


def Pr(row, j):
    return f"'P&L'!{cols[12 + j]}{row}"


def nueva(nombre, titulo, sub):
    ws = wb.create_sheet(nombre)
    TABS_ORDER.append(nombre)
    title(ws, titulo, sub)
    put(ws, "A4", "Item", bold=True, fill=SUB)
    put(ws, "B4", f"='P&L'!{PC}5&\"-\"&RIGHT('P&L'!{PC}4,2)", bold=True, fill=SUB)
    for m in range(12):
        put(ws, f"{L(3 + m)}4", f"='P&L'!{YC[m]}5&\"-\"&RIGHT('P&L'!{YC[m]}4,2)", bold=True, fill=G27)
    put(ws, "O4", "Full year", bold=True, fill=SUB)
    ws.column_dimensions["A"].width = 64
    for c in range(2, 16):
        ws.column_dimensions[L(c)].width = 12
    ws.freeze_panes = "B5"
    ws._r = 6
    ws._blk = 0
    return ws


def bloque(ws, titulo, formula, filas, total=None, chequeo=None):
    """filas: (etiqueta, fn(j)->fórmula|valor|None, opciones). opciones: prev (llena
    dic anterior), memo (no suma en total), fmt, color. total: fn(j) del resultado.
    chequeo: fn(m) celda de Resumen/FinPlan contra la que se compara el resultado."""
    r = ws._r
    ws._blk += 1
    letra = chr(64 + ws._blk)
    put(ws, f"A{r}", f"{letra}. {titulo.upper()}", GOLD, bold=True, fill=SEC)
    for c in range(2, 16):
        ws.cell(row=r, column=c).fill = SEC
    r += 1
    put(ws, f"A{r}", "= " + formula, "595959", size=9)
    ws[f"A{r}"].data_type = "s"
    ws[f"A{r}"].alignment = _Al(wrap_text=True, vertical="top")
    ws.merge_cells(f"A{r}:O{r}")
    ws.row_dimensions[r].height = max(15, 13 * (1 + len(formula) // 150))
    r += 1
    for et, fn, *op in filas:
        o = op[0] if op else {}
        put(ws, f"A{r}", et, color=o.get("lc", BLACK))
        fmt = o.get("fmt", NUM)
        if o.get("prev"):
            put(ws, f"B{r}", fn(-1), o.get("color", GREEN), fmt)
        for m in range(12):
            v = fn(m)
            if v is None:
                continue
            put(ws, f"{L(3 + m)}{r}", v, o.get("color", GREEN if isinstance(v, str) and "!" in v else (BLUE if not isinstance(v, str) else BLACK)), fmt)
        if not o.get("memo") and fmt == NUM:
            put(ws, f"O{r}", f"=SUM(C{r}:N{r})", fmt=NUM, bold=True)
        r += 1
    if total:
        put(ws, f"A{r}", "= Result", bold=True, fill=RES)
        ws[f"A{r}"].data_type = "s"
        for c in range(2, 16):
            ws.cell(row=r, column=c).fill = RES
        for m in range(12):
            put(ws, f"{L(3 + m)}{r}", total(m, r), fmt=NUM, bold=True, fill=RES)
        put(ws, f"O{r}", f"=SUM(C{r}:N{r})", fmt=NUM, bold=True, fill=RES)
        res_row = r
        r += 1
        if chequeo:
            put(ws, f"A{r}", "Difference vs " + chequeo[0], "595959", size=9)
            for m in range(12):
                put(ws, f"{L(3 + m)}{r}", f'=IF(ROUND({L(3 + m)}{res_row}-{chequeo[1](m)},0)=0,"✓","✗ "&TEXT({L(3 + m)}{res_row}-{chequeo[1](m)},"#,##0"))', "2E7D32", size=9)
            r += 1
    ws._r = r + 1
    return r


RS = lambda row: (lambda m: f"Resumen!{RC[m]}{row}")
LINK = lambda row: ("the Summary (Resumen) row", RS(row))

# ───────────────────────── 1. Ingresos y cobros ─────────────────────────
ws = nueva("Revenue & collections", "Revenue & collections — deposits and agencies",
           "How cash comes in: advance deposits for stays (timing matrix), deposits applied when guests stay, and agency credit.")
bloque(ws, "Deposits Received (advance deposits collected)",
       "Gross factor × Σ (revenue of the next 4 months × matrix % collected 4, 3, 2 and 1 months before) − retention + prior month retention released + same-month deposit. Matrix and factor in 'Supuestos' (inputs).",
       [("Revenue of the month (P&L)", lambda j: f"={Pr(6, j)}", {"memo": True}),
        ("+ Advance deposits for stays in the next 4 months (gross)", lambda j: f"={Vr(11, j)}"),
        ("− Retention of the month", lambda j: f"=-{Vr(12, j)}"),
        ("+ Prior month retention released", lambda j: f"={Vr(13, j)}"),
        ("+ Same-month deposit", lambda j: f"={Vr(14, j)}")],
       total=lambda m, r: f"=SUM({L(3 + m)}{r - 4}:{L(3 + m)}{r - 1})", chequeo=LINK(21))
bloque(ws, "Deposits Applied (deposits used when guests stay)",
       "Revenue of the month × % collected in advance (sum of the 4 advance columns of the matrix) × gross factor + same-month deposit. Released from the deposit liability (negative).",
       [("Revenue of the month", lambda j: f"={Vr(7, j)}", {"memo": True}),
        ("% of revenue collected in advance", lambda j: f"={Vr(16, j)}", {"memo": True, "fmt": PCT}),
        ("Deposit gross factor", lambda j: f"={GF}", {"memo": True, "fmt": NUM2}),
        ("− Deposit applied (revenue × % × factor)", lambda j: f"=-{Vr(7, j)}*{Vr(16, j)}*{GF}"),
        ("− Same-month deposit", lambda j: f"=-{Vr(14, j)}")],
       total=lambda m, r: f"={L(3 + m)}{r - 2}+{L(3 + m)}{r - 1}", chequeo=LINK(22))
bloque(ws, "Accounts Receivable (agency credit)",
       "Collection of prior month credit − new credit of the month (revenue × matrix % collected the following month; agencies at 8 days).",
       [("Agency credit of the month (balance)", lambda j: f"={Vr(19, j)}", {"memo": True, "prev": True}),
        ("+ Collection of prior month credit", lambda j: f"={Vr(20, j)}"),
        ("− New credit to collect", lambda j: f"=-{Vr(19, j)}")],
       total=lambda m, r: f"={L(3 + m)}{r - 2}+{L(3 + m)}{r - 1}", chequeo=LINK(24))

# ───────────────────────── 2. Proveedores y planilla ─────────────────────────
ws = nueva("Suppliers & payroll", "Suppliers, payroll and fees — accounts payable",
           "The whole P&L cost base is paid: suppliers 60% in the month / 40% the next; payroll invoice and fees 100% the following month.")
bloque(ws, "Accounts Payable (Δ of what is left unpaid)",
       "Payable balance = 40% of suppliers (base − payroll − fees) + payroll invoice excluding aguinaldo + fees of the month. Movement = month balance − prior month balance.",
       [("Cost base (opex + overhead + non-allocated)", lambda j: f"={Vr(8, j)}", {"memo": True}),
        ("   of which: payroll (invoice + aguinaldo accrual)", lambda j: f"={Vr(46, j)}", {"memo": True}),
        ("   of which: fees (management + payroll processing)", lambda j: f"={Vr(52, j)}", {"memo": True}),
        ("   other suppliers", lambda j: f"={Vr(8, j)}-{Vr(46, j)}-{Vr(52, j)}", {"memo": True}),
        ("Suppliers payable next month (40%)", lambda j: f"={Vr(23, j)}", {"memo": True, "prev": True}),
        ("Payroll invoice payable next month", lambda j: f"={Vr(47, j)}", {"memo": True, "prev": True}),
        ("Fees payable next month", lambda j: f"={Vr(53, j)}", {"memo": True, "prev": True}),
        ("+ Total balance of the month", lambda j: f"={Vr(23, j)}+{Vr(47, j)}+{Vr(53, j)}"),
        ("− Prior month balance (paid this month)", lambda j: f"=-({Vr(23, j - 1)}+{Vr(47, j - 1)}+{Vr(53, j - 1)})")],
       total=lambda m, r: f"={L(3 + m)}{r - 2}+{L(3 + m)}{r - 1}", chequeo=LINK(23))
bloque(ws, "Cash paid out (memo)",
       "Cash out = P&L expenses − Δ accounts payable. The aguinaldo accrual is not paid monthly (it goes through Provisions and is paid in December).",
       [("Prior month payroll invoice paid (excl. aguinaldo)", lambda j: f"=Resumen!{RC[j]}53"),
        ("Aguinaldo accrual (no cash; paid in December)", lambda j: f"=Resumen!{RC[j]}54"),
        ("Prior month fees paid (management + payroll processing)", lambda j: f"=Resumen!{RC[j]}55"),
        ("Other suppliers paid (60% of month + 40% of prior)", lambda j: f"=Resumen!{RC[j]}56")],
       total=lambda m, r: f"=SUM({L(3 + m)}{r - 4}:{L(3 + m)}{r - 1})",
       chequeo=("expenses − Δ payables", lambda m: f"(-Resumen!{RC[m]}10-Resumen!{RC[m]}23)"))

# ───────────────────────── 3. Factura de planilla ─────────────────────────
NOMB = {"c6000_sw": "6000 Base salary", "c6001_overtime": "6001 Overtime", "c6002_day_off": "6002 Day off worked",
        "c6003_working_holiday": "6003 Holidays worked", "c6004_disabilities": "6004 Sick leave",
        "c6010_commissions": "6010 Commissions (part of salary)", "c6024_vacations_taken": "6024 Vacations taken",
        "c6027_incentive_bonus": "6027 Incentive bonus", "c6020_ccss": "6020 CCSS — social security",
        "c6022_occ_hazard": "6022 Work-risk policy (INS)", "c6023_vacation_prov": "6023 Vacation provision",
        "c6026_severance": "6026 Notice and severance (when given)", "c6025_cafeteria": "6025 Cafeteria",
        "c6028_housing": "6028 Housing", "c6029_transport": "6029 Transport", "c6030_other": "6030 Other benefits",
        "c6031_contract_labour": "6031 Contract labour", "c6021_aguinaldo": "6021 Aguinaldo accrual"}
BASE = ["c6000_sw", "c6001_overtime", "c6002_day_off", "c6003_working_holiday", "c6004_disabilities", "c6010_commissions", "c6024_vacations_taken", "c6027_incentive_bonus"]
CARG = ["c6020_ccss", "c6022_occ_hazard", "c6023_vacation_prov", "c6026_severance"]
OTRO = ["c6025_cafeteria", "c6028_housing", "c6029_transport", "c6030_other"]
ws = nueva("Payroll invoice", "Payroll provider invoice — breakdown by concept",
           "Owner 12/13-Dec-2026: the monthly invoice carries only what is paid that month and is paid 100% the following month. Aguinaldo and vacations are accrued at the hotel and billed when given. Amounts from FinPlan (blue).")
grp = {}
for key, tit, ks, txt in (("A", "Salary base (subject to CCSS and aguinaldo)", BASE, "Everything the employee earns that is the base for social security and aguinaldo; billed in the monthly invoice."),
                          ("B", "Charges on the base", CARG, "Social security (CCSS), work-risk policy, vacations and severance when given: billed by the provider in the invoice."),
                          ("C", "Other benefits", OTRO, "Non-salary benefits.")):
    ks = [k for k in ks if any(abs(v) > 0.005 for v in PLAN.get(k, [0]))]
    if not ks:
        continue
    rr = bloque(ws, tit, txt, [(NOMB[k], (lambda k: lambda j: PLAN[k][j])(k), {"color": BLUE}) for k in ks],
                total=(lambda n: lambda m, r: f"=SUM({L(3 + m)}{r - n}:{L(3 + m)}{r - 1})")(len(ks)))
    grp[key] = rr - 1
if any(abs(v) > 0.005 for v in PLAN.get("c6031_contract_labour", [0])):
    rr = bloque(ws, "Contract labour (contractors)",
                "Already the amount the contractor bills: no social security, aguinaldo, vacation or severance. IVA is added and goes to IVA input credit.",
                [("6031 Amount billed by the contractor", lambda j: PLAN["c6031_contract_labour"][j], {"color": BLUE}),
                 ("+ IVA (memo)", lambda j: f"={IVA}*{L(3 + j)}{ws._r + 2}", {"memo": True})],
                total=lambda m, r: f"={L(3 + m)}{r - 2}")
    grp["CL"] = rr - 1
suma_fact = lambda m: "+".join(f"{L(3 + m)}{v}" for v in grp.values()) or "0"
r0 = ws._r
bloque(ws, "Total payroll of the month",
       "Monthly invoice (base + charges + other + contract labour, before IVA) + aguinaldo accrual (6021) = P&L payroll. Aguinaldo is NOT on the monthly invoice: it is paid in December (Aguinaldo tab).",
       [("Provider monthly invoice (excl. aguinaldo)", lambda j: f"={suma_fact(j)}"),
        ("+ Aguinaldo accrual (hotel expense, not on the invoice)", lambda j: PLAN["c6021_aguinaldo"][j], {"color": BLUE}),
        ("13% IVA on the invoice (memo, IVA input credit)", lambda j: f"={IVA}*{L(3 + j)}{r0 + 2}", {"memo": True})],
       total=lambda m, r: f"={L(3 + m)}{r - 3}+{L(3 + m)}{r - 2}",
       chequeo=("P&L payroll ('P&L' row 13)", lambda m: Pr(13, m)))
# (vacaciones: ya están dentro del salario de la factura del P&L; la factura mensual
#  las excluye y se pagan al disfrutarse — ver 'Aguinaldo & service')
bloque(ws, "Payment to the payroll provider (cash out)",
       "Pays the prior month invoice (excl. aguinaldo) + the December aguinaldo invoice (12 months: prior December → November).",
       [("Invoice unpaid at month-end", lambda j: f"={Vr(47, j)}", {"memo": True, "prev": True}),
        ("Payment of prior month invoice", lambda j: f"=Resumen!{RC[j]}53"),
        ("+ Aguinaldo invoice (12 months)", lambda j: f"={Vr(50, j)}"),
        ("+ Vacations taken, billed when given (May–Oct)", lambda j: f"={Vr(56, j)}")],
       total=lambda m, r: f"={L(3 + m)}{r - 3}+{L(3 + m)}{r - 2}+{L(3 + m)}{r - 1}")

# ───────────────────────── 4. Management fees ─────────────────────────
ws = nueva("Management fees", "Management fees and payroll processing",
           "Owner 13-Dec-2026: fee = greater of 3% of revenue and 5,000 — no incentive fee, Costa Rican company (no withholding), carries IVA. Payroll processing = account 7465. Both paid 100% the following month (the month must close to know the amount).")
r0 = ws._r
bloque(ws, "Management fee of the month",
       "Fee = the greater of % × total revenue of the month and the monthly minimum. If the month has no revenue (October, closed) or the % falls short, the minimum is charged.",
       [("Total revenue of the month", lambda j: f"={Pr(6, j)}", {"memo": True}),
        ("% of revenue (contract)", lambda j: HON["pct"][j], {"memo": True, "fmt": PCT, "color": BLUE}),
        ("× % of revenue", lambda j: f"={L(3 + j)}{r0 + 2}*{L(3 + j)}{r0 + 3}", {"memo": True}),
        ("Monthly minimum", lambda j: HON["minimo"][j], {"memo": True, "color": BLUE}),
        ("Minimum top-up (when % is lower)", lambda j: f"=MAX(0,{L(3 + j)}{r0 + 5}-{L(3 + j)}{r0 + 4})")],
       total=lambda m, r: f"={L(3 + m)}{r - 3}+{L(3 + m)}{r - 1}",
       chequeo=("FinPlan fee", lambda m: str(HON["fee"][m])))
fee_row = ws._r - 3
r1 = ws._r
bloque(ws, "Payroll processing (payroll provider fee)",
       "Account 7465 in Administration: what the payroll company charges to process payroll. Invoiced at month close.",
       [("7465 Payroll processing", lambda j: HON["proc"][j], {"color": BLUE})],
       total=lambda m, r: f"={L(3 + m)}{r - 1}")
proc_row = ws._r - 2
bloque(ws, "Fee payment (cash out)",
       "Management fee + payroll processing are paid 100% the following month. The prior December fee is paid in January. 13% IVA goes to IVA input credit.",
       [("Fees of the month (management + payroll processing)", lambda j: f"={L(3 + j)}{fee_row}+{L(3 + j)}{proc_row}", {"memo": True}),
        ("Unpaid at month-end", lambda j: f"={Vr(53, j)}", {"memo": True, "prev": True}),
        ("Payment of prior month fees", lambda j: f"=Resumen!{RC[j]}55"),
        ("13% IVA on the fees (memo)", lambda j: f"={IVA}*({L(3 + j)}{fee_row}+{L(3 + j)}{proc_row})", {"memo": True})],
       total=lambda m, r: f"={L(3 + m)}{r - 2}",
       chequeo=("prior month fees ('P&L' row 29)", lambda m: f"{cols[11 + m]}29".join(["'P&L'!", ""])))

# ───────────────────────── 5. IVA y renta ─────────────────────────
ws = nueva("IVA & income tax", "IVA (VAT) and income tax",
           "IVA output (13% × revenue) − IVA input (13% × cost base) − card IVA withholding; the balance is remitted the following month and any credit is carried forward.")
bloque(ws, "Tax credits/debits (IVA)",
       "Cash effect = obligation of the month − IVA remitted for the prior month. Obligation = output IVA − input IVA − card IVA withholding (5% × 45% of collections).",
       [("Output IVA (13% × revenue)", lambda j: f"={Vr(28, j)}", {"memo": True}),
        ("Input IVA (13% × cost base)", lambda j: f"={Vr(29, j)}", {"memo": True}),
        ("Operating collections of the month", lambda j: f"={Vr(31, j)}", {"memo": True}),
        ("Collected by card", lambda j: f"={Vr(32, j)}", {"memo": True}),
        ("Card IVA withholding", lambda j: f"={Vr(33, j)}", {"memo": True}),
        ("+ IVA obligation of the month", lambda j: f"={Vr(34, j)}"),
        ("Credit carried forward (memo)", lambda j: f"={Vr(37, j)}", {"memo": True, "prev": True}),
        ("IVA to remit (paid next month)", lambda j: f"={Vr(36, j)}", {"memo": True, "prev": True}),
        ("− IVA remitted for prior month", lambda j: f"=-{Vr(36, j - 1)}")],
       total=lambda m, r: f"={L(3 + m)}{r - 4}+{L(3 + m)}{r - 1}", chequeo=LINK(25))
bloque(ws, "Card income-tax withholding",
       "Income-tax withholding % × card collections (currently 0%).",
       [("− Income-tax withholding", lambda j: f"={Vr(40, j)}")],
       total=lambda m, r: f"={L(3 + m)}{r - 1}", chequeo=LINK(27))
bloque(ws, "Income tax (annual settlement)",
       "Amount and payment month in 'Supuestos' (owner: 0 for now).",
       [("− Income tax paid", lambda j: f"=Resumen!{RC[j]}32")],
       total=lambda m, r: f"={L(3 + m)}{r - 1}", chequeo=LINK(32))

# ───────────────────────── 6. Aguinaldo y servicio ─────────────────────────
ws = nueva("Aguinaldo & service", "Aguinaldo, vacation provision and 10% service charge",
           "Aguinaldo: monthly accrual from payroll; in December the period prior December → November is paid (Costa Rica law). Service: 10% of F&B consumption, paid to employees the following month.")
r0 = ws._r
bloque(ws, "Provisions (aguinaldo)",
       "+ Accrual of the month (expense, no cash out) − December payment of the 12 months (prior December + Jan–Nov). This year's December accrual is paid next year.",
       [("+ Accrual of the month", lambda j: f"={Vr(49, j)}", {"prev": True}),
        ("− Aguinaldo payment (12 months)", lambda j: f"=-{Vr(50, j)}"),
        ("Aguinaldo payable balance (cumulative)", lambda j: (f"={Vr(49, -1)}" if j == -1 else f"={'B' if j == 0 else L(2 + j)}{r0 + 4}+{L(3 + j)}{r0 + 2}+{L(3 + j)}{r0 + 3}"), {"memo": True, "prev": True, "color": BLACK})],
       total=lambda m, r: f"={L(3 + m)}{r - 3}+{L(3 + m)}{r - 2}")
agu_res = ws._r - 2
r0 = ws._r
bloque(ws, "Provisions (vacations) — balance only, no P&L effect",
       "Owner 14-Dec-2026: each month accrues 1 day per person of total salary (contributory salary ÷ 30); it is already inside salary, so the P&L does not change. It is not on the monthly invoice and is paid when vacations are taken (May–October weights in 'Supuestos' column L).",
       [("Value of 1 day of the whole payroll ('P&L' row 30)", lambda j: f"={Pr(30, j)}", {"memo": True}),
        ("+ Accrual of the month (× days in Supuestos)", lambda j: f"={Vr(55, j)}", {"prev": True}),
        ("− Vacations taken, paid", lambda j: f"=-{Vr(56, j)}"),
        ("Vacation provision balance (cumulative)", lambda j: f"={Vr(57, j)}", {"memo": True, "prev": True, "color": BLACK})],
       total=lambda m, r: f"={L(3 + m)}{r - 3}+{L(3 + m)}{r - 2}")
vac_res = ws._r - 2
bloque(ws, "Provisions (total)",
       "Aguinaldo + vacations = Summary row 'Provisions'.",
       [("Aguinaldo", lambda j: f"={L(3 + j)}{agu_res}"),
        ("Vacations", lambda j: f"={L(3 + j)}{vac_res}")],
       total=lambda m, r: f"={L(3 + m)}{r - 2}+{L(3 + m)}{r - 1}", chequeo=LINK(26))
bloque(ws, "10% service charge payable",
       "10% × F&B revenue (food + beverage + misc) collected with the sale − the prior month amount, paid to employees.",
       [("F&B revenue (food + beverage + misc)", lambda j: f"={Vr(9, j)}", {"memo": True}),
        ("+ Service collected", lambda j: f"={Vr(42, j)}", {"prev": True}),
        ("− Service paid to employees (prior month)", lambda j: f"=-{Vr(43, j)}")],
       total=lambda m, r: f"={L(3 + m)}{r - 2}+{L(3 + m)}{r - 1}", chequeo=LINK(28))

# ───────────────────────── 7. Capex ─────────────────────────
ws = nueva("Capex", "Projects / Capex",
           "Owner 13-Dec-2026: only the 4% (P&L capital reserve) for now. Additional projects are entered in 'Supuestos'.")
bloque(ws, "Subtotal #2 Projects",
       "Approved + new + small capex (manual or % of revenue in 'Supuestos') + Large Improvement 4% (P&L capital reserve).",
       [("Capex previously approved", lambda j: f"=Resumen!{RC[j]}14"),
        ("Capex new", lambda j: f"=Resumen!{RC[j]}15"),
        ("Small projects", lambda j: f"=Resumen!{RC[j]}16"),
        ("Large Improvement Budget 4% (capital reserve)", lambda j: f"=Resumen!{RC[j]}17")],
       total=lambda m, r: f"=SUM({L(3 + m)}{r - 4}:{L(3 + m)}{r - 1})", chequeo=LINK(18))

# ───────────────────────── 8. Otros (seguro) ─────────────────────────
ws = nueva("Other (insurance)", "Other movements — prepaid insurance and manual items",
           "The P&L expenses insurance monthly; cash pays it in advance every N months (semiannual). Contributions, FX and adjustments = 0 (owner).")
bloque(ws, "Other (prepaid insurance)",
       "+ Monthly P&L expense (no cash) − advance payment of the next N months in the payment month (Supuestos: every 6 months from January).",
       [("Insurance expense of the month (P&L)", lambda j: f"={Pr(PLR['Property insurance'], j)}"),
        ("− Insurance paid in advance", lambda j: f"=Resumen!{RC[j]}34-{Pr(PLR['Property insurance'], j)}")],
       total=lambda m, r: f"={L(3 + m)}{r - 2}+{L(3 + m)}{r - 1}", chequeo=LINK(34))
bloque(ws, "Contributions, FX and adjustments",
       "Manual in 'Supuestos' (currently 0).",
       [("Contributions / (Distributions)", lambda j: f"=Resumen!{RC[j]}33"),
        ("Exchange rate variations", lambda j: f"=Resumen!{RC[j]}35"),
        ("House Ledger", lambda j: f"=Resumen!{RC[j]}36"),
        ("Manual adjustment", lambda j: f"=Resumen!{RC[j]}37")],
       total=lambda m, r: f"=SUM({L(3 + m)}{r - 4}:{L(3 + m)}{r - 1})")

# ───────────────────────── 9. Resultado ─────────────────────────
ws = nueva("Result", "Result — from operations to ending cash",
           "Net change = Operating (revenue − expenses) − Projects + Balance sheet changes + Other. Ending cash = beginning + net change; compared against FinPlan.")
bloque(ws, "Net change in cash",
       "Subtotal #1 − Subtotal #2 + Subtotal #3 + Subtotal #4.",
       [("Subtotal #1 Net Operating Income", lambda j: f"=Resumen!{RC[j]}11"),
        ("− Subtotal #2 Projects", lambda j: f"=-Resumen!{RC[j]}18"),
        ("+ Subtotal #3 Balance Sheet Changes", lambda j: f"=Resumen!{RC[j]}29"),
        ("+ Subtotal #4 Other", lambda j: f"=Resumen!{RC[j]}38")],
       total=lambda m, r: f"=SUM({L(3 + m)}{r - 4}:{L(3 + m)}{r - 1})", chequeo=LINK(40))
bloque(ws, "Ending cash",
       "Beginning cash + net change. Must equal FinPlan ending cash (Control).",
       [("Beginning cash", lambda j: f"=Resumen!{RC[j]}41", {"memo": True}),
        ("+ Net change", lambda j: f"=Resumen!{RC[j]}40", {"memo": True})],
       total=lambda m, r: f"={L(3 + m)}{r - 2}+{L(3 + m)}{r - 1}",
       chequeo=("FinPlan ending cash", lambda m: f"Resumen!{RC[m]}44"))
