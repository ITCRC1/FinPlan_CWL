# Pestaña Balance Sheet FORMULADA (owner 14-dic-2026: «todo debe estar formulado entre los tabs»).
# exec dentro de libro_budget.py. Último balance real + los meses de 2026 que falten (forecast anclado) + 12 meses del año.
# owner 2026-12-21: antes fijo «oct-26 real + nov–dic November CF»; con el balance real de nov-26 cargado
# FinPlan devuelve 13 columnas (dic-26 + 2027) y el libro pedía 14 → IndexError y «Failed to fetch».
from app.export.cf_paquete.formulas import balance as _balance

_RES = {"NET_OPERATING_INCOME": 11, "CAPEX_PREV": 14, "CAPEX_NEW": 15, "CAPEX_SMALL": 16, "CAPEX_LARGE": 17,
        "WC_DEP_RECV": 21, "WC_DEP_APPL": 22, "WC_AP": 23, "WC_AR": 24, "WC_TAX": 25, "WC_PROV": 26,
        "WC_RENTTAX": 27, "WC_SERVICE": 28, "OTH_RENTA": 32, "OTH_CONTRIB": 33, "OTH_OTHER": 34,
        "OTH_FX": 35, "OTH_HOUSE": 36, "OTH_ADJUST": 37}
_SKIP = {"BEGINNING_CASH", "ENDING_CASH", "NET_CHANGE", "REVENUE", "OPEX", "OVERHEAD", "NONALLOC", "TOTAL_EXPENSES"}
_cf26 = {k: v for k, v in CF26.items() if k not in _SKIP and not k.startswith(("SUBTOTAL", "TOTAL"))}
_keys = list(_RES) + [k for k in _cf26 if k not in _RES]
_npre = len(BS["lines"][0]["values"]) - 12          # meses de 2026 proyectados (después del último balance real)
assert 0 <= _npre <= 12 and all(len(ln["values"]) == _npre + 12 for ln in BS["lines"]), "balance de FinPlan con columnas desparejas"
_m0 = 12 - _npre                                    # índice (0 = ene) del primer mes proyectado de 2026
_MES_ES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
_yy = str(SC["year"] - 1)[2:]
_ult_txt = f"{_MES_ES[_m0 - 1]}-{_yy}" if _m0 else f"dic-{str(SC['year'] - 2)[2:]}"
_pre_txt = (f"{_MES_ES[_m0]}-{_yy}" if _npre == 1 else f"{_MES_ES[_m0]}–{_MES_ES[11]} {SC['year'] - 1}") if _npre else ""
_mov = {}
for _k in _keys:
    _v26 = _cf26.get(_k) or [0] * 12
    _mov[_k] = [round(float(_v26[_m0 + i] or 0), 2) for i in range(_npre)] + \
               [f"=Resumen!{RC[m]}{_RES[_k]}" if _k in _RES else 0 for m in range(12)]
_pl = {k: ["=" + PLREF(k, _m0 + j) for j in range(_npre + 12)]
       for k in ("NET_PROFIT", "DEPRECIATION", "INCOME_TAXES", "CAPITAL_RESERVE")}
_meses = [(SC["year"] - 1, _m0 + 1 + i) for i in range(_npre)] + [(SC["year"], m) for m in range(1, 13)]
_caja = [f"='Real 2026'!{L(3 + _m0 + i)}{_REAL_END}" for i in range(_npre)] + [f"=Resumen!{RC[m]}42" for m in range(12)]
Bz, _BZ = _balance(
    wb, "Balance Sheet", f"Balance Sheet proyectado — {LABEL}",
    f"Columna C = balance REAL de {_ult_txt} (Integrity / owner-dashboard){'; todo es del Hotel: las Villas no tuvieron movimientos en ' + str(SC['year'] - 1) if SC.get('unidad') else ''}. Después, estimado mes a mes hasta dic-{str(SC['year'])[2:]}. Cada mes = mes anterior + movimientos del cash flow + P&L, TODO con fórmulas "
    f"({_pre_txt}: Forecast {ANC_V}; {SC['year']}: hoja Resumen y P&L del año). Al pie, el balance de FinPlan para control. "
    "Owner 14-dic-2026: se deja así mientras contabilidad revisa aguinaldo, vacaciones e IVA.",
    BS, _meses, _mov, _pl, _caja, f"{_pre_txt}: Forecast {ANC_V} (dato) · {SC['year']}: hoja Resumen (fórmula)", anio=SC["year"], ver_ancla=True)
_c = _BZ["cols"]
put(K, "B60", f"Balance Sheet: Σ |balance de este libro − balance de FinPlan| ({_npre + 12} meses) — debe ser 0", bold=True)
put(K, "C60", f"=SUMPRODUCT(ABS('Balance Sheet'!{_c[0]}{_BZ['chk'] + 3}:{_c[-1]}{_BZ['chk'] + 3}))", fmt=NUM, bold=True, fill=YEL)
put(K, "B61", "Balance Sheet: Σ |activos − pasivos y capital| — debe ser 0", bold=True)
put(K, "C61", f"=SUMPRODUCT(ABS('Balance Sheet'!{_c[0]}{_BZ['chk'] + 1}:{_c[-1]}{_BZ['chk'] + 1}))", fmt=NUM, bold=True, fill=YEL)
put(K, "B62", "Balance Sheet: Σ |caja del balance − caja del cash flow| — debe ser 0", bold=True)
put(K, "C62", f"=SUMPRODUCT(ABS('Balance Sheet'!{_c[0]}{_BZ['chk'] + 2}:{_c[-1]}{_BZ['chk'] + 2}))", fmt=NUM, bold=True, fill=YEL)
put(K, "B63", "Balance Sheet: Σ |conciliación cuenta por cuenta con el cash flow| — debe ser 0", bold=True)
put(K, "C63", f"=SUM('Balance Sheet'!{_c[0]}{_BZ['conc']}:{_c[-1]}{_BZ['conc']})", fmt=NUM, bold=True, fill=YEL)
