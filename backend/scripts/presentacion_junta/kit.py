# -*- coding: utf-8 -*-
"""Piezas de diseño para la presentacion de junta (sobre la plantilla del owner, 4:3)."""
from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_LABEL_POSITION, XL_TICK_LABEL_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.ns import qn
from lxml import etree

RED = RGBColor(0xFF, 0x00, 0x00)        # rojo de los titulos de la plantilla
DRED = RGBColor(0xC0, 0x00, 0x00)       # Budget 2027 / encabezados
GRAY = RGBColor(0xA6, 0xA6, 0xA6)       # Forecast Nov 2026
DGRAY = RGBColor(0x59, 0x59, 0x59)
TXT = RGBColor(0x26, 0x26, 0x26)
MUTED = RGBColor(0x88, 0x88, 0x88)
PINK = RGBColor(0xF2, 0xDC, 0xDB)       # filas de total (como la plantilla)
LIGHT = RGBColor(0xF5, 0xF5, 0xF5)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
GOOD = RGBColor(0x2E, 0x7D, 0x32)
BAD = RGBColor(0xC6, 0x28, 0x28)
FONT = 'Calibri'

FOOT = 'Budget 2027 vs Forecast November 2026  ·  Source: FinPlan CWL'


class Deck:
    def __init__(self, template):
        self.prs = Presentation(template)
        lst = self.prs.slides._sldIdLst
        for sid in list(lst):
            self.prs.part.drop_rel(sid.rId)
            lst.remove(sid)
        self.lay = {l.name: l for l in self.prs.slide_layouts}
        self.n = 0

    # ── slides ──────────────────────────────────────────────────────────
    def title_slide(self, title, sub):
        s = self.prs.slides.add_slide(self.lay['TITLE'])
        self.n += 1
        ph = {p.placeholder_format.idx: p for p in s.placeholders}
        t = ph[0].text_frame
        t.text = ''
        r = t.paragraphs[0].add_run()
        r.text = title
        _font(r, 40, True, RED)
        t.paragraphs[0].alignment = PP_ALIGN.CENTER
        st = ph[1].text_frame
        st.text = ''
        for i, line in enumerate(sub):
            p = st.paragraphs[0] if i == 0 else st.add_paragraph()
            p.alignment = PP_ALIGN.CENTER
            r = p.add_run()
            r.text = line
            _font(r, 22 if i == 0 else 18, False, MUTED)
        for idx in list(ph):
            if idx not in (0, 1):
                ph[idx]._element.getparent().remove(ph[idx]._element)
        return s

    def slide(self, title, notes=None, size=28):
        s = self.prs.slides.add_slide(self.lay['TITLE_ONLY'])
        self.n += 1
        for p in list(s.placeholders):
            if p.placeholder_format.idx == 0:
                p.left, p.top, p.width, p.height = Inches(0.4), Inches(0.22), Inches(9.2), Inches(0.7)
                tf = p.text_frame
                tf.text = ''
                tf.word_wrap = True
                tf.vertical_anchor = MSO_ANCHOR.MIDDLE
                pr = tf.paragraphs[0]
                pr.alignment = PP_ALIGN.CENTER
                r = pr.add_run()
                r.text = title
                _font(r, size, True, RED)
            else:
                p._element.getparent().remove(p._element)
        self.text(s, FOOT, 0.4, 7.1, 7.0, 0.25, 8, color=MUTED)
        self.text(s, str(self.n), 8.9, 7.1, 0.7, 0.25, 8, color=MUTED, align='r')
        # notas del orador: no se escriben (el archivo va al dueño)
        return s

    # ── texto ───────────────────────────────────────────────────────────
    def text(self, s, txt, x, y, w, h, size=12, bold=False, color=TXT, align='l', anchor='t', italic=False):
        tb = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tf = tb.text_frame
        tf.word_wrap = True
        tf.margin_left = tf.margin_right = Inches(0.04)
        tf.margin_top = tf.margin_bottom = Inches(0.02)
        tf.vertical_anchor = {'t': MSO_ANCHOR.TOP, 'm': MSO_ANCHOR.MIDDLE, 'b': MSO_ANCHOR.BOTTOM}[anchor]
        lines = txt if isinstance(txt, list) else [txt]
        for i, line in enumerate(lines):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.alignment = {'l': PP_ALIGN.LEFT, 'c': PP_ALIGN.CENTER, 'r': PP_ALIGN.RIGHT}[align]
            for seg in (line if isinstance(line, list) else [line]):
                if isinstance(seg, tuple):
                    t, o = seg
                else:
                    t, o = seg, {}
                r = p.add_run()
                r.text = t
                _font(r, o.get('size', size), o.get('bold', bold), o.get('color', color), o.get('italic', italic))
        return tb

    def bullets(self, s, items, x, y, w, h, size=13, gap=4, color=TXT):
        """items: lista de str | (str, nivel) | ('##', titulo) para encabezado."""
        tb = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tf = tb.text_frame
        tf.word_wrap = True
        first = True
        for it in items:
            lvl = 0
            head = False
            if isinstance(it, tuple):
                if it[0] == '##':
                    head, it = True, it[1]
                else:
                    it, lvl = it
            p = tf.paragraphs[0] if first else tf.add_paragraph()
            first = False
            p.space_after = Pt(gap)
            if head:
                p.space_before = Pt(6)
                segs = it if isinstance(it, list) else [it]
                for sg in segs:
                    r = p.add_run()
                    r.text = sg
                    _font(r, size + 1, True, DRED)
                continue
            pPr = p._p.get_or_add_pPr()
            ind = 0.22 + 0.22 * lvl
            pPr.set('marL', str(int(Inches(ind))))
            pPr.set('indent', str(int(-Inches(0.18))))
            bu = etree.SubElement(pPr, qn('a:buFont'))
            bu.set('typeface', 'Arial')
            bc = etree.SubElement(pPr, qn('a:buChar'))
            bc.set('char', '•' if lvl == 0 else '–')
            segs = it if isinstance(it, list) else [it]
            for sg in segs:
                if isinstance(sg, tuple):
                    t, o = sg
                else:
                    t, o = sg, {}
                r = p.add_run()
                r.text = t
                _font(r, size - (1 if lvl else 0), o.get('bold', False), o.get('color', color))
        return tb

    def card(self, s, x, y, w, h, label, value, sub=None, sub_color=None, vsize=24):
        sh = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
        sh.adjustments[0] = 0.08
        sh.fill.solid()
        sh.fill.fore_color.rgb = LIGHT
        sh.line.fill.background()
        sh.shadow.inherit = False
        self.text(s, label, x + 0.1, y + 0.08, w - 0.2, 0.3, 10.5, True, DGRAY)
        self.text(s, value, x + 0.1, y + 0.36, w - 0.2, 0.5, vsize, True, DRED)
        if sub:
            self.text(s, sub, x + 0.1, y + h - 0.38, w - 0.2, 0.32, 10, False, sub_color or DGRAY)
        return sh

    # ── tablas ──────────────────────────────────────────────────────────
    def table(self, s, rows, x, y, w, cols, rh=0.25, fs=10, kinds=None, hdr_fs=None):
        """rows: lista de filas; una celda es str o (str, {'color','bold','fill'}).
        kinds: por fila: h (encabezado) · b · t (total) · s (subtitulo) · k (negrita)."""
        n, m = len(rows), len(rows[0])
        kinds = kinds or (['h'] + ['b'] * (n - 1))
        gf = s.shapes.add_table(n, m, Inches(x), Inches(y), Inches(w), Inches(rh * n))
        tbl = gf.table
        tot = sum(cols)
        for j, cw in enumerate(cols):
            tbl.columns[j].width = Emu(int(Inches(w) * cw / tot))
        tblPr = tbl._tbl.tblPr
        tblPr.set('firstRow', '0')
        tblPr.set('bandRow', '0')
        for i, row in enumerate(rows):
            tbl.rows[i].height = Inches(rh)
            k = kinds[i]
            for j in range(m):
                cell = tbl.cell(i, j)
                v = row[j] if j < len(row) else ''
                o = {}
                if isinstance(v, tuple):
                    v, o = v
                cell.margin_left = cell.margin_right = Inches(0.05)
                cell.margin_top = cell.margin_bottom = Inches(0.01)
                cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                fill = {'h': DRED, 't': PINK, 's': LIGHT}.get(k, WHITE)
                fill = o.get('fill', fill)
                cell.fill.solid()
                cell.fill.fore_color.rgb = fill
                tf = cell.text_frame
                tf.word_wrap = True
                tf.text = ''
                p = tf.paragraphs[0]
                if k == 'h':
                    p.alignment = PP_ALIGN.CENTER if j else PP_ALIGN.LEFT
                else:
                    p.alignment = PP_ALIGN.LEFT if j == 0 else PP_ALIGN.RIGHT
                if 'align' in o:
                    p.alignment = {'l': PP_ALIGN.LEFT, 'c': PP_ALIGN.CENTER, 'r': PP_ALIGN.RIGHT}[o['align']]
                r = p.add_run()
                r.text = str(v)
                col = WHITE if k == 'h' else o.get('color', TXT)
                bold = k in ('h', 't', 's', 'k') or o.get('bold', False)
                _font(r, o.get('size', hdr_fs if (k == 'h' and hdr_fs) else fs), bold, col, o.get('italic', False))
                _borders(cell, bottom=(k in ('h', 't')) or i == n - 1, top=(k == 't'))
        return gf

    # ── graficos ────────────────────────────────────────────────────────
    def bars(self, s, cats, series, x, y, w, h, colors=None, fmt='#,##0', labels=True, title=None,
             kind='col', legend=True, fs=9, label_fs=8, gap=60, overlap=-10, number_axis=True,
             spread=False, axis_min=None):
        cd = CategoryChartData()
        cd.categories = cats
        for name, vals in series:
            cd.add_series(name, vals)
        ct = {'col': XL_CHART_TYPE.COLUMN_CLUSTERED, 'bar': XL_CHART_TYPE.BAR_CLUSTERED,
              'line': XL_CHART_TYPE.LINE_MARKERS, 'stack': XL_CHART_TYPE.COLUMN_STACKED}[kind]
        gf = s.shapes.add_chart(ct, Inches(x), Inches(y), Inches(w), Inches(h), cd)
        ch = gf.chart
        ch.font.size = Pt(fs)
        ch.font.name = FONT
        ch.font.color.rgb = DGRAY
        colors = colors or [GRAY, DRED]
        for i, ser in enumerate(ch.series):
            c = colors[i % len(colors)]
            if kind == 'line':
                ser.format.line.color.rgb = c
                ser.format.line.width = Pt(2.25)
                ser.smooth = False
                ser.marker.format.fill.solid()
                ser.marker.format.fill.fore_color.rgb = c
                ser.marker.format.line.color.rgb = c
                ser.marker.size = 6
            else:
                ser.format.fill.solid()
                ser.format.fill.fore_color.rgb = c
                ser.invert_if_negative = False   # una barra negativa no puede salir en blanco
            if labels:
                ser.data_labels.show_value = True
                ser.data_labels.number_format = fmt
                ser.data_labels.number_format_is_linked = False
                ser.data_labels.font.size = Pt(label_fs)
                ser.data_labels.font.color.rgb = DGRAY
                if kind == 'stack':
                    ser.data_labels.position = XL_LABEL_POSITION.CENTER
                    ser.data_labels.font.color.rgb = WHITE
                elif kind == 'line':
                    ser.data_labels.position = XL_LABEL_POSITION.ABOVE
                else:
                    ser.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
        if kind in ('col', 'bar', 'stack'):
            pl = ch.plots[0]
            pl.gap_width = gap
            if kind != 'stack':
                pl.overlap = overlap
        if kind == 'stack' and labels:
            # un tramo en cero no lleva etiqueta: salía como un punto blanco sobre el eje
            for j, (_, vals) in enumerate(series):
                for i, v in enumerate(vals):
                    if not v:
                        d = ch.series[j].points[i].data_label._get_or_add_dLbl()
                        for c in list(d):
                            if c.tag != qn('c:idx'):
                                d.remove(c)
                        etree.SubElement(d, qn('c:delete')).set('val', '1')
        if kind == 'line' and labels and spread and len(series) > 1:
            _labels_sin_choque(ch, series, fmt, label_fs, axis_min or 0)
        va = ch.value_axis
        if axis_min is not None:
            va.minimum_scale = axis_min
        va.has_major_gridlines = True
        va.major_gridlines.format.line.color.rgb = RGBColor(0xE3, 0xE3, 0xE3)
        va.format.line.fill.background()
        va.tick_labels.number_format = fmt
        va.tick_labels.number_format_is_linked = False
        va.tick_labels.font.size = Pt(fs)
        va.visible = number_axis
        ca = ch.category_axis
        ca.format.line.color.rgb = RGBColor(0xBF, 0xBF, 0xBF)
        ca.tick_labels.font.size = Pt(fs)
        ca.has_major_gridlines = False
        if any(v is not None and v < 0 for _, vals in series for v in vals):
            # con un mes negativo, los nombres de los meses van abajo del todo y no
            # quedan debajo de la barra negativa ni de su número
            ca.tick_label_position = XL_TICK_LABEL_POSITION.LOW
        ch.has_legend = legend and len(series) > 1
        if ch.has_legend:
            ch.legend.position = XL_LEGEND_POSITION.BOTTOM
            ch.legend.include_in_layout = False
            ch.legend.font.size = Pt(fs)
        if title:
            ch.has_title = True
            ch.chart_title.text_frame.text = title
            r = ch.chart_title.text_frame.paragraphs[0].runs[0]
            _font(r, fs + 2, True, TXT)
        else:
            ch.has_title = False
        return gf

    def save(self, path):
        self.prs.save(path)


