# -*- coding: utf-8 -*-
"""Las hojas que reconstruyen el ingreso (RV3 Inputs, Supuestos, 1, 2, 0, R1–R8), al día.

Owner, 2026-12-15: «actualiza todo de la v14 a la v17». En noviembre cuadraban al
centavo. Después FinPlan pasó el Budget 2027 a drivers y abrió los supuestos por mes
(% de bebida, % que no consume, % que no paga el fee), y estas hojas seguían con un
valor para todo el año. Acá:

  RV3 Inputs   bloque nuevo «Package assumptions by month»: FinPlan | Mine | USED
  Supuestos    filas 18–27 con doce meses; fila 16, el factor neto del paquete
  1, 2, R1–R8  cada fórmula toma el valor de SU mes, con los redondeos del motor
  0 y Cadena   el valor del mes elegido en «0 Paso a paso»

**Los redondeos son los del motor y solo en versiones por drivers** (RV_motor = 1):
noches a 4 decimales, tarifa neta a 2, y cada línea del paquete a centavos antes y
después del «no consume». En una versión por checkbook la cuenta es la de siempre.

Los datos del mes llegan por `/api/consolidado/revenue-supuestos/` (claves EFECT|…).
Si el servidor no las manda, las hojas usan el anual y RV3 Inputs lo avisa.
"""
MARCA = "Package assumptions by month"
FILA = 103                       # RV3 Inputs: encabezado del bloque nuevo
PERILLAS = 10                    # RV3 Inputs filas 31..40, Supuestos 18..27
EN_PORCENTAJE = {22, 23, 25, 26, 27}
RV, SU, UNO, DOS = "'RV3 Inputs'!", "Supuestos!", "'1 Rooms'!", "'2 Lineas de ingreso'!"


def _dato(clave, si_no):
    return f"IFERROR(INDEX('RV Data'!$B:$B,MATCH({clave},'RV Data'!$A:$A,0)),{si_no})"


def _info(campo):
    return f"""IFERROR(INDEX('RV Data'!$C:$C,MATCH("INFO|{campo}|0",'RV Data'!$A:$A,0)),"")"""


def _lleno(f):
    return isinstance(f, str) and f.startswith("=")


def _reemplazar(ws, columnas, viejo_nuevo):
    """Cambia pedazos de fórmula en las columnas dadas. Devuelve cuántas celdas tocó."""
    n, ur = 0, ws.UsedRange
    for r in range(1, ur.Row + ur.Rows.Count):
        for c in columnas:
            celda = ws.Range(f"{c}{r}")
            f = celda.Formula2
            if not _lleno(f):
                continue
            g = f
            for v, nue in viejo_nuevo:
                g = g.replace(v, nue)
            if g != f:
                celda.Formula2 = g
                n += 1
    return n


def _total(base, no_consume, bev=None):
    """El total de una línea: en drivers, con los redondeos del motor."""
    k = f"(1-{no_consume})"
    antes = f"ROUND(({base})/{k},2)"
    if bev:
        antes = f"ROUND({antes}*{bev},2)"
    simple = f"({base})*{bev}" if bev else base
    return f"=IF(RV_motor=1,ROUND({antes}*{k},2),ROUND({simple},2))"


