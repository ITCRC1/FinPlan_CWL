# -*- coding: utf-8 -*-
"""La revisión del mes en un libro: las mismas hojas que la pantalla.

Recibe lo que devuelve `revision_mes.armar` y lo dibuja; no calcula nada. Si la
pantalla y el Excel armaran cada uno sus cifras, un día no coincidirían y la
diferencia aparecería en un archivo que ya se mandó.

Los detalles van plegados (esquema de Excel): se ve la cuenta, y con el «+» salen
el detalle, el proveedor y la factura.

Owner, 2026-12-17: *«me gusta más revisarlo en Excel… que sea fácil, placentera y
que no sea complicado»*. Por eso el libro tiene, además de las hojas de la pantalla:

* **Inicio**: las cifras del mes, por dónde empezar y un enlace a cada hoja;
* **Hallazgos** como lista que se filtra y se marca «Revisado», con el avance en Inicio
  y un enlace de cada uno a su cuenta;
* **Movimientos**: todas las líneas del mayor juntas, para buscar una factura sin
  abrir grupo por grupo.
"""
from __future__ import annotations

import datetime
import io
import re
from functools import lru_cache

from openpyxl import Workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.hyperlink import Hyperlink

from app.hotel_actual import HOTEL_NAME

_FUENTE = "Arial"
_TINTA = {"sec": "1F3A4D", "tot": "D9E4EA", "sub": "EEF3F6", "dep": "DDE7ED"}
_GRUPO = {"Resumen": "1F3A4D", "Estados financieros": "2B5C8A", "Reportes": "3F6F8F", "Repartos": "0F766E", "Ingresos": "1E6B52", "Costo": "9A5B13",
          "Planilla": "5B4B8A", "Opex y propiedad": "8B3A3A"}
_FORMATO = {
    "usd": '#,##0.00;(#,##0.00);"-"', "usd2": '#,##0.00;(#,##0.00);"-"',
    "pct": '0.0%;-0.0%;"-"', "pct2": '0.00%;-0.00%;"-"',
    "n": '#,##0;-#,##0;"-"', "n1": '#,##0.0;-#,##0.0;"-"',
    "var": '#,##0.00;(#,##0.00);"-"', "varp": '0.0%;-0.0%;"-"',
    "fav": '#,##0.00;(#,##0.00);"-"', "favp": '0.0%;-0.0%;"-"', "cero": '#,##0.00;(#,##0.00);0',
}
#: El mes que se revisa, el Forecast y el Budget: encabezado, fila normal, fila de total.
#: Los mismos colores que la pantalla (`Hoja.tsx`, `VERSION`).
_VERSION = {"A": ("2453C4", "E7ECF9", "CAD5F2"), "F": ("9C6412", "F5EEE5", "E7D9C6"), "B": ("6B4FA0", "EFECF5", "DBD4E8")}
#: La celda del mes que se pasó, y la de lo que se esperaba y no llegó (`revision_mes/desvios.py`).
#: Claros, para que el número se lea encima, y distintos de los tres de arriba.
_MARCA = {"x": "FFE58A", "f": "A9E3DC"}
#: Todo número negativo va en rojo, en todas las hojas (owner, 2026-12-17).
_NEGATIVO = "C00000"
#: El color de un estado se decide por cómo EMPIEZA: «SE PASÓ» y «SE PASÓ DE
#: UNO» son la misma familia.
_ESTADO = (
    (("ALTA", "SE PASÓ", "NO LLEGÓ", "VER", "SIN PRESUPUESTO"), "F8D7D3", "8B1A1A"),
    (("MEDIA", "REVISAR", "FALTA?", "CAMBIÓ", "PROVISIÓN", "SIN REGISTRO"), "FBEBC8", "6B4700"),
    (("OK",), "DCEFE4", "14532D"),
    (("BAJA",), "E8ECEF", "374151"),
)


def _poner(ws, fila: int, col: int, v):
    """Escribe una celda. Un texto que empieza con `=` queda como texto, no como
    fórmula: las descripciones vienen del mayor, o sea de lo que alguien escribió.
    """
    if not isinstance(v, str):
        return ws.cell(row=fila, column=col, value=v)
    x = ws.cell(row=fila, column=col)
    x.value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", v)
    x.data_type = "s"
    return x


