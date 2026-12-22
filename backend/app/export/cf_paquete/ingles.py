"""El paquete Cash Flow del Budget en INGLÉS (owner, 2026-12-21: «este excel interno
debe estar en inglés», «en forma controlada»).

Un solo diccionario, aplicado al libro ya armado — así ningún número ni fórmula se
toca a mano:

· `HOJAS`: nombre de cada pestaña en español → inglés. `traducir()` renombra la
  pestaña y reescribe TODA fórmula que la nombra ('Real 2026'!M20, Resumen!C42…),
  más validaciones de datos, nombres definidos e hipervínculos internos.
· `textos_en.json`: cada texto del libro en forma de PLANTILLA — los números se
  reemplazan por ⟨0⟩, ⟨1⟩… (ver `plantilla`) — y su traducción con los mismos
  marcadores. Así una nota que dice «caja dic-26 290,549» se traduce igual aunque
  cambie el número.

Lo que no esté en el diccionario queda como está (no rompe nada); la prueba
`test_paquete_en_ingles` barre el libro y lista lo que quedó en español.
"""
import json
import os
import re

# Pestañas: español → inglés. Las que ya están en inglés no se listan.
HOJAS = {
    "Resumen": "Summary",
    "Cash Flow Directo": "Direct Cash Flow",
    "Directo · Cobros": "Direct · Collections",
    "Directo · Planilla": "Direct · Payroll",
    "Directo · Proveedores": "Direct · Suppliers",
    "Directo · Impuestos": "Direct · Taxes",
    "Capex y financiamiento": "Capex & financing",
    "Puente utilidad → caja": "Profit to cash bridge",
    "Supuestos": "Inputs",
    "Auditoría externa": "External audit",
    "Modelos corridos": "Model runs",
    "Ventana": "Window",
    "P&L 26-28 (cálculo)": "P&L 26-28 (calc)",
    "Real 2026": "Actual 2026",
    "Cómo auditar": "How to audit",
    "Criterios": "Criteria",
    "Mejoras vs 2026": "Improvements vs 2026",
    "Pendientes": "Open items",
    "P&L 2026 (apoyo)": "P&L 2026 (support)",
    "P&L 2028 (apoyo)": "P&L 2028 (support)",
    "P&L 2027 (apoyo)": "P&L 2027 (support)",
    "P&L 2029 (apoyo)": "P&L 2029 (support)",
    # Con todo el libro en inglés el «(EN)» sobra; «Inputs» son los datos editables y
    # «Assumptions» la explicación de cada uno (no son la misma pestaña).
    "Assumptions (EN)": "Assumptions",
}

_NUM = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?%?(?![\w])")
_MARCA = re.compile(r"⟨(\d+)⟩")
_DIR = os.path.dirname(os.path.abspath(__file__))


def plantilla(s: str) -> tuple[str, list[str]]:
    """«caja dic-26 290,549» → («caja dic-⟨0⟩ ⟨1⟩», ['26', '290,549'])."""
    nums = []

    def _m(mo):
        nums.append(mo.group(0))
        return f"⟨{len(nums) - 1}⟩"
    return _NUM.sub(_m, s), nums


def _cargar() -> dict:
    with open(os.path.join(_DIR, "textos_en.json"), encoding="utf-8") as f:
        return json.load(f)


TEXTOS = _cargar()


def traducir_texto(s: str) -> str:
    if not isinstance(s, str) or not s:
        return s
    tpl, nums = plantilla(s)
    en = TEXTOS.get(tpl)
    if en is None:
        return s
    return _MARCA.sub(lambda mo: nums[int(mo.group(1))], en)


def _cita(nombre: str) -> str:
    return "'" + nombre.replace("'", "''") + "'"


def _patrones(hojas: dict) -> list:
    """(regex, reemplazo) por pestaña, de la más larga a la más corta para que
    «P&L 2026 (apoyo)» no se coma a otra. Cubre 'Hoja'!A1 y Hoja!A1."""
    out = []
    for vieja in sorted(hojas, key=len, reverse=True):
        nueva = _cita(hojas[vieja])
        out.append((re.compile(re.escape(_cita(vieja)) + r"!"), nueva + "!"))
        if re.fullmatch(r"[A-Za-z_][\w.]*", vieja):          # sin comillas solo si el nombre lo permite
            out.append((re.compile(r"(?<![\w.'])" + re.escape(vieja) + r"!"), nueva + "!"))
    return out


def renombrar_formula(f: str, pats: list) -> str:
    # Los textos entre comillas dobles de una fórmula no se tocan (no nombran hojas).
    partes = re.split(r'("(?:[^"]|"")*")', f)
    for i in range(0, len(partes), 2):
        for rx, rep in pats:
            partes[i] = rx.sub(rep, partes[i])
    return "".join(partes)


def traducir(wb) -> None:
    """Traduce el libro en su lugar: pestañas, fórmulas que las nombran, textos y comentarios."""
    hojas = {v: n for v, n in HOJAS.items() if v in wb.sheetnames}
    pats = _patrones(hojas)
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                v = c.value
                # Solo las FÓRMULAS (data_type 'f') nombran hojas. Hay textos que empiezan con
                # «=» (las explicaciones de las pestañas en inglés): asignarlos como valor los
                # convertía en fórmula y Excel no abría el libro. Se devuelven como texto.
                if c.data_type == "f" and isinstance(v, str):
                    c.value = renombrar_formula(v, pats)
                elif isinstance(v, str):
                    nuevo = traducir_texto(v)
                    if nuevo != v:
                        c.value = nuevo
                        c.data_type = "s"
                if c.comment is not None:
                    c.comment.text = traducir_texto(c.comment.text)
                if c.hyperlink is not None and c.hyperlink.location:
                    c.hyperlink.location = renombrar_formula("=" + c.hyperlink.location, pats)[1:]
        for dv in ws.data_validations.dataValidation:
            for k in ("formula1", "formula2"):
                if getattr(dv, k):
                    setattr(dv, k, renombrar_formula(getattr(dv, k), pats))
            for k in ("prompt", "promptTitle", "error", "errorTitle"):
                if getattr(dv, k, None):
                    setattr(dv, k, traducir_texto(getattr(dv, k)))
        for cf in ws.conditional_formatting:
            for rule in cf.rules:
                if rule.formula:
                    rule.formula = [renombrar_formula(x, pats) for x in rule.formula]
    for dn in list(wb.defined_names.values()) if hasattr(wb.defined_names, "values") else []:
        if dn.attr_text:
            dn.attr_text = renombrar_formula(dn.attr_text, pats)
    for ws in wb.worksheets:
        if ws.title in hojas:
            ws.title = hojas[ws.title]