def bloque_rv3(wb):
    ws = wb.Worksheets("RV3 Inputs")
    h, a = FILA, FILA + 1
    z, modos = a + PERILLAS - 1, a + PERILLAS + 1
    ws.Range(f"A89:AR{89 + 1 + PERILLAS}").Copy()
    ws.Range(f"A{h - 1}").PasteSpecial(-4122)
    ws.Application.CutCopyMode = False
    ws.Range(f"E{h - 1}").Value, ws.Range(f"S{h - 1}").Value, ws.Range(f"AG{h - 1}").Value = \
        "FinPlan", "Mine (blank = FinPlan)", "USED"
    ws.Range(f"A{h}:C{h}").Formula2 = ((MARCA, "FinPlan key", "Mine, all year"),)
    for bloque in ("E90:P90", "S90:AD90", "AG90:AR90"):
        ws.Range(bloque).Copy(ws.Range(bloque.replace("90", str(h))))
    ws.Range(f"A{a}:A{z}").Formula2 = "=A31"
    ws.Range(f"B{a}:B{z}").Formula2 = "=B31"
    ws.Range(f"C{a}:C{z}").Formula2 = "=IF($D31<>\"\",$D31,\"\")"
    ws.Range(f"E{a}:P{z}").Formula2 = "=" + _dato(f'"EFECT|"&$B{a}&"|"&E$13', "$C31")
    ws.Range(f"AG{a}:AR{z}").Formula2 = f'=IF(S{a}<>"",S{a},IF($D31<>"",$D31,E{a}))'
    for r in (f"C{a}:C{z}", f"E{a}:P{z}", f"S{a}:AD{z}", f"AG{a}:AR{z}"):
        ws.Range(r).NumberFormat = "General"
    # Retail e Innoceana pueden ser un monto digitado en vez de un % de Rooms.
    for i, (t, linea, modo, fila) in enumerate((("Retail", "RETAIL", "retail_modo", 39),
                                                ("Innoceana", "INNOCEANA", "innoceana_modo", 40))):
        r, k = modos + i, a + fila - 31
        ws.Range(f"A{r}:B{r}").Formula2 = ((f"{t} · typed amount of the month ($) — blank = % of Room Revenue",
                                            "=" + _info(modo)),)
        ws.Range(f"E{r}:P{r}").Formula2 = f'=IF($B{r}="manual",{_dato(f"""{chr(34)}OTRO|{linea}|{chr(34)}&E$13""", 0)},"")'
        ws.Range(f"AG{r}:AR{r}").Formula2 = f'=IF(OR(S{k}<>"",$D{fila}<>""),"",E{r})'
        ws.Range(f"E{r}:P{r}").NumberFormat = ws.Range(f"AG{r}:AR{r}").NumberFormat = "#,##0.00"
    ws.Range("A30").Value = "Whole-year assumptions — in a drivers version FinPlan's monthly values (block below) win; a «Mine» here applies to every month"
    ws.Range("D9").Formula2 = (
        '=IF(B9="checkbook","The P&L reads the Revenue Checkbook: the «Checkbook FinPlan» rows are what it books.",'
        f'IF(B9="","",IF(ISNA(MATCH("EFECT|food|1",\'RV Data\'!$A:$A,0)),'
        '"⚠ FinPlan did not send the monthly assumptions: the annual ones are used and the rebuild will not tie.",'
        '"The P&L calculates from drivers, with the assumptions of each month (block at the bottom of this sheet).")))')
    # Cómo redondea el motor en drivers. En checkbook, 12 decimales = no redondear.
    r = modos + 3
    for k, (t, nombre, si, no) in enumerate((("Calculated by the drivers engine (1 = yes)", "RV_motor", 1, 0),
                                             ("Decimals of the occupied nights", "RV_dn", 4, 12),
                                             ("Decimals of the net rate", "RV_dt", 2, 12))):
        ws.Range(f"A{r + k}:B{r + k}").Formula2 = ((t, f'=IF($B$9="drivers",{si},{no})'),)
        wb.Names.Add(nombre, f"='RV3 Inputs'!$B${r + k}")
    return a, modos


def supuestos(wb, a):
    ws = wb.Worksheets("Supuestos")
    ws.Range("A17").Value = "Supuestos del paquete, mes a mes"
    ws.Range("E29:P29").Copy(ws.Range("E17"))
    ws.Range("A15:Q15").Copy()
    ws.Range("A16:Q16").PasteSpecial(-4122)
    ws.Range("A16").Value = "Factor neto del PAQUETE = promedio de (tarifa neta ÷ rack) de las categorías con rack"
    ws.Range("C16").Value = "así lo calcula el motor en drivers"
    ws.Range("E16:P16").Formula2 = (f"=IF(RV_motor=1,IFERROR(ROUND(AVERAGE(IF(E39:E45>0,{UNO}E41:E47/"
                                    "IF(E39:E45>0,E39:E45,1))),6),E15),E15)")
    for r in range(18, 28):
        ws.Range(f"E{r}").Copy()
        ws.Range(f"F{r}:P{r}").PasteSpecial(-4122)
        ws.Range(f"E{r}:P{r}").Formula2 = f"={RV}AG${a + r - 18}" + ("/100" if r in EN_PORCENTAJE else "")
        ws.Range(f"C{r}").Value = "RV3 Inputs, bloque por mes"
    ws.Application.CutCopyMode = False