_COMO_ABRIR = "Se abre con el + de la izquierda; los números 1, 2, 3… de arriba abren todo un nivel."


def _como_abrir(h: dict) -> str:
    """Qué abre cada número de la esquina, con su nombre, cuando la hoja tiene un nivel por número."""
    ns = h.get("niveles") or []
    if not ns or max(f["n"] for f in h["filas"]) > len(ns):
        return _COMO_ABRIR
    return "Se abre con el + de la izquierda, o con los números de arriba: " + " · ".join(f"{i} {x}" for i, x in enumerate(ns, 1)) + "."


_MOV = ("Artículo o concepto", "Descripción del asiento")


def _bandas(ws, cols) -> None:
    """Un rótulo arriba de cada bloque de columnas, en las hojas que traen varios."""
    t = [c["t"] for c in cols]
    if _MOV[0] not in t:
        return
    a, b = t.index(_MOV[0]) + 1, t.index(_MOV[1]) + 1
    for desde, hasta, rotulo, color in ((2, a - 1, "EL MES", "1F3A4D"), (a, b, "EL MOVIMIENTO: qué, cuándo y con qué factura", "5B6670"),
                                        (b + 1, len(cols), "ACUMULADO DEL AÑO", "1F3A4D")):
        for j in range(desde, hasta + 1):
            x = ws.cell(row=3, column=j, value=rotulo if j == desde else None)
            x.font = _fuente(name=_FUENTE, size=9, bold=True, color=color)
            x.border = Border(bottom=Side(style="medium", color=color))


def _codigo(v):
    """Un asiento o una cuenta (`1731`) como número: en texto, Excel llena la hoja de
    triángulos verdes de advertencia."""
    return int(v) if isinstance(v, str) and re.fullmatch(r"[1-9]\d{0,8}", v) else v


def _enlace(x, hoja: str, celda: str = "A1", ayuda: str = "") -> None:
    """Lleva a otra hoja del mismo libro."""
    destino = hoja.replace("'", "''")
    x.hyperlink = Hyperlink(ref=x.coordinate, location=f"'{destino}'!{celda}", tooltip=ayuda or None)
    x.font = _fuente(name=_FUENTE, size=x.font.sz or 10, bold=x.font.b, underline="single", color="1D4FB8")


def _nombre(titulo: str, usados: set[str]) -> str:
    n = re.sub(r"[\[\]:*?/\\]", " ", titulo)[:31].strip() or "Hoja"
    base, i = n, 2
    while n.lower() in usados:
        n, i = f"{base[:28]} {i}", i + 1
    usados.add(n.lower())
    return n


# Un libro abierto hasta la factura pasa de 150,000 celdas y usa unas pocas decenas
# de estilos: se arma cada uno una vez y se comparte, que es lo que tarda.
_fuente = lru_cache(maxsize=None)(Font)
_alinear = lru_cache(maxsize=None)(Alignment)


@lru_cache(maxsize=None)
def _fondo(color: str) -> PatternFill:
    return PatternFill("solid", fgColor=color)


#: Hasta qué nivel se ve cada hoja al abrirla (las demás, la línea). En los reportes
#: conviene ver ya la cuenta: es lo que se revisa, y a donde llevan los hallazgos.
_ABIERTA = {"planilla": 2, "opex": 2, "costo": 2, "puesto": 3, "propiedad": 1}
#: De dónde sale el renglón de cada cuenta, para enlazar los hallazgos: `clase → hoja`.
_HOJA_CUENTA = {"5": "costo", "6": "planilla", "7": "opex", "8": "propiedad"}


#: Para que no salga «####» ni se corte «SIN PRESUPUESTO».
_ANCHO_MIN = {"varp": 10, "favp": 10, "pct": 10, "est": 20}
#: Un desvío de miles por ciento no dice nada más que «muchísimo» (la base es casi cero).
_PCT_ENORME = '">999%";"<-999%"'


