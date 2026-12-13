"""La factura mensual del proveedor de planilla NO trae el aguinaldo (owner,
13-dic-2026): la provisión es gasto del hotel y sale entera en diciembre por
Provisiones. Diferirla con la factura la movía un mes y la contaba en dos filas."""
from app.engine.cashflow_budget import WC_MODEL_DEFAULTS, wc_schedule


def _p(**kw):
    p = dict(WC_MODEL_DEFAULTS)
    p.update(payroll_next_pct=1.0, aguinaldo_series=[10.0] * 12, aguinaldo_pay_month=12)
    p.update(kw)
    return p


def test_factura_diferida_excluye_aguinaldo():
    R = [1000.0] * 12
    C = [500.0] * 12
    pr = [200.0] * 12          # planilla total = 190 factura + 10 aguinaldo
    s = wc_schedule(R, C, _p(), pr=pr)
    assert all(abs(v - 190.0) < 1e-6 for v in s["deferred_payroll"])


def test_aguinaldo_neto_cero_hasta_diciembre():
    R = [1000.0] * 12
    C = [500.0] * 12
    pr = [200.0] * 12
    s = wc_schedule(R, C, _p(), pr=pr)
    # A/P de planilla no se mueve con el aguinaldo (factura plana = sin Δ)
    assert all(abs(s["deferred_payroll"][t] - s["deferred_payroll"][t - 1]) < 1e-6 for t in range(1, 12))
    assert abs(s["agu_pay"][11] - 120.0) < 1e-6


def test_management_fee_se_paga_100_el_mes_siguiente():
    R = [1000.0] * 12
    C = [500.0] * 12
    p = _p(_fee_window=[30.0] * 12, ap_same_pct=0.6)
    s = wc_schedule(R, C, p, pr=[200.0] * 12)
    assert all(abs(v - 30.0) < 1e-6 for v in s["deferred_fee"])
    # el resto de proveedores (500 − 200 planilla − 30 fee) sigue al 40%
    assert all(abs(v - 0.4 * 270.0) < 1e-6 for v in s["deferred_vendors"])


def test_fee_regla_activa_aunque_los_criterios_no_traigan_la_clave():
    p = {k: v for k, v in _p(_fee_window=[30.0] * 12).items() if k != "mgmt_fee_next_pct"}
    s = wc_schedule([1000.0] * 12, [500.0] * 12, p, pr=[200.0] * 12)
    assert all(abs(v - 30.0) < 1e-6 for v in s["deferred_fee"])
