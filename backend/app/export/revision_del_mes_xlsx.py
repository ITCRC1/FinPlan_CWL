# -*- coding: utf-8 -*-
"""La revisión del mes en un libro: las mismas hojas que la pantalla.

Recibe lo que devuelve `revision_mes.armar` y lo dibuja; no calcula nada. Si la
pantalla y el Excel armaran cada uno sus cifras, un día no coincidirían y la
diferencia aparecería en un archivo que ya se mandó.

Los detalles van plegados (esquema de Excel): se ve la cuenta, y con el «+» salen
el detalle, el proveedor y la factura.
"""
from __future__ import annotations

import io
import re
from functools import lru_cache

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

_FUENTE = "Arial"
_TINTA = {"sec": "1F3A4D", "tot": "D9E4EA", "sub": "EEF3F6", "dep": "EEF3F6"}
_GRUPO = {"Resumen": "1F3A4D", "Estados financieros": "2B5C8A", "Reportes": "3F6F8F", "Ingresos": "1E6B52", "Costo": "9A5B13",
          "Planilla": "5B4B8A", "Opex y propiedad": "8B3A3A"}
_FORMATO = {
    "usd": '#,##0;(#,##0);"-"', "usd2": '#,##0.00;(#,##0.00);"-"',
    "pct": '0.0%;-0.0%;"-"', "pct2": '0.00%;-0.00%;"-"',
    "n": '#,##0;-#,##0;"-"', "n1": '#,##0.0;-#,##0.0;"-"',
    "var": '#,##0;(#,##0);"-"', "varp": '0.0%;-0.0%;"-"',
    "fav": '#,##0;(#,##0);"-"', "favp": '0.0%;-0.0%;"-"',
}
#: El mes que se revisa, el Forecast y el Budget: encabezado, fila normal, fila de total.
#: Los mismos colores que la pantalla (`Hoja.tsx`, `VERSION`).
_VERSION = {"A": ("2453C4", "E7ECF9", "CAD5F2"), "F": ("9C6412", "F5EEE5", "E7D9C6"), "B": ("6B4FA0", "EFECF5", "DBD4E8")}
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


def _dibujar(ws, h: dict, r: dict) -> None:
    cols = h["cols"]
    ws.sheet_view.showGridLines = False
    ws.sheet_properties.tabColor = _GRUPO.get(h["grupo"], "1F3A4D")
    ws.sheet_properties.outlinePr.summaryBelow = False
    periodo = f"{r['nombre_mes']} {r['anio']}"
    _poner(ws, 1, 1, h["titulo"] if periodo.lower() in h["titulo"].lower() else f"{h['titulo']} · {periodo}")
    ws["A1"].font = _fuente(name=_FUENTE, size=14, bold=True, color="1F3A4D")
    _poner(ws, 2, 1, h.get("sub") or "")
    ws["A2"].font = _fuente(name=_FUENTE, size=9, color="5B6670")
    linea = Side(style="thin", color="C9D3DA")
    borde = Border(top=linea, bottom=linea)
    for j, c in enumerate(cols, 1):
        x = ws.cell(row=4, column=j, value=c["t"])
        x.font = _fuente(name=_FUENTE, size=9, bold=True, color="FFFFFF")
        x.fill = _fondo(_VERSION[c["v"]][0] if c.get("v") else "1F3A4D")
        x.alignment = _alinear(horizontal="left" if c["f"] in ("t", "est") else "right",
                                vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(j)].width = max(6, min(c.get("w") or 12, 70))
    ws.row_dimensions[4].height = 30
    i = 4
    for f in h["filas"]:
        i += 1
        t, n, negrita = f["t"], f["n"], f["t"] in ("sec", "tot", "sub", "dep")
        for j, c in enumerate(cols, 1):
            v = f["v"][j - 1] if j - 1 < len(f["v"]) else None
            pinta = _VERSION[c["v"]] if c.get("v") and t not in ("sec", "nota", "aire") else None
            if v is None and t not in _TINTA and not pinta:
                continue
            x = _poner(ws, i, j, v)
            fmt = (f.get("f") or {}).get(str(j - 1), (f.get("f") or {}).get(j - 1, c["f"]))
            color = "FFFFFF" if t == "sec" else "5B6670" if t == "nota" else "111827"
            numero = isinstance(v, (int, float)) and not isinstance(v, bool)
            if numero:
                x.number_format = _FORMATO.get(fmt, "General")
                if fmt in ("var", "varp") and t != "sec":
                    color = "B42318" if v > 0 else "14532D" if v < 0 else color
                elif fmt in ("fav", "favp") and t != "sec":
                    color = "14532D" if v > 0 else "B42318" if v < 0 else color
            x.font = _fuente(name=_FUENTE, size=9, bold=negrita, italic=t == "nota", color=color)
            if pinta:
                x.fill = _fondo(pinta[2 if t in _TINTA else 1])
            elif t in _TINTA:
                x.fill = _fondo(_TINTA[t])
            if t == "tot":
                x.border = borde
            x.alignment = _alinear(
                horizontal="right" if numero or (t == "sec" and c["f"] not in ("t", "est")) else "left",
                vertical="top", indent=min(n, 6) if j == 1 else 0,
                wrap_text=bool(isinstance(v, str) and c["f"] == "t" and (c.get("w") or 0) >= 40 and t != "nota"))
            if fmt == "est" and isinstance(v, str) and t != "sec":
                for inicios, fondo, texto in _ESTADO:
                    if v.upper().startswith(inicios):
                        x.fill = _fondo(fondo)
                        x.font = _fuente(name=_FUENTE, size=9, bold=True, color=texto)
                        break
        if n >= 2 and h["clave"] not in ("resumen", "hallazgos"):
            ws.row_dimensions[i].outlineLevel = min(n - 1, 7)
            ws.row_dimensions[i].hidden = True
    if not h["filas"]:
        ws.cell(row=5, column=1, value=h.get("vacia") or "Sin datos para este mes.").font = Font(
            name=_FUENTE, size=10, italic=True, color="5B6670")
    ws.freeze_panes = "B5"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = "4:4"


def construir(r: dict) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    usados: set[str] = set()
    for h in r["hojas"]:
        _dibujar(wb.create_sheet(_nombre(h["titulo"], usados)), h, r)
    ws = wb.create_sheet(_nombre("Avisos", usados))
    ws.column_dimensions["A"].width = 120
    for k, t in enumerate(["Avisos de esta corrida", *(r["avisos"] or ["Ninguno."]), "",
                           f"Budget: {r['version'].get('B', '—')} · Forecast: {r['version'].get('F', '—')} · "
                           f"Mes: {r['version'].get('A', '—')} · Mes pasado: {r['version'].get('P', '—')}"], 1):
        _poner(ws, k, 1, t).font = Font(name=_FUENTE, size=12 if k == 1 else 10, bold=k == 1)
    for hoja in wb.worksheets:
        hoja.sheet_view.zoomScale = 90
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()
