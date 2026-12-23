"""Pestañas formuladas del paquete del Cash Flow (owner, 14-dic-2026: «todo debe estar
formulado entre los tabs» · «que venga el P&L completo de donde saca los datos el
cash flow»).

· `pl_completo`: todas las líneas del P&L de FinPlan; el detalle es dato (azul) y
  TODOS los subtotales son fórmula (total revenues, operating profit, GOP, non-op,
  EBITDA, EBT, utilidad neta…). Cada fórmula se verifica contra FinPlan antes de
  escribirse: si una no reprodujera el dato, esa línea queda como valor y se avisa.
· `balance`: el Balance Sheet reconstruido con fórmulas — mes anterior + movimientos
  del cash flow + P&L —, con la MISMA regla del motor (app/engine/balance_desde_cashflow.py),
  y al pie el balance de FinPlan con la diferencia (debe ser 0)."""
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter as L
from openpyxl.comments import Comment

from app.engine.balance_desde_cashflow import (
    MAPA_CF, CAPEX_DESTINO, DEPRECIABLES, NO_DEPRECIA, CAJA, YTD, PREVIOS, RESERVA,
    DIFERIDO_ACTIVO, NO_MOV, _busca, _bloques_de_totales)

BLUE, GREEN, BLACK, GREY = "0000FF", "008000", "000000", "808080"
NUM = '#,##0;(#,##0);"-"'
HDR = PatternFill("solid", fgColor="16234D")
TOT = PatternFill("solid", fgColor="DCE6F1")
SEC = PatternFill("solid", fgColor="E8EDF7")
YEL = PatternFill("solid", fgColor="FFFF00")


def _f(**k):
    return Font(name="Arial", size=k.pop("size", 10), **k)


def _put(ws, ref, v, color=BLACK, fmt=None, bold=False, fill=None, size=10, italic=False):
    c = ws[ref]
    c.value = v
    c.font = _f(color=color, bold=bold, size=size, italic=italic)
    if fmt:
        c.number_format = fmt
    if fill:
        c.fill = fill
    return c


def _hdr(ws, row, col, labels):
    for i, t in enumerate(labels):
        c = ws.cell(row=row, column=col + i, value=t)
        c.font = _f(bold=True, color="FFFFFF")
        c.fill = HDR
        c.alignment = Alignment(horizontal="center", wrap_text=True)


# ───────────────────────────── P&L completo ─────────────────────────────
# Duplicados que FinPlan repite al final con otro código: se muestran una vez y
# las otras hojas apuntan a la línea principal.
ALIAS = {"GOP": "TOTAL_GOP", "EBITDA_BEFORE": "EBITDA_BEFORE_CAPITAL", "EBITDA_AFTER": "EBITDA_AFTER_CAPITAL",
         "TOTAL_OPEXP": "TOTAL_OPERATING_EXPENSES", "TOTAL_OVERHEAD": "TOTAL_OVERHEAD_EXPENSES",
         "TOTAL_OP_PROFIT": "OPERATING_PROFIT", "TOTAL_NON_OP": "TOTAL_NON_OP_EXPENSES"}


def _definiciones(codes):
    """Subtotal → [(código, signo)]. Se arma con los códigos que existen."""
    c = [x for x in codes if x not in ALIAS]
    d = {
        "TOTAL_REVENUES": [(x, 1) for x in c if x.startswith("REV_")],
        "TOTAL_OPERATING_EXPENSES": [(x, 1) for x in c if x.startswith(("OPEX_", "COS_"))],
        "OPERATING_PROFIT": [("TOTAL_REVENUES", 1), ("TOTAL_OPERATING_EXPENSES", -1)],
        "TOTAL_OVERHEAD_EXPENSES": [(x, 1) for x in c if x.startswith(("OH_", "COH_"))],
        "TOTAL_GOP": [("OPERATING_PROFIT", 1), ("TOTAL_OVERHEAD_EXPENSES", -1)],
        "TOTAL_RENT_MGMT_FEES": [("RENT", 1), ("MGMT_FEE_3", 1), ("MGMT_FEE_5_ROYALTIES", 1)],
        "TOTAL_PROPERTY_INSURANCE": [("PROPERTY_INSURANCE", 1)],
        "TOTAL_OTHER_EXPENSES": [("OTHER_EXPENSES", 1)],
        "TOTAL_NON_OP_EXPENSES": [("TOTAL_RENT_MGMT_FEES", 1), ("TOTAL_PROPERTY_INSURANCE", 1), ("TOTAL_OTHER_EXPENSES", 1)],
        "EBITDA_BEFORE_CAPITAL": [("TOTAL_GOP", 1), ("TOTAL_NON_OP_EXPENSES", -1)],
        "CAPITAL_EXPENSE": [("CAPITAL_RESERVE", 1), ("LARGE_CAPEX", 1)],
        "EBITDA_AFTER_CAPITAL": [("EBITDA_BEFORE_CAPITAL", 1), ("CAPITAL_EXPENSE", -1)],
        "FINANCIAL_EXPENSES": [("BANK_INTEREST", 1), ("LEASINGS_RENTS", 1), ("FINANCIAL_LOSSES", 1)],
        "TOTAL_DEPRECIATIONS": [("DEPRECIATION", 1), ("ASSET_LOSS", 1)],
        "EBT": [("EBITDA_AFTER_CAPITAL", 1), ("FINANCIAL_EXPENSES", -1), ("TOTAL_DEPRECIATIONS", -1)],
        "NET_PROFIT": [("EBT", 1), ("INCOME_TAXES", -1)],
    }
    # Operating profit por departamento = revenue − gasto − costo de ventas del depto.
    for x in c:
        if not x.startswith("PROFIT_"):
            continue
        s = x[len("PROFIT_"):]
        rev = [f"REV_{s}"] + (["REV_ROOMS_OTHER"] if s == "ROOMS" else []) + (["REV_FB_BEV", "REV_FB_MISC"] if s == "FB" else [])
        cost = [f"OPEX_{s}", f"COS_{s}"] + (["COS_FB_FOOD", "COS_FB_BEV", "COS_FB_MISC"] if s == "FB" else [])
        d[x] = [(r, 1) for r in rev if r in c] + [(k, -1) for k in cost if k in c]
    return {k: [(p, s) for p, s in v if p in c] for k, v in d.items() if k in c}


