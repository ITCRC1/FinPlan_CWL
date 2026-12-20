"""Misceláneos 4800: monto manual que llega a «Other Revenue» del P&L.

Owner, 2026-12-20: en el Budget por drivers no había dónde poner otros ingresos
(«no veo la opción en el checkbook») y Other Revenue salía en $0. «Crea la
cuenta… me gusta más la 4800 Misceláneos».
"""
from decimal import Decimal

from app.api import revenue_api as ra
from app.engine import pl_engine
from app.engine.recalculate import revenue_line_dict
from app.engine.revenue_calculator import RevenueResult, _OTHER_LINE_TO_FIELD
from app.models.revenue_entry import REVENUE_LINES, REVENUE_LINE_ACCOUNT
from app.models.revenue_other import OTHER_REVENUE_LINES


def test_es_linea_manual_con_su_cuenta():
    assert "MISC_OTHER" in REVENUE_LINES and "MISC_OTHER" in OTHER_REVENUE_LINES
    assert REVENUE_LINE_ACCOUNT["MISC_OTHER"] == ("280", "4800")
    assert ra.dueno_de_linea("MISC_OTHER") == "manual"
    assert _OTHER_LINE_TO_FIELD["MISC_OTHER"] == "misc_other"


def test_suma_al_total_y_cae_en_other_revenue():
    r = RevenueResult(month=1, year=2027)
    r.misc_other = Decimal("4000")
    assert r.total_revenue == Decimal("4000")
    assert revenue_line_dict(r)["misc_other"] == Decimal("4000")
    assert pl_engine.REVENUE_LINE_TO_REPORT_LINE["misc_other"] == "REV_MISC_OTHER"
