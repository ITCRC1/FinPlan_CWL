"""Paquete del Cash Flow para el dueño: P&L completo con subtotales en fórmula y
Balance Sheet formulado desde el cash flow (owner, 14-dic-2026)."""
import io
from openpyxl import Workbook, load_workbook

from app.export.cf_paquete.formulas import pl_completo, pl_estado, balance, _definiciones

META = [("SEC_REVENUES", "REVENUES", "R"), ("REV_ROOMS", "Rooms", "R"), ("REV_FB", "Food", "R"),
        ("TOTAL_REVENUES", "TOTAL REVENUES", "R"), ("OPEX_ROOMS", "Rooms", "O"), ("COS_FB_FOOD", "Food cost", "O"),
        ("TOTAL_OPERATING_EXPENSES", "Total opex", "O"), ("PROFIT_ROOMS", "Rooms", "P"),
        ("OPERATING_PROFIT", "OP", "P"), ("OH_ADMIN", "Admin", "H"), ("TOTAL_OVERHEAD_EXPENSES", "OH", "H"),
        ("TOTAL_GOP", "GOP", "G"), ("NET_PROFIT", "NET", "N"), ("GOP", "GOP dup", "G")]


def _lines(k=1.0):
    rev, fb, op, cos, oh = 100 * k, 40 * k, 30 * k, 10 * k, 20 * k
    return {"REV_ROOMS": [rev] * 12, "REV_FB": [fb] * 12, "TOTAL_REVENUES": [rev + fb] * 12,
            "OPEX_ROOMS": [op] * 12, "COS_FB_FOOD": [cos] * 12, "TOTAL_OPERATING_EXPENSES": [op + cos] * 12,
            "PROFIT_ROOMS": [rev - op] * 12, "OPERATING_PROFIT": [rev + fb - op - cos] * 12,
            "OH_ADMIN": [oh] * 12, "TOTAL_OVERHEAD_EXPENSES": [oh] * 12,
            "TOTAL_GOP": [rev + fb - op - cos - oh] * 12, "NET_PROFIT": [7] * 12, "GOP": [rev + fb - op - cos - oh] * 12}


def test_pl_completo_subtotales_son_formulas():
    wb = Workbook()
    ws, row, cols = pl_completo(wb, "P&L completo", "t", "s", META, [(2026, _lines()), (2027, _lines(2))], 1, col0=4)
    assert "GOP" in row and row["GOP"] == row["TOTAL_GOP"]          # duplicado → línea principal
    f = ws[f"{cols[0]}{row['TOTAL_REVENUES']}"].value
    assert isinstance(f, str) and f.startswith("=")
    assert ws[f"{cols[0]}{row['TOTAL_GOP']}"].value == f"={cols[0]}{row['OPERATING_PROFIT']}-{cols[0]}{row['TOTAL_OVERHEAD_EXPENSES']}"
    assert ws[f"{cols[13]}{row['PROFIT_ROOMS']}"].value == f"={cols[13]}{row['REV_ROOMS']}-{cols[13]}{row['OPEX_ROOMS']}"
    assert ws[f"{cols[0]}{row['REV_ROOMS']}"].value == 100          # detalle = dato


def test_subtotal_que_no_cuadra_queda_como_valor():
    l = _lines()
    l["TOTAL_REVENUES"] = [999] * 12
    wb = Workbook()
    ws, row, cols = pl_completo(wb, "P", "t", "s", META, [(2026, l)], 0, col0=3)
    assert ws[f"{cols[0]}{row['TOTAL_REVENUES']}"].value == 999


def test_definiciones_por_departamento():
    d = _definiciones(["REV_FB", "REV_FB_BEV", "OPEX_FB", "COS_FB_FOOD", "PROFIT_FB"])
    assert set(d["PROFIT_FB"]) == {("REV_FB", 1), ("REV_FB_BEV", 1), ("OPEX_FB", -1), ("COS_FB_FOOD", -1)}


def test_balance_formulado_cierra_el_anio_en_enero():
    bs = {"lines": [
        {"label": "($) - Banks", "section": "ASSET", "is_total": False, "anchor": 100, "values": [110, 120]},
        {"label": "Total Cash", "section": "ASSET", "is_total": True, "anchor": 100, "values": [110, 120]},
        {"label": "Total Assets", "section": "ASSET", "is_total": True, "anchor": 100, "values": [110, 120]},
        {"label": "P&L from previous yrs", "section": "EQUITY", "is_total": False, "anchor": 60, "values": [60, 100]},
        {"label": "YTD Profit & Loss", "section": "EQUITY", "is_total": False, "anchor": 40, "values": [50, 20]},
        {"label": "Total Capital & Liab.", "section": "EQUITY", "is_total": True, "anchor": 100, "values": [110, 120]},
    ], "checks": {}, "avisos": []}
    mov = {"NET_OPERATING_INCOME": [10, 20]}
    pl = {"NET_PROFIT": [10, 20], "DEPRECIATION": [0, 0], "INCOME_TAXES": [0, 0], "CAPITAL_RESERVE": [0, 0]}
    wb = Workbook()
    ws, info = balance(wb, "Balance Sheet", "t", "s", bs, [(2026, 12), (2027, 1)], mov, pl, None, "x")
    # enero: la utilidad acumulada pasa a años anteriores y el YTD arranca de cero
    assert ws["E8"].value.startswith("=D8+D9")
    assert not ws["E9"].value.startswith("=D9")
    out = io.BytesIO()
    wb.save(out)
    load_workbook(io.BytesIO(out.getvalue()))


def test_pl_estado_cierra_con_gop_ebitda_net_profit():
    meta = META + [("TOTAL_NON_OP_EXPENSES", "NON OP", "X"), ("EBITDA_BEFORE_CAPITAL", "EBITDA", "E"),
                   ("CAPITAL_RESERVE", "CR", "C"), ("CAPITAL_EXPENSE", "CE", "C"), ("EBITDA_AFTER_CAPITAL", "EA", "E"),
                   ("DEPRECIATION", "DEP", "D"), ("EBT", "EBT", "T"), ("INCOME_TAXES", "TAX", "T")]
    wb = Workbook()
    ws, row = pl_estado(wb, "P&L 2027", "t", "s", meta, _lines())
    for code in ("TOTAL_GOP", "EBITDA_BEFORE_CAPITAL", "NET_PROFIT"):
        assert ws[f"C{row[code]}"].value.startswith("=")
    assert row["NET_PROFIT"] > row["EBITDA_BEFORE_CAPITAL"] > row["TOTAL_GOP"]
    assert "PROFIT_ROOMS" not in row          # sin el desglose por departamento que confundía
