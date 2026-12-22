"""Balance Sheet proyectado DESDE EL CASH FLOW (owner, 14-dic-2026).

«Reconstruir el balance partiendo de los actuales de octubre y estimar hasta
2027; el efectivo disponible tiene que pegar con el balance estimado; el modelo
debe quedar vivo: se actualiza solo al mover las versiones 2027».

Regla: cada partida del cash flow del mes mueve UNA línea del balance, con el
signo que corresponde. La caja del balance = caja del ancla + net change del
cash flow, así que pega con la caja del cash flow por construcción, y el balance
cuadra (Total assets = Capital & Liab.) porque todo peso de caja tiene su
contrapartida:

    Net Operating Income (EBITDA antes de capital) se abre con el P&L del mes:
        utilidad neta           → YTD Profit & Loss (patrimonio)
        depreciación            → baja el activo fijo depreciable (no es caja)
        renta del P&L (30%)     → consume el impuesto diferido activo (pérdidas
                                  fiscales); la renta no se paga (owner)
        capital reserve 4%      → pasivo Capital reserves (fondo apartado)
        diferencia (si hubiera) → YTD Profit & Loss, informada en `avisos`
    CapEx (todas las filas)     → Buildings (in progress)
    Depósitos recibidos/aplicados → Deposits (guests)
    A/R agencias                → A/R - Travel Agencies
    A/P (proveedores, planilla, fees) → A/P - USD Vendors
    IVA / renta retenida        → Tax Provisions - Payable
    Provisiones (aguinaldo…), servicio 10% → Payroll provisions
    Guest ledger                → Guest Ledger (In house)
    Aportes de socios           → Owners Capital
    Diferencial cambiario       → Exchange rate effect
    Otros / ajustes             → Expense provisions

En enero, el YTD Profit & Loss del año que cerró pasa a «P&L from previous yrs».
"""
from __future__ import annotations

# (prefijo/clave de fila del cash flow, palabras de la línea del balance, naturaleza)
#  naturaleza: +1 = pasivo/patrimonio (sube con entrada de caja)
#              −1 = activo (baja con entrada de caja)
MAPA_CF = [
    ("WC_DEP_", ("deposits (guests)", "deposits"), +1),
    ("WC_AR", ("a/r - travel", "a/r"), -1),
    ("WC_AP", ("a/p - usd vendors", "a/p - usd", "a/p"), +1),
    ("WC_TAX", ("tax provisions", "taxes payable"), +1),
    ("WC_RENTTAX", ("tax provisions", "taxes payable"), +1),
    ("OTH_RENTA", ("tax provisions", "taxes payable"), +1),
    ("WC_PROV", ("payroll provisions", "other current liabilities"), +1),
    ("WC_SERVICE", ("payroll provisions", "other current liabilities"), +1),
    ("OTH_HOUSE", ("guest ledger",), -1),
    ("OTH_CONTRIB", ("owners capital", "scp"), +1),
    ("OTH_FX", ("exchange rate effect",), +1),
    ("OTH_", ("expense provisions", "other current liabilities"), +1),
]
CAPEX_DESTINO = ("buildings (in progress)", "in progress", "buildings")
DEPRECIABLES = ("buildings", "furniture", "vehicle", "equipment", "machinery")
NO_DEPRECIA = ("in progress", "land")
CAJA = ("($) - banks", "banks")
YTD = ("ytd profit",)
PREVIOS = ("p&l from previous", "previous yrs", "retained")
RESERVA = ("capital reserve",)
DIFERIDO_ACTIVO = ("deferred taxes (deferred losses", "deferred losses")
# filas del cash flow que NO son movimientos (subtotales, caja, partes del NOI)
NO_MOV = {"BEGINNING_CASH", "ENDING_CASH", "NET_CHANGE", "NET_OPERATING_INCOME",
          "REVENUE", "OPEX", "OVERHEAD", "NONALLOC", "TOTAL_EXPENSES"}