def modelo(wb, modos):
    u = wb.Worksheets("1 Rooms")
    u.Range("E17:P23").Formula2 = f"=ROUND({SU}E30*E5,RV_dn)"
    u.Range("E41:P47").Formula2 = f"=IF(ISNUMBER({SU}E48),{SU}E48,ROUND({SU}E39*{SU}E$15,RV_dt))"
    d = wb.Worksheets("2 Lineas de ingreso")
    nc = f"{SU}E$23"
    for fila, std in ((12, 36), (13, 37)):
        d.Range(f"E{fila}:P{fila}").Formula2 = f"={UNO}E{std}*{SU}E$18*{SU}E$16*(1-{nc})"
    for fila, std, tar in ((26, 36, 19), (27, 37, 19), (33, 36, 20), (34, 37, 20)):
        d.Range(f"E{fila}:P{fila}").Formula2 = f"={UNO}E{std}/{SU}E$21*{SU}E${tar}*{SU}E$16*(1-{nc})"
    for fila, base in ((19, 12), (20, 13)):
        d.Range(f"E{fila}:P{fila}").Formula2 = f"=E{base}*{SU}E$22"
    for fila, std in ((40, 36), (41, 37)):
        d.Range(f"E{fila}:P{fila}").Formula2 = f"={UNO}E{std}*{SU}E$24*(1-{SU}E$25)"
    d.Range("E14:P14").Formula2 = _total("E12+E13", nc)
    d.Range("E21:P21").Formula2 = _total("E12+E13", nc, f"{SU}E$22")
    d.Range("E28:P28").Formula2 = _total("E26+E27", nc)
    d.Range("E35:P35").Formula2 = _total("E33+E34", nc)
    for fila, pct, m in ((47, 26, modos), (54, 27, modos + 1)):
        manual = f"ISNUMBER({RV}AG${m})"
        d.Range(f"E{fila}:P{fila}").Formula2 = f"=IF({manual},{RV}AG${m},{UNO}E57*{SU}E${pct})"
        d.Range(f"E{fila + 1}:P{fila + 1}").Formula2 = f"=IF({manual},0,{UNO}E58*{SU}E${pct})"
    d.Range("C46").Value = "Room Revenue × % Retail; si en FinPlan está en manual, el monto digitado (todo al Hotel)"
    d.Range("C53").Value = "Room Revenue × % Innoceana; si está en manual, el monto digitado"
    f = d.Range("E61").Formula2
    if "WELLNESS" not in f:
        d.Range("E61:P61").Formula2 = f + "+" + _dato("\"CB|WELLNESS|\"&'RV3 Inputs'!E$13", 0)
        d.Range("A60").Value, d.Range("A61").Value = "4201 · Spa + Wellness", "4201 · Spa + Wellness · hotel (no se reparte por set)"
    d.Range("C66").Value = "Monto digitado en FinPlan"
    d.Range("A2").Formula2 = (
        f'=IF({RV}$B$9="checkbook","El P&L de esta versión lee el Revenue Checkbook. ","El P&L de esta versión se calcula '
        'desde los drivers, con los supuestos de cada mes; FinPlan copia el resultado al Revenue Checkbook. ")&'
        '"Las filas de arriba reconstruyen cada línea con su fórmula y los redondeos de FinPlan: la Diferencia debe ser 0,00 '
        'y la columna R debe decir ✓."')