def _labels_sin_choque(ch, series, fmt, label_fs, piso=0):
    """Owner, 2026-12-11: en el gráfico de ADR los números salían uno encima del otro.
    Mes por mes: si dos series dan el mismo número se muestra una sola etiqueta. Cada
    etiqueta prueba arriba, abajo, derecha e izquierda del punto y se queda con el
    lugar donde no pisa ninguna línea, marcador ni otra etiqueta."""
    vals_all = [v for _, vals in series for v in vals if v is not None]
    if not vals_all:
        return
    n = len(series[0][1])
    techo = max(vals_all) * 1.08
    H = 0.085 * (techo - piso)          # alto de una etiqueta, en unidades del eje
    W = 0.42                            # ancho, en categorías
    G = 0.02 * (techo - piso)           # separación del marcador
    segs = []
    for _, vals in series:
        for k in range(n - 1):
            if vals[k] is not None and vals[k + 1] is not None:
                segs.append((k, vals[k], vals[k + 1]))
    marcas = [(k, v) for _, vals in series for k, v in enumerate(vals) if v is not None]

    def choques(b, puestas, propio):
        x0, x1, y0, y1 = b
        c = 0
        if x0 < -0.5 or x1 > n - 0.5 or y0 < piso or y1 > techo + H:
            c += 3
        # lo que roza el borde de la etiqueta no la tapa: se mide el centro
        dx, dy = (x1 - x0) * 0.12, (y1 - y0) * 0.15
        x0, x1, y0, y1 = x0 + dx, x1 - dx, y0 + dy, y1 - dy
        for k, a, z in segs:
            for t in range(21):
                x = k + t / 20
                y = a + (z - a) * t / 20
                if x0 <= x <= x1 and y0 <= y <= y1:
                    c += 1
                    break
        for k, v in marcas:
            if (k, v) != propio and x0 - 0.05 <= k <= x1 + 0.05 and y0 - G <= v <= y1 + G:
                c += 2
        for q in puestas:
            if not (x1 <= q[0] or q[1] <= x0 or y1 <= q[2] or q[3] <= y0):
                c += 5
        return c

    puestas = []
    for i in range(n):
        pts = [(j, series[j][1][i]) for j in range(len(series)) if series[j][1][i] is not None]
        vistos, mostrar, ocultar = {}, [], []
        for j, v in reversed(pts):           # la última serie (la consolidada) gana el empate
            k = round(v)
            if k in vistos:
                ocultar.append(j)
            else:
                vistos[k] = j
                mostrar.append((j, v))
        mostrar.sort(key=lambda t: -t[1])
        pos = {}
        for r, (j, v) in enumerate(mostrar):
            cand = {
                XL_LABEL_POSITION.ABOVE: (i - W / 2, i + W / 2, v + G, v + G + H),
                XL_LABEL_POSITION.BELOW: (i - W / 2, i + W / 2, v - G - H, v - G),
                XL_LABEL_POSITION.RIGHT: (i + 0.07, i + 0.07 + W, v - H / 2, v + H / 2),
                XL_LABEL_POSITION.LEFT: (i - 0.07 - W, i - 0.07, v - H / 2, v + H / 2),
            }
            orden = list(cand)
            if r == len(mostrar) - 1 and r > 0:  # la más baja prefiere abajo
                orden = [orden[1], orden[0], orden[2], orden[3]]
            mejor = min(orden, key=lambda p: (choques(cand[p], puestas, (i, v)), orden.index(p)))
            pos[j] = mejor
            puestas.append(cand[mejor])
        for j in range(len(series)):
            ser = ch.series[j]
            dl = ser.points[i].data_label
            if j in ocultar:
                d = dl._get_or_add_dLbl()
                for c in list(d):
                    if c.tag != qn('c:idx'):
                        d.remove(c)
                etree.SubElement(d, qn('c:delete')).set('val', '1')
                continue
            if j not in pos:
                continue
            dl.font.size = Pt(label_fs)
            dl.font.color.rgb = DGRAY
            dl.position = pos[j]
            d = dl._get_or_add_dLbl()
            if d.find(qn('c:numFmt')) is None:
                nf = etree.Element(qn('c:numFmt'))
                nf.set('formatCode', fmt)
                nf.set('sourceLinked', '0')
                d.find(qn('c:idx')).addnext(nf)