def completar_secciones(base: list[dict]) -> list[dict]:
    """Las líneas sin sección antes del primer pasivo/patrimonio son ACTIVO.
    El balance real de nov-2026 vino sin la fila «Assets» (Integrity cambió el
    formato): los activos quedaron con sección vacía, _busca(…, "ASSET") no
    encontraba la caja y el balance proyectado la dejaba fija en el saldo real
    (owner 2026-12-21). Se corrige al leer, sin tocar lo cargado."""
    vista = False
    for ln in base:
        sec = ln.get("section") or ""
        if sec in ("LIABILITY", "EQUITY"):
            vista = True
        elif not sec and not vista:
            ln["section"] = "ASSET"
    return base


def _busca(base, claves, seccion=None, excluir=()):
    for clave in claves:
        for i, ln in enumerate(base):
            low = ln["label"].strip().lower()
            if ln["is_total"] or (seccion and ln.get("section") != seccion):
                continue
            if any(x in low for x in excluir):
                continue
            if low.startswith(clave) or clave in low:
                return i
    return None


def _bloques_de_totales(base):
    """Para cada total, qué líneas de detalle suma (aprendido del ancla real:
    el sufijo MÁS LARGO de detalles —primero del bloque, después de la sección—
    cuya suma da el total del ancla). «Capital & Liab.» = pasivo + patrimonio."""
    out = {}
    for i, ln in enumerate(base):
        if not ln["is_total"]:
            continue
        low = ln["label"].strip().lower()
        a = float(ln["usd"] or 0)
        if "capital & liab" in low or "capital and liab" in low:
            out[i] = [k for k, x in enumerate(base[:i]) if not x["is_total"]
                      and x.get("section") in ("LIABILITY", "EQUITY")]
            continue
        sec = ln.get("section")
        det_sec = [k for k in range(i) if not base[k]["is_total"] and base[k].get("section") == sec]
        ult_total = max([k for k in range(i) if base[k]["is_total"]
                         and base[k].get("section") == sec] + [-1])
        det_blq = [k for k in det_sec if k > ult_total]
        elegido = None
        for cand in (det_blq, det_sec):
            for n in range(len(cand), 0, -1):
                suf = cand[-n:]
                if abs(sum(float(base[k]["usd"] or 0) for k in suf) - a) <= 2.0:
                    elegido = suf
                    break
            if elegido is not None:
                break
        if elegido is None and abs(a) < 0.5:
            elegido = []          # encabezado (Assets, Liabilities, Capital…)
        out[i] = elegido if elegido is not None else None
    return out


