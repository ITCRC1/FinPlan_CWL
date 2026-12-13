"""Provisión de vacaciones solo en balance (owner, 14-dic-2026): 1 día por
persona por mes según su salario total; se disfrutan may–oct; no afecta P&L."""
from app.engine.cashflow_budget import _vacaciones, wc_schedule


def test_se_provisiona_cada_mes_y_se_paga_may_oct():
    dia = [100.0] * 12                      # valor de 1 día de toda la planilla
    acc, pay = _vacaciones({"vac_series": dia}, 24)
    assert acc == [100.0] * 24
    assert all(pay[t] == 0 for t in (0, 1, 2, 3, 10, 11))
    assert all(pay[t] > 0 for t in range(4, 10))
    saldo = 0.0
    for t in range(24):
        saldo += acc[t] - pay[t]
        if t % 12 == 9:                     # al cerrar octubre la provisión queda en 0
            assert abs(saldo) < 1e-6
    assert abs(sum(acc[:10]) - sum(pay[:10])) < 1e-6


def test_dias_en_cero_apaga():
    acc, pay = _vacaciones({"vac_series": [100.0] * 12, "vac_dias_mes": 0}, 12)
    assert not any(acc) and not any(pay)


def test_sin_planilla_no_cambia_nada():
    R, C = [1000.0] * 12, [500.0] * 12
    a = wc_schedule(R, C, {})
    b = wc_schedule(R, C, {"vac_series": None})
    assert a["WC_PROV"] == b["WC_PROV"]


def test_entra_en_provisiones_de_planilla():
    R, C = [1000.0] * 12, [500.0] * 12
    base = wc_schedule(R, C, {})["WC_PROV"]
    con = wc_schedule(R, C, {"vac_series": [10.0] * 12})["WC_PROV"]
    dif = [con[t] - base[t] for t in range(12)]
    assert dif[0] == 10.0                   # enero: se provisiona, no sale caja
    assert dif[6] < 0                       # julio: se pagan vacaciones
