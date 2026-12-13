# Pestaña Balance Sheet FORMULADA (owner 14-dic-2026: «todo debe estar formulado entre los tabs»).
# exec dentro de libro_budget.py. Oct-26 real + nov–dic 2026 (Forecast November CF) + 12 meses del año.
from app.export.cf_paquete.formulas import balance as _balance

_RES = {"NET_OPERATING_INCOME": 11, "CAPEX_PREV": 14, "CAPEX_NEW": 15, "CAPEX_SMALL": 16, "CAPEX_LARGE": 17,
        "WC_DEP_RECV": 21, "WC_DEP_APPL": 22, "WC_AP": 23, "WC_AR": 24, "WC_TAX": 25, "WC_PROV": 26,
        "WC_RENTTAX": 27, "WC_SERVICE": 28, "OTH_RENTA": 32, "OTH_CONTRIB": 33, "OTH_OTHER": 34,
        "OTH_FX": 35, "OTH_HOUSE": 36, "OTH_ADJUST": 37}
_SKIP = {"BEGINNING_CASH", "ENDING_CASH", "NET_CHANGE", "REVENUE", "OPEX", "OVERHEAD", "NONALLOC", "TOTAL_EXPENSES"}
_cf26 = {k: v for k, v in CF26.items() if k not in _SKIP and not k.startswith(("SUBTOTAL", "TOTAL"))}
_keys = list(_RES) + [k for k in _cf26 if k not in _RES]
_mov = {}
for _k in _keys:
    _v26 = _cf26.get(_k) or [0] * 12
    _mov[_k] = [round(float(_v26[10] or 0), 2), round(float(_v26[11] or 0), 2)] + \
               [f"=Resumen!{RC[m]}{_RES[_k]}" if _k in _RES else 0 for m in range(12)]
_pl = {k: ["=" + PLREF(k, 10 + j) for j in range(14)]
       for k in ("NET_PROFIT", "DEPRECIATION", "INCOME_TAXES", "CAPITAL_RESERVE")}
_meses = [(2026, 11), (2026, 12)] + [(SC["year"], m) for m in range(1, 13)]
_caja = [f"='Real 2026'!M{_REAL_END}", f"='Real 2026'!N{_REAL_END}"] + [f"=Resumen!{RC[m]}42" for m in range(12)]
Bz, _BZ = _balance(
    wb, "Balance Sheet", f"Balance Sheet proyectado — {LABEL}",
    f"Se muestra {SC['year']} (dic-{str(SC['year'] - 1)[2:]} = punto de partida). Oct-26 real y nov-26 están ocultos (clic derecho → Mostrar). Cada mes = mes anterior + movimientos del cash flow + P&L, TODO con fórmulas "
    "(nov–dic 2026: Forecast November CF; 2027: hoja Resumen y P&L del año). Al pie, el balance de FinPlan para control. "
    "Owner 14-dic-2026: se deja así mientras contabilidad revisa aguinaldo, vacaciones e IVA.",
    BS, _meses, _mov, _pl, _caja, "nov–dic 2026: Forecast November CF (dato) · 2027: hoja Resumen (fórmula)", anio=SC["year"])
_c = _BZ["cols"]
put(K, "B60", "Balance Sheet: Σ |balance de este libro − balance de FinPlan| (14 meses) — debe ser 0", bold=True)
put(K, "C60", f"=SUMPRODUCT(ABS('Balance Sheet'!{_c[0]}{_BZ['chk'] + 3}:{_c[-1]}{_BZ['chk'] + 3}))", fmt=NUM, bold=True, fill=YEL)
put(K, "B61", "Balance Sheet: Σ |activos − pasivos y capital| — debe ser 0", bold=True)
put(K, "C61", f"=SUMPRODUCT(ABS('Balance Sheet'!{_c[0]}{_BZ['chk'] + 1}:{_c[-1]}{_BZ['chk'] + 1}))", fmt=NUM, bold=True, fill=YEL)
put(K, "B62", "Balance Sheet: Σ |caja del balance − caja del cash flow| — debe ser 0", bold=True)
put(K, "C62", f"=SUMPRODUCT(ABS('Balance Sheet'!{_c[0]}{_BZ['chk'] + 2}:{_c[-1]}{_BZ['chk'] + 2}))", fmt=NUM, bold=True, fill=YEL)
put(K, "B63", "Balance Sheet: Σ |conciliación cuenta por cuenta con el cash flow| — debe ser 0", bold=True)
put(K, "C63", f"=SUM('Balance Sheet'!{_c[0]}{_BZ['conc']}:{_c[-1]}{_BZ['conc']})", fmt=NUM, bold=True, fill=YEL)