def validaciones(wb, modos):
    """R1–R8: las mismas cuentas, paso a paso, con el valor de cada mes."""
    meses = "EFGHIJKLMNOP"
    filas_pkg = {"R2 Food": 1, "R3 Beverage": 1, "R4 Tours": 1, "R5 Transporte": 1}
    for s in wb.Worksheets:
        if not (s.Name[:1] == "R" and s.Name[1:2].isdigit() and s.Name[2:3] == " "):
            continue
        ur = s.UsedRange
        for r in range(6, ur.Row + ur.Rows.Count):
            t = str(s.Range(f"A{r}").Value or "")
            f = s.Range(f"E{r}").Formula2
            if not _lleno(f):
                continue
            rg = s.Range(f"E{r}:P{r}")
            if t == "Noches ocupadas" and "ROUND(" not in f:
                rg.Formula2 = f"=ROUND({f[1:]},RV_dn)"
            elif t == "Neta por fórmula":
                rg.Formula2 = f"=ROUND({f[1:]},RV_dt)"
            elif f.startswith(f"={SU}$E$"):
                rg.Formula2 = f"={SU}E$" + f.split("$")[-1]
                s.Range(f"C{r}").Value = "Supuestos fila " + f.split("$")[-1]
            elif t == "(−) Comisiones de canal" and s.Name in filas_pkg:
                rg.Formula2 = f.replace("(1-E20)", "(1-E21)")
        if s.Name in filas_pkg:
            s.Range("A20:R20").Copy()
            s.Range("A21:R21").PasteSpecial(-4122)
            s.Range("A21:D21").Value = (("FACTOR NETO DEL PAQUETE (el que usa esta línea)",
                                         "promedio de tarifa neta ÷ rack de las categorías", "Supuestos fila 16", "factor"),)
            s.Range("E21:P21").Formula2 = f"={SU}E16"
        for r in range(6, ur.Row + ur.Rows.Count):
            t = str(s.Range(f"A{r}").Value or "")
            if "(un valor para todo el año)" in t:
                s.Range(f"A{r}").Value = t.replace("(un valor para todo el año)", "(el valor de cada mes)")
    wb.Application.CutCopyMode = False
    R = {n: wb.Worksheets(n) for n in ("R2 Food", "R3 Beverage", "R4 Tours", "R5 Transporte",
                                       "R7 Retail e Innoceana", "R8 Spa y otros")}
    R["R2 Food"].Range("E93:P93").Formula2 = _total("E91+E92", "E72")
    R["R3 Beverage"].Range("E97:P97").Formula2 = _total("E82+E89", "E72", "E73")
    R["R4 Tours"].Range("E99:P99").Formula2 = _total("E97+E98", "E75")
    R["R4 Tours"].Range("R73").Formula2 = f'=IF(SUMPRODUCT(ABS(E73:P73-{SU}E19:P19))<0.005,"✓","✗")'
    R["R5 Transporte"].Range("E97:P97").Formula2 = _total("E95+E96", "E73")
    s7 = R["R7 Retail e Innoceana"]
    for fila, pct, m in ((104, 100, modos), (112, 101, modos + 1)):
        manual = f"ISNUMBER({RV}AG${m})"
        s7.Range(f"E{fila}:P{fila}").Formula2 = f"=IF({manual},{RV}AG${m},E96*E{pct})"
        s7.Range(f"E{fila + 1}:P{fila + 1}").Formula2 = f"=IF({manual},0,E97*E{pct})"
        for k in (0, 1):
            b = s7.Range(f"B{fila + k}")
            b.Value = str(b.Value) + ("; en manual, el monto digitado" if k == 0 else "; en manual, cero")
    s8 = R["R8 Spa y otros"]
    s8.Range("A7").Value = "4201 · Spa + Wellness"
    s8.Range("B9").Value = "monto digitado mes a mes"
    assert all(_lleno(s7.Range(f"{c}104").Formula2) for c in meses)


