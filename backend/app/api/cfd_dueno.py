"""Tres tabs del Cash Flow Directo para justificarle al dueño los supuestos.

Owner 2026-12-14: «estos tabs son los suficientes para poder justificar a un dueño todos
los supuestos» → faltaban (1) los SUPUESTOS a la vista con su fuente, (2) el PUENTE de la
utilidad neta del P&L a la caja, conciliado contra el método directo, y (3) CAPEX y
FINANCIAMIENTO en su propio tab. No hay cálculo nuevo: todo sale del P&L, del flujo
indirecto y del resultado del directo que la pantalla ya muestra.
"""
from __future__ import annotations


def _z(n=12):
    return [0.0] * n


def _row(label, values, kind="data", **kw):
    vals = [round(float(v or 0), 2) for v in values]
    return {"label": label, "values": vals, "full_year": round(sum(vals), 2), "kind": kind, **kw}


def _sec(label):
    return {"label": label, "values": _z(), "full_year": 0, "kind": "section"}


def tabs_dueno(result: dict, indirecto: dict, pl: dict, params: dict, opening: float,
               idioma: str = "es", year: int | None = None) -> dict:
    en = (idioma or "es").lower().startswith("en")
    T = (lambda es, e: e) if en else (lambda es, e: es)
    rows = {r.get("key"): r for r in (indirecto.get("rows") or []) if r.get("key")}
    if "OTH_OTHER" in rows:   # en CWL es el seguro: pago semestral − gasto mensual del P&L
        rows["OTH_OTHER"] = {**rows["OTH_OTHER"], "label": T("Otros: seguro prepagado (pago semestral − gasto mensual del P&L)",
                                                              "Other: prepaid insurance (semi-annual payment − monthly P&L expense)")}
    v = lambda k: [float(x or 0) for x in ((rows.get(k) or {}).get("values") or _z())[:12]] + _z(max(0, 12 - len((rows.get(k) or {}).get("values") or [])))
    P = lambda c: [float(x or 0) for x in (pl.get(c) or _z())[:12]]
    res = result.get("resumen") or []
    by_lk = {r.get("label_key"): r for r in res if r.get("label_key")}
    rv = lambda lk: [float(x or 0) for x in ((by_lk.get(lk) or {}).get("values") or _z())]

    # ── 1. PUENTE: utilidad neta → caja ─────────────────────────────────────
    np_, tax, dep, fin, cap = P("NET_PROFIT"), P("INCOME_TAXES"), P("TOTAL_DEPRECIATIONS"), P("FINANCIAL_EXPENSES"), P("CAPITAL_EXPENSE")
    noi = v("NET_OPERATING_INCOME")
    ebitda = [np_[i] + tax[i] + dep[i] + fin[i] + cap[i] for i in range(12)]
    puente = [_sec(T("A. De la utilidad neta del P&L al EBITDA (lo que no es caja se suma de vuelta)",
                     "A. From P&L net profit to EBITDA (non-cash items added back)")),
              _row(T("Utilidad neta (Net Profit del P&L)", "Net Profit (P&L)"), np_),
              _row(T("(+) Impuesto de renta devengado (se paga cuando se liquida)", "(+) Accrued income tax (paid when settled)"), tax),
              _row(T("(+) Depreciación (no sale de caja)", "(+) Depreciation (non-cash)"), dep),
              _row(T("(+) Gastos financieros", "(+) Financial expenses"), fin),
              _row(T("(+) Reserva de capital 4% (sale de caja como capex, abajo)", "(+) 4% capital reserve (leaves as capex, below)"), cap),
              _row(T("= EBITDA antes de capital (Net Operating Income)", "= EBITDA before capital (Net Operating Income)"), ebitda, "sub"),
              _row(T("   Control: vs Net Operating Income del flujo indirecto (debe ser 0)", "   Check: vs indirect Net Operating Income (must be 0)"),
                   [round(ebitda[i] - noi[i]) for i in range(12)], "memo"),
              _sec(T("B. Cambios de balance (capital de trabajo): la plata que entra o sale antes o después del P&L",
                     "B. Balance sheet changes (working capital): cash that moves before or after the P&L"))]
    wc_keys = [k for k, r in rows.items() if k.startswith("WC_")]
    wc_tot = _z()
    for k in wc_keys:
        vals = v(k)
        wc_tot = [wc_tot[i] + vals[i] for i in range(12)]
        puente.append(_row(rows[k].get("label") or k, vals))
    puente.append(_row(T("= Subtotal cambios de balance", "= Balance sheet changes subtotal"), wc_tot, "sub"))
    puente.append(_sec(T("C. Inversión y otros movimientos", "C. Investment and other movements")))
    capex = v("SUBTOTAL_CAPEX")
    puente.append(_row(T("(−) Capex (ver tab Capex y financiamiento)", "(−) Capex (see Capex & financing tab)"), [-x for x in capex]))
    oth_tot = _z()
    for k, r in rows.items():
        if k.startswith("OTH_"):
            vals = v(k)
            oth_tot = [oth_tot[i] + vals[i] for i in range(12)]
            puente.append(_row(r.get("label") or k, vals))
    neto_ind = [noi[i] - capex[i] + wc_tot[i] + oth_tot[i] for i in range(12)]
    puente.append(_row(T("▶ VARIACIÓN DE CAJA — método indirecto", "▶ NET CHANGE IN CASH — indirect method"), neto_ind, "total_strong"))
    neto_dir = rv("flujo_neto_total")
    puente += [_sec(T("D. Conciliación con el método directo", "D. Reconciliation with the direct method")),
               _row(T("Flujo neto total — método directo (tab Resumen)", "Total net flow — direct method (Summary tab)"), neto_dir),
               _row(T("Diferencia (debe ser 0)", "Difference (must be 0)"), [round(neto_dir[i] - neto_ind[i]) for i in range(12)], "total")]

    # ── 2. CAPEX Y FINANCIAMIENTO ───────────────────────────────────────────
    capf = [_sec(T("A. Capex del presupuesto (flujo indirecto)", "A. Budget capex (indirect cash flow)"))]
    for k in ("CAPEX_PREV", "CAPEX_NEW", "CAPEX_SMALL", "CAPEX_LARGE"):
        if k in rows:
            capf.append(_row(rows[k].get("label") or k, v(k)))
    capf.append(_row(T("= Total capex", "= Total capex"), capex, "sub"))
    capf.append(_row(T("   Referencia: reserva de capital 4% en el P&L", "   Reference: 4% capital reserve in the P&L"), cap, "memo"))
    capf.append(_sec(T("B. Capital, préstamos y ajustes cargados a mano en el Resumen", "B. Capital, loans and adjustments entered by hand in the Summary")))
    man_tot = _z()
    for r in res:
        if r.get("key") and r.get("kind") == "input":
            vals = [float(x or 0) for x in r.get("values") or _z()]
            sg = -1 if r["key"] in ("CAP_CAPEX", "CAP_RESERVA", "CAP_OTRO", "FIN_SERVICIO", "FIN_INTERES", "FIN_DISTRIB", "ADJ_SALIDA") else 1
            man_tot = [man_tot[i] + sg * vals[i] for i in range(12)]
            capf.append(_row(r.get("label", "").strip(), vals, label_key=r.get("label_key")))
    capf.append(_row(T("= Efecto neto en caja de lo manual", "= Net cash effect of manual entries"), man_tot, "sub"))
    capf.append(_sec(T("C. Otros movimientos del flujo indirecto", "C. Other movements from the indirect cash flow")))
    for k, r in rows.items():
        if k.startswith("OTH_"):
            capf.append(_row(r.get("label") or k, v(k)))
    capf.append(_row(T("= Subtotal otros movimientos", "= Other movements subtotal"), oth_tot, "sub"))
    capf.append(_row(T("▶ TOTAL INVERSIÓN, FINANCIAMIENTO Y OTROS", "▶ TOTAL INVESTMENT, FINANCING AND OTHER"),
                     [-capex[i] + man_tot[i] + oth_tot[i] for i in range(12)], "total_strong"))
    capf.append(_sec(T("D. Posición de caja", "D. Cash position")))
    ini, fin_c = rv("saldo_inicial_de_caja"), rv("saldo_final_de_caja")
    r_ini = _row(T("Saldo inicial de caja", "Opening cash"), ini, "cash")
    r_ini["full_year"] = ini[0] if ini else 0
    r_fin = _row(T("Saldo final de caja", "Ending cash"), fin_c, "total_strong")
    r_fin["full_year"] = fin_c[-1] if fin_c else 0
    capf += [r_ini, r_fin]

    # ── 3. SUPUESTOS ────────────────────────────────────────────────────────
    p = params or {}
    g = lambda k, d=0: p.get(k, d) if p.get(k) is not None else d
    S = []
    def add(grupo, label, valor, tipo, fuente):
        S.append({"grupo": grupo, "label": label, "valor": valor, "tipo": tipo, "fuente": fuente})
    GC, GP, GN, GI, GO = (T("Caja inicial", "Opening cash"), T("Cobros", "Collections"), T("Pagos", "Payments"),
                          T("Impuestos", "Taxes"), T("Inversión y otros", "Investment & other"))
    add(GC, T("Caja inicial del año", "Opening cash for the year"), opening, "usd",
        T("Cierre de diciembre del año anterior: balance real del último mes cerrado + proyección de los meses que faltan (Forecast vigente).",
          "Prior-year December close: actual balance of the last closed month + projection of the remaining months (current Forecast)."))
    add(GP, T("Factor bruto del depósito", "Deposit gross-up factor"), g("dep_gross_factor", 1), "x",
        T("Depósito bruto ÷ revenue neto. Medido en Opera (deposit ledger 2026): el depósito incluye IVA y servicio.",
          "Gross deposit ÷ net revenue. Measured in Opera (2026 deposit ledger): deposits include VAT and service."))
    add(GP, T("Depósito del mismo mes (% del revenue)", "Same-month deposit (% of revenue)"), g("dep_same_month"), "pct",
        T("Reservas que pagan en el mismo mes de la estadía (estudio Opera 2026).", "Bookings paid in the stay month (Opera 2026 study)."))
    add(GP, T("Retención de depósitos", "Deposit holdback"), g("retention"), "pct",
        T("Parte del depósito que retiene el procesador y libera el mes siguiente. 0% según el estudio de Opera.",
          "Share held by the processor and released next month. 0% per the Opera study."))
    add(GP, T("% del cobro con tarjeta", "% collected by card"), g("card_pct"), "pct",
        T("Opera 2026: cobros con tarjeta (incl. BAC Compra Click) ÷ cobros totales.", "Opera 2026: card collections (incl. BAC Compra Click) ÷ total collections."))
    add(GP, T("Retención de IVA en tarjeta", "Card VAT withholding"), g("card_iva_ret"), "pct",
        T("El adquirente retiene IVA sobre lo cobrado con tarjeta; es crédito fiscal (tab Impuestos).",
          "The acquirer withholds VAT on card collections; it is a tax credit (Taxes tab)."))
    add(GP, T("Retención de renta en tarjeta", "Card income-tax withholding"), g("card_renta_ret"), "pct",
        T("Retención de renta del adquirente; es anticipo del impuesto de renta.", "Acquirer income-tax withholding; an advance on income tax."))
    add(GP, T("Servicio 10% A&B", "10% F&B service charge"), g("service_rate"), "pct",
        T("Ley: 10% sobre alimentos y bebidas, se cobra al huésped y se paga a los empleados.", "By law: 10% on F&B, charged to guests and paid to staff."))
    add(GP, T("Matriz de cobro", "Collection matrix"), T("ver tabla abajo", "see table below"), "txt",
        T("% del revenue de cada mes de estadía según cuándo se cobra (estudio de depósitos Opera 2026 + reglas del owner).",
          "% of each stay month's revenue by when it is collected (Opera 2026 deposit study + owner rules)."))
    add(GN, T("Proveedores pagados el mismo mes", "Suppliers paid in the same month"), g("ap_same_pct"), "pct",
        T("El resto se paga el mes siguiente (criterio del modelo 2026).", "The rest is paid next month (2026 model criterion)."))
    add(GN, T("Factura de planilla pagada el mes siguiente", "Payroll invoice paid next month"), g("payroll_next_pct", 1), "pct",
        T("Owner 12-dic-2026: la factura de payroll se paga 100% el mes siguiente.", "Owner 12-Dec-2026: the payroll invoice is paid 100% next month."))
    add(GN, T("Management fee", "Management fee"), g("honorarios_pct"), "pct",
        T("3% del revenue (mínimo según contrato); se paga 100% el mes siguiente (owner 13-dic-2026).",
          "3% of revenue (contract minimum applies); paid 100% next month (owner 13-Dec-2026)."))
    add(GN, T("Rezago del pago del servicio 10%", "10% service payout lag"), g("service_lag", 1), "int",
        T("Meses entre el cobro al huésped y el pago a los empleados.", "Months between collection from guests and payout to staff."))
    add(GN, T("Mes de pago del aguinaldo", "Christmas bonus (aguinaldo) pay month"), g("aguinaldo_pay_month", 12), "int",
        T("Diciembre: paga el período dic del año anterior a nov. Se provisiona cada mes en el P&L.",
          "December: covers Dec of the prior year to Nov. Accrued monthly in the P&L."))
    add(GN, T("CCSS patronal", "Employer social security (CCSS)"), g("ccss_rate"), "pct", T("Tasa legal vigente.", "Current statutory rate."))
    add(GN, T("CCSS obrera (se retiene al empleado)", "Employee social security (withheld)"), g("ccss_obrera_rate"), "pct", T("Tasa legal vigente.", "Current statutory rate."))
    add(GN, T("Seguro: pago cada N meses", "Insurance: paid every N months"), g("seguro_pago_meses", 6), "int",
        T("Owner 13-dic-2026: prepago semestral; el gasto mensual va en el P&L y la caja sale en el mes de pago.",
          "Owner 13-Dec-2026: paid semi-annually; monthly expense in the P&L, cash leaves in the pay month."))
    add(GI, T("Tasa de IVA", "VAT rate"), g("iva_rate"), "pct",
        T("13% general. El IVA de ventas menos el de compras y las retenciones se remite el mes siguiente; si da a favor, se arrastra.",
          "13% standard. Sales VAT less purchase VAT and withholdings is remitted next month; credits carry forward."))
    add(GI, T("Tasa de impuesto de renta", "Income tax rate"), g("renta_tasa"), "pct",
        T("Se devenga en el P&L; la caja sale solo cuando se liquida.", "Accrued in the P&L; cash leaves only on settlement."))
    add(GI, T("Impuesto de renta pagado en el año", "Income tax paid in the year"), g("renta_pago_manual"), "usd",
        T("Owner 13-dic-2026: 0 porque 2026 cierra en pérdida.", "Owner 13-Dec-2026: 0 because 2026 closes at a loss."))
    add(GO, T("Capex: reserva de reposición", "Capex: replacement reserve"), sum(cap), "usd",
        T("4% del revenue (reserva de capital del P&L) + proyectos aprobados, nuevos y pequeños cargados en el Cash Flow Budget.",
          "4% of revenue (P&L capital reserve) + approved, new and small projects entered in the Cash Flow Budget."))
    add(GO, T("Préstamos, distribuciones y ajustes", "Loans, distributions and adjustments"), sum(abs(x) for x in man_tot), "usd",
        T("Solo lo que se carga a mano en el Resumen (tab Capex y financiamiento).", "Only what is entered by hand in the Summary (Capex & financing tab)."))
    tm = p.get("timing_matrix") or []
    matriz = {"columnas": [T("4 meses antes", "4 months before"), T("3 meses antes", "3 months before"), T("2 meses antes", "2 months before"),
                           T("1 mes antes", "1 month before"), T("Mismo mes", "Same month"), T("Mes siguiente (crédito)", "Next month (credit)")],
              "filas": [[round(float(x or 0), 4) for x in fila] for fila in tm]}
    return {"supuestos": S, "matriz_cobro": matriz, "puente": puente, "capex_fin": capf}
