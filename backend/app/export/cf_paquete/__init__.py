"""Paquete completo del Cash Flow para el dueño (owner, 14-dic-2026: «necesito bajar
el paquete completo de Cash Flow para el Dueño, lo bajé y solo tiene 1 tab»).

· Budget 2027 (cualquier versión): el libro auditable — Resumen, Balance Sheet,
  supuestos, Ventana de 36 meses con fórmulas, pestañas de cálculo por área,
  P&L, Real 2026 y Control contra FinPlan (C32 = 0).
· Cualquier otro escenario (forecasts, otros años): libro de valores de FinPlan con
  subtotales y caja en fórmula — Cash Flow (real / forecast), Balance Sheet, P&L,
  provisiones, criterios y control.

Los datos salen de los MISMOS endpoints que usa la pantalla, así el Excel dice lo
mismo que la app."""
import io
import os

_DIR = os.path.dirname(os.path.abspath(__file__))


def _r(x):
    return [round(float(v or 0), 2) for v in (x or [0] * 12)]


def _datos(V: dict, A: dict, N: dict, key: str) -> dict:
    """Nombres que espera libro_budget.py (los de data27.py). V = versión,
    A = año anterior (forecast al que está anclada la caja), N = año siguiente."""
    def l(d, code):
        return _r((d["lines"] or {}).get(code))

    def inp(d, k):
        return _r(((d["cf"].get("calculo") or {}).get("inputs") or {}).get(k))

    def plan(d, k):
        return _r(((d["cf"].get("calculo") or {}).get("planilla") or {}).get(k))

    sc = V["scenario"]
    P = dict(V["cf"]["wc_model"]["params"])
    fp = {r["key"]: _r(r["values"]) for r in V["cf"]["rows"]}
    nop, ins, oth = l(V, "TOTAL_NON_OP"), l(V, "PROPERTY_INSURANCE"), l(V, "OTHER_EXPENSES")
    h = V["cf"]["calculo"]["honorarios"]
    g = dict(
        KEY=key, SC=sc, LABEL=f"{sc['type'].title()} {sc['year']} · {sc['version']}{sc.get('unidad') or ''}",
        CRIT_DE=(V["cf"].get("criterios_de") or {}).get("label") or f"{sc['type'].title()} {sc['version']} {sc['year']}",
        P=P, TM=P["timing_matrix"], FP=fp, OPENING=fp["BEGINNING_CASH"][0],
        AGUI=_r(P.get("aguinaldo_series") or plan(V, "c6021_aguinaldo")),
        AGU26=plan(A, "c6021_aguinaldo"), AGU28=plan(N, "c6021_aguinaldo") if N else [0] * 12,
        FEE27=_r(P.get("fee_series")), FEE26=_r(P.get("fee_prior")), FEE28=_r(P.get("fee_next")),
        VAC27=_r(P.get("vac_series")), VAC26=_r(P.get("vac_prior")), VAC28=_r(P.get("vac_next")),
        VDIAS=float(P.get("vac_dias_mes", 1.0)),
        VUSO=[float(x) for x in (P.get("vac_uso") or [0, 0, 0, 0, 1, 1, 1, 1, 1, 1, 0, 0])],
        PAY26=inp(A, "payroll"), PAY27=inp(V, "payroll"), PAY28=[0] * 12,
        FB26=inp(A, "fb"), FB27=inp(V, "fb"), FB28=inp(N, "fb") if N else [0] * 12,
        PL27=dict(REV_ROOMS=l(V, "REV_ROOMS"), GOP=l(V, "GOP"),
                  RENT_FEES=[round(nop[i] - ins[i] - oth[i], 2) for i in range(12)],
                  INSURANCE=ins, OTHER=oth, EBITDA=l(V, "EBITDA_BEFORE"), CAPRES=l(V, "CAPITAL_RESERVE"),
                  DEPREC=l(V, "DEPRECIATION"), EBT=l(V, "EBT"), TAX=l(V, "INCOME_TAXES"), NET=l(V, "NET_PROFIT")),
        PLAN={k: _r(v) for k, v in V["cf"]["calculo"]["planilla"].items()},
        HON=dict(pct=h["pct_fee"], minimo=h["minimo"], fee=h["fee"], roy=h["roy"], proc=h["proc"]),
        BS=V["bs"], # Seguro: sin el parámetro el motor NO prorratea (fila «Other» manual); antes el libro
        # suponía semestral y el control C32 dejaba de dar 0 (2026-12-21).
        SEGURO_MESES=P.get("seguro_pago_meses"), SEGURO_INICIO=P.get("seguro_mes_inicio") or 1,
        # Renta: lo que paga FinPlan (fila «Impuesto de renta» del cash flow), no un 0 tecleado.
        RENTA_PAGO=round(-sum(fp.get("OTH_RENTA") or [0] * 12), 2),
        RENTA_MES=next((m + 1 for m, x in enumerate(fp.get("OTH_RENTA") or []) if abs(x) > 0.004), int(P.get("renta_mes_pago") or 3)),
        NOVCF_NET=_r(next(r["values"] for r in A["cf"]["rows"] if r["key"] == "NET_CHANGE")),
        # owner 2026-12-21: el ancla ya no es fija («November CF», real ene–oct). Se lee del escenario
        # anclado: versión y último mes real (December CF = real ene–nov + forecast dic).
        ANC_V=(A.get("scenario") or {}).get("version") or "November CF",
        ANC_THR=int((A.get("scenario") or {}).get("actuals_through") or 10),
        PLMETA=V["plmeta"], LINES26=A["lines"], LINES27=V["lines"], LINES28=(N or {}).get("lines") or {},
        CF26={r["key"]: r["values"] for r in A["cf"]["rows"]},
        DIR_END=next((r["values"] for r in ((V.get("dir") or {}).get("resumen") or []) if (r.get("label") or "").strip().upper().startswith("SALDO FINAL")), None),
        DIR_NOM=[(r["label"], r["values"]) for r in ((V.get("dir") or {}).get("aux_nomina") or [])
                 if r.get("kind") in ("data", "sub", "total_strong") and any(abs(float(x or 0)) > 0.004 for x in (r.get("values") or []))],
    )
    for pre, d in (("26", A), ("27", V), ("28", N)):
        for nm, code in (("R", "TOTAL_REVENUES"), ("OPX", "TOTAL_OPEXP"), ("OVH", "TOTAL_OVERHEAD"), ("NOP", "TOTAL_NON_OP")):
            g[nm + pre] = l(d, code) if d else [0] * 12
    return g