def paso_a_paso(wb, modos):
    s, mes = wb.Worksheets("0 Paso a paso"), "$D$5"

    def de(fila):
        return f"INDEX({SU}$E${fila}:$P${fila},{mes})"
    s.Range("H17:H23").Formula2 = "=ROUND(F17*G17,RV_dn)"
    s.Range("K17:K23").Formula2 = "=IF(ISNUMBER(J17),J17,ROUND(I17*$E$13,RV_dt))"
    for c, f in (("D32", 18), ("D33", 22), ("D34", 19), ("E34", 21), ("D35", 20), ("E35", 21),
                 ("D36", 24), ("D37", 26), ("D38", 27)):
        s.Range(c).Formula2 = "=" + de(f)
    for r in (32, 34, 35):
        s.Range(f"F{r}").Formula2, s.Range(f"G{r}").Formula2 = "=" + de(16), "=1-" + de(23)
        s.Range(f"J{r}").Formula2 = _total(f"H{r}+I{r}", de(23))
    s.Range("G36").Formula2 = "=1-" + de(25)
    s.Range("J33").Formula2 = _total("H32+I32", de(23), "D33")
    for r, m in ((37, modos), (38, modos + 1)):
        v = f"INDEX({RV}$AG${m}:$AR${m},{mes})"
        s.Range(f"H{r}").Formula2 = f"=IF(ISNUMBER({v}),{v},B{r}*D{r})"
        s.Range(f"I{r}").Formula2 = f"=IF(ISNUMBER({v}),0,C{r}*D{r})"
        s.Range(f"K{r}").Value = "Room Revenue × %; si en FinPlan la línea está en manual, el monto digitado del mes."
    s.Range("A39").Value = "4201 · Spa + Wellness"
    s.Range("K41").Value = "Monto digitado en FinPlan."
    # TEXT(x,"#,##0.00") depende del idioma del Excel y escribía «-9984,940.00».
    _reemplazar(s, "P", [('TEXT(O', 'FIXED(O'), (',"#,##0.00")', ',2)')])

    c = wb.Worksheets("Cadena por pax-noche")
    _reemplazar(c, "BDEFG", [(f"{SU}E$15", f"INDEX({SU}$E$16:$P$16,'0 Paso a paso'!$D$5)")]
                + [(f"{SU}$E${f}", f"INDEX({SU}$E${f}:$P${f},'0 Paso a paso'!$D$5)") for f in range(18, 28)])
    c.Range("I5:I9").Formula2 = f"=INDEX({UNO}$E$36:$P$36,'0 Paso a paso'!$D$5)"
    c.Range("J5:J9").Formula2 = f"=INDEX({UNO}$E$37:$P$37,'0 Paso a paso'!$D$5)"
    for col, k in (("K", 0), ("L", 1)):
        c.Range(f"{col}11").Formula2 = "=" + "+".join(
            f"INDEX({DOS}$E${f + k}:$P${f + k},'0 Paso a paso'!$D$5)" for f in (12, 19, 26, 33, 40))
    c.Range("A2").Formula2 = ("=\"Mes: \"&'0 Paso a paso'!$B$5&\" (se elige en «0 Paso a paso»). Lo que deja UN huésped por UNA "
                              "noche en cada línea del paquete. Es igual en Standard y en Villas: el paquete no mira la categoría.\"")
    c.Range("A6").Formula2 = f"=\"Beverage (\"&FIXED(100*INDEX({SU}$E$22:$P$22,'0 Paso a paso'!$D$5),0)&\"% del Food)\""
    c.Range("A11").Value = "Control: el mismo paquete, ese mes, en la hoja 2"
    c.Range("A12").Formula2 = (f"=\"Factor neto del paquete en el mes: \"&FIXED(INDEX({SU}$E$16:$P$16,'0 Paso a paso'!$D$5),4)&"
                               f"\". Tours y Transporte se cobran una vez por estadía: por eso se dividen entre \"&"
                               f"FIXED(INDEX({SU}$E$21:$P$21,'0 Paso a paso'!$D$5),0)&\" noches.\"")
    c.Range("A13").Value = "Los supuestos cambian de un mes a otro: por eso esta hoja muestra un solo mes y no el año."


def textos(wb):
    """Los rótulos que decían «Working» o la fecha de noviembre, ligados a lo leído."""
    s = wb.Worksheets("Resumen")
    s.Range("A1").Formula2 = f'="CWL · "&{RV}$B$8&": reconstrucción del ingreso, Standard vs Villas"'
    s.Range("A2").Formula2 = (f'="El P&L de esta versión sale de: "&IF({RV}$B$9="checkbook","Revenue Checkbook","drivers, con los '
                              f'supuestos de cada mes")&" · leído de FinPlan el "&{RV}$B$10')
    s.Range("A13").Value = "4201 · Spa + Wellness"
    # Doce redondeos mensuales pueden separar el total de la suma de sus partes hasta 12 centavos.
    s.Range("I5:I17").Formula2 = '=IF(AND(ABS(G5)<0.005,ABS(B5+C5+D5-E5)<0.15),"✓ cuadra","✗ revisar")'
    s.Range("A3").Formula2 = ('="Control general: "&IF(COUNTIF(I5:I17,"✗*")=0,"✓ las 12 líneas cuadran al centavo con FinPlan",'
                              '"✗ hay líneas que no cuadran: ver columna I")')
    for hoja, celda, viejo, nuevo in (
            ("Mejora B27", "C7", "Actualizado = Budget 2027 Working en vivo", '="Actualizado = "&ver_B27&" en vivo'),
            ("Marketing Summary B27", "B2", "del Budget 2027 (versión Working)", None),
            ("My analisis", "N2", "Budget 2027 Working", None)):
        c = wb.Worksheets(hoja).Range(celda)
        t = str(c.Value or "")
        if viejo in t:
            antes, despues = t.split(viejo, 1)
            q = (lambda x: x.replace('"', '""'))
            if nuevo:
                c.Formula2 = nuevo + q(despues) + '"'
            else:
                c.Formula2 = f'="{q(antes)}' + ('"&ver_B27&"' if hoja == "My analisis" else 'del "&ver_B27&"') + f'{q(despues)}"'
    c = wb.Worksheets("My analisis").Range("B296")
    f = c.Formula2
    for k in ("G175", "G188", "G216"):    # crecer desde cero no tiene porcentaje: daba #VALUE!
        f = f.replace(f'"+"&', "").replace(f'FIXED({k}*100,1)&"%"', f'IF({k}="","n/a",FIXED({k}*100,1)&"%")')
    c.Formula2 = f


