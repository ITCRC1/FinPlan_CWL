"""El residuo cambiario del reparto se queda en quien lo recibió.

Owner, 2026-12-18: «la contabilidad está bien, lo que está mal es FinPlan». En
colones Cafetería y Lavandería netean; en dólares sobra lo que mueve el tipo de
cambio entre el gasto (todo el mes) y el reparto (último día). Nov-2026: 119,21.
"""
from app.importers.gl_detail_importer import repartir_residuo_de_reparto, CONCEPT_BY_ACCT


def _blk():
    c6025 = CONCEPT_BY_ACCT["6025"]
    return {
        "reparto_excluido": {"0220": {11: 21891.94}, "0161": {11: 4892.53}},
        "contrapartidas": [
            {"dept_code": "0220", "account_code": "4999", "months": {11: -21978.96}},
            {"dept_code": "0161", "account_code": "4999", "months": {11: -4924.73}}],
        "payroll": [{"dept_code": "0113", "concept": c6025, "months": {11: 2759.90}},
                    {"dept_code": "0200", "concept": c6025, "months": {11: 4573.86}},
                    {"dept_code": "0161", "concept": c6025, "months": {11: 306.50}}],
        "opex": [{"dept_code": "0110", "account_code": "7310", "months": {11: 3164.14}},
                 {"dept_code": "0120", "account_code": "7310", "months": {11: 384.62}},
                 {"dept_code": "0220", "account_code": "7310", "months": {11: 1248.42}}],
    }


def test_el_residuo_baja_el_gasto_de_quien_recibio_y_cuadra_al_centavo():
    b = _blk()
    antes = sum(f["months"][11] for f in b["payroll"] + b["opex"])
    repartir_residuo_de_reparto(b)
    despues = sum(f["months"][11] for f in b["payroll"] + b["opex"])
    assert round(despues - antes, 2) == round(-87.02 - 32.20, 2)
    # Los departamentos de reparto no reciben: se excluyen enteros.
    assert next(f for f in b["payroll"] if f["dept_code"] == "0161")["months"][11] == 306.50
    assert next(f for f in b["opex"] if f["dept_code"] == "0220")["months"][11] == 1248.42


def test_sin_reparto_posteado_no_se_toca_nada():
    b = _blk()
    b["contrapartidas"] = []
    repartir_residuo_de_reparto(b)
    assert b["payroll"][0]["months"][11] == 2759.90 and b["residuo_reparto"] == []


def test_un_reparto_incompleto_no_se_esconde():
    b = _blk()
    b["reparto_excluido"]["0220"][11] = 30000.00     # repartió mucho menos que el gasto
    repartir_residuo_de_reparto(b)
    assert all(r["dept_code"] != "0220" for r in b["residuo_reparto"])
