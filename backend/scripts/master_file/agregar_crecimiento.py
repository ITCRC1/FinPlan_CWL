# -*- coding: utf-8 -*-
"""AM24 Owner Growth: la primera página del dueño, dentro del Master File.

Owner, 2026-11-28: *«debe ser un análisis para el dueño, para que tenga visión
de qué tanto crecen sus ingresos, noches y ocupación y qué tanto crecen sus
costos totales, gastos totales y planilla total. Cuánto FTE por mes»*. Y sobre
el Master File: *«basate en lo que ya hemos creado y si crees que podemos usar y
mejorar este también»*.

Lee SOLO las tablas que el libro ya baja de FinPlan (tMotor, tGL, tPosiciones)
y los totales de 'AM01 Rooms KPIs', con las mismas definiciones de AM10 (los
departamentos de allocation 0220 y 0161 fuera, que es lo que hace cuadrar
costo + planilla + opex con el P&L). Las versiones son los nombres ver_A25 /
ver_F26 / ver_B27 / ver_B26 de 'AM98 Versions'.

Bloques:
  A.1 Crecimiento anual: A25 · F26 · B27, crecimiento % de cada salto y Δ $.
      Tres frases que dicen la brecha ingreso vs gasto, noches vs planilla.
  A.2 Por noche ocupada.
  A.3 Índice (A25 = 100) con gráfico.
  A.4 FTE por mes: B27 y B26 Final de las posiciones; F26 y A25 a mano (FinPlan
      no guarda FTE de forecast ni de actual), noches, FTE por 100 noches,
      planilla y planilla por FTE; y el FTE del B27 por departamento.
  Control: gasto total − (ingreso − GOP) = 0.

Lo que el owner escribe en las filas amarillas sobrevive a una nueva corrida.

Uso: python agregar_crecimiento.py <master.xlsx>   (edita y guarda ese archivo)
"""
import os
import sys

import win32com.client as w

LIBRO = os.path.normpath(sys.argv[1])
HOJA = "AM24 Owner Growth"
MESES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
MC = [chr(ord("C") + i) for i in range(12)]          # C..N, como AM01
VERS = [("A25", "ver_A25"), ("F26", "ver_F26"), ("B27", "ver_B27")]
COL = {"A25": "C", "F26": "D", "B27": "E"}           # tabla anual
AM01 = {"avail": {"B27": 9, "F26": 34, "A25": 59}, "occ": {"B27": 10, "F26": 35, "A25": 60},
        "guests": {"B27": 11, "F26": 36, "A25": 61}, "villas_occ": {"B27": 25, "F26": 50, "A25": 75}}
EXCL = '{"0220","0161"}'
USD, USD0, N1, PCT, IDX = '#,##0.00;(#,##0.00);"-"', '#,##0;(#,##0);"-"', '#,##0.0;(#,##0.0);"-"', '0.0%;-0.0%;"-"', '0'
AMARILLO, AZUL, GRIS, VERDE = 0xCCF2FF, 0x5F3A1E, 0xF2F2F2, 0xE4F1E8


def motor(ver, linea, col=13):
    lineas = linea if isinstance(linea, (list, tuple)) else [linea]
    arr = "{" + ",".join(f'"{x}"' for x in lineas) + "}"
    return f'IFERROR(SUM(SUMIFS(INDEX(tMotor[[M01]:[Annual]],0,{col}),tMotor[Etiqueta],{ver},tMotor[Linea],{arr})),0)'


def gl(ver, cat, col=13):
    return (f'(IFERROR(SUMIFS(INDEX(tGL[[M01]:[Annual]],0,{col}),tGL[Etiqueta],{ver},tGL[Category],"{cat}"),0)'
            f'-IFERROR(SUM(SUMIFS(INDEX(tGL[[M01]:[Annual]],0,{col}),tGL[Etiqueta],{ver},tGL[Category],"{cat}",tGL[Dept code],{EXCL})),0))')


def am01(cual, v, col="O"):
    return f"'AM01 Rooms KPIs'!{col}{AM01[cual][v]}"


