# Textos por versión — exec al final de build_gen.py
if KEY != "W":
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and not c.value.startswith("="):
                    v = c.value.replace("Budget 2027 · Working", LABEL).replace("Budget 2027 Working", LABEL)
                    if v != c.value:
                        c.value = v
    S["A2"].value = (f"Celdas AZULES = datos de entrada. Todo lo demás es fórmula. P&L: FinPlan · {LABEL}. "
                     f"Criterios de caja y caja inicial: {CRIT_DE} (owner 14-dic-2026: todas las versiones corren con los mismos criterios y arrancan con la misma caja; solo cambian los montos).")
for ws in wb.worksheets:
    for ref in ("A1", "A2"):
        c = ws[ref]
        if isinstance(c.value, str) and "12-dic-2026" in c.value:
            c.value = c.value.replace("12-dic-2026", "14-dic-2026")