def _dibujar(ws, h: dict, r: dict, lugares: dict) -> None:
    """Dibuja una hoja. En `lugares` anota dónde quedó cada cuenta: `{(departamento, cuenta): (hoja, celda)}`."""
    # El recuadro para pasar plata al Forecast es de la pantalla: en el Excel sería una columna vacía.
    fuera = [j for j, c in enumerate(h["cols"]) if c["f"] == "pase"]
    if fuera:
        q = lambda xs: [x for j, x in enumerate(xs) if j not in fuera]   # noqa: E731
        reind = {j: j - sum(1 for k in fuera if k < j) for j in range(len(h["cols"])) if j not in fuera}
        h = {**h, "cols": q(h["cols"]),
             "filas": [{**f, "v": q(f["v"]),
                        **({"f": {str(reind[int(k)]): v for k, v in f["f"].items() if int(k) in reind}} if f.get("f") else {}),
                        **({"m": {str(reind[int(k)]): v for k, v in f["m"].items() if int(k) in reind}} if f.get("m") else {})}
                       for f in h["filas"]]}
    cols = h["cols"]
    # Donde ya hay departamentos, la cuenta va sin negrita ni fondo: si todo resalta, nada resalta.
    con_depto = any(f["t"] == "dep" for f in h["filas"])
    plegable = any(f["n"] >= 2 for f in h["filas"])
    abierta, depto = _ABIERTA.get(h["clave"], 1), ""
    ws.sheet_format.outlineLevelRow = min(max((f["n"] for f in h["filas"]), default=1) - 1, 7) if plegable else 0
    ws.sheet_properties.tabColor = _GRUPO.get(h["grupo"], "1F3A4D")
    ws.sheet_properties.outlinePr.summaryBelow = False
    periodo = f"{r['nombre_mes']} {r['anio']}"
    _poner(ws, 1, 1, h["titulo"] if periodo.lower() in h["titulo"].lower() else f"{h['titulo']} · {periodo}")
    ws["A1"].font = _fuente(name=_FUENTE, size=14, bold=True, color="1F3A4D")
    _poner(ws, 2, 1, " ".join(x for x in (h.get("sub"), _como_abrir(h) if plegable else "") if x))
    ws["A2"].font = _fuente(name=_FUENTE, size=10, color="5B6670")
    ws["A3"] = "← Inicio"
    _enlace(ws["A3"], "Inicio", ayuda="Volver a la portada")
    _bandas(ws, cols)
    linea = Side(style="thin", color="C9D3DA")
    borde = Border(top=linea, bottom=linea)
    for j, c in enumerate(cols, 1):
        x = ws.cell(row=4, column=j, value=c["t"])
        x.font = _fuente(name=_FUENTE, size=10, bold=True, color="FFFFFF")
        x.fill = _fondo(_VERSION[c["v"]][0] if c.get("v") else "1F3A4D")
        x.alignment = _alinear(horizontal="left" if c["f"] in ("t", "est") else "right",
                                vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(j)].width = max(_ANCHO_MIN.get(c["f"], 6), min(c.get("w") or 12, 70))
    ws.row_dimensions[4].height = 30
    i, anterior = 4, 0
    for f in h["filas"]:
        i += 1
        n, t = f["n"], "n" if con_depto and f["t"] == "sub" else f["t"]
        # En «por puesto» el puesto es lo que se busca: va en negrita para no perderse entre sus cuentas.
        negrita = t in ("sec", "tot", "sub", "dep") or (h["clave"] == "puesto" and f["t"] == "sub")
        for j, c in enumerate(cols, 1):
            v = f["v"][j - 1] if j - 1 < len(f["v"]) else None
            pinta = _VERSION[c["v"]] if c.get("v") and t not in ("sec", "nota", "aire") else None
            m = f.get("m") or {}
            marca = m.get(j - 1) or m.get(str(j - 1))
            if v is None and t not in _TINTA and not pinta and not marca:
                continue
            x = _poner(ws, i, j, _codigo(v) if c["f"] == "t" and j > 1 else v)
            v, fmt = x.value, (f.get("f") or {}).get(str(j - 1), (f.get("f") or {}).get(j - 1, c["f"]))
            color = "FFFFFF" if t == "sec" else "5B6670" if t == "nota" else "111827" if n <= abierta or negrita else "4B5563"
            numero = isinstance(v, (int, float)) and not isinstance(v, bool) and fmt != "t"
            if numero:
                x.number_format = _PCT_ENORME if fmt in ("varp", "favp") and abs(v) >= 10 else _FORMATO.get(fmt, "General")
                if fmt == "cero":
                    color = _NEGATIVO if abs(v) >= .5 else "14532D"
                elif v < 0 and t != "sec":
                    color = _NEGATIVO
            x.font = _fuente(name=_FUENTE, size=10, bold=negrita, italic=t == "nota", color=color)
            if marca:
                x.fill = _fondo(_MARCA[marca])
            elif pinta:
                x.fill = _fondo(pinta[2 if t in _TINTA else 1])
            elif t in _TINTA:
                x.fill = _fondo(_TINTA[t])
            if t == "tot":
                x.border = borde
            x.alignment = _alinear(
                horizontal="right" if numero or (t == "sec" and c["f"] not in ("t", "est")) else "left",
                vertical="top", indent=min(n, 6) if j == 1 else 0 if numero or t == "sec" else 1,
                wrap_text=bool(isinstance(v, str) and c["f"] == "t" and (c.get("w") or 0) >= 40 and t != "nota"))
            if fmt == "est" and isinstance(v, str) and t != "sec":
                for inicios, fondo, texto in _ESTADO:
                    if v.upper().startswith(inicios):
                        x.fill = _fondo(fondo)
                        x.font = _fuente(name=_FUENTE, size=10, bold=True, color=texto)
                        break
        if n >= 2:
            ws.row_dimensions[i].outlineLevel = min(n - 1, 7)
            ws.row_dimensions[i].hidden = n > abierta
        if i > 5 and n > anterior and n > max(abierta, 1):
            ws.row_dimensions[i - 1].collapsed = True
        anterior = n
        texto = str(f["v"][0] or "") if f["v"] else ""
        if t == "dep":
            depto = re.sub(r" \(\w+\)$", "", texto)
        elif f["t"] == "sub" and h["clave"] in _HOJA_CUENTA.values() and (m := re.match(r"(\d{4}) ", texto)):
            lugares.setdefault((depto, m[1]), (ws.title, f"A{i}"))
    if not h["filas"]:
        ws.cell(row=5, column=1, value=h.get("vacia") or "Sin datos para este mes.").font = Font(
            name=_FUENTE, size=10, italic=True, color="5B6670")
    ws.freeze_panes = "B5"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = "4:4"
    mov = next((j for j, c in enumerate(cols, 1) if c["t"] == _MOV[0]), 0)
    if mov and i > 4:      # al imprimir, las cifras; el asiento y la factura quedan para la pantalla
        ws.print_area = f"A1:{get_column_letter(mov - 1)}{i}"


