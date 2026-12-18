"""La plata no se muda de departamento.

Owner, 2026-12-18, con US$1.610 de Transporte (5360-0152) en «Claro del Bosque
Cost»: *«la teoría dice que no debería cambiar el departamento original»*.

Una cuenta sin regla en su departamento toma la regla de la cuenta más cercana
de la misma clase EN ESE departamento (`vecina`), y no la de otro departamento.
El FALLBACK a otro departamento queda sólo para cuando el departamento no tiene
ninguna regla de esa clase.
"""
from app.engine import pl_engine


def _r(dept, cuenta, linea):
    return {"dept_code": dept, "account_code": cuenta, "report_line_code": linea,
            "active_status": "YES"}


REGLAS = [
    _r("0205", "5360", "COH_CLARO_HUERTA"),
    _r("0152", "5350", "COS_TRANSPORTATION"),
    _r("0152", "7105", "OPEX_TRANSPORTATION"),
    _r("0110", "7255", "OPEX_ROOMS"),
    _r("0200", "7030", "OH_MAINTENANCE"),
    _r("0200", "7480", "OH_MAINTENANCE"),
    _r("0121", "4120", "REV_PRIVATE_BAR"),
    _r("0121", "4999", "OPEX_PRIVATE_BAR"),
    _r("0121", "5201", "COS_PRIVATE_BAR"),
    _r("0120", "5165", "COS_FB_MISC"),
    _r("0120", "4110", "REV_FB"),
]


def test_el_costo_de_transporte_se_queda_en_transporte():
    m, como = pl_engine.construir_resolvedor(REGLAS)("0152", "5360")
    assert (m["report_line_code"], como) == ("COS_TRANSPORTATION", "vecina")


def test_mantenimiento_no_cae_en_habitaciones():
    m, como = pl_engine.construir_resolvedor(REGLAS)("0200", "7255")
    assert (m["report_line_code"], como) == ("OH_MAINTENANCE", "vecina")


def test_el_private_bar_se_queda_en_el_private_bar():
    res = pl_engine.construir_resolvedor(REGLAS)
    assert res("0121", "5165")[0]["report_line_code"] == "COS_PRIVATE_BAR"
    # La 4999 (crédito de reparto, que va a gasto) no sirve de vecina de un ingreso.
    assert res("0121", "4110")[0]["report_line_code"] == "REV_PRIVATE_BAR"


def test_la_regla_propia_sigue_mandando():
    m, como = pl_engine.construir_resolvedor(REGLAS)("0205", "5360")
    assert (m["report_line_code"], como) == ("COH_CLARO_HUERTA", "exact")


def test_sin_reglas_de_esa_clase_en_el_departamento_queda_el_descarte_marcado():
    m, como = pl_engine.construir_resolvedor(REGLAS)("0300", "5360")
    assert (m["report_line_code"], como) == ("COH_CLARO_HUERTA", "FALLBACK")


def test_el_precierre_avisa_lo_que_quedo_sin_regla_propia():
    from decimal import Decimal
    from app.revision import nivel1_estructura as n1
    res = pl_engine.construir_resolvedor(REGLAS)

    def como_de(d, c):
        m, como = res(d, c)
        return ((m or {}).get("report_line_code", ""), como)

    filas = [{"fila": 1, "cuenta": "5360-0152", "cuenta_base": 5360, "descripcion": "TRANSPORTATION COST",
              "depto": "0152", "destino_finplan": "0152", "mes_usd": Decimal("1610")}]
    h = n1.cuentas_sin_regla_propia(filas, como_de)
    assert len(h) == 1 and h[0].clave == "cuenta_sin_regla_propia"
    assert n1.cuentas_en_linea_prestada(filas, como_de) == []
