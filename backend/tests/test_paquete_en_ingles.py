"""El paquete Cash Flow del Budget sale en inglés (owner, 2026-12-21: «este excel
interno debe estar en inglés», «en forma controlada»): un solo diccionario, aplicado
al libro armado, sin tocar números ni fórmulas."""
import collections
import re

from openpyxl import Workbook

from app.export.cf_paquete import ingles

_M = re.compile(r"⟨\d+⟩")


def test_el_diccionario_conserva_los_numeros():
    for es, en in ingles.TEXTOS.items():
        assert collections.Counter(_M.findall(es)) == collections.Counter(_M.findall(en)), es
        assert not re.search(r"[ñáéíóú¿¡]", en), en


def test_nombres_de_pestana_validos_y_sin_choques():
    nuevos = list(ingles.HOJAS.values())
    assert len(nuevos) == len(set(nuevos))
    assert not set(nuevos) & set(ingles.HOJAS), "una pestaña nueva no puede llamarse como una vieja"
    for n in nuevos:
        assert len(n) <= 31 and not re.search(r"[\[\]:*?/\\]", n), n


def test_plantilla_con_numeros():
    tpl, nums = ingles.plantilla("caja dic-26 290,549 (1.67%)")
    assert tpl == "caja dic-⟨0⟩ ⟨1⟩ (⟨2⟩)" and nums == ["26", "290,549", "1.67%"]
    assert ingles.plantilla("Supuestos C19")[0] == "Supuestos C19"      # celdas no son números


def test_traduce_hojas_formulas_y_textos_sin_tocar_numeros():
    wb = Workbook()
    r = wb.active
    r.title = "Resumen"
    s = wb.create_sheet("Real 2026")
    x = wb.create_sheet("Revenue & collections")
    r["A1"] = "Cambio neto de caja"
    r["C42"] = 123.45
    s["M20"] = 7
    s["A1"] = "=Resumen!C42+'Real 2026'!M20"
    s["A2"] = '=IF(Resumen!C42=0,"Resumen!C42 no es hoja","x")'
    x["A7"] = "= Result"                                   # texto que empieza con «=»
    x["A7"].data_type = "s"
    ingles.traducir(wb)
    assert wb.sheetnames == ["Summary", "Actual 2026", "Revenue & collections"]
    a = wb["Actual 2026"]
    assert a["A1"].value == "='Summary'!C42+'Actual 2026'!M20"
    assert a["A2"].value == '=IF(\'Summary\'!C42=0,"Resumen!C42 no es hoja","x")'   # el texto entre comillas no
    assert wb["Summary"]["C42"].value == 123.45 and a["M20"].value == 7
    assert wb["Summary"]["A1"].value == ingles.TEXTOS.get("Cambio neto de caja", "Cambio neto de caja")
    assert x["A7"].data_type == "s" and x["A7"].value == "= Result"


def test_el_libro_del_budget_se_traduce_al_final():
    from pathlib import Path
    libro = (Path(ingles.__file__).parent / "libro_budget.py").read_text(encoding="utf-8")
    i, j = libro.index("traducir(wb)"), libro.index("wb.save(OUT)")
    assert i < j, "se traduce el libro ya armado, justo antes de guardarlo"