def proyectar_balance(anchor_lines: list[dict], meses: list[dict]) -> dict:
    """anchor_lines: balance real [{label, section, is_total, indent, usd}].
    meses: por mes proyectado {"mes": 1..12, "cf": {fila: valor}, "pl": {NET_PROFIT,
    DEPRECIATION, INCOME_TAXES, CAPITAL_RESERVE}, "caja_cf": caja final del CF,
    "fuente": etiqueta}. Devuelve líneas con valores, chequeos y avisos."""
    base = completar_secciones([dict(l) for l in anchor_lines])
    cur = [float(l["usd"] or 0) for l in base]
    bloques = _bloques_de_totales(base)
    i_caja = _busca(base, CAJA, "ASSET")
    i_ytd = _busca(base, YTD, "EQUITY")
    i_prev = _busca(base, PREVIOS, "EQUITY")
    i_res = _busca(base, RESERVA, "LIABILITY")
    i_dif = _busca(base, DIFERIDO_ACTIVO, "ASSET")
    i_capex = _busca(base, CAPEX_DESTINO, "ASSET")
    deprec = [i for i, ln in enumerate(base) if not ln["is_total"] and ln.get("section") == "ASSET"
              and any(k in ln["label"].lower() for k in DEPRECIABLES)
              and not any(k in ln["label"].lower() for k in NO_DEPRECIA)]
    peso = sum(max(0.0, cur[i]) for i in deprec) or 1.0
    w = {i: max(0.0, cur[i]) / peso for i in deprec}
    destino = {}
    avisos: list[str] = []
    sin_linea: set[str] = set()
    cols, chk_cuadre, chk_caja, caja_cf, residuos = [], [], [], [], []
    i_tot_caja = next((i for i, ln in enumerate(base) if ln["is_total"]
                       and "cash" in ln["label"].lower()), None)

    def aplica(i, v):
        if i is not None and v:
            cur[i] += v

    for m in meses:
        cf, pl = m.get("cf", {}), m.get("pl", {})
        if m.get("mes") == 1 and i_ytd is not None and i_prev is not None:
            cur[i_prev] += cur[i_ytd]          # cierre de año
            cur[i_ytd] = 0.0
        # 1) movimientos de capital de trabajo, otros y capex
        for k, v in cf.items():
            if k in NO_MOV or k.startswith(("SUBTOTAL", "TOTAL")) or not v:
                continue
            if k.startswith("CAPEX_"):
                aplica(i_capex, float(v))      # capex = salida de caja → activo fijo
                continue
            regla = next((r for r in MAPA_CF if k.startswith(r[0])), None)
            if regla is None:
                sin_linea.add(k)
                regla = ("", ("expense provisions", "other current liabilities"), +1)
            if k not in destino:
                d = _busca(base, regla[1])
                if d is None:      # sin línea propia: a un pasivo de respaldo (nunca se pierde)
                    sin_linea.add(k)
                    d = _busca(base, ("expense provisions", "other current liabilities"), "LIABILITY") \
                        or _busca(base, ("",), "LIABILITY")
                    destino[k] = (d, +1)
                else:
                    destino[k] = (d, regla[2])
            aplica(destino[k][0], destino[k][1] * float(v))
        # 2) el NOI se abre con el P&L
        noi = float(cf.get("NET_OPERATING_INCOME", 0) or 0)
        np_ = float(pl.get("NET_PROFIT", 0) or 0)
        dep = float(pl.get("DEPRECIATION", 0) or 0)
        tax = float(pl.get("INCOME_TAXES", 0) or 0)
        res = float(pl.get("CAPITAL_RESERVE", 0) or 0)
        resid = noi - (np_ + dep + tax + res)
        residuos.append(round(resid, 2))
        aplica(i_ytd, np_ + resid)
        for i, wi in w.items():
            cur[i] -= dep * wi
        aplica(i_dif, -tax)
        aplica(i_res, res)
        # 3) caja
        aplica(i_caja, float(cf.get("NET_CHANGE", 0) or 0))
        # 4) totales
        for i, blq in bloques.items():
            if blq is not None:
                cur[i] = sum(cur[k] for k in blq)
        ta = next((cur[i] for i, ln in enumerate(base) if ln["is_total"]
                   and ln["label"].strip().lower().startswith("total assets")), 0.0)
        cl = next((cur[i] for i, ln in enumerate(base) if ln["is_total"]
                   and "capital & liab" in ln["label"].lower()), 0.0)
        chk_cuadre.append(round(ta - cl, 2))
        caja_bs = cur[i_tot_caja] if i_tot_caja is not None else (cur[i_caja] if i_caja is not None else 0.0)
        ccf = m.get("caja_cf")
        caja_cf.append(round(ccf, 2) if ccf is not None else None)
        chk_caja.append(round(caja_bs - ccf, 2) if ccf is not None else None)
        cols.append([round(x, 2) for x in cur])

    if sin_linea:
        avisos.append("Filas del cash flow sin línea propia en el balance (van a Expense provisions): "
                      + ", ".join(sorted(sin_linea)))
    if any(abs(r) > 1 for r in residuos):
        avisos.append("El Net Operating Income del cash flow no es igual al EBITDA antes de capital "
                      "del P&L en algunos meses; la diferencia va al YTD Profit & Loss.")
    if any(b is None for b in bloques.values()):
        avisos.append("Algún total del balance no se pudo reconstruir desde el ancla.")
    lines = [{"label": ln["label"], "section": ln.get("section", ""), "is_total": ln["is_total"],
              "indent": ln.get("indent", 0), "anchor": round(float(ln["usd"] or 0), 2),
              "values": [c[i] for c in cols]} for i, ln in enumerate(base)]
    return {"lines": lines, "checks": {"cuadre": chk_cuadre, "caja_cf": caja_cf,
                                       "caja_vs_cf": chk_caja, "residuo_noi": residuos},
            "avisos": avisos}
