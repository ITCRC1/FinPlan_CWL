"""Balance proyectado desde el cash flow: cuadra cada mes y la caja pega con el CF."""
from app.engine.balance_desde_cashflow import proyectar_balance

ANCLA = [
    ("Assets", "ASSET", True, 0), ("A/R - Travel Agencies", "ASSET", False, 25000),
    ("($) - Banks", "ASSET", False, 400000), ("Local currency", "ASSET", False, 17000),
    ("Total Cash & Banks", "ASSET", True, 417000),
    ("Deferred Taxes (Deferred Losses for future tax reductions)", "ASSET", False, 3700000),
    ("Land", "ASSET", False, 2000000), ("Buildings", "ASSET", False, 6000000),
    ("Buildings (in progress)", "ASSET", False, 700000), ("Vehicles", "ASSET", False, 400000),
    ("Total Fixed Assets", "ASSET", True, 9100000), ("Total assets", "ASSET", True, 13242000),
    ("Liabilities", "LIABILITY", True, 0), ("A/P - USD Vendors", "LIABILITY", False, 130000),
    ("Payroll provisions and other current liabilities", "LIABILITY", False, 77000),
    ("Tax Provisions - Payable", "LIABILITY", False, -71000), ("Expense provisions", "LIABILITY", False, 12000),
    ("Capital reserves", "LIABILITY", False, 9000), ("Deposits (guests)", "LIABILITY", False, 958000),
    ("Total current liabilities", "LIABILITY", True, 1115000), ("Total liabilities", "LIABILITY", True, 1115000),
    ("Capital", "EQUITY", True, 0), ("YTD Profit & Loss", "EQUITY", False, -441000),
    ("Hovde", "EQUITY", False, 11700000), ("SCP", "EQUITY", False, 3962000),
    ("Total Owners Capital", "EQUITY", True, 15662000),
    ("P&L from previous yrs", "EQUITY", False, -3094000),
    ("Total capital", "EQUITY", True, 12127000), ("Capital & Liab. Sum", "EQUITY", True, 13242000),
]


def _ancla():
    return [{"label": l, "section": s, "is_total": t, "indent": 0, "usd": v} for l, s, t, v in ANCLA]


def _mes(mes, caja_ini, noi, capex, wc, pl):
    net = noi - capex + sum(wc.values())
    cf = {"NET_OPERATING_INCOME": noi, "CAPEX_LARGE": capex, "NET_CHANGE": net,
          "SUBTOTAL_CAPEX": capex, "SUBTOTAL_WC": sum(wc.values()), "TOTAL_EXPENSES": -1.0,
          "ENDING_CASH": caja_ini + net, **wc}
    return {"mes": mes, "cf": cf, "pl": pl, "caja_cf": caja_ini + net}


def test_cuadra_y_pega_con_caja():
    pl = {"NET_PROFIT": 20000, "DEPRECIATION": 30000, "INCOME_TAXES": 10000, "CAPITAL_RESERVE": 15000}
    m1 = _mes(11, 417000, 75000, 15000, {"WC_DEP_RECV": 300000, "WC_DEP_APPL": -100000, "WC_AR": -5000,
                                          "WC_AP": 12000, "WC_TAX": -8000, "WC_PROV": 4000, "OTH_HOUSE": 1000}, pl)
    m2 = _mes(12, m1["caja_cf"], 75000, 15000, {"WC_DEP_APPL": -50000, "WC_SERVICE": 500}, pl)
    m3 = _mes(1, m2["caja_cf"], 75000, 0, {"WC_AP": -20000}, pl)
    r = proyectar_balance(_ancla(), [m1, m2, m3])
    assert all(abs(x) < 0.01 for x in r["checks"]["cuadre"])
    assert all(abs(x) < 0.01 for x in r["checks"]["caja_vs_cf"])
    ln = {l["label"]: l["values"] for l in r["lines"]}
    assert ln["YTD Profit & Loss"][2] == 20000          # enero arranca de cero
    assert ln["P&L from previous yrs"][2] == -3094000 - 441000 + 40000
    assert ln["Total Owners Capital"][2] == 15662000      # no mete el YTD
    assert ln["Land"][2] == 2000000                       # la tierra no se deprecia
    assert len(r["avisos"]) == 1 and "OTH_HOUSE" in r["avisos"][0]   # sin Guest Ledger en este ancla


def test_ancla_sin_fila_assets_igual_mueve_la_caja():
    """Balance real de nov-2026: Integrity no trajo la fila «Assets» y los activos se
    cargaron con sección vacía. La caja tiene que moverse igual (owner 2026-12-21)."""
    pl = {"NET_PROFIT": 20000, "DEPRECIATION": 30000, "INCOME_TAXES": 10000, "CAPITAL_RESERVE": 15000}
    ancla = [dict(l, section="" if l["section"] == "ASSET" else l["section"]) for l in _ancla()[1:]]
    m1 = _mes(12, 417000, 75000, 15000, {"WC_DEP_APPL": -50000, "WC_AP": 12000}, pl)
    m2 = _mes(1, m1["caja_cf"], 75000, 0, {"WC_AP": -20000}, pl)
    r = proyectar_balance(ancla, [m1, m2])
    assert all(abs(x) < 0.01 for x in r["checks"]["cuadre"])
    assert all(abs(x) < 0.01 for x in r["checks"]["caja_vs_cf"])
    ln = {l["label"]: l for l in r["lines"]}
    assert ln["($) - Banks"]["values"][0] == 400000 + 75000 - 15000 - 50000 + 12000
    assert ln["($) - Banks"]["section"] == "ASSET" and ln["A/P - USD Vendors"]["section"] == "LIABILITY"