def hallazgos(wb):
    """Los mismos trece puntos de noviembre, con la cifra de la versión leída."""
    s = wb.Worksheets("Hallazgos")

    def usd(x):
        return f'"$"&FIXED({x},0)'

    def pct(x, d=1):
        return f'FIXED(100*({x}),{d})&"%"'

    def rango(f, d=0):
        a = f"{SU}$E${f}:$P${f}"
        return f'IF(MIN({a})=MAX({a}),"es "&{pct(f"MIN({a})", d)}&" todo el año","va de "&{pct(f"MIN({a})", d)}&" a "&{pct(f"MAX({a})", d)}&" según el mes")'
    R = "Resumen!"
    paquete = "+".join(f"{R}C{r}" for r in (6, 7, 8, 9, 10))
    T = [
        ("Cuadre general", f'{R}A3&". Total calculado: "&{usd(R + "E17")}&"; FinPlan: "&{usd(R + "F17")}&"."'),
        ("Villas: volumen del año", f'"La versión leída tiene "&FIXED({R}C22,1)&" noches de villa y "&{usd(R + "C5")}&" de Rooms, '
         f'con ocupación de "&{pct(R + "C24")}&". Con 0% de ocupación: "&TEXTJOIN(", ",TRUE,IF(({SU}$E$36:$P$36=0)*({SU}$E$6:$P$6=1),'
         f'{SU}$E$4:$P$4,""))&". Conviene confirmar que sea a propósito."'),
        ("Villas: ¿la tarifa ya incluye el paquete?", f'"Cada huésped de villa paga "&{usd(R + "C25")}&" netos por noche y además genera Food, '
         f'Beverage, Tours, Transporte y Sustainability a la misma tarifa que un huésped Standard. En el año suma "&{usd(paquete)}&". '
         'Si la tarifa es todo incluido, ese monto está contado dos veces."'),
        ("Pax por habitación", f'"Standard: "&FIXED({R}B26,2)&" · Villas: "&FIXED({R}C26,2)&". Food, Beverage, Tours, Transporte y '
         f'Sustainability son proporcionales al pax: cada 0,1 pax mueve cerca de "&{usd(f"SUM({R}E6:E10)/{R}E26*0.1")}&" al año."'),
        ("Factor neto de canales", f'"Queda "&FIXED({SU}$E$15,4)&" de cada dólar de rack en enero: TA "&{pct(SU + "$E$9", 0)}&" con "&'
         f'{pct(SU + "$E$10")}&" de comisión, OTA "&{pct(SU + "$E$11", 0)}&" con "&{pct(SU + "$E$12")}&" y Directo "&{pct(SU + "$E$13", 0)}&'
         f'" con "&{pct(SU + "$E$14")}&". No aplica a las villas con neta fijada a mano ni al Sustainability Fee."'),
        ("Rooms Standard", f'FIXED({R}B22,1)&" noches, ADR neto de $"&FIXED({R}B25,2)&" y "&{usd(R + "B5")}&" en el año. La neta de cada '
         'categoría es rack × factor neto."'),
        ("% que no consume", f'"Este % "&{rango(23)}&". Baja Food, Beverage, Tours y Transporte; no toca Rooms ni Sustainability."'),
        ("Beverage no tiene precio", f'"Es un % del Food de cada mes; ese % "&{rango(22)}&". Para moverlo hay que mover el Food o ese %."'),
        ("Tours y Transporte se cobran por estadía", f'"Tours: $"&FIXED({SU}$E$19,0)&" y Transporte: $"&FIXED({SU}$E$20,0)&" por estadía, '
         f'divididos entre "&FIXED({SU}$E$21,1)&" noches. Si las estadías se alargan, estas dos líneas bajan: hay menos llegadas para las mismas noches."'),
        ("Sustainability Fee", f'"$"&FIXED({SU}$E$24,2)&" por huésped y noche, sin comisión de canal. El % que no paga "&{rango(25)}&"."'),
        ("Retail", f'IF({RV}$B${FILA + PERILLAS + 2}="manual","En esta versión es un monto digitado mes a mes, no un % de Rooms","En esta versión es un % '
         f'de Rooms")&": "&{usd(R + "E11")}&" en el año."'),
        ("Spa, Laundry y F&B Misc no siguen a la ocupación", f'"Son montos digitados: Spa + Wellness "&{usd(R + "E13")}&", Laundry externo "&'
         f'{usd(R + "E14")}&" y F&B Misc "&{usd(R + "E15")}&". No se reparten entre Standard y Villas."'),
        ("Enero y las villas", f'"FinPlan cuenta "&FIXED({UNO}$E$13,0)&" noches de villa disponibles en enero y "&FIXED({UNO}$E$25,1)&" ocupadas; las villas '
         f'abren el 1 de febrero. La ocupación de enero del hotel completo es "&{pct(UNO + "$E$72")}&"; solo Standard, "&{pct(UNO + "$E$62")}&"."'),
    ]
    s.Range("A1").Formula2 = f'="Lo que hay que saber de cada componente · "&{RV}$B$8'
    for i, (t, f) in enumerate(T):
        s.Range(f"B{4 + i}").Value = t
        s.Range(f"C{4 + i}").Formula2 = "=" + f