xl = w.DispatchEx("Excel.Application")
xl.Visible = False; xl.DisplayAlerts = False; xl.AskToUpdateLinks = False
# ⚠️ Excel en español invierte punto y coma si el formato va en inglés: 3.093.799
# salía «3093799,338.10» y 58,5% salía 5,8%. Se escribe en el idioma de Excel.
_intl = xl.International          # pywin32 lo devuelve entero: índice 0 = constante 1
DEC, MIL = _intl[3 - 1], _intl[4 - 1]   # xlDecimalSeparator = 3, xlThousandsSeparator = 4
print('separadores de Excel:', repr(DEC), repr(MIL))


def loc(fmt: str) -> str:
    # translate cambia los dos signos a la vez: coma -> miles, punto -> decimal.
    return fmt.translate(str.maketrans({",": MIL, ".": DEC}))


wb = xl.Workbooks.Open(LIBRO, 0)
try:
    xl.Calculation = -4135
    # Lo que el owner haya escrito en las filas amarillas, para devolverlo.
    guardado = {}
    for s in list(wb.Worksheets):
        if s.Name == HOJA:
            for r in range(1, s.UsedRange.Row + s.UsedRange.Rows.Count + 1):
                if str(s.Cells(r, 2).Value or "").startswith("FTE — ") and "type" in str(s.Cells(r, 2).Value):
                    guardado[str(s.Cells(r, 2).Value)] = [s.Cells(r, 3 + i).Value for i in range(12)]
            s.Delete()
    antes = wb.Worksheets("AM97 Controls")
    ws = wb.Worksheets.Add(antes)
    ws.Name = HOJA
    ws.Cells.Font.Name = "Calibri"; ws.Cells.Font.Size = 10
    ws.Columns(1).ColumnWidth = 2; ws.Columns(2).ColumnWidth = 52
    for c in range(3, 17):
        ws.Columns(c).ColumnWidth = 13

    def titulo(r, t, sub=None):
        ws.Cells(r, 2).Value = t; ws.Cells(r, 2).Font.Bold = True; ws.Cells(r, 2).Font.Size = 12
        if sub:
            ws.Cells(r + 1, 2).Value = sub; ws.Cells(r + 1, 2).Font.Italic = True; ws.Cells(r + 1, 2).Font.Color = 0x808080

    def encabezado(r, textos, desde=2):
        for i, t in enumerate(textos):
            c = ws.Cells(r, desde + i)
            c.Formula = t if str(t).startswith("=") else t
            c.Font.Bold = True; c.Font.Color = 0xFFFFFF; c.Interior.Color = AZUL; c.WrapText = True
        ws.Rows(r).RowHeight = 30

    ws.Cells(1, 2).Value = "CWL · Owner view — growth: what comes in vs what goes out"
    ws.Cells(1, 2).Font.Bold = True; ws.Cells(1, 2).Font.Size = 14
    ws.Cells(2, 2).Value = ("Read this page first. Everything comes from the tables this file downloads from FinPlan "
                            "(Data → Refresh All). Total expenses = cost of sales + payroll + opex of every department, "
                            "without the allocation centres (cafeteria 0220, laundry 0161) — the same total the P&L uses: revenue − GOP.")
    ws.Cells(2, 2).WrapText = False; ws.Cells(2, 2).Font.Italic = True

    # ── A.1 Crecimiento anual ───────────────────────────────────────────
    r0 = 4
    titulo(r0, "A.1 · Growth — full year")
    encabezado(r0 + 1, ["Line", "=ver_A25", "=ver_F26", "=ver_B27",
                        '="Growth "&ver_F26&" vs "&ver_A25', '="Growth "&ver_B27&" vs "&ver_F26',
                        '="Δ $ "&ver_B27&" − "&ver_F26'])
    filas = {}
    defs = [
        ("sec", "What comes in"),
        ("rev", "Total revenue", lambda v, x: motor(x, "TOTAL_REVENUES"), USD, "pct"),
        ("rooms", "   Rooms revenue", lambda v, x: motor(x, ["REV_ROOMS", "REV_ROOMS_OTHER"]), USD, "pct"),
        ("villas", "      of which Villas", lambda v, x: f'IFERROR(-SUM(SUMIFS(INDEX(tGL[[M01]:[Annual]],0,13),tGL[Etiqueta],{x},tGL[Category],"REVENUE",tGL[Dept code],{{"0115","0116"}})),0)', USD, "pct"),
        ("nonrooms", "   Non-room revenue (F&B, tours, transport, spa…)", None, USD, "pct"),
        ("avail", "Available room nights", lambda v, x: am01("avail", v), USD0, "pct"),
        ("occ", "Occupied room nights", lambda v, x: am01("occ", v), N1, "pct"),
        ("vocc", "   of which Villas", lambda v, x: am01("villas_occ", v), N1, "pct"),
        ("occpct", "Occupancy %", None, PCT, "pts"),
        ("adr", "ADR (rooms revenue ÷ occupied nights)", None, USD, "pct"),
        ("guests", "Guests (guest-nights)", lambda v, x: am01("guests", v), N1, "pct"),
        ("sec", "What goes out"),
        ("cos", "Cost of sales (class 5)", lambda v, x: gl(x, "COST_OF_SALES"), USD, "pct"),
        ("pay", "Payroll (class 6, all departments)", lambda v, x: gl(x, "PAYROLL"), USD, "pct"),
        ("opex", "Operating expenses (class 7)", lambda v, x: gl(x, "OPERATING_EXPENSES"), USD, "pct"),
        ("resid", "Allocation centres not fully distributed (cafeteria 0220 + laundry 0161; should be 0)",
         lambda v, x: f'IFERROR(SUM(SUMIFS(INDEX(tGL[[M01]:[Annual]],0,13),tGL[Etiqueta],{x},tGL[Dept code],{EXCL},tGL[Category],{{"COST_OF_SALES";"PAYROLL";"OPERATING_EXPENSES";"ALLOCATIONS"}})),0)', USD, "abs"),
        ("tot", "TOTAL EXPENSES = cost + payroll + opex (+ residue)", None, USD, "pct"),
        ("sec", "What is left"),
        ("gop", "GOP (what operations leave)", lambda v, x: motor(x, "TOTAL_GOP"), USD, "pct"),
        ("gopm", "GOP margin %", None, PCT, "pts"),
        ("fees", "Management fees (+ royalties)", lambda v, x: motor(x, ["MGMT_FEE_3", "MGMT_FEE_5_ROYALTIES"]), USD, "pct"),
        ("net", "Net profit", lambda v, x: motor(x, "NET_PROFIT"), USD, "pct"),
        ("netm", "Net margin %", None, PCT, "pts"),
        ("fte", "FTE — average of the year (A.4)", None, N1, "pct"),
    ]
    r = r0 + 1
    for d in defs:
        r += 1
        if d[0] == "sec":
            ws.Cells(r, 2).Value = d[1]; ws.Cells(r, 2).Font.Bold = True
            ws.Range(ws.Cells(r, 2), ws.Cells(r, 8)).Interior.Color = GRIS
            continue
        clave, etiqueta, fn, fmt, tipo = d
        filas[clave] = r
        ws.Cells(r, 2).Value = etiqueta
        for v, x in VERS:
            if fn:
                ws.Range(f"{COL[v]}{r}").Formula = "=" + fn(v, x)
        ws.Range(f"C{r}:E{r}").NumberFormatLocal = loc(fmt)
        if tipo == "pct":
            # Sobre una base negativa (GOP o utilidad en pérdida) un % no dice nada: «n/m».
            ws.Range(f"F{r}").Formula = f'=IF(C{r}="","",IF(N(C{r})<=0,"n/m",D{r}/C{r}-1))'
            ws.Range(f"G{r}").Formula = f'=IF(D{r}="","",IF(N(D{r})<=0,"n/m",E{r}/D{r}-1))'
            ws.Range(f"F{r}:G{r}").NumberFormatLocal = loc(PCT)
            ws.Range(f"F{r}:G{r}").HorizontalAlignment = -4152
            ws.Range(f"H{r}").Formula = f'=IF(OR(D{r}="",E{r}=""),"",E{r}-D{r})'; ws.Range(f"H{r}").NumberFormatLocal = loc(fmt)
        elif tipo == "abs":
            ws.Range(f"H{r}").Formula = f'=IF(OR(D{r}="",E{r}=""),"",E{r}-D{r})'
            ws.Range(f"H{r}").NumberFormatLocal = loc(fmt)
        else:   # puntos porcentuales
            ws.Range(f"F{r}").Formula = f"=(D{r}-C{r})*100"
            ws.Range(f"G{r}").Formula = f"=(E{r}-D{r})*100"
            ws.Range(f"F{r}:G{r}").NumberFormatLocal = loc('0.0" pts";-0.0" pts"')
    f = filas
    for c in "CDE":
        ws.Range(f"{c}{f['nonrooms']}").Formula = f"={c}{f['rev']}-{c}{f['rooms']}"
        ws.Range(f"{c}{f['occpct']}").Formula = f'=IF(N({c}{f["avail"]})=0,"",{c}{f["occ"]}/{c}{f["avail"]})'
        ws.Range(f"{c}{f['adr']}").Formula = f'=IF(N({c}{f["occ"]})=0,"",{c}{f["rooms"]}/{c}{f["occ"]})'
        ws.Range(f"{c}{f['tot']}").Formula = f"={c}{f['cos']}+{c}{f['pay']}+{c}{f['opex']}+{c}{f['resid']}"
        ws.Range(f"{c}{f['gopm']}").Formula = f'=IF(N({c}{f["rev"]})=0,"",{c}{f["gop"]}/{c}{f["rev"]})'
        ws.Range(f"{c}{f['netm']}").Formula = f'=IF(N({c}{f["rev"]})=0,"",{c}{f["net"]}/{c}{f["rev"]})'
    for k in ("tot", "rev", "gop", "net"):
        ws.Range(f"B{f[k]}:H{f[k]}").Font.Bold = True
    ws.Range(f"B{f['tot']}:H{f['tot']}").Interior.Color = VERDE
    fin_a1 = r

    # Las tres frases (sin TEXT(): su formato depende del idioma de Excel)
    def pc(celda):
        return f'ROUND({celda}*100,1)&"%"'
    r = fin_a1 + 2
    ws.Cells(r, 2).Value = "What the owner has to see"; ws.Cells(r, 2).Font.Bold = True
    frases = [
        f'="Revenue grows "&{pc("G"+str(f["rev"]))}&" and total expenses "&{pc("G"+str(f["tot"]))}&" ("&ver_B27&" vs "&ver_F26&"): "&IF(G{f["rev"]}>=G{f["tot"]},"revenue grows faster — the hotel gains efficiency by "&ROUND((G{f["rev"]}-G{f["tot"]})*100,1)&" pts.","expenses grow faster — the hotel loses efficiency by "&ROUND((G{f["tot"]}-G{f["rev"]})*100,1)&" pts.")',
        f'="Occupied nights grow "&{pc("G"+str(f["occ"]))}&" and payroll "&{pc("G"+str(f["pay"]))}&"; average FTE goes from "&IF(N(D{f["fte"]})=0,"(not typed)",ROUND(D{f["fte"]},1))&" to "&ROUND(E{f["fte"]},1)&"."',
        f'="Cost of sales grows "&{pc("G"+str(f["cos"]))}&" against revenue "&{pc("G"+str(f["rev"]))}&": "&IF(G{f["cos"]}<=G{f["rev"]},"the cost follows revenue or better.","the cost grows faster than what it sells.")',
        f'="Same view one year back ("&ver_F26&" vs "&ver_A25&"): revenue "&{pc("F"+str(f["rev"]))}&", total expenses "&{pc("F"+str(f["tot"]))}&", payroll "&{pc("F"+str(f["pay"]))}&", occupied nights "&{pc("F"+str(f["occ"]))}&"."',
    ]
    for t in frases:
        r += 1
        ws.Range(f"B{r}").Formula = t; ws.Range(f"B{r}").Font.Size = 11; ws.Range(f"B{r}").Font.Bold = True
    r += 1
    ws.Range(f"B{r}").Formula = (f'="Control (must be 0): total expenses − (revenue − GOP) = "&ROUND(E{f["tot"]}-(E{f["rev"]}-E{f["gop"]}),2)'
                                 f'&" · "&ROUND(D{f["tot"]}-(D{f["rev"]}-D{f["gop"]}),2)&" · "&ROUND(C{f["tot"]}-(C{f["rev"]}-C{f["gop"]}),2)')
    ws.Range(f"B{r}").Font.Color = 0x808080
    fila_control = r

    # ── A.2 Por noche ocupada ───────────────────────────────────────────
    r += 2
    titulo(r, "A.2 · Per occupied room night", "Is growth coming from volume, or does each night cost more?")
    r += 2
    encabezado(r, ["Per occupied night", "=ver_A25", "=ver_F26", "=ver_B27",
                   '="Growth "&ver_F26&" vs "&ver_A25', '="Growth "&ver_B27&" vs "&ver_F26'])
    for k, et in (("rev", "Revenue"), ("cos", "Cost of sales"), ("pay", "Payroll"), ("opex", "Opex"),
                  ("tot", "TOTAL EXPENSES"), ("gop", "GOP")):
        r += 1
        ws.Cells(r, 2).Value = et
        for c in "CDE":
            ws.Range(f"{c}{r}").Formula = f'=IF(N({c}{f["occ"]})=0,"",{c}{f[k]}/{c}{f["occ"]})'
        ws.Range(f"C{r}:E{r}").NumberFormatLocal = loc(USD)
        ws.Range(f"F{r}").Formula = f'=IFERROR(D{r}/C{r}-1,"")'
        ws.Range(f"G{r}").Formula = f'=IFERROR(E{r}/D{r}-1,"")'
        ws.Range(f"F{r}:G{r}").NumberFormatLocal = loc(PCT)
        if k in ("tot", "gop"):
            ws.Range(f"B{r}:G{r}").Font.Bold = True

    # ── A.3 Índice ──────────────────────────────────────────────────────
    r += 2
    titulo(r, "A.3 · Index (first year = 100)", "Which grows faster: what comes in or what goes out")
    r += 2
    encabezado(r, ["Index", "=ver_A25", "=ver_F26", "=ver_B27"])
    idx_ini = r
    for k, et in (("rev", "Total revenue"), ("occ", "Occupied room nights"), ("tot", "Total expenses"), ("pay", "Payroll")):
        r += 1
        ws.Cells(r, 2).Value = et
        for c in "CDE":
            ws.Range(f"{c}{r}").Formula = f'=IF(N($C{f[k]})=0,"",{c}{f[k]}/$C{f[k]}*100)'
        ws.Range(f"C{r}:E{r}").NumberFormatLocal = loc(IDX)
    idx_fin = r
    graf = ws.ChartObjects().Add(ws.Range("J5").Left, ws.Range("J5").Top, 520, 280)
    ch = graf.Chart
    ch.ChartType = 51   # columnas agrupadas
    ch.SetSourceData(ws.Range(f"B{idx_ini}:E{idx_fin}"), 1)   # series por fila
    ch.HasTitle = True
    ch.ChartTitle.Text = "Growth index (first year = 100)"

    # ── A.4 FTE por mes ─────────────────────────────────────────────────
    r += 2
    titulo(r, "A.4 · FTE by month",
           "Budget FTE comes from the payroll positions. FinPlan keeps no FTE for the Forecast or the Actual: "
           "type them in the yellow rows (they survive a rebuild).")
    r += 2
    encabezado(r, ["Month"] + MESES + ["Average / FY"])
    fila = {}

    def fila_meses(clave, etiqueta, formula_mes, fmt, agregado="avg", entrada=False):
        nonlocal_r = fila_meses.r + 1
        fila_meses.r = nonlocal_r
        fila[clave] = nonlocal_r
        ws.Cells(nonlocal_r, 2).Value = etiqueta
        for i, c in enumerate(MC):
            if entrada:
                ws.Range(f"{c}{nonlocal_r}").Interior.Color = AMARILLO
            elif formula_mes:
                ws.Range(f"{c}{nonlocal_r}").Formula = "=" + formula_mes(i, c)
        ws.Range(f"C{nonlocal_r}:O{nonlocal_r}").NumberFormatLocal = loc(fmt)
        if agregado == "avg":
            ws.Range(f"O{nonlocal_r}").Formula = f'=IF(COUNT(C{nonlocal_r}:N{nonlocal_r})=0,"",AVERAGE(C{nonlocal_r}:N{nonlocal_r}))'
        elif agregado == "sum":
            ws.Range(f"O{nonlocal_r}").Formula = f"=SUM(C{nonlocal_r}:N{nonlocal_r})"
        elif agregado:
            ws.Range(f"O{nonlocal_r}").Formula = agregado
        return nonlocal_r
    fila_meses.r = r

    fte_pos = lambda x: (lambda i, c: f"SUMIFS(tPosiciones[FTE {i+1:02d}],tPosiciones[Etiqueta],{x})")
    fila_meses("fte_b27", '="FTE — "&ver_B27&" (positions)"', fte_pos("ver_B27"), "0.0")
    fila_meses("fte_f26", "FTE — Forecast 2026 (type here)", None, "0.0", entrada=True)
    fila_meses("fte_a25", "FTE — Actual 2025 (type here)", None, "0.0", entrada=True)
    fila_meses("fte_b26", '="FTE — "&ver_B26&" (reference)"', fte_pos("ver_B26"), "0.0")
    occ = lambda v: (lambda i, c: f"'AM01 Rooms KPIs'!{c}{AM01['occ'][v]}")
    fila_meses("occ_b27", '="Occupied nights — "&ver_B27', occ("B27"), USD0, "sum")
    fila_meses("occ_f26", '="Occupied nights — "&ver_F26', occ("F26"), USD0, "sum")
    fila_meses("occ_a25", '="Occupied nights — "&ver_A25', occ("A25"), USD0, "sum")
    for v, et in (("b27", "ver_B27"), ("f26", "ver_F26"), ("a25", "ver_A25")):
        fila_meses(f"p100_{v}", f'="FTE per 100 occupied nights — "&{et}',
                   lambda i, c, v=v: f'IF(OR(N({c}{fila["occ_"+v]})=0,N({c}{fila["fte_"+v]})=0),"",{c}{fila["fte_"+v]}/{c}{fila["occ_"+v]}*100)',
                   "0.00", f'=IF(OR(N(O{fila["occ_"+v]})=0,N(O{fila["fte_"+v]})=0),"",O{fila["fte_"+v]}/(O{fila["occ_"+v]}/12)*100)')
    for v, x in (("b27", "ver_B27"), ("f26", "ver_F26"), ("a25", "ver_A25")):
        fila_meses(f"pay_{v}", f'="Payroll — "&{x}', lambda i, c, x=x: gl(x, "PAYROLL", i + 1), USD, "sum")
    fila_meses("ppf_b27", '="Payroll per FTE — "&ver_B27',
               lambda i, c: f'IF(N({c}{fila["fte_b27"]})=0,"",{c}{fila["pay_b27"]}/{c}{fila["fte_b27"]})', USD)
    fila_meses("alerta", "⚠ FTE per 100 nights > 125% of the year (budget)",
               lambda i, c: f'IF(OR({c}{fila["p100_b27"]}="",N($O${fila["p100_b27"]})=0),"",IF({c}{fila["p100_b27"]}>1.25*$O${fila["p100_b27"]},"⚠",""))',
               "@", None)
    # textos de las etiquetas que son fórmula
    for k, et in (("fte_b27", '="FTE — "&ver_B27&" (positions)"'), ("fte_b26", '="FTE — "&ver_B26&" (reference)"'),
                  ("occ_b27", '="Occupied nights — "&ver_B27'), ("occ_f26", '="Occupied nights — "&ver_F26'),
                  ("occ_a25", '="Occupied nights — "&ver_A25'), ("pay_b27", '="Payroll — "&ver_B27'),
                  ("pay_f26", '="Payroll — "&ver_F26'), ("pay_a25", '="Payroll — "&ver_A25'),
                  ("ppf_b27", '="Payroll per FTE — "&ver_B27'),
                  ("p100_b27", '="FTE per 100 occupied nights — "&ver_B27'),
                  ("p100_f26", '="FTE per 100 occupied nights — "&ver_F26'),
                  ("p100_a25", '="FTE per 100 occupied nights — "&ver_A25')):
        ws.Range(f"B{fila[k]}").Formula = et
    ws.Range(f"B{fila['fte_b27']}:O{fila['fte_b27']}").Font.Bold = True
    ws.Range(f"C{fila['alerta']}:N{fila['alerta']}").HorizontalAlignment = -4108
    ws.Range(f"C{fila['alerta']}:N{fila['alerta']}").Font.Color = 0x0000C0
    # FTE promedio del año a la tabla A.1 (F26/A25 solo si se escribieron)
    ws.Range(f"E{f['fte']}").Formula = f"=O{fila['fte_b27']}"
    ws.Range(f"D{f['fte']}").Formula = f'=IF(COUNT(C{fila["fte_f26"]}:N{fila["fte_f26"]})=0,"",O{fila["fte_f26"]})'
    ws.Range(f"C{f['fte']}").Formula = f'=IF(COUNT(C{fila["fte_a25"]}:N{fila["fte_a25"]})=0,"",O{fila["fte_a25"]})'
    # devolver lo que el owner había escrito
    for k in ("fte_f26", "fte_a25"):
        et = str(ws.Cells(fila[k], 2).Value)
        if et in guardado:
            for i, val in enumerate(guardado[et]):
                if val not in (None, ""):
                    ws.Cells(fila[k], 3 + i).Value = val

    # FTE del Budget por departamento
    r = fila_meses.r + 2
    titulo(r, '="A.4b · FTE by department and month — "&ver_B27')
    ws.Cells(r, 2).Formula = '="A.4b · FTE by department and month — "&ver_B27'
    r += 1
    encabezado(r, ["Department (GL)"] + MESES + ["Average"])
    deptos = [("Rooms — front desk, reservations, housekeeping, guest services", ["0111", "0112", "0113", "0114"]),
              ("Villas", ["0115", "0116"]), ("F&B — kitchen, restaurant", ["0120", "0121", "0122", "0123", "0124", "0125", "0128"]),
              ("Spa", ["0130", "0131", "0132", "0133", "0140"]), ("Tours / activities", ["0150"]),
              ("Transportation", ["0152"]), ("Innoceana / other operated", ["0155", "0156", "0151", "0165"]),
              ("Administration — management, finance, purchasing, HR, security", ["0180", "0181", "0182", "0183", "0184", "0186"]),
              ("Sales & marketing", ["0190", "0191"]), ("Maintenance & utilities", ["0200", "0205", "0210"]),
              ("IT", ["0230"]), ("Laundry (allocation centre)", ["0160", "0161", "0162"]),
              ("Cafeteria (allocation centre)", ["0220"])]
    d_ini = r + 1
    for et, codigos in deptos:
        r += 1
        ws.Cells(r, 2).Value = et
        arr = "{" + ",".join(f'"{x}"' for x in codigos) + "}"
        for i, c in enumerate(MC):
            ws.Range(f"{c}{r}").Formula = f"=SUM(SUMIFS(tPosiciones[FTE {i+1:02d}],tPosiciones[Etiqueta],ver_B27,tPosiciones[Dept code],{arr}))"
        ws.Range(f"O{r}").Formula = f"=AVERAGE(C{r}:N{r})"
    r += 1
    ws.Cells(r, 2).Value = "Other departments (not listed above)"
    for c in MC + ["O"]:
        ws.Range(f"{c}{r}").Formula = f"={c}{fila['fte_b27']}-SUM({c}{d_ini}:{c}{r-1})" if c != "O" else f"=AVERAGE(C{r}:N{r})"
    r += 1
    ws.Cells(r, 2).Value = "TOTAL"
    for c in MC + ["O"]:
        ws.Range(f"{c}{r}").Formula = f"=SUM({c}{d_ini}:{c}{r-1})"
    ws.Range(f"B{r}:O{r}").Font.Bold = True; ws.Range(f"B{r}:O{r}").Interior.Color = VERDE
    ws.Range(f"C{d_ini}:O{r}").NumberFormatLocal = loc("0.0")

    ws.Activate()
    xl.ActiveWindow.DisplayGridlines = False
    ws.Range("C6").Select()
    xl.ActiveWindow.FreezePanes = False

    # Índice
    ix = wb.Worksheets("00 Index")
    ult = ix.Cells(ix.Rows.Count, 2).End(-4162).Row
    if not any(str(ix.Cells(k, 2).Value) == HOJA for k in range(5, ult + 1)):
        n0 = ix.Cells(ult, 1).Value
        ix.Cells(ult + 1, 2).Formula = HOJA
        ix.Cells(ult + 1, 3).Formula = ("Owner page: how much revenue, nights and occupancy grow vs total cost, total expenses "
                                         "and payroll (A25 → F26 → B27), per occupied night, growth index and FTE by month")
        if isinstance(n0, (int, float)):
            ix.Cells(ult + 1, 1).Formula = str(int(n0) + 1)

    xl.Calculation = -4105
    xl.CalculateFull()
    print("control fila", fila_control, "→", ws.Range(f"B{fila_control}").Text)
    wb.Save()
    print("listo:", LIBRO)
finally:
    wb.Close(False)
    xl.Quit()