# ── Hallazgos ────────────────────────────────────────────────────────────────

_REVISADO = ("Sí", "Preguntar", "Pendiente")
#: Las columnas en el orden de quien revisa: qué tan grave, qué es, cuánto, y al
#: lado dónde anotar. La evidencia va al final.
_COL_HALLAZGO = [("Revisado", 11), ("Prioridad", 10), ("Tipo de cuenta", 17), ("Qué es", 21), ("Departamento", 19), ("Cuenta", 9),
                 ("Monto USD", 12), ("Qué pasa", 56), ("Qué hacer", 32), ("Mi comentario", 32), ("Evidencia", 46)]


def _hallazgos(ws, h: dict, r: dict, lugares: dict) -> int:
    """La lista de hallazgos, sin renglones de sección para que se pueda filtrar.

    Devuelve la última fila, que es lo que necesita el avance de Inicio.
    """
    ws.sheet_properties.tabColor = "C2410C"
    ws["A1"] = f"Hallazgos · {r['nombre_mes']} {r['anio']}"
    ws["A1"].font = _fuente(name=_FUENTE, size=14, bold=True, color="1F3A4D")
    ws["A2"] = "Elegí «Sí» en Revisado y la fila se apaga. Filtrá con las flechas del encabezado. El número de cuenta lleva a su detalle."
    ws["A2"].font = _fuente(name=_FUENTE, size=10, color="5B6670")
    ws["A3"] = "← Inicio"
    _enlace(ws["A3"], "Inicio", ayuda="Volver a la portada")
    for j, (t, w) in enumerate(_COL_HALLAZGO, 1):
        x = ws.cell(row=4, column=j, value=t)
        x.font = _fuente(name=_FUENTE, size=10, bold=True, color="FFFFFF")
        x.fill = _fondo("8A6100" if t in ("Revisado", "Mi comentario") else "1F3A4D")
        x.alignment = _alinear(horizontal="left", vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(j)].width = w
    ws.row_dimensions[4].height = 30
    i, tipo = 4, ""
    linea = Border(bottom=Side(style="thin", color="DDE3E7"))
    for f in h["filas"]:
        if f["t"] == "sec":
            tipo = re.sub(r":.*$", "", str(f["v"][0])).capitalize().replace(" · ", " ", 1)
            tipo = tipo[:2] + tipo[2:].capitalize()
            continue
        if f["t"] in ("nota", "aire"):
            continue
        i += 1
        que, pr, depto, cuenta, usd, pasa, hacer, ev = (list(f["v"]) + [None] * 8)[:8]
        for j, v in enumerate((None, pr, tipo, que, depto, _codigo(cuenta), usd, pasa, hacer, None, ev), 1):
            x = _poner(ws, i, j, v)
            x.font = _fuente(name=_FUENTE, size=10, bold=j == 7, color=_NEGATIVO if j == 7 and (v or 0) < 0 else "111827" if j < 10 else "4B5563")
            x.alignment = _alinear(horizontal="right" if j == 7 else "left", vertical="top", wrap_text=j > 2 and j != 7)
            x.border = linea
            if j == 7:
                x.number_format = _FORMATO["usd"]
            if j in (1, 10):
                x.fill = _fondo("FFFBEB")
        for inicios, fondo, texto in _ESTADO:
            if str(pr or "").upper().startswith(inicios):
                ws.cell(row=i, column=2).fill = _fondo(fondo)
                ws.cell(row=i, column=2).font = _fuente(name=_FUENTE, size=10, bold=True, color=texto)
                break
        if sitio := lugares.get((depto, str(cuenta))):
            _enlace(ws.cell(row=i, column=6), *sitio, ayuda="Ver la cuenta con su detalle y sus facturas")
        # Excel no ajusta solo el alto de un renglón que nadie tocó: se calcula con el texto más largo.
        lineas = max(-(-len(str(v or "")) // max(int(w * (.9 if t == "Evidencia" else 1.08)), 1)) for v, (t, w) in
                     zip((None, None, tipo, que, depto, None, None, pasa, hacer, None, ev), _COL_HALLAZGO))
        ws.row_dimensions[i].height = max(1, lineas) * 13.5 + 4
    if i == 4:
        ws["A5"] = h.get("vacia") or "Sin hallazgos en el mes."
        return 4
    ws.freeze_panes = "B5"
    ws.auto_filter.ref = f"A4:{get_column_letter(len(_COL_HALLAZGO))}{i}"
    lista = DataValidation(type="list", formula1=f'"{",".join(_REVISADO)}"', allow_blank=True)
    lista.add(f"A5:A{i}")
    ws.add_data_validation(lista)
    todo = f"A5:{get_column_letter(len(_COL_HALLAZGO))}{i}"
    ws.conditional_formatting.add(todo, FormulaRule(formula=['$A5="Sí"'], font=Font(color="9AA5AD"), fill=PatternFill(bgColor="F1F4F6"), stopIfTrue=True))
    ws.conditional_formatting.add(f"A5:A{i}", FormulaRule(formula=['$A5="Preguntar"'], font=Font(color="6B4700", bold=True), fill=PatternFill(bgColor="FBD38D")))
    _imprimir(ws)
    return i


# ── Movimientos ──────────────────────────────────────────────────────────────

_CLASE = {"4": "4 Ingreso", "5": "5 Costo de ventas", "6": "6 Planilla", "7": "7 Opex", "8": "8 Propiedad", "R": "Reparto interno"}
_COL_MOV = [("Mes", 10), ("Tipo de cuenta", 17), ("Departamento", 22), ("Cuenta", 9), ("Nombre de la cuenta", 28), ("Detalle o transaction code", 32),
            ("Proveedor o concepto", 36), ("Artículo", 24), ("Monto USD", 13), ("Fecha", 11), ("Asiento", 9), ("Factura", 20),
            ("Descripción del asiento", 44)]


def _fecha(v):
    try:
        return datetime.datetime.strptime(v, "%d/%m/%y")
    except (TypeError, ValueError):
        return v


def _movimientos(ws, r: dict) -> None:
    """Una línea del mayor por renglón: la hoja para buscar, filtrar o sacar una tabla dinámica."""
    filas = r.get("movimientos") or []
    ws.sheet_properties.tabColor = "0F766E"
    ws["A1"] = f"Movimientos del mes y del mes pasado · {r['nombre_mes']} {r['anio']}"
    ws["A1"].font = _fuente(name=_FUENTE, size=14, bold=True, color="1F3A4D")
    ws["A2"] = "Para encontrar una factura, un proveedor o un artículo: tocá la flecha del encabezado y escribí. La suma de arriba cambia con el filtro."
    ws["A2"].font = _fuente(name=_FUENTE, size=10, color="5B6670")
    ws["A3"] = "← Inicio"
    _enlace(ws["A3"], "Inicio", ayuda="Volver a la portada")
    for j, (t, w) in enumerate(_COL_MOV, 1):
        x = ws.cell(row=4, column=j, value=t)
        x.font = _fuente(name=_FUENTE, size=10, bold=True, color="FFFFFF")
        x.fill = _fondo("1F3A4D")
        x.alignment = _alinear(horizontal="right" if t == "Monto USD" else "left", vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(j)].width = w
    ws.row_dimensions[4].height = 30
    rojo = _fuente(name=_FUENTE, size=10, color=_NEGATIVO)
    letra, izq, der = _fuente(name=_FUENTE, size=10, color="111827"), _alinear(horizontal="left"), _alinear(horizontal="right")
    actual = f"{r['anio']}-{r['mes']:02d}"
    i = 4
    # Primero el mes que se revisa.
    for cl, depto, cta, nom, det, prov, art, f, as_, nd, desc, mes, usd in sorted(filas, key=lambda x: x[11] != actual):
        i += 1
        for j, v in enumerate((mes, _CLASE.get(cl, cl), depto, _codigo(cta), nom, det, prov, art, usd, _fecha(f), _codigo(as_), _codigo(nd), desc), 1):
            if v in (None, ""):
                continue
            x = _poner(ws, i, j, v)
            x.font, x.alignment = rojo if j == 9 and v < 0 else letra, der if j == 9 else izq
            if j == 9:
                x.number_format = _FORMATO["usd2"]
            elif j == 10 and isinstance(v, datetime.datetime):
                x.number_format = "dd/mm/yyyy"
    if i == 4:
        ws["A5"] = "Sin movimientos del mayor en estos meses."
        return
    ws["H3"], ws["I3"] = "Suma de lo filtrado:", f'=IF(SUBTOTAL(103,A5:A{i})=ROWS(A5:A{i}),"Filtrá primero",SUBTOTAL(109,I5:I{i}))'
    for c in ("H3", "I3"):
        ws[c].font, ws[c].alignment = _fuente(name=_FUENTE, size=10, bold=True, color="0F766E"), der
    ws["I3"].number_format = _FORMATO["usd2"]
    ws.freeze_panes = "A5"
    ws.auto_filter.ref = f"A4:{get_column_letter(len(_COL_MOV))}{i}"
    _imprimir(ws)


def _imprimir(ws) -> None:
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = "4:4"


# ── Inicio ───────────────────────────────────────────────────────────────────

def _inicio(ws, r: dict, nombres: dict, fin_hallazgos: int) -> None:
    """La portada: cómo salió el mes, por dónde empezar y un enlace a cada hoja."""
    ws.sheet_view.showGridLines = False
    ws.sheet_properties.tabColor = "1F3A4D"
    for c, w in zip("ABCDEFGH", (3, 34, 17, 17, 17, 17, 12, 40)):
        ws.column_dimensions[c].width = w
    v, i = r["version"], 1

    def texto(fila, col, t, size=10, bold=False, color="111827", **al):
        x = _poner(ws, fila, col, t)
        x.font = _fuente(name=_FUENTE, size=size, bold=bold, color=color)
        x.alignment = _alinear(vertical="center", **al)
        return x

    def titulo(fila, t):
        for j in range(2, 9):
            ws.cell(row=fila, column=j).border = Border(bottom=Side(style="medium", color="1F3A4D"))
        texto(fila, 2, t, 12, True, "1F3A4D")
        ws.row_dimensions[fila].height = 22

    def largo(fila, t, desde=3, color="374151"):
        ws.merge_cells(start_row=fila, start_column=desde, end_row=fila, end_column=8)
        texto(fila, desde, t, color=color, wrap_text=True)
        ancho = sum(ws.column_dimensions[c].width for c in "ABCDEFGH"[desde - 1:])
        ws.row_dimensions[fila].height = max(18, -(-len(t) // int(ancho * 1.15)) * 14 + 4)

    texto(1, 2, f"Revisión del mes · {r['nombre_mes']} {r['anio']}", 18, True, "1F3A4D")
    ws.row_dimensions[1].height = 30
    texto(2, 2, f"{HOTEL_NAME}. {v.get('A') or 'Mes'} contra {v.get('F') or 'Forecast (no hay)'} y {v.get('B') or 'Budget (no hay)'}. "
                "Montos en USD. Este libro no cambia nada en FinPlan.", color="5B6670")

    i = 4
    titulo(i, "Cómo salió el mes")
    i += 1
    for j, (t, c) in enumerate((("", None), (f"{v.get('A') or 'Mes'}", "A"), ("Forecast", "F"), ("Budget", "B"), ("Var vs Budget", None), ("%", None)), 2):
        x = texto(i, j, t, bold=True, color="FFFFFF", horizontal="left" if j == 2 else "right")
        x.fill = _fondo(_VERSION[c][0] if c else "1F3A4D")
    for k in r["tarjetas"]:
        i += 1
        a, fc, b = k["a"], k["fc"], k["b"]
        var = a - b if a is not None and b is not None else None
        # Se pasó: más gasto que los dos, o menos ingreso que los dos. La misma regla que en las hojas.
        plan = [z for z in (fc, b) if z is not None]
        paso = a is not None and plan and all((a > z) if k["gasto"] else (a < z) for z in plan)
        fmt = _FORMATO[k["f"]]
        texto(i, 2, k["t"], bold=k["t"] == "GOP")
        for j, (x_, c) in enumerate(((a, "A"), (fc, "F"), (b, "B"), (var, None), (var / abs(b) if var is not None and b and k["f"] == "usd" else None, None)), 3):
            x = texto(i, j, x_, bold=k["t"] == "GOP" or j == 3, horizontal="right",
                      color=_NEGATIVO if x_ is not None and x_ < 0 else "111827")
            x.number_format = _FORMATO["pct"] if j == 7 else fmt
            if j == 6 and k["f"] == "pct" and x_ is not None:      # una diferencia de porcentajes son puntos
                x.value, x.number_format = x_ * 100, '0.0" pts";-0.0" pts"'
            if c:
                x.fill = _fondo(_MARCA["x"] if c == "A" and paso else _VERSION[c][1])
        ws.row_dimensions[i].height = 18

    i += 2
    titulo(i, "Por dónde empezar")
    ha = r["hallazgos"]
    H = nombres.get("hallazgos")
    pasos = [("hallazgos", "1. Hallazgos", f"{ha['total']} cosas por revisar, {ha['alta']} de prioridad alta. Marcá «Sí» en cada una cuando la veas."),
             ("pl-mes", "2. P&L del mes", "El mes completo. Cada línea se abre hasta la cuenta, la factura y el artículo."),
             ("opex", "3. Opex por departamento", "Qué cuenta se pasó en cada departamento. Al lado están Payroll y Cost, iguales."),
             ("movimientos", "4. Movimientos", "Todas las facturas y asientos en una sola lista, para buscar y filtrar.")]
    for clave, t, d in pasos:
        if clave not in nombres:
            continue
        i += 1
        _enlace(texto(i, 2, t, 11, True), nombres[clave])
        largo(i, d)
        if clave == "hallazgos" and fin_hallazgos > 4:
            i += 1
            rango = f"'{H}'!A5:A{fin_hallazgos}"
            texto(i, 2, "    Tu avance", color="5B6670")
            x = texto(i, 3, None, bold=True, color="0F766E", horizontal="left")
            x.value = f'=COUNTIF({rango},"Sí")&" de {ha["total"]} revisados · "&COUNTIF({rango},"Preguntar")&" por preguntar"'

    if r.get("repartos"):
        i += 2
        titulo(i, "Repartos: tienen que quedar en cero")
        for z in r["repartos"]:
            i += 1
            _enlace(texto(i, 2, z["titulo"], 11, True), nombres[z["clave"]])
            largo(i, z["texto"], color="14532D" if z["ok"] else "B42318")

    i += 2
    titulo(i, "Cómo se usa")
    for t, d in (("Si dice «Vista protegida»", "Tocá «Habilitar edición»; sin eso no se puede abrir el detalle ni filtrar."),
                 ("Abrir el detalle", "Con el + del margen izquierdo. Los números 1, 2, 3… de la esquina abren o cierran todo un nivel."),
                 ("Volver", "En cada hoja, «← Inicio» en la celda A3."),
                 ("Rojo", "Todo número negativo.")):
        i += 1
        texto(i, 2, t, bold=True)
        largo(i, d)
    for t, marca, d in (("Celda amarilla", "x", "El mes se pasó: gasto más alto que Forecast y Budget, o ingreso más bajo que los dos. Aunque sea por poco; «OK» en Estado quiere decir que está dentro de la tolerancia."),
                        ("Celda turquesa", "f", "Falta: se esperaba un gasto y casi no llegó. Puede ser una factura pendiente."),
                        ("Al abrir una celda pintada", None, "Sigue pintado lo que causó el desvío. El puesto y la factura no tienen presupuesto propio: ahí se pinta lo que más subió contra el mes pasado.")):
        i += 1
        x = texto(i, 2, t, bold=True)
        if marca:
            x.fill = _fondo(_MARCA[marca])
        largo(i, d)
    i += 1
    texto(i, 2, "Colores de las columnas", bold=True)
    for j, (t, c) in enumerate(((f"{v.get('A') or 'El mes'}", "A"), ("Forecast", "F"), ("Budget", "B")), 3):
        texto(i, j, t, bold=True, color="FFFFFF", horizontal="center").fill = _fondo(_VERSION[c][0])

    if r["avisos"]:
        i += 2
        titulo(i, "Antes de leer las cifras")
        for t in r["avisos"]:
            i += 1
            largo(i, f"• {t}", 2, "6B4700")

    i += 2
    titulo(i, "Todas las hojas")
    grupo = None
    for h in r["hojas"]:
        if h["grupo"] != grupo:
            grupo, i = h["grupo"], i + 1
            texto(i, 2, grupo.upper(), 9, True, _GRUPO.get(grupo, "1F3A4D"))
            ws.row_dimensions[i].height = 20
        i += 1
        _enlace(texto(i, 2, h["titulo"], indent=1), nombres[h["clave"]])
        largo(i, h.get("sub") or "", color="5B6670")
        if h["clave"] == "pl-meses":
            i += 1
            _enlace(texto(i, 2, "Movimientos", indent=1), nombres["movimientos"])
            largo(i, "Cada línea del mayor del mes y del mes pasado, con proveedor, artículo, asiento y factura.", color="5B6670")
    _imprimir(ws)
    ws.print_title_rows = None
    ws.page_setup.orientation = "portrait"


def construir(r: dict) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    usados: set[str] = set()
    portada = wb.create_sheet(_nombre("Inicio", usados))
    # Los controles, al final; lo demás, en el orden de la pantalla.
    nombres = {h["clave"]: _nombre(h["titulo"], usados) for h in r["hojas"]}
    hojas = {h["clave"]: wb.create_sheet(nombres[h["clave"]]) for h in r["hojas"]}
    lugares: dict = {}
    for h in r["hojas"]:
        if h["clave"] != "hallazgos":
            _dibujar(hojas[h["clave"]], h, r, lugares)
    fin = 4
    if "resumen" in hojas:      # «Maintenance · 7155 Electrical…» lleva a esa cuenta
        for x in hojas["resumen"]["A"]:
            m = re.match(r"(.+) · (\d{4}) ", str(x.value or ""))
            if m and (sitio := lugares.get((m[1], m[2]))):
                _enlace(x, *sitio, ayuda="Ver la cuenta con su detalle y sus facturas")
    for h in r["hojas"]:
        if h["clave"] == "hallazgos":
            fin = _hallazgos(hojas["hallazgos"], h, r, lugares)
    nombres["movimientos"] = _nombre("Movimientos", usados)
    donde = next((i + 1 for i, w in enumerate(wb.worksheets) if w.title == nombres.get("pl-meses")), len(wb.worksheets))
    _movimientos(wb.create_sheet(nombres["movimientos"], donde), r)
    _inicio(portada, r, nombres, fin)
    for hoja in wb.worksheets:
        hoja.sheet_view.zoomScale = 90 if hoja is not portada else 100
    wb.active = 0
    wb.calculation.fullCalcOnLoad = True
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()