def libro_budget(V: dict, A: dict, N: dict) -> bytes:
    key = "W" if (V["scenario"].get("version") or "").strip().lower() == "working" else V["scenario"].get("version") or "V"
    ns = _datos(V, A, N, key)
    out = io.BytesIO()
    ns.update(OUT=out, __file__=os.path.join(_DIR, "libro_budget.py"), __name__="cf_paquete_libro")
    code = open(os.path.join(_DIR, "libro_budget.py"), encoding="utf-8").read()
    exec(compile(code, "libro_budget.py", "exec"), ns)
    return out.getvalue()


def libro_valores(V: dict, thr: int) -> bytes:
    """Libro de cualquier escenario que no es el budget del año (forecasts, otros años):
    Cash Flow enlazado al P&L completo, capital de trabajo y otros = dato de FinPlan
    (en los meses reales es la caja del banco), subtotales/caja = fórmula, Balance
    formulado desde el Cash Flow y el P&L, criterios y control."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter as L
    from app.export.cf_paquete.formulas import pl_estado, balance

    cf, lines, bs = V["cf"], V["lines"] or {}, V.get("bs")
    sc = V["scenario"]
    yy = str(sc["year"])[2:]
    P = cf["wc_model"]["params"] if cf.get("wc_model") else {}
    ROWS = {r["key"]: r for r in cf["rows"]}
    F = lambda **k: Font(name="Arial", size=k.pop("size", 10), **k)
    BLUE, GREEN, BLACK = "0000FF", "008000", "000000"
    NUM = '#,##0;(#,##0);"-"'
    PCT = '0.0%;(0.0%);"-"'
    HDR = PatternFill("solid", fgColor="16234D")
    TOT = PatternFill("solid", fgColor="DCE6F1")
    REAL = PatternFill("solid", fgColor="E2EFDA")
    FC = PatternFill("solid", fgColor="FFF2CC")
    YEL = PatternFill("solid", fgColor="FFFF00")
    MES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]
    label = f"{sc['type'].title()} {sc['year']} · {sc['version']}{sc.get('unidad') or ''}"
    crit = (cf.get("criterios_de") or {}).get("label") or label
    wb = Workbook()

    def put(ws, ref, v, color=BLACK, fmt=None, bold=False, fill=None, size=10):
        c = ws[ref]
        c.value = v
        c.font = F(color=color, bold=bold, size=size)
        if fmt:
            c.number_format = fmt
        if fill:
            c.fill = fill
        return c

    def hdr(ws, row, labels):
        for i, t in enumerate(labels):
            c = ws.cell(row=row, column=1 + i, value=t)
            c.font = F(bold=True, color="FFFFFF")
            c.fill = HDR
            c.alignment = Alignment(horizontal="center", wrap_text=True)

    def title(ws, t, sub):
        put(ws, "A1", t, "16234D", bold=True, size=14)
        put(ws, "A2", sub, "595959", size=9)

    R = wb.active
    R.title = "Cash Flow"
    RC = [L(3 + m) for m in range(12)]
    PLN = f"P&L {sc['year']}"
    _, PLR = pl_estado(wb, PLN, f"P&L {sc['year']} — {label}",
                       ("Ene–" + MES[thr - 1].lower() + " real. " if thr else "") + "Formato del P&L de la app. Detalle de FinPlan (azul); "
                       "subtotales = fórmula. Las filas de Operating Performance del Cash Flow salen de aquí.",
                       V["plmeta"], lines, posicion=1)
    title(R, f"Corcovado Wilderness Lodge — Cash Flow {sc['year']} ({label})",
          (f"Ene–{MES[thr - 1].lower()} = REAL (caja del balance contable; 'Ajuste a caja real' cuadra con el banco). " if thr else "")
          + f"Meses proyectados con los criterios de caja de {crit}. Operating Performance = fórmula a la hoja P&L; "
          "capital de trabajo y otros = dato de FinPlan (azul); subtotales y caja = fórmula.")
    hdr(R, 4, ["", "Concepto"] + [f"{m}-{yy}" for m in MES] + [f"Total {sc['year']}"])
    for m in range(12):
        put(R, f"{RC[m]}5", "Real" if m < thr else ("Forecast" if sc["type"] == "FORECAST" else "Budget"),
            bold=True, fill=REAL if m < thr else FC)
    OPL = {"REVENUE": ("TOTAL_REVENUES", 1), "OPEX": ("TOTAL_OPEXP", -1), "OVERHEAD": ("TOTAL_OVERHEAD", -1), "NONALLOC": ("TOTAL_NON_OP", -1)}
    # diferencias de FinPlan entre la fila del cash flow y el P&L (p.ej. non-allocated real de las cuentas 8xxx)
    dif = [round(sum(float(ROWS[k]["values"][m] or 0) - sg * float((lines.get(c) or [0] * 12)[m] or 0)
                     for k, (c, sg) in OPL.items() if k in ROWS), 2) for m in range(12)]
    hay_dif = any(abs(x) > 0.5 for x in dif)
    POS = {}
    plan = [("Operating Performance", ["REVENUE", "OPEX", "OVERHEAD", "NONALLOC"] + (["DIF_PL"] if hay_dif else []) + ["TOTAL_EXPENSES", "NET_OPERATING_INCOME"]),
            ("Projects / CapEx", ["CAPEX_PREV", "CAPEX_NEW", "CAPEX_SMALL", "CAPEX_LARGE", "SUBTOTAL_CAPEX"]),
            ("Balance Sheet / Working Capital", ["WC_DEP_RECV", "WC_DEP_APPL", "WC_AP", "WC_AR", "WC_TAX", "WC_PROV", "WC_RENTTAX", "WC_SERVICE", "SUBTOTAL_WC"]),
            ("Other Cash Movements", ["OTH_RENTA", "OTH_CONTRIB", "OTH_OTHER", "OTH_FX", "OTH_HOUSE", "OTH_ADJUST", "OTH_RECON", "SUBTOTAL_OTH"]),
            ("Cash", ["NET_CHANGE", "BEGINNING_CASH", "ENDING_CASH"])]
    r = 6
    for sec, keys in plan:
        put(R, f"B{r}", sec.upper(), "16234D", bold=True)
        r += 1
        first = r
        for k in keys:
            row = ROWS.get(k)
            if row is None and not k.startswith(("SUBTOTAL", "DIF_", "TOTAL_EXP", "NET_OP")):
                continue
            POS[k] = r
            strong = k.startswith(("TOTAL", "SUBTOTAL", "NET_", "ENDING", "BEGINNING"))
            lab = {"DIF_PL": "Diferencia FinPlan: cash flow vs P&L (meses reales, cuentas 8xxx)",
                   "SUBTOTAL_OTH": "Subtotal #4 Other"}.get(k, row["label"] if row else k)
            put(R, f"B{r}", lab, bold=strong)
            for m in range(12):
                c = RC[m]
                if k in OPL:
                    code, sg = OPL[k]
                    v = f"={'-' if sg < 0 else ''}'{PLN}'!{c}{PLR[code]}"
                elif k == "DIF_PL":
                    v = dif[m]
                elif k == "TOTAL_EXPENSES":
                    v = f"=SUM({c}{POS['OPEX']}:{c}{r - 1})"
                elif k == "NET_OPERATING_INCOME":
                    v = f"={c}{POS['REVENUE']}+{c}{POS['TOTAL_EXPENSES']}"
                elif k.startswith("SUBTOTAL"):
                    v = f"=SUM({c}{first}:{c}{r - 1})"
                elif k == "NET_CHANGE":
                    v = f"={c}{POS['NET_OPERATING_INCOME']}-{c}{POS['SUBTOTAL_CAPEX']}+{c}{POS['SUBTOTAL_WC']}+{c}{POS['SUBTOTAL_OTH']}"
                elif k == "BEGINNING_CASH":
                    v = round(float(row["values"][0] or 0), 2) if m == 0 else f"={RC[m - 1]}{r + 1}"
                elif k == "ENDING_CASH":
                    v = f"={c}{POS['BEGINNING_CASH']}+{c}{POS['NET_CHANGE']}"
                else:
                    v = round(float(row["values"][m] or 0), 2)
                color = GREEN if isinstance(v, str) and "!" in v else (BLACK if isinstance(v, str) else BLUE)
                put(R, f"{c}{r}", v, color, NUM, bold=strong)
            put(R, f"O{r}", "=C%d" % r if k == "BEGINNING_CASH" else ("=N%d" % r if k == "ENDING_CASH" else f"=SUM(C{r}:N{r})"), fmt=NUM, bold=True)
            if strong:
                for col in range(2, 16):
                    R.cell(row=r, column=col).fill = TOT
            r += 1
        r += 1
    put(R, f"B{r}", "Control: caja final según FinPlan", bold=True)
    for m in range(12):
        put(R, f"{RC[m]}{r}", round(float(ROWS["ENDING_CASH"]["values"][m] or 0), 2), BLUE, NUM)
    r += 1
    put(R, f"B{r}", "Diferencia Excel − FinPlan (debe ser 0)", bold=True)
    for m in range(12):
        put(R, f"{RC[m]}{r}", f"=ROUND({RC[m]}{POS['ENDING_CASH']}-{RC[m]}{r - 1},0)", fmt=NUM, bold=True)
    chk = r
    r += 2
    put(R, f"B{r}", "Caja mínima del año", bold=True)
    put(R, f"C{r}", f"=MIN(C{POS['ENDING_CASH']}:N{POS['ENDING_CASH']})", fmt=NUM, bold=True, fill=YEL)
    R.column_dimensions["A"].width = 3
    R.column_dimensions["B"].width = 50
    for c in range(3, 16):
        R.column_dimensions[L(c)].width = 12
    R.freeze_panes = "C6"

    BZ = None
    if bs and bs.get("lines"):
        ay, am = int(bs["anchor_year"]), int(bs["anchor_month"])
        n = min(len(bs["lines"][0]["values"]), 12 * (sc["year"] - ay) + 12 - am)
        meses, y, mm = [], ay, am
        for _ in range(n):
            mm += 1
            if mm > 12:
                mm, y = 1, y + 1
            meses.append((y, mm))
        inicio = "real"
        if meses and not all(y == sc["year"] for y, _ in meses) and meses[-1][0] == sc["year"]:
            # Budget de un año que NO sigue al balance real (p. ej. 2028 con real
            # a oct-26): la hoja arranca en el balance PROYECTADO de dic del año
            # anterior —el que FinPlan arrastra desde el real por la cadena de
            # escenarios— y formula los doce meses del año pedido.
            k = next(i for i, (y, _) in enumerate(meses) if y == sc["year"])
            bs = {**bs, "anchor_year": sc["year"] - 1, "anchor_month": 12,
                  "lines": [{**ln, "anchor": ln["values"][k - 1], "values": ln["values"][k:k + 12]} for ln in bs["lines"]]}
            ay, am = sc["year"] - 1, 12
            meses = meses[k:k + 12]
            inicio = "proyectado (FinPlan)"
        if all(y == sc["year"] for y, _ in meses):
            idx = [mm - 1 for _, mm in meses]
            mov = {k: [f"='Cash Flow'!{RC[i]}{POS[k]}" for i in idx]
                   for k in ["NET_OPERATING_INCOME"] + [k for k in POS if k.startswith(("CAPEX_", "WC_", "OTH_"))]}
            pl = {k: [f"='{PLN}'!{RC[i]}{PLR[k]}" for i in idx] for k in ("NET_PROFIT", "DEPRECIATION", "INCOME_TAXES", "CAPITAL_RESERVE")}
            caja = [f"='Cash Flow'!{RC[i]}{POS['ENDING_CASH']}" for i in idx]
            _, BZ = balance(wb, "Balance Sheet", f"Balance Sheet proyectado — {label}",
                            (f"{MES[am - 1]}-{str(ay)[2:]} = balance real de contabilidad." if inicio == "real" else
                             f"{MES[am - 1]}-{str(ay)[2:]} = balance proyectado por FinPlan (real de contabilidad + cash flow de los años anteriores).")
                            + f" Cada mes = mes anterior + movimientos de la hoja Cash Flow + "
                            "la hoja P&L, TODO con fórmulas. Al pie, el balance de FinPlan para control. Owner 14-dic-2026: se deja así "
                            "mientras contabilidad revisa aguinaldo, vacaciones e IVA.",
                            bs, meses, mov, pl, caja, "hoja Cash Flow, fórmula", inicio=inicio)

    if P:
        C = wb.create_sheet("Criterios")
        title(C, "Criterios de caja", f"Owner 14-dic-2026: todas las versiones y los forecasts corren con los criterios de caja de {crit}.")
        hdr(C, 4, ["", "Criterio", "Valor"])
        items = [("Factor bruto del depósito", "dep_gross_factor", "0.00"), ("Depósito del mismo mes", "dep_same_month", PCT),
                 ("% del cobro con tarjeta", "card_pct", PCT), ("Retención IVA tarjeta", "card_iva_ret", PCT), ("Tasa de IVA", "iva_rate", PCT),
                 ("% proveedores pagado el mismo mes", "ap_same_pct", PCT), ("Factura de planilla: % mes siguiente", "payroll_next_pct", PCT),
                 ("Servicio 10% A&B", "service_rate", PCT), ("Mes de pago del aguinaldo", "aguinaldo_pay_month", "0"),
                 ("Seguro: cada N meses", "seguro_pago_meses", "0"), ("Vacaciones: días por persona por mes (solo balance)", "vac_dias_mes", "0.0")]
        for i, (a, k, fmt) in enumerate(items):
            put(C, f"B{5 + i}", a)
            put(C, f"C{5 + i}", P.get(k, 1.0 if k == "vac_dias_mes" else None), BLUE, fmt)
        rr = 6 + len(items)
        if P.get("timing_matrix"):
            put(C, f"B{rr}", "Matriz de cobro (% del revenue del mes de estadía): 4m antes · 3m · 2m · 1m · mismo mes · mes siguiente", bold=True)
            for i in range(12):
                put(C, f"B{rr + 1 + i}", MES[i])
                for j in range(6):
                    put(C, f"{L(3 + j)}{rr + 1 + i}", P["timing_matrix"][i][j], BLUE, PCT)
        C.column_dimensions["B"].width = 52

    K = wb.create_sheet("Control")
    title(K, "Control del libro (todo debe dar 0)", label)
    put(K, "B4", "Cash Flow: Σ |caja Excel − caja FinPlan| (12 meses)", bold=True)
    put(K, "C4", f"=SUMPRODUCT(ABS('Cash Flow'!C{chk}:N{chk}))", fmt=NUM, bold=True, fill=YEL)
    if BZ:
        c0, c1 = BZ["cols"][0], BZ["cols"][-1]
        for i, t in enumerate(("Balance: Σ |activos − pasivos y capital|", "Balance: Σ |caja del balance − caja del Cash Flow|",
                               "Balance: Σ |balance de este libro − balance de FinPlan|")):
            put(K, f"B{5 + i}", t, bold=True)
            put(K, f"C{5 + i}", f"=SUMPRODUCT(ABS('Balance Sheet'!{c0}{BZ['chk'] + 1 + i}:{c1}{BZ['chk'] + 1 + i}))", fmt=NUM, bold=True, fill=YEL)
    if BZ:
        put(K, "B8", "Balance: Σ |conciliación cuenta por cuenta con el Cash Flow|", bold=True)
        put(K, "C8", f"=SUM('Balance Sheet'!{BZ['cols'][0]}{BZ['conc']}:{BZ['cols'][-1]}{BZ['conc']})", fmt=NUM, bold=True, fill=YEL)
    put(K, "B9", "Caja final del año", bold=True)
    put(K, "C9", f"='Cash Flow'!N{POS['ENDING_CASH']}", GREEN, NUM, bold=True)
    K.column_dimensions["B"].width = 64
    K.column_dimensions["C"].width = 14
    from app.export.cf_paquete.formulas import formato_dolares, guia
    guia(wb, f"Cómo auditar este libro — {label}", [
        ("sec", "Cadena de cálculo", "De dónde sale cada número"),
        ("row", f"1. {PLN}", "P&L del año en el formato de la app. Detalle = dato de FinPlan (azul); Total Revenues, GOP, EBITDA, EBT y Net Profit = fórmula; control al pie."),
        ("row", "2. Cash Flow", f"Revenue y gastos = enlace a '{PLN}' (verde). Capital de trabajo y otros movimientos = dato de FinPlan (en los meses reales es la caja del banco; en los proyectados, el modelo con los criterios de {crit}). Subtotales y caja = fórmula."),
        ("row", "3. Balance Sheet", "Último balance real + cada mes = mes anterior + movimientos de la hoja Cash Flow + P&L (bloque de movimientos en la misma hoja). Al pie, el balance de FinPlan."),
        ("row", "4. Criterios", "Los criterios de caja usados en los meses proyectados."),
        ("sec", "Controles (todos deben dar 0)", "Dónde"),
        ("row", "Control", "C4 = caja vs FinPlan; C5–C7 = balance cuadra, caja del balance = caja del cash flow, balance = FinPlan; C8 = conciliación cuenta por cuenta"),
        ("row", "Conciliación balance ↔ cash flow", "En la pestaña Balance Sheet, debajo del balance: Δ de cada cuenta = línea(s) del Cash Flow o del P&L que la mueven; diferencia = 0."),
        ("row", f"{PLN}", "Al pie: Total revenues, GOP, EBITDA y Net profit contra FinPlan"),
    ])
    formato_dolares(wb)
    if "Balance Sheet" in wb.sheetnames:          # owner: el balance va en la última pestaña
        wb.move_sheet("Balance Sheet", offset=len(wb.sheetnames) - 1 - wb.sheetnames.index("Balance Sheet"))
    for ws in wb.worksheets:
        ws.sheet_view.showGridLines = False
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


async def _dump(scenario_id: str, months: int | None, sin_villas: bool = False) -> dict:
    """`sin_villas`: el cash flow y el P&L de la unidad Hotel, como si las Villas no
    estuvieran (la misma vista «Without Villas» de la pantalla)."""
    from app.api.pl_api import get_cashflow_budget, get_pl_doce_meses, get_pl_monthly, get_balance_sheet_projection
    cf = await get_cashflow_budget(scenario_id, sin_villas)
    if sin_villas:
        pm = await get_pl_monthly(scenario_id, unidad="hotel")
        pl = {"meses": pm["months"]}
    else:
        pl = await get_pl_doce_meses(scenario_id)
    lines, meta = {}, []
    for m in pl["meses"]:
        for ln in m["lines"]:
            lines.setdefault(ln["line_code"], [0.0] * 12)[m["month"] - 1] = float(ln.get("amount_usd") or 0)
            if m["month"] == pl["meses"][0]["month"]:
                meta.append((ln["line_code"], ln.get("line_name") or ln["line_code"], ln.get("section") or ""))
    bs = None
    if months:
        try:
            bs = await get_balance_sheet_projection(scenario_id, months, sin_villas)
        except Exception:      # sin balance real cargado: el paquete sale sin la hoja Balance
            bs = None
    return {"cf": cf, "lines": lines, "plmeta": meta, "bs": bs}


async def _vecino(vec_id: str, este_id: str, V: dict, sin_villas: bool) -> dict:
    """El año vecino. Sin Villas, uno que no se puede abrir por unidad (Budget 2028
    importado) se trae consolidado y pierde la MISMA proporción que pierde este año
    en cada mes — la regla de la pantalla (`con_la_proporcion`), para que el paquete
    dé los mismos números que el cash flow «Without Villas»."""
    if not sin_villas:
        return await _dump(vec_id, None)
    from app.db import get_session
    from app.models.scenario import Scenario
    from app.api._cashflow_criterios import se_abre_por_unidad, con_la_proporcion
    async with get_session() as s:
        abre = await se_abre_por_unidad(s, await s.get(Scenario, vec_id))
    if abre:
        return await _dump(vec_id, None, True)
    D = await _dump(vec_id, None)
    C = await _dump(este_id, None)
    # El revenue del año vecino (la Ventana lo usa para los depósitos del cruce de año) con
    # la misma proporción que el motor (`ventana_wc`, serie()).
    # Sin esto el libro sin Villas cobraba en sep–dic los depósitos de un 2028 CON Villas
    # (C32 ≠ 0, owner 2026-12-21).
    lc, ls, lv = C["lines"], V["lines"], D["lines"]
    _r = lambda d, m: float((d.get("TOTAL_REVENUES") or [0.0] * 12)[m] or 0)
    kr = [_r(ls, m) / _r(lc, m) if _r(lc, m) else 1.0 for m in range(12)]
    # El revenue del año vecino (renglón por renglón y su total: la hoja de apoyo suma el
    # detalle con fórmulas) con la proporción del revenue de este año. Los gastos quedan como
    # los da FinPlan: con ellos el Excel cuadra con la caja de FinPlan (C32 = 0). Las
    # utilidades suben o bajan lo mismo que el revenue, para que el control al pie de la
    # hoja dé 0.
    d_rev, hecho = [0.0] * 12, set()
    for cod, _n, sec in D["plmeta"]:
        if (sec or "").strip().upper() != "REVENUES" or cod not in lv or cod in hecho:
            continue
        hecho.add(cod)
        for m in range(12):
            viejo = float(lv[cod][m] or 0)
            lv[cod][m] = viejo * kr[m]
            if cod == "TOTAL_REVENUES":
                d_rev[m] = lv[cod][m] - viejo
    for cod in ("OPERATING_PROFIT", "TOTAL_GOP", "EBITDA_BEFORE_CAPITAL", "EBITDA_AFTER_CAPITAL",
                "EBT", "NET_PROFIT"):
        if cod in lv:
            lv[cod] = [float(lv[cod][m] or 0) + d_rev[m] for m in range(12)]
    con = C["cf"].get("calculo") or {}
    sin = V["cf"].get("calculo") or {}
    cal = D["cf"].get("calculo") or {}
    for grupo, clave in (("planilla", "c6021_aguinaldo"), ("inputs", "fb")):
        serie = (cal.get(grupo) or {}).get(clave)
        if serie:
            cal[grupo][clave] = con_la_proporcion(serie, (con.get(grupo) or {}).get(clave),
                                                  (sin.get(grupo) or {}).get(clave))
    return D


async def armar_paquete(scenario_id: str, sin_villas: bool = False) -> tuple[bytes, str]:
    """Arma el paquete completo y devuelve (bytes, nombre de archivo).

    `sin_villas` (owner, 21-dic-2026: «por qué no puede generar el reporte de full
    package sin villas»): el mismo paquete con el cash flow y el P&L de la unidad
    Hotel. **Va sin la hoja Balance Sheet**: el balance real es de toda la empresa y
    no se parte por unidad; proyectarlo con el flujo sin Villas daría un balance que
    no cuadra con el real ni con nada."""
    from sqlalchemy import select
    from app.db import get_session
    from app.models.scenario import Scenario
    from app.models.balance_sheet_line import BalanceSheetLine
    from app.api._cashflow_criterios import escenario_vecino
    from app.api.pl_api import actual_de_verdad
    async with get_session() as s:
        scn = await s.get(Scenario, scenario_id)
        if scn is None:
            raise ValueError("escenario no encontrado")
        ant = await escenario_vecino(s, scn, -1)
        sig = await escenario_vecino(s, scn, +1)
        ult = (await s.execute(select(BalanceSheetLine.year, BalanceSheetLine.month)
               .join(Scenario, Scenario.id == BalanceSheetLine.scenario_id)
               .where(Scenario.hotel_id == scn.hotel_id, actual_de_verdad())
               .order_by(BalanceSheetLine.year.desc(), BalanceSheetLine.month.desc()).limit(1))).first()
        sc = {"type": scn.type, "version": scn.version or "", "year": scn.year, "actuals_through": getattr(scn, "actuals_through", None) or 0}
        sc_ant = {"version": ant.version or "", "actuals_through": getattr(ant, "actuals_through", None) or 0} if ant else None
        ids = (scn.id, ant.id if ant else None, sig.id if sig else None)
    meses = 12 * (sc["year"] - ult[0]) + (12 - ult[1]) if ult else None
    meses = max(3, min(36, meses)) if meses else None
    # Sin Villas también lleva balance (owner 2026-12-21): real nov-26 (todo Hotel) → 2027 sin Villas.
    V = await _dump(ids[0], meses, sin_villas)
    if sin_villas:
        sc["unidad"] = " · Sin Villas"
    V["scenario"] = sc
    base = f"Cash_Flow_{sc['type'].title()}_{sc['year']}_{(sc['version'] or '').replace(' ', '-')}" + ("_sin_Villas" if sin_villas else "")
    es_budget_con_ventana = sc["type"] == "BUDGET" and ids[1] and ult and (sc["year"] - ult[0]) == 1 and V["cf"].get("calculo")
    if es_budget_con_ventana:
        try:
            from app.api.cashflow_directo_api import get_cashflow_directo
            V["dir"] = await get_cashflow_directo(ids[0], idioma="es", sin_villas=sin_villas)
        except Exception:
            V["dir"] = None
        A = await _vecino(ids[1], ids[0], V, sin_villas)
        A["scenario"] = sc_ant
        N = await _vecino(ids[2], ids[0], V, sin_villas) if ids[2] else None
        return libro_budget(V, A, N), base + "_paquete.xlsx"
    return libro_valores(V, int(sc["actuals_through"] or 0)), base + "_paquete.xlsx"