def _font(r, size, bold, color, italic=False):
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.italic = italic
    r.font.name = FONT
    r.font.color.rgb = color


def _borders(cell, bottom=False, top=False):
    tcPr = cell._tc.get_or_add_tcPr()
    for tag in ('a:lnL', 'a:lnR', 'a:lnT', 'a:lnB'):
        for e in tcPr.findall(qn(tag)):
            tcPr.remove(e)
    spec = {'a:lnL': None, 'a:lnR': None, 'a:lnT': 'BFBFBF' if top else None,
            'a:lnB': '7F7F7F' if bottom else 'E3E3E3'}
    # el orden del esquema es lnL, lnR, lnT, lnB y va ANTES de los rellenos
    first_fill = None
    for e in tcPr:
        if e.tag in (qn('a:solidFill'), qn('a:noFill'), qn('a:gradFill')):
            first_fill = e
            break
    for tag in ('a:lnL', 'a:lnR', 'a:lnT', 'a:lnB'):
        ln = etree.Element(qn(tag))
        col = spec[tag]
        if col is None:
            ln.set('w', '0')
            etree.SubElement(ln, qn('a:noFill'))
        else:
            ln.set('w', '9525' if tag == 'a:lnB' and col == 'E3E3E3' else '12700')
            sf = etree.SubElement(ln, qn('a:solidFill'))
            c = etree.SubElement(sf, qn('a:srgbClr'))
            c.set('val', col)
        if first_fill is not None:
            first_fill.addprevious(ln)
        else:
            tcPr.append(ln)