def arreglar_am12(wb):
    """AM12, filas 282–296 (v15 en adelante): copia del bloque «BUDGET 2027» pegada una
    columna a la derecha. Enero mostraba febrero, diciembre daba #REF! y la columna del
    Forecast apuntaba a filas vacías."""
    s = wb.Worksheets("AM12 Volume by month")
    if s.Range("D282").Value != "BUDGET 2027" or "E$4" not in str(s.Range("E283").Formula2):
        return
    for r in range(283, 297):
        f = s.Range(f"E{r}").Formula2
        if _lleno(f):
            assert s.Range(f"D{r}").Value == s.Range(f"C{r - 51}").Value, f"AM12 fila {r}: otro rótulo"
            s.Range(f"E{r}:P{r}").Formula2 = f.replace("E$4", "D$4")
            s.Range(f"S{r}").Formula2 = f"=P{r - 51}"
    s.Range("D210:O210").Copy(s.Range("E282"))
    s.Range("Q282").Value, s.Range("S282").Value, s.Range("T282").Value = "Full year Budget 2027", "Forecast 2026", "Δ $"


def aplicar(wb):
    """Idempotente: si el bloque ya está, no lo vuelve a armar."""
    if wb.Worksheets("RV3 Inputs").Range(f"A{FILA}").Value == MARCA:
        return
    arreglar_am12(wb)
    a, modos = bloque_rv3(wb)
    supuestos(wb, a)
    modelo(wb, modos)
    validaciones(wb, modos)
    paso_a_paso(wb, modos)
    textos(wb)
    hallazgos(wb)


def poner_filas(wb, filas):
    """Escribe en tRV_Data lo que devuelve el servicio, para probar antes de publicarlo."""
    lo = wb.Worksheets("RV Data").ListObjects(1)
    n = len(filas)
    lo.DataBodyRange.ClearContents()
    lo.Resize(wb.Worksheets("RV Data").Range(f"A1:C{n + 1}"))
    lo.DataBodyRange.Value = tuple(
        (f["clave"], f["valor"], None if f["texto"] is None else "'" + f["texto"]) for f in filas)