def pl_completo(wb, nombre, titulo, sub, meta, bloques, total_bloque, col0=4, posicion=None):
    """meta: [(code, name, section)] en el orden de FinPlan. bloques: [(año, {code: [12]})].
    Devuelve (ws, fila_por_código, letras de columna). Las columnas de mes empiezan en col0."""
    ws = wb.create_sheet(nombre, posicion) if posicion is not None else wb.create_sheet(nombre)
    _put(ws, "A1", titulo, "16234D", bold=True, size=14)
    _put(ws, "A2", sub, "595959", size=9, italic=True)
    n = 12 * len(bloques)
    cols = [L(col0 + j) for j in range(n)]
    totc = L(col0 + n)
    MES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]
    _hdr(ws, 4, 1, ["Línea del P&L", "Código"] + [""] * (col0 - 3))
    _hdr(ws, 5, 1, ["", ""] + [""] * (col0 - 3))
    for j in range(n):
        _hdr(ws, 4, col0 + j, [str(bloques[j // 12][0])])
        _hdr(ws, 5, col0 + j, [MES[j % 12]])
    _hdr(ws, 4, col0 + n, [f"Total {bloques[total_bloque][0]}"])
    codes = [m[0] for m in meta if m[0] not in ALIAS]
    defs = _definiciones(codes)
    data = lambda code, j: float(((bloques[j // 12][1] or {}).get(code) or [0] * 12)[j % 12] or 0)
    # una fórmula solo se escribe si reproduce el dato de FinPlan en TODOS los meses
    def _calc(code, j, memo):
        if (code, j) in memo:
            return memo[(code, j)]
        v = sum(s * _calc(p, j, memo) for p, s in defs[code]) if code in defs else round(data(code, j), 2)
        memo[(code, j)] = v
        return v
    memo, como_valor = {}, []
    for code in list(defs):
        if any(abs(_calc(code, j, memo) - data(code, j)) > 1.0 for j in range(n)):
            como_valor.append(code)
            del defs[code]
            memo = {}
    row, r, sec_prev = {}, 6, None
    for code, name, section in meta:
        if code in ALIAS or code in row:
            continue
        if code.startswith("SEC_"):
            r += 0 if r == 6 else 1
            _put(ws, f"A{r}", name.upper(), "16234D", bold=True, fill=SEC)
            for j in range(n + col0 - 1):
                ws.cell(row=r, column=2 + j).fill = SEC
            r += 1
            continue
        row[code] = r
        r += 1
    for code, name, section in meta:
        if code not in row:
            continue
        rr = row[code]
        es_total = code in defs
        strong = es_total and not code.startswith("PROFIT_")
        _put(ws, f"A{rr}", name, bold=strong)
        _put(ws, f"B{rr}", code, GREY, size=8)
        for j in range(n):
            c = cols[j]
            if es_total:
                parts = defs[code]
                pos = [f"{c}{row[p]}" for p, s in parts if s > 0]
                neg = [f"{c}{row[p]}" for p, s in parts if s < 0]
                if len(pos) > 2 and not neg and all(row[p] == row[parts[0][0]] + i for i, (p, s) in enumerate(parts)):
                    f = f"=SUM({c}{row[parts[0][0]]}:{c}{row[parts[-1][0]]})"
                else:
                    f = "=" + ("+".join(pos) if pos else "0") + "".join(f"-{x}" for x in neg)
                _put(ws, f"{c}{rr}", f, BLACK, NUM, bold=strong)
            else:
                _put(ws, f"{c}{rr}", round(data(code, j), 2), BLUE, NUM)
        a, b = cols[12 * total_bloque], cols[12 * total_bloque + 11]
        _put(ws, f"{totc}{rr}", f"=SUM({a}{rr}:{b}{rr})", fmt=NUM, bold=True)
        if strong:
            for col in range(1, col0 + n + 1):
                ws.cell(row=rr, column=col).fill = TOT
    r += 1
    _put(ws, f"A{r}", "Azul = dato de FinPlan (detalle por departamento y partida). Negro = fórmula. "
                      "Capital reserve e impuesto de renta son dato: FinPlan los calcula con reglas propias "
                      "(reserva por escenario; renta con pérdidas fiscales acumuladas).", "595959", size=9)
    if como_valor:
        r += 1
        _put(ws, f"A{r}", "Subtotales que quedaron como valor porque la suma no reproducía FinPlan: "
             + ", ".join(como_valor), "C00000", size=9)
    ws.column_dimensions["A"].width = 38
    ws.column_dimensions["B"].width = 14
    for j in range(col0 - 3):
        ws.column_dimensions[L(3 + j)].width = 2
    for j in range(n + 1):
        ws.column_dimensions[L(col0 + j)].width = 11
    ws.freeze_panes = f"{L(col0)}6"
    for code, main in ALIAS.items():
        if main in row:
            row[code] = row[main]
    return ws, row, cols


# ───────────────────────────── Balance formulado ─────────────────────────────
MOV_LABEL = {
    "NET_OPERATING_INCOME": "Net Operating Income (EBITDA antes de capital)",
    "CAPEX_PREV": "Capex aprobado", "CAPEX_NEW": "Capex nuevo", "CAPEX_SMALL": "Proyectos pequeños",
    "CAPEX_LARGE": "Large improvement 4%", "WC_DEP_RECV": "Depósitos recibidos", "WC_DEP_APPL": "Depósitos aplicados",
    "WC_AP": "Δ Cuentas por pagar", "WC_AR": "Δ Cuentas por cobrar", "WC_TAX": "IVA", "WC_PROV": "Provisiones (aguinaldo + vacaciones)",
    "WC_RENTTAX": "Retención renta tarjeta", "WC_SERVICE": "Servicio 10%", "OTH_RENTA": "Impuesto de renta pagado",
    "OTH_CONTRIB": "Aportes / (distribuciones)", "OTH_OTHER": "Other (seguro prepagado)", "OTH_FX": "Diferencial cambiario",
    "OTH_HOUSE": "House ledger", "OTH_ADJUST": "Ajuste manual", "OTH_RECON": "Ajuste a caja real",
}
MOV_ORDEN = list(MOV_LABEL)
PL_LABEL = {"NET_PROFIT": "Utilidad neta del mes", "DEPRECIATION": "Depreciación (no es caja)",
            "INCOME_TAXES": "Impuesto de renta devengado (consume el diferido activo)",
            "CAPITAL_RESERVE": "Capital reserve 4% (fondo apartado)"}


def balance(wb, nombre, titulo, sub, bs, meses, mov, pl, caja_ref, fuente_mov, posicion=None, anio=None, inicio="real", ver_ancla=False):
    """bs: respuesta de balance-sheet-projection (lines con anchor y values).
    meses: [(año, mes)] de cada columna proyectada. mov: {fila CF: [n celdas]} y
    pl: {NET_PROFIT…: [n celdas]} — fórmula (str '=…', verde) o número (azul).
    caja_ref: [n] fórmula de la caja final del cash flow de este libro (o None)."""
    ws = wb.create_sheet(nombre, posicion) if posicion is not None else wb.create_sheet(nombre)
    MES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]
    n = len(meses)
    ay, am = meses[0] if meses[0][1] > 1 else (meses[0][0] - 1, 13)
    am -= 1
    C = [L(4 + i) for i in range(n)]
    _put(ws, "A1", titulo, "16234D", bold=True, size=14)
    _put(ws, "A2", sub, "595959", size=9, italic=True)
    _hdr(ws, 4, 2, ["Cuenta", f"{MES[am - 1]}-{str(ay)[2:]} " + ("real" if inicio == "real" else "proyectado")] + [f"{MES[m - 1]}-{str(y)[2:]}" for y, m in meses])
    base = [{"label": ln["label"], "section": ln.get("section", ""), "is_total": bool(ln.get("is_total")),
             "indent": ln.get("indent", 0), "usd": ln.get("anchor") or 0} for ln in bs["lines"]]
    nb = len(base)
    R0 = 5
    rb = {i: R0 + i for i in range(nb)}
    keys = [k for k in MOV_ORDEN if k in mov] + [k for k in mov if k not in MOV_ORDEN]
    # cuántas cuentas concilian (para reservar el bloque de conciliación debajo del balance)
    _dest = set()
    for k in keys:
        if k in NO_MOV:
            continue
        if k.startswith("CAPEX_"):
            _dest.add(_busca(base, CAPEX_DESTINO, "ASSET"))
            continue
        regla = next((x for x in MAPA_CF if k.startswith(x[0])), None) or ("", ("expense provisions", "other current liabilities"), +1)
        d = _busca(base, regla[1])
        if d is None:
            d = _busca(base, ("expense provisions", "other current liabilities"), "LIABILITY") or _busca(base, ("",), "LIABILITY")
        _dest.add(d)
    _dest |= {_busca(base, CAJA, "ASSET"), _busca(base, RESERVA, "LIABILITY"), _busca(base, DIFERIDO_ACTIVO, "ASSET")}
    _dest -= {None, _busca(base, YTD, "EQUITY"), _busca(base, PREVIOS, "EQUITY")}
    G = len(_dest) + 2                      # + utilidades (YTD + años anteriores) + activos depreciables
    RC0 = R0 + nb + 6                       # conciliación
    # bloque de movimientos (debajo de la conciliación)
    M0 = RC0 + 3 * G + 5
    rm = {}
    _put(ws, f"B{M0 - 1}", "MOVIMIENTOS QUE MUEVEN EL BALANCE (" + fuente_mov + ")", "16234D", bold=True)
    r = M0
    for k in keys:
        rm[k] = r
        _put(ws, f"B{r}", MOV_LABEL.get(k, k))
        for i in range(n):
            v = mov[k][i]
            _put(ws, f"{C[i]}{r}", v, GREEN if isinstance(v, str) else BLUE, NUM)
        r += 1
    rnet = r
    _put(ws, f"B{r}", "Cambio neto de caja", bold=True)
    capex = [k for k in keys if k.startswith("CAPEX_")]
    otros = [k for k in keys if k not in capex and k != "NET_OPERATING_INCOME"]
    for i in range(n):
        f = f"={C[i]}{rm['NET_OPERATING_INCOME']}" + "".join(f"-{C[i]}{rm[k]}" for k in capex) + "".join(f"+{C[i]}{rm[k]}" for k in otros)
        _put(ws, f"{C[i]}{r}", f, fmt=NUM, bold=True, fill=TOT)
    r += 2
    rp = {}
    _put(ws, f"B{r - 1}", "DEL P&L (abre el Net Operating Income)", "16234D", bold=True)
    for k in ("NET_PROFIT", "DEPRECIATION", "INCOME_TAXES", "CAPITAL_RESERVE"):
        rp[k] = r
        _put(ws, f"B{r}", PL_LABEL[k])
        for i in range(n):
            v = pl[k][i]
            _put(ws, f"{C[i]}{r}", v, GREEN if isinstance(v, str) else BLUE, NUM)
        r += 1
    rres = r
    _put(ws, f"B{r}", "NOI − (utilidad + depreciación + renta + reserva) → va a la utilidad del año")
    for i in range(n):
        _put(ws, f"{C[i]}{r}", f"=ROUND({C[i]}{rm['NET_OPERATING_INCOME']}-{C[i]}{rp['NET_PROFIT']}-{C[i]}{rp['DEPRECIATION']}-{C[i]}{rp['INCOME_TAXES']}-{C[i]}{rp['CAPITAL_RESERVE']},2)", fmt=NUM)
    r += 2

    # destino de cada movimiento (la misma regla del motor)
    bloques = _bloques_de_totales(base)
    i_caja = _busca(base, CAJA, "ASSET")
    i_ytd = _busca(base, YTD, "EQUITY")
    i_prev = _busca(base, PREVIOS, "EQUITY")
    i_res = _busca(base, RESERVA, "LIABILITY")
    i_dif = _busca(base, DIFERIDO_ACTIVO, "ASSET")
    i_capex = _busca(base, CAPEX_DESTINO, "ASSET")
    deprec = [i for i, ln in enumerate(base) if not ln["is_total"] and ln.get("section") == "ASSET"
              and any(k in ln["label"].lower() for k in DEPRECIABLES)
              and not any(k in ln["label"].lower() for k in NO_DEPRECIA)]
    peso = "+".join(f"MAX(0,$C${rb[i]})" for i in deprec) or "1"
    entra = {i: [] for i in range(nb)}      # i → [(fila del bloque, signo)]
    for k in keys:
        if k in NO_MOV:
            continue
        if k.startswith("CAPEX_"):
            if i_capex is not None:
                entra[i_capex].append((rm[k], 1))
            continue
        regla = next((x for x in MAPA_CF if k.startswith(x[0])), None) or ("", ("expense provisions", "other current liabilities"), +1)
        d = _busca(base, regla[1])
        sg = regla[2]
        if d is None:
            d = _busca(base, ("expense provisions", "other current liabilities"), "LIABILITY") or _busca(base, ("",), "LIABILITY")
            sg = 1
        entra[d].append((rm[k], sg))
    if i_caja is not None:
        entra[i_caja].append((rnet, 1))
    if i_res is not None:
        entra[i_res].append((rp["CAPITAL_RESERVE"], 1))
    if i_dif is not None:
        entra[i_dif].append((rp["INCOME_TAXES"], -1))
    if i_ytd is not None:
        entra[i_ytd] += [(rp["NET_PROFIT"], 1), (rres, 1)]

    cash_row = None
    for i, ln in enumerate(base):
        rr = rb[i]
        tot = ln["is_total"]
        _put(ws, f"B{rr}", ("   " * int(ln.get("indent") or 0)) + ln["label"], bold=tot)
        _put(ws, f"C{rr}", round(float(ln["usd"] or 0), 2), BLUE, NUM, bold=tot)
        if tot and "cash" in ln["label"].lower() and cash_row is None:
            cash_row = rr
        for j in range(n):
            c, p = C[j], (C[j - 1] if j else "C")
            if tot:
                blq = bloques.get(i)
                if blq is None:
                    f = round(float(bs["lines"][i]["values"][j] or 0), 2)
                elif not blq:
                    f = 0
                elif blq == list(range(blq[0], blq[-1] + 1)):
                    f = f"=SUM({c}{rb[blq[0]]}:{c}{rb[blq[-1]]})"
                else:
                    f = "=" + "+".join(f"{c}{rb[k]}" for k in blq)
                _put(ws, f"{c}{rr}", f, BLACK if isinstance(f, str) else BLUE, NUM, bold=True)
                continue
            enero = meses[j][1] == 1
            partes = [] if (enero and i == i_ytd) else [f"{p}{rr}"]
            if enero and i == i_prev and i_ytd is not None:
                partes.append(f"+{p}{rb[i_ytd]}")
            partes += [("+" if s > 0 else "-") + f"{c}{f_}" for f_, s in entra[i]]
            if i in deprec:
                partes.append(f"-{c}{rp['DEPRECIATION']}*MAX(0,$C${rr})/({peso})")
            f = "=" + "".join(partes).lstrip("+") if partes else "=0"
            if f == "=":
                f = "=0"
            _put(ws, f"{c}{rr}", f, BLACK, NUM)
        if tot:
            for col in range(2, 4 + n):
                ws.cell(row=rr, column=col).fill = TOT
    # ── CONCILIACIÓN balance ↔ cash flow (owner 14-dic-2026: «el balance no debe ir de adorno,
    #    debe haber forma de conciliarlo con los datos del cash flow») ──
    etq = {rm[k]: MOV_LABEL.get(k, k) for k in rm}
    etq.update({rnet: "Cambio neto de caja (cash flow)", rres: "Diferencia NOI vs P&L"})
    etq.update({rp[k]: {"NET_PROFIT": "Utilidad neta (P&L)", "DEPRECIATION": "Depreciación (P&L)",
                        "INCOME_TAXES": "Renta devengada (P&L)", "CAPITAL_RESERVE": "Capital reserve (P&L)"}[k] for k in rp})
    grupos = []
    for i in range(nb):
        if base[i]["is_total"] or i in (i_ytd, i_prev) or i in deprec or not entra[i]:
            continue
        grupos.append((base[i]["label"], [i], list(entra[i])))
    if i_ytd is not None:
        grupos.append(("Utilidades (YTD P&L + años anteriores)", [x for x in (i_ytd, i_prev) if x is not None], list(entra[i_ytd])))
    if deprec:
        grupos.append(("Activos depreciables (edificios, mobiliario, vehículos…)", deprec, [(rp["DEPRECIATION"], -1)] + [e for i in deprec for e in entra[i]]))
    grupos = grupos[:G]
    _put(ws, f"B{RC0}", "CONCILIACIÓN BALANCE ↔ CASH FLOW: cambio de cada cuenta en el mes = línea del cash flow / P&L que la mueve", "FFFFFF", bold=True, fill=HDR)
    for col in range(3, 4 + n):
        ws.cell(row=RC0, column=col).fill = HDR
    rr = RC0 + 1
    filas_dif = []
    for lab, idxs, fuentes in grupos:
        _put(ws, f"B{rr}", f"Δ {lab} (balance)", bold=True)
        txt = " ".join(("+ " if s_ > 0 else "− ") + etq.get(f_, "") for f_, s_ in fuentes).lstrip("+ ")
        _put(ws, f"B{rr + 1}", f"   Cash flow / P&L: {txt}", "595959", size=9)
        _put(ws, f"B{rr + 2}", "   Diferencia (debe ser 0)", GREY, size=9, italic=True)
        for j in range(n):
            c, p = C[j], (C[j - 1] if j else "C")
            _put(ws, f"{c}{rr}", "=" + "+".join(f"({c}{rb[i]}-{p}{rb[i]})" for i in idxs), BLACK, NUM, bold=True)
            src = "".join(("+" if s_ > 0 else "-") + f"{c}{f_}" for f_, s_ in fuentes).lstrip("+") or "0"
            _put(ws, f"{c}{rr + 1}", "=" + src, BLACK, NUM, size=9)
            _put(ws, f"{c}{rr + 2}", f"=ROUND({c}{rr}-{c}{rr + 1},0)", GREY, NUM, size=9)
        filas_dif.append(rr + 2)
        rr += 3
    _put(ws, f"B{rr}", "Σ |diferencias| de la conciliación (debe ser 0)", bold=True)
    for j in range(n):
        c = C[j]
        _put(ws, f"{c}{rr}", "=" + "+".join(f"ABS({c}{x})" for x in filas_dif) if filas_dif else 0, BLACK, NUM, bold=True, fill=YEL)
    r_conc = rr

    # chequeos
    r_chk = R0 + nb + 1
    ta = next((rb[i] for i, ln in enumerate(base) if ln["is_total"] and ln["label"].strip().lower().startswith("total assets")), None)
    cl = next((rb[i] for i, ln in enumerate(base) if ln["is_total"] and "capital & liab" in ln["label"].lower()), None)
    _put(ws, f"B{r_chk}", "CHEQUEOS", bold=True)
    _put(ws, f"B{r_chk + 1}", "Activos − (pasivos + capital) — debe ser 0")
    _put(ws, f"B{r_chk + 2}", "Caja del balance − caja final del cash flow de este libro — debe ser 0")
    _put(ws, f"B{r_chk + 3}", "Balance de este libro − balance de FinPlan (Σ |dif| de todas las cuentas) — debe ser 0")
    for j in range(n):
        c = C[j]
        if ta and cl:
            _put(ws, f"{c}{r_chk + 1}", f"=ROUND({c}{ta}-{c}{cl},0)", fmt=NUM, bold=True)
        if cash_row and caja_ref and caja_ref[j]:
            _put(ws, f"{c}{r_chk + 2}", f"=ROUND({c}{cash_row}-{caja_ref[j][1:]},0)", fmt=NUM, bold=True)
    # balance de FinPlan (control)
    rf0 = r + 1
    _put(ws, f"B{r}", "BALANCE SEGÚN FINPLAN (control, valores)", "16234D", bold=True)
    for i, ln in enumerate(bs["lines"]):
        rr = rf0 + i
        _put(ws, f"B{rr}", ("   " * int(ln.get("indent") or 0)) + ln["label"], GREY, size=9)
        for j in range(n):
            _put(ws, f"{C[j]}{rr}", round(float(ln["values"][j] or 0), 2), BLUE, NUM, size=9)
    for j in range(n):
        c = C[j]
        _put(ws, f"{c}{r_chk + 3}", f"=ROUND(SUMPRODUCT(ABS({c}{R0}:{c}{R0 + nb - 1}-{c}{rf0}:{c}{rf0 + nb - 1})),0)", fmt=NUM, bold=True)
    for a in bs.get("avisos") or []:
        r = rf0 + nb + 1
        _put(ws, f"B{r}", "Aviso de FinPlan: " + a, "595959", size=9)
    _put(ws, f"B{rf0 + nb + 3}",
         "Cómo se mueve cada cuenta (misma regla de FinPlan): depósitos ← depósitos recibidos/aplicados; A/R ← Δ cuentas por cobrar; "
         "A/P ← Δ proveedores, planilla y fees; Tax provisions ← IVA, retención y renta; Payroll provisions ← aguinaldo + vacaciones + servicio 10%; "
         "Buildings (in progress) ← capex; YTD P&L ← utilidad neta (+ diferencia NOI); activos depreciables ← − depreciación (proporcional al saldo de oct); "
         "impuesto diferido activo ← − renta devengada; Capital reserves ← reserva 4%; caja ← cambio neto. En enero la utilidad del año pasa a 'P&L from previous yrs'.",
         "595959", size=9)
    ws.column_dimensions["A"].width = 2
    ws.column_dimensions["B"].width = 54
    for c in range(3, 4 + n):
        ws.column_dimensions[L(c)].width = 12
    ws.freeze_panes = "C5"
    # Owner 14-dic-2026: «debe ser para el período que se pide». Se ven el cierre del año
    # anterior (punto de partida) y los meses del año; lo demás queda oculto (el cálculo lo usa).
    if anio is not None and any(y != anio for y, _ in meses):
        prim = next(i for i, (y, _) in enumerate(meses) if y == anio)
        ini = prim - 1                       # columna del cierre anterior (-1 = el ancla real)
        # ver_ancla (owner 2026-12-21: «poner el balance real a nombre y el estimado por mes»):
        # se ve el último balance REAL y los meses estimados que lo llevan al cierre del año anterior.
        if ini >= 0:
            if not ver_ancla:
                ws.column_dimensions["C"].hidden = True
            y0, m0 = meses[ini]
            ws[f"{C[ini]}4"].value = f"{MES[m0 - 1]}-{str(y0)[2:]} " + ("estimado" if ver_ancla else "(inicio)")
        for i in range(n):
            if ver_ancla and i < prim:
                ws[f"{C[i]}4"].value = f"{MES[meses[i][1] - 1]}-{str(meses[i][0])[2:]} estimado"
                continue
            if i < ini or (meses[i][0] != anio and i != ini):
                ws.column_dimensions[C[i]].hidden = True
    return ws, {"chk": r_chk, "cols": C, "cash": cash_row, "conc": r_conc}


# ─────────────── P&L en el formato del owner (cascada de la app) ───────────────
# Owner, 14-dic-2026: «el P&L debe ser en este formato que conocemos… necesito que
# cierre con GOP, EBITDA y Net Profit». Mismo orden que el P&L Statement de la app.
REV_ORDEN = ["REV_ROOMS", "REV_ROOMS_OTHER", "REV_FB", "REV_FB_BEV", "REV_FB_MISC", "REV_PRIVATE_BAR", "REV_SPA",
             "REV_TOURS", "REV_RETAIL", "REV_TRANSPORTATION", "REV_LAUNDRY", "REV_INNOCEANA", "REV_CROWTHER_LAB",
             "REV_SUSTAINABILITY", "REV_MISC_OTHER"]
FUERTES = {"TOTAL_GOP", "EBITDA_BEFORE_CAPITAL", "NET_PROFIT"}


def pl_estado(wb, nombre, titulo, sub, meta, lines, todas=None, posicion=None, col0=3):
    """Un año, 12 meses + total, en la cascada del owner. Detalle = dato (azul),
    subtotales = fórmula. `todas`: lista de dicts de líneas para decidir qué
    detalle mostrar (se omite el que está en cero en todos). Devuelve (ws, fila por código)."""
    ws = wb.create_sheet(nombre, posicion) if posicion is not None else wb.create_sheet(nombre)
    MES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]
    cols = [L(col0 + m) for m in range(12)]
    totc = L(col0 + 12)
    name = {c: n for c, n, _ in meta}
    # Owner 23-dic-2026: sin sección «Overhead cost of sales»: el costo de ventas del overhead se suma a la línea
    # de overhead del mismo departamento (OH_X + COH_X). La cafetería (crédito de distribución + su costo) netea a 0 y no se ve.
    def _fusion(d):
        d = dict(d)
        for c_ in [x for x in d if x.startswith("COH_")]:
            o_ = "OH_" + c_[4:]
            if o_ in name:
                d[o_] = [float(a or 0) + float(b or 0) for a, b in zip(d.get(o_) or [0] * 12, d.pop(c_) or [0] * 12)]
        return d
    lines = _fusion(lines)
    todas = [_fusion(x) for x in (todas or [lines])]
    vivo = lambda c: any(abs(float(x or 0)) > 0.004 for d in todas for x in (d.get(c) or []))
    val = lambda c, m: float((lines.get(c) or [0] * 12)[m] or 0)
    det = lambda pref: [c for c, _, _ in meta if c.startswith(pref) and vivo(c)]
    revs = [c for c in REV_ORDEN if c in name and vivo(c)] + [c for c in det("REV_") if c not in REV_ORDEN]
    plan = [
        ("REVENUE", revs, ("TOTAL_REVENUES", "TOTAL REVENUES", "sum")),
        ("DEPARTMENTAL EXPENSES", det("OPEX_"), None),
        ("COST OF SALES", det("COS_"), ("TOTAL_OPERATING_EXPENSES", "Total Operating Expenses", "sum2")),
        (None, [], ("OPERATING_PROFIT", "OPERATING PROFIT", [("TOTAL_REVENUES", 1), ("TOTAL_OPERATING_EXPENSES", -1)])),
        ("OVERHEAD EXPENSES", det("OH_") + det("COH_"), ("TOTAL_OVERHEAD_EXPENSES", "Total Overhead Expenses", "sum")),
        (None, [], ("TOTAL_GOP", "GROSS OPERATING PROFIT (GOP)", [("OPERATING_PROFIT", 1), ("TOTAL_OVERHEAD_EXPENSES", -1)])),
        ("NON-OPERATING EXPENSES", [c for c in ("RENT", "MGMT_FEE_3", "MGMT_FEE_5_ROYALTIES", "PROPERTY_INSURANCE", "OTHER_EXPENSES") if c in name],
         ("TOTAL_NON_OP_EXPENSES", "Total Non-Op Expenses", "sum")),
        (None, [], ("EBITDA_BEFORE_CAPITAL", "EBITDA BEFORE CAPITAL", [("TOTAL_GOP", 1), ("TOTAL_NON_OP_EXPENSES", -1)])),
        ("CAPITAL", [c for c in ("CAPITAL_RESERVE", "LARGE_CAPEX") if c in name], ("CAPITAL_EXPENSE", "Total Capital Expense", "sum")),
        (None, [], ("EBITDA_AFTER_CAPITAL", "EBITDA AFTER CAPITAL", [("EBITDA_BEFORE_CAPITAL", 1), ("CAPITAL_EXPENSE", -1)])),
        ("FINANCIAL & DEPRECIATION", [c for c in ("BANK_INTEREST", "LEASINGS_RENTS", "FINANCIAL_LOSSES", "DEPRECIATION", "ASSET_LOSS")
                                     if c in name and (vivo(c) or c == "DEPRECIATION")], None),
        (None, [], ("EBT", "EARNINGS BEFORE TAXES (EBT)", "ebt")),
        (None, [c for c in ("INCOME_TAXES",) if c in name], None),
        (None, [], ("NET_PROFIT", "NET PROFIT", [("EBT", 1), ("INCOME_TAXES", -1)])),
    ]
    _put(ws, "A1", titulo, "16234D", bold=True, size=14)
    _put(ws, "A2", sub, "595959", size=9, italic=True)
    _hdr(ws, 4, 1, ["Concepto"] + [""] * (col0 - 2) + MES + ["Total"])
    row, r = {}, 5
    margen = {}
    fin_dep = []
    for sec, dets, tot in plan:
        if sec:
            r += 1 if r > 5 else 0
            _put(ws, f"A{r}", sec, "16234D", bold=True)
            r += 1
        first = r
        for c in dets:
            row[c] = r
            lab = {"INCOME_TAXES": "Income Taxes"}.get(c, name.get(c, c))
            _put(ws, f"A{r}", "   " + lab.title() if lab.isupper() else "   " + lab)
            for m in range(12):
                _put(ws, f"{cols[m]}{r}", round(val(c, m), 2), BLUE, NUM)
            _put(ws, f"{totc}{r}", f"=SUM({cols[0]}{r}:{cols[11]}{r})", fmt=NUM)
            if sec == "FINANCIAL & DEPRECIATION":
                fin_dep.append(c)
            r += 1
        if tot:
            code, lab, how = tot
            row[code] = r
            strong = code in FUERTES
            _put(ws, f"A{r}", lab, bold=True)
            for m in range(12):
                c_ = cols[m]
                if how == "sum":
                    f = f"=SUM({c_}{first}:{c_}{r - 1})" if r > first else "=0"
                elif how == "sum2":       # dos bloques seguidos (gasto + costo de ventas)
                    f = f"=SUM({c_}{blk_ini}:{c_}{r - 1})"
                elif how == "ebt":
                    f = f"={c_}{row['EBITDA_AFTER_CAPITAL']}" + "".join(f"-{c_}{row[x]}" for x in fin_dep)
                else:
                    f = "=" + "".join(("+" if s > 0 else "-") + f"{c_}{row[p]}" for p, s in how).lstrip("+")
                _put(ws, f"{c_}{r}", f, BLACK, NUM, bold=True)
            _put(ws, f"{totc}{r}", f"=SUM({cols[0]}{r}:{cols[11]}{r})", fmt=NUM, bold=True)
            fillp = PatternFill("solid", fgColor="16234D") if strong else TOT
            for col in range(1, col0 + 13):
                cell = ws.cell(row=r, column=col)
                cell.fill = fillp
                if strong:
                    cell.font = _f(bold=True, color="FFFFFF")
            if code in ("TOTAL_GOP", "EBITDA_BEFORE_CAPITAL", "NET_PROFIT"):
                margen[code] = r
                r += 1
                _put(ws, f"A{r}", "   % sobre revenue", GREY, size=9, italic=True)
                for c_ in cols + [totc]:
                    _put(ws, f"{c_}{r}", f"=IF({c_}{row['TOTAL_REVENUES']}=0,0,{c_}{r - 1}/{c_}{row['TOTAL_REVENUES']})", GREY, '0.0%;(0.0%);"-"', size=9)
            r += 1
        if sec in ("DEPARTMENTAL EXPENSES", "OVERHEAD EXPENSES"):
            blk_ini = first
    # verificación contra FinPlan de los subtotales clave
    r += 1
    _put(ws, f"A{r}", "Control: subtotal de esta hoja − FinPlan (debe ser 0)", bold=True)
    r += 1
    chk_rows = []
    for code, lab in (("TOTAL_REVENUES", "Total revenues"), ("TOTAL_GOP", "GOP"), ("EBITDA_BEFORE_CAPITAL", "EBITDA"), ("NET_PROFIT", "Net profit")):
        _put(ws, f"A{r}", "   " + lab, GREY, size=9)
        for m in range(12):
            _put(ws, f"{cols[m]}{r}", f"=ROUND({cols[m]}{row[code]}-{round(val(code, m), 2)},0)", GREY, NUM, size=9)
        chk_rows.append(r)
        r += 1
    r += 1
    _put(ws, f"A{r}", "Azul = dato de FinPlan; negro = fórmula. Se omiten las líneas en cero. Capital reserve e impuesto de renta "
                      "son dato de FinPlan (reglas propias: reserva por escenario, renta con pérdidas fiscales).", "595959", size=9)
    ws.column_dimensions["A"].width = 40
    for j in range(col0 - 2):
        ws.column_dimensions[L(2 + j)].width = 2
    for c_ in cols:
        ws.column_dimensions[c_].width = 12
    ws.column_dimensions[totc].width = 14
    ws.freeze_panes = f"{cols[0]}5"
    ws.sheet_view.showGridLines = False
    for a, main in ALIAS.items():
        if main in row:
            row[a] = row[main]
    row["_chk"] = chk_rows
    return ws, row


def formato_dolares(wb):
    """Owner, 14-dic-2026: «cualquier negativo debe venir en rojo y entre paréntesis» y
    «debe traer el signo de dólares». Se aplica a toda celda con formato de monto."""
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                f = c.number_format or ""
                if "%" in f and "[Red]" not in f and f.startswith("0.0%"):
                    c.number_format = '0.0%;[Red](0.0%);"-"'
                    continue
                if "#,##0" in f and "%" not in f and "$" not in f:
                    dec = ".00" if "#,##0.00" in f else ""
                    c.number_format = f'"$"#,##0{dec};[Red]("$"#,##0{dec});"-"'


def guia(wb, titulo, filas, posicion=None):
    """Hoja «Cómo auditar» (owner, 14-dic-2026: «que las fórmulas se puedan auditar
    fácilmente para validar los datos»). filas: [(tipo, a, b)] con tipo sec|row|txt."""
    ws = wb.create_sheet("Cómo auditar", posicion) if posicion is not None else wb.create_sheet("Cómo auditar")
    _put(ws, "A1", titulo, "16234D", bold=True, size=14)
    _put(ws, "A2", "Cada cifra se puede seguir hasta su origen: clic en la celda, Ctrl+[ salta a la celda de donde sale "
                   "(Ctrl+] o F5 + Enter para volver). En la cinta: Fórmulas → Rastrear precedentes / dependientes.", "595959", size=9, italic=True)
    r = 4
    for tipo, a, b in filas:
        if tipo == "sec":
            r += 1
            _put(ws, f"A{r}", a, "FFFFFF", bold=True, fill=HDR)
            ws.cell(row=r, column=2).fill = HDR
            if b:
                _put(ws, f"B{r}", b, "FFFFFF", bold=True, fill=HDR)
        elif tipo == "row":
            _put(ws, f"A{r}", a, bold=True)
            _put(ws, f"B{r}", b)
        else:
            _put(ws, f"A{r}", a, "595959", size=9)
        ws.cell(row=r, column=2).alignment = Alignment(wrap_text=True, vertical="top")
        ws.cell(row=r, column=1).alignment = Alignment(wrap_text=True, vertical="top")
        r += 1
    _put(ws, "A3", "Azul = dato de FinPlan  ·  Negro = fórmula  ·  Verde = enlace a otra pestaña  ·  Amarillo = control (debe dar 0)", bold=True)
    ws.column_dimensions["A"].width = 44
    ws.column_dimensions["B"].width = 110
    ws.sheet_view.showGridLines = False
    return ws
