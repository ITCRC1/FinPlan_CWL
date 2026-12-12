# -*- coding: utf-8 -*-
"""Las láminas de la presentación de junta, en orden.

No se corre solo: lo ejecuta armar_pptx.py por bloques. Cada bloque empieza con
un encabezado `# <n> · <nombre>`; todo lo anterior al primero es el preámbulo
(datos y funciones) y tiene que correr sin error en cualquier hotel."""
import sys, os, collections
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from modelo import cargar, money, num, pct, var_pct, MES
import kit
from kit import Deck, GOOD, BAD, TXT, DRED, GRAY, DGRAY, MUTED, RED, PINK, LIGHT

TPL, DATA, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
M = cargar(DATA)
META = M['raw']['meta']
HOTEL, HOTEL_NAME = META['hotel'], META['hotel_name']
YB, YF = int(META['yb']), int(META['yf'])
P, G, K = M['P'], M['G'], M['kpi']
F, B = 'F26', 'B27'                  # llaves internas: F = Forecast vigente, B = Budget
kF, kB = K[F], K[B]
LB = f'Budget {YB}'
LF_LARGO = f"Forecast {META['fc_mes']} {YF}"
LF = f"Forecast {META['fc_mes'][:3]} {YF}"
CF, CB = f'F{YF % 100:02d}', f'B{YB % 100:02d}'
kit.FOOT = f'{LB} vs {LF_LARGO}  ·  Source: FinPlan {HOTEL}'
HDR = ['', LF, LB, 'Var $', 'Var %']
MES_L = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October',
         'November', 'December']
if HOTEL == 'CWL':
    CERR = [9]                                    # octubre cerrado en los dos años
else:   # meses cerrados del hotel (tabla hotels) o sin noches disponibles en ningún escenario
    _cm = {int(x) - 1 for x in str(META.get('closed_months') or '').replace(';', ',').split(',') if x.strip().isdigit()}
    CERR = sorted(_cm | {m for m in range(12) if not kB['av'][m] and not kF['av'][m]})
OPEN = [i for i in range(12) if i not in CERR]
MO = [MES[i] for i in OPEN]
CERR_TXT = f" ({', '.join(MES_L[i] for i in CERR)} closed)" if CERR else ''
D = Deck(TPL)
import json as _json, os as _os
SUP = _json.load(open(_os.path.join(_os.path.dirname(DATA), 'data_sup.json'), encoding='utf-8'))
SUPB = SUP['B27'].get('supuestos') or {}
MENS = SUPB.get('mensual') or {}


def meses_con(clave):
    vals = MENS.get(clave) or [None] * 12
    grupos = {}
    for i, v in enumerate(vals):
        if v is not None:
            grupos.setdefault(v, []).append(MES[i])
    return grupos


def describe(clave, anual, fmt='{:.0f}%'):
    g = meses_con(clave)
    extra = [f"{fmt.format(v)} {', '.join(ms)}" for v, ms in g.items() if v != anual]
    return fmt.format(anual) + (f" ({'; '.join(extra)})" if extra else '')


BEV_A = float(SUP['B27'].get('beverage_pct') or 34)
NC_A = float(SUPB.get('no_consume_pct') or 0)
NP_A = float(SUP['B27'].get('sust_no_paga_efectivo') or 0)


def vc(b, f, cost=False, money_fmt=True):
    d = b - f
    good = (d < 0) if cost else (d > 0)
    col = TXT if abs(d) < 0.5 else (GOOD if good else BAD)
    return (money(d) if money_fmt else num(d), {'color': col})


def vp(b, f, cost=False):
    if f < 0 and not cost:
        return ('n/m', {'color': GOOD if b > f else BAD})
    d = b - f
    good = (d < 0) if cost else (d > 0)
    col = TXT if abs(d) < 0.5 else (GOOD if good else BAD)
    return (var_pct(b, f), {'color': col})


def row(label, f, b, cost=False, fmt=money):
    return [label, fmt(f), fmt(b), vc(b, f, cost, fmt is money), vp(b, f, cost)]


def pp(b, f):
    d = (b - f) * 100
    return (f"{d:+.1f} pp", {'color': GOOD if d > 0.05 else (BAD if d < -0.05 else TXT)})


RAW = M['raw']


def gl_mes(k, cat, key):
    """{grupo: [12 meses]} del mayor por categoria (PAYROLL por depto, el resto por renglon)."""
    t = collections.defaultdict(lambda: [0.0] * 12)
    for r in RAW[f'gl_{k}']['cuentas']:
        if r['categoria'] == cat:
            for i, v in enumerate(r['meses'][:12]):
                t[r[key]][i] += v
    return t


def kfmt(x):
    if abs(x) < 50:
        return '–'
    v = x / 1000
    return f"({abs(v):,.1f})" if v < 0 else f"{v:,.1f}"


def month_slide(title, filas, nota, cost=True, extra=None, bullets=None, notes=None):
    """filas: [(etiqueta, meses_B27[12], total_F26)] — la ultima es el total.
    extra: filas ya formateadas que van debajo (porcentajes, FTE)."""
    s = D.slide(title, notes=notes or f'{LB} by month from FinPlan {HOTEL} (Budget Working {YB}, recalculated '
                f'with the monthly assumptions). {LF_LARGO} shown as the annual comparison.')
    hdr = ['USD 000'] + MES + [LB, LF, 'Var %']
    rows, kinds = [hdr], ['h']
    for i, (lab, mb, tf) in enumerate(filas):
        tb = sum(mb)
        rows.append([lab] + [kfmt(v) for v in mb] + [kfmt(tb), kfmt(tf),
                    vp(tb, tf, cost) if abs(tf) >= 0.5 else ('new' if abs(tb) >= 0.5 else '–')])
        kinds.append('t' if i == len(filas) - 1 else 'b')
    for r in (extra or []):
        rows.append(r)
        kinds.append('s')
    rh = 0.27 if len(rows) <= 16 else 0.24
    D.table(s, rows, 0.2, 1.0, 9.6, [1.9] + [0.52] * 12 + [0.66, 0.66, 0.55], rh=rh, fs=7.5, kinds=kinds, hdr_fs=8)
    y = 1.0 + rh * len(rows) + 0.1
    D.text(s, nota, 0.2, y, 9.6, 0.3, 8.5, False, MUTED, italic=True)
    if bullets:
        D.bullets(s, bullets, 0.4, y + 0.4, 9.2, 6.9 - (y + 0.4), size=11.5, gap=4)
    return s


def pico(mb):
    i = max(range(12), key=lambda j: mb[j])
    return MES[i], mb[i]


def q(vals, qi):
    return sum(vals[qi * 3:(qi + 1) * 3])


REV_LINES = [('Rooms', ['REV_ROOMS']), ('F&B', ['REV_FB', 'REV_FB_BEV', 'REV_FB_MISC', 'REV_PRIVATE_BAR']),
             ('Spa', ['REV_SPA']), ('Tours & Activities', ['REV_TOURS', 'REV_INNOCEANA']),
             ('Transportation', ['REV_TRANSPORTATION']), ('Gift Shop', ['REV_RETAIL', 'REV_TIENDA']),
             ('Laundry', ['REV_LAUNDRY']), ('Sustainability Fee', ['REV_SUSTAINABILITY']),
             ('Other Revenue', ['REV_MISC_OTHER'])]
if HOTEL != 'CWL':   # líneas propias del hotel (Club, Área Recreativa, …)
    _ya = {n for n, _ in REV_LINES}
    REV_LINES += [(n, c['rev']) for n, c in M['OPS'].items() if n not in _ya and c['rev']]


def rev(k, lines, m=None):
    return sum(P(k, l, m) for l in lines)


TR_F, TR_B = P(F, 'TOTAL_REVENUES'), P(B, 'TOTAL_REVENUES')
GOP_F, GOP_B = P(F, 'TOTAL_GOP'), P(B, 'TOTAL_GOP')
NP_F, NP_B = P(F, 'NET_PROFIT'), P(B, 'NET_PROFIT')
EA_F, EA_B = P(F, 'EBITDA_AFTER_CAPITAL'), P(B, 'EBITDA_AFTER_CAPITAL')
EB_F, EB_B = P(F, 'EBITDA_BEFORE_CAPITAL'), P(B, 'EBITDA_BEFORE_CAPITAL')
FT = (GOP_B - GOP_F) / (TR_B - TR_F) if abs(TR_B - TR_F) > 1 else 0.0   # flow-through del GOP
hab = M['hab']
std = {k: [c for c, v in hab[k].items() if v['set'] == 'Habitaciones estándar'] for k in (F, B)}
STD_OC = sum(sum(hab[B][c]['oc']) for c in std[B])
STD_RR = sum(sum(hab[B][c]['rev']) for c in std[B])
STD_AV = sum(sum(hab[B][c]['av']) for c in std[B])
V = (hab[B].get('SH07') if HOTEL == 'CWL' else None) or {f_: [0.0] * 12 for f_ in ('av', 'oc', 'pax', 'rev')}   # las Villas son de CWL
VIL_OC, VIL_RR, VIL_AV = sum(V['oc']), sum(V['rev']), sum(V['av'])

# ── Standard / Villas / Consolidated (siempre separados) ───────────────
from pptx.dml.color import RGBColor
VCOL = RGBColor(0xB8, 0x86, 0x0B)          # color de las villas en los graficos
SN = 'Habitaciones estándar'
SS = {f_: [sum(v[f_][i] for v in hab[B].values() if v['set'] == SN) for i in range(12)] for f_ in ('av', 'oc', 'pax', 'rev')}
VV = {f_: [float(x) for x in V[f_]] for f_ in ('av', 'oc', 'pax', 'rev')}
if HOTEL == 'CWL':
    assert abs(sum(SS['rev']) + sum(VV['rev']) - P(B, 'REV_ROOMS')) < 1, 'Standard + Villas != Rooms'
    assert abs(sum(SS['pax']) + sum(VV['pax']) - kB['GU']) < 1, 'pax'
    assert abs(sum(SS['oc']) + sum(VV['oc']) - kB['OC']) < 1, 'noches'


def kset(d):
    av, oc, gu, rr = sum(d['av']), sum(d['oc']), sum(d['pax']), sum(d['rev'])
    return {'AV': av, 'OC': oc, 'GU': gu, 'RR': rr, 'OCC': oc / av if av else 0, 'ADR': rr / oc if oc else 0,
            'REVPAR': rr / av if av else 0, 'GPR': gu / oc if oc else 0,
            'oc': d['oc'], 'av': d['av'], 'rev': d['rev'], 'pax': d['pax'],
            'occ': [o / a if a else 0 for o, a in zip(d['oc'], d['av'])],
            'adr': [r / o if o else 0 for r, o in zip(d['rev'], d['oc'])]}


kS, kV = kset(SS), kset(VV)
# Ingreso auxiliar que generan los huespedes de las villas: las lineas del paquete se cobran por
# pax-noche sin mirar la categoria, asi que cada mes se reparten por la parte de pax de las villas.
AUX = [('F&B – food', 'REV_FB', 'COS_FB_FOOD'), ('F&B – beverage', 'REV_FB_BEV', 'COS_FB_BEV'),
       ('Tours & activities', 'REV_TOURS', 'COS_TOURS'),
       ('Transportation', 'REV_TRANSPORTATION', 'COS_TRANSPORTATION'),
       ('Sustainability fee', 'REV_SUSTAINABILITY', None)]
VSH = [VV['pax'][m] / kB['gu'][m] if kB['gu'][m] else 0 for m in range(12)]
VAUX = {lc: [P(B, lc, m) * VSH[m] for m in range(12)] for _n, lc, _c in AUX}
VAUX_M = [sum(VAUX[lc][m] for _n, lc, _c in AUX) for m in range(12)]
VAUX_T = sum(VAUX_M)
AUX_T = sum(P(B, lc) for _n, lc, _c in AUX)
AUX_F = sum(P(F, lc) for _n, lc, _c in AUX)
COSR = {lc: (P(B, c) / P(B, lc) if c and P(B, lc) else 0) for _n, lc, c in AUX}
VCOS = sum(sum(VAUX[lc]) * COSR[lc] for _n, lc, _c in AUX)
_vd = collections.defaultdict(float)       # costos directos del depto Villas (0115)
for _r in RAW['gl_B27']['cuentas']:
    if _r['dept'] == '0115' and _r['categoria'] in ('PAYROLL', 'OPERATING_EXPENSES'):
        _vd['comm' if _r['nombre'].strip().lower() == 'commissions' else _r['categoria']] += _r['anual']
VPAY, VOPX, VCOMM = _vd['PAYROLL'], _vd['OPERATING_EXPENSES'], _vd['comm']
VREV = VIL_RR + VAUX_T
VCONTRIB = VREV - VCOS - VCOMM - VPAY - VOPX
TRM_B = [P(B, 'TOTAL_REVENUES', m) for m in range(12)]
if HOTEL == 'CWL':   # reglas de CWL que usa el caso de las Villas
    for _m in range(12):
        assert abs(P(B, 'MGMT_FEE_3', _m) - max(0.03 * TRM_B[_m], 5000)) < 1, 'cambio la regla del management fee'
        assert abs(P(B, 'CAPITAL_RESERVE', _m) - 0.04 * TRM_B[_m]) < 1, 'cambio la regla de la reserva de capital'
    assert abs(P(B, 'INCOME_TAXES') - 0.3 * max(P(B, 'EBT'), 0)) < 2, 'cambio la regla del impuesto'


def villa_case(x):
    """x = parte de las noches de villa presupuestadas que se logra (misma tarifa, mismo patron mensual).
    Se mueven con el ingreso: costo de ventas del paquete, comisiones de villa, management fee (3%, minimo
    $5,000 por mes) y reserva de capital (4%). Se quedan: planilla y demas gasto del depto Villas, y el resto
    del hotel. Impuesto 30% sobre utilidad positiva."""
    lm = [(1 - x) * (VV['rev'][m] + VAUX_M[m]) for m in range(12)]
    lost = sum(lm)
    gop = GOP_B - lost + (1 - x) * (VCOS + VCOMM)
    fee = sum(max(0.03 * (TRM_B[m] - lm[m]), 5000) for m in range(12))
    eb = gop - (P(B, 'TOTAL_NON_OP_EXPENSES') - P(B, 'MGMT_FEE_3') + fee)
    ea = eb - 0.04 * (TR_B - lost)
    ebt = ea - P(B, 'FINANCIAL_EXPENSES') - P(B, 'TOTAL_DEPRECIATIONS')
    return {'x': x, 'oc': x * VIL_OC, 'occ': x * VIL_OC / VIL_AV, 'rr': x * VIL_RR, 'aux': x * VAUX_T,
            'tr': TR_B - lost, 'lost': lost, 'gop': gop, 'eb': eb, 'ea': ea, 'ebt': ebt,
            'np': ebt - 0.3 * max(ebt, 0)}


_c1 = villa_case(1.0) if VIL_AV else None
assert _c1 is None or abs(_c1['gop'] - GOP_B) < 1 and abs(_c1['ea'] - EA_B) < 2 and abs(_c1['np'] - NP_B) < 2, ('caso base', _c1)
sB, sF = M['sup'][B], M['sup'][F]
LS3 = [f'{LF}\n(standard only)', f'{LB}\nStandard', f'{LB}\nVillas', f'{LB}\nConsolidated']


def row3(label, f, s_, v_, c_, fmt=money, occ=False):
    if occ:
        return [label, pct(f), pct(s_), pct(v_), pct(c_), pp(s_, f), pp(c_, f)]
    return [label, fmt(f), fmt(s_), fmt(v_), fmt(c_), vp(s_, f), vp(c_, f)]

# Catálogo de departamentos del hotel (para nombrar las láminas fuera de CWL)
NOMBRE_GRUPO = {'ROOMS': 'Rooms', 'FB': 'Food & Beverage', 'SPA': 'Spa', 'TOURS': 'Tours & Activities',
                'TRANSPORT': 'Transportation', 'ADMIN': 'Administration', 'SALES': 'Sales & Marketing',
                'MAINTENANCE': 'Maintenance', 'IT': 'Information Systems', 'CAFETERIA': 'Employee Cafeteria',
                'LAUNDRY_OPS': 'Laundry', 'UTILITIES': 'Utilities'}
OVERHEAD_GRUPOS = {'ADMIN', 'SALES', 'MAINTENANCE', 'IT', 'CAFETERIA', 'UTILITIES', 'LAUNDRY_OPS', 'OTHER_OVERHEAD'}
_dep = RAW['deptos']


def areas_planilla(overhead):
    """Departamentos raíz con planilla, agrupados por nombre (dos raíces de Spa van juntas)."""
    out = collections.OrderedDict()
    for _r in sorted(set(M['glpay'][F]) | set(M['glpay'][B])):
        if abs(M['glpay'][F].get(_r, 0)) + abs(M['glpay'][B].get(_r, 0)) < 1:
            continue
        _g = (_dep.get(_r) or {}).get('grupo') or ''
        if overhead is not None and (_g in OVERHEAD_GRUPOS) != overhead:
            continue
        _n = NOMBRE_GRUPO.get(_g) or (_dep.get(_r) or {}).get('name') or _r
        out.setdefault(_n, []).append(_r)
    return out


def planilla_de_area(nm, roots):
    POS_AREAS[nm] = [d_ for r_ in roots for d_ in _hijos.get(r_, []) + [r_]]
    if max(abs(sum(M['glpay'][F].get(r_, 0) for r_ in roots)), abs(sum(M['glpay'][B].get(r_, 0) for r_ in roots))) >= 1000 \
            or any(M['pos'].get(dp) for dp in POS_AREAS[nm]):
        pay_slide(f'Payroll Analysis – {nm}', roots, nm)
_hijos = collections.defaultdict(list)
for _dc, _v in _dep.items():
    _hijos[_v['padre'] or _dc].append(_dc)


# ════════════════════════════════════════════════════════════════════════
# 1 · Portada
D.title_slide(f'{LB} – Executive Board Presentation',
              ['SCP Corcovado Wilderness Lodge' if HOTEL == 'CWL' else HOTEL_NAME,
               f'Financial Outlook, Operational Drivers and Strategic Position {YB}',
               f'{LB} vs {LF_LARGO}'])

# 2 · Executive highlights
s = D.slide(f'{LB} at a Glance',
            notes=f'All figures from FinPlan {HOTEL}: {LB} (Working) against {LF_LARGO} '
                  '(January–October actual, November–December forecast). October is closed in both years.')
cw, ch_, gx = 2.15, 1.25, 0.2
cards = [
    ('Total Revenue', money(TR_B), f"{var_pct(TR_B, TR_F)} vs {money(TR_F)}", GOOD),
    ('Gross Operating Profit', money(GOP_B), f"{pct(GOP_B / TR_B)} margin vs {pct(GOP_F / TR_F)}", GOOD),
    ('EBITDA after Capital', money(EA_B), f"vs {money(EA_F)} in Forecast", GOOD),
    ('Net Profit', money(NP_B), f"vs {money(NP_F)} in Forecast", GOOD),
    ('Occupancy', pct(kB['OCC']), f"{(kB['OCC'] - kF['OCC']) * 100:+.1f} pp vs {pct(kF['OCC'])}", GOOD),
    ('ADR (rooms)', money(kB['ADR']), f"{var_pct(kB['ADR'], kF['ADR'])} vs {money(kF['ADR'])}", GOOD),
    ('Room Nights Sold', num(kB['OC']), f"{var_pct(kB['OC'], kF['OC'])} vs {num(kF['OC'])}", GOOD),
    ('Total Guests', num(kB['GU']), f"{var_pct(kB['GU'], kF['GU'])} vs {num(kF['GU'])}", GOOD),
]
for i, (lab, val, sub, col) in enumerate(cards):
    r_, c_ = divmod(i, 4)
    D.card(s, 0.4 + c_ * 2.33, 1.15 + r_ * 1.45, cw, ch_,
           lab, val, sub, col, vsize=22)
FT = (GOP_B - GOP_F) / (TR_B - TR_F)
D.bullets(s, [
    [('Revenue grows ', {}), (f"{money(TR_B - TR_F)} ({var_pct(TR_B, TR_F)})", {'bold': True}),
     (f": Standard rooms {money(STD_RR)} ({var_pct(STD_RR, kF['RR'])}); the new Villas add {money(VIL_RR)} "
      f"of rooms revenue plus {money(VAUX_T)} of package revenue from villa guests.", {})],
    [('GOP more than triples to ', {}), (money(GOP_B), {'bold': True}),
     (f"; {pct(FT, 0)} of every incremental revenue dollar flows to GOP.", {})],
    [('Net profit turns from a ', {}), (f"{money(NP_F)} loss", {'bold': True}),
     (' to ', {}), (f"{money(NP_B)} profit", {'bold': True}),
     (f" after capital reserve ({money(P(B, 'CAPITAL_RESERVE'))}), depreciation and income tax.", {})],
], 0.45, 4.15, 9.1, 2.8, size=14, gap=8)

# 2g · Executive highlights — genérico
s = D.slide(f'{LB} at a Glance')


def _col(b, f, cost=False):
    return GOOD if ((b < f) if cost else (b >= f)) else BAD


cards = [
    ('Total Revenue', money(TR_B), f"{var_pct(TR_B, TR_F)} vs {money(TR_F)}", _col(TR_B, TR_F)),
    ('Gross Operating Profit', money(GOP_B), f"{pct(GOP_B / TR_B)} margin vs {pct(GOP_F / TR_F)}", _col(GOP_B, GOP_F)),
    ('EBITDA after Capital', money(EA_B), f"vs {money(EA_F)} in Forecast", _col(EA_B, EA_F)),
    ('Net Profit', money(NP_B), f"vs {money(NP_F)} in Forecast", _col(NP_B, NP_F)),
    ('Occupancy', pct(kB['OCC']), f"{(kB['OCC'] - kF['OCC']) * 100:+.1f} pp vs {pct(kF['OCC'])}", _col(kB['OCC'], kF['OCC'])),
    ('ADR (rooms)', money(kB['ADR']), f"{var_pct(kB['ADR'], kF['ADR'])} vs {money(kF['ADR'])}", _col(kB['ADR'], kF['ADR'])),
    ('Room Nights Sold', num(kB['OC']), f"{var_pct(kB['OC'], kF['OC'])} vs {num(kF['OC'])}", _col(kB['OC'], kF['OC'])),
    ('Total Guests', num(kB['GU']), f"{var_pct(kB['GU'], kF['GU'])} vs {num(kF['GU'])}", _col(kB['GU'], kF['GU'])),
]
for i, (lab, val, sub, col) in enumerate(cards):
    r_, c_ = divmod(i, 4)
    D.card(s, 0.4 + c_ * 2.33, 1.15 + r_ * 1.45, 2.15, 1.25, lab, val, sub, col, vsize=22)


def _sube(b, f, sube='grows', baja='falls'):
    return sube if b >= f else baja


nr_F, nr_B = TR_F - P(F, 'REV_ROOMS'), TR_B - P(B, 'REV_ROOMS')
D.bullets(s, [
    [(f"Revenue {_sube(TR_B, TR_F)} ", {}), (f"{money(abs(TR_B - TR_F))} ({var_pct(TR_B, TR_F)})", {'bold': True}),
     (f": rooms {money(P(F, 'REV_ROOMS'))} → {money(P(B, 'REV_ROOMS'))} ({var_pct(P(B, 'REV_ROOMS'), P(F, 'REV_ROOMS'))}); "
      f"non-room {money(nr_F)} → {money(nr_B)} ({var_pct(nr_B, nr_F)}).", {})],
    [('GOP ', {}), (f"{money(GOP_F)} → {money(GOP_B)}", {'bold': True}),
     (f"; margin {pct(GOP_F / TR_F)} → {pct(GOP_B / TR_B)}.", {})],
    [('Net profit ', {}), (f"{money(NP_F)} → {money(NP_B)}", {'bold': True}),
     (' after non-operating expenses, capital reserve, depreciation and taxes.', {})],
], 0.45, 4.15, 9.1, 2.8, size=14, gap=8)

# 3 · Inventario
s = D.slide('Unit Categories and Total Inventory',
            notes='Available nights = units × operating days. Both years close in October (334 operating days).')
rows = [['Category', 'Units', f'Available nights\n{LF}', f'Available nights\n{LB}', 'Var']]
kinds = ['h']
for nset, lset in ((SN, 'Standard rooms'), ('Villas', 'Villas Deluxe')):
    cats = [(c, v) for c, v in hab[B].items() if v['set'] == nset and v['units']]
    if not cats:
        continue
    sub, uB, aF, aB = [], 0, 0, 0
    for c, v in cats:
        avF = v['units'] * 334 if c in hab[F] else 0
        avB = sum(v['av'])
        sub.append(['    ' + v['tipo'] + ('  (new)' if c not in hab[F] else ''), str(v['units']), num(avF), num(avB),
                    vc(avB, avF, money_fmt=False)])
        uB, aF, aB = uB + v['units'], aF + avF, aB + avB
    rows.append([lset, str(uB), num(aF), num(aB), vc(aB, aF, money_fmt=False)])
    kinds.append('k')
    rows += sub
    kinds += ['b'] * len(sub)
rows.append(['Consolidated', str(sum(v['units'] for v in hab[B].values() if v['units'])), num(kF['AV']), num(kB['AV']),
             vc(kB['AV'], kF['AV'], money_fmt=False)])
kinds.append('t')
D.table(s, rows, 0.6, 1.15, 8.8, [3.6, 0.8, 1.5, 1.5, 1.0], rh=0.3, fs=10.5, kinds=kinds)
D.bullets(s, [
    f"Standard inventory is unchanged: 30 units × 334 operating days = {num(STD_AV)} available nights.",
    f"{LB} adds the 3 Villas Deluxe (Ocean Front Villas): {num(VIL_AV)} available nights, "
    f"lifting total inventory to {num(kB['AV'])} (+{var_pct(kB['AV'], kF['AV'])[1:]}).",
    f"October remains closed in both years; {YB} has 365 days less October (31) = 334 operating days.",
], 0.6, 4.75, 8.8, 2.0, size=13)

# 3g · Inventario — genérico
s = D.slide('Unit Categories and Total Inventory')
rows = [['Category', 'Units', f'Available nights\n{LF}', f'Available nights\n{LB}', 'Var']]
for c, v in hab[B].items():
    if not v['units']:
        continue
    avF, avB = sum(hab[F][c]['av']) if c in hab[F] else 0, sum(v['av'])
    rows.append([v['tipo'] + ('  (new)' if c not in hab[F] else ''), str(v['units']), num(avF), num(avB),
                 vc(avB, avF, money_fmt=False)])
rows.append(['Total', str(sum(v['units'] for v in hab[B].values() if v['units'])), num(kF['AV']), num(kB['AV']),
             vc(kB['AV'], kF['AV'], money_fmt=False)])
D.table(s, rows, 0.6, 1.15, 8.8, [3.6, 0.8, 1.5, 1.5, 1.0], rh=0.32, fs=10.5,
        kinds=['h'] + ['b'] * (len(rows) - 2) + ['t'])
_u = sum(v['units'] for v in hab[B].values() if v['units'])
_ops = sum(1 for m in range(12) if kB['av'][m])
D.bullets(s, [f"{_u} units available in {LB}: {num(kB['AV'])} available nights "
              f"({var_pct(kB['AV'], kF['AV'])} vs {num(kF['AV'])} in the Forecast)."] +
          ([f"Closed months: {', '.join(MES_L[i] for i in CERR)}."] if CERR else []),
          0.6, 1.15 + 0.32 * len(rows) + 0.4, 8.8, 1.6, size=13)

# 4 · Canales
s = D.slide('Channels and Commissions',
            notes='Net factor = 1 − Σ(channel mix × commission). It converts rack rates into net room revenue.')
rows = [['Channel', f'% Sold\n{LF}', f'% Commission\n{LF}', f'% Sold\n{LB}', f'% Commission\n{LB}']]
for cf, cb in zip(M['channels'][F], M['channels'][B]):
    rows.append([cb['label'], pct(cf['mix']), pct(cf['comm'], 2), pct(cb['mix']), pct(cb['comm'], 2)])
nfF, nfB = M['sup'][F]['nf'], M['sup'][B]['nf']
rows.append(['Total / weighted commission', '100.0%', pct(1 - nfF, 2), '100.0%', pct(1 - nfB, 2)])
rows.append(['Net factor (share of rack retained)', '', pct(nfF, 1), '', pct(nfB, 1)])
D.table(s, rows, 0.7, 1.25, 8.6, [3.0, 1.4, 1.4, 1.4, 1.4], rh=0.42, fs=12, kinds=['h', 'b', 'b', 'b', 't', 'k'])
D.bullets(s, [
    [(f"Travel agencies stay the core channel at {pct(M['channels'][B][0]['mix'], 0)} of sales, now at a ", {}),
     (f"{pct(M['channels'][B][0]['comm'], 0)} commission", {'bold': True}),
     (f" ({pct(M['channels'][F][0]['comm'], 0)} in the Forecast).", {})],
    [(f"Direct {'grows' if M['channels'][B][2]['mix'] >= M['channels'][F][2]['mix'] else 'falls'} from {pct(M['channels'][F][2]['mix'], 0)} to ", {}), (pct(M['channels'][B][2]['mix'], 0), {'bold': True}),
     (f" of sales and carries a {pct(M['channels'][B][2]['comm'], 2)} commission load.", {})]
    if HOTEL == 'CWL' or abs(M['channels'][B][2]['mix'] - M['channels'][F][2]['mix']) > 1e-6 else
    [('Direct stays at ', {}), (pct(M['channels'][B][2]['mix'], 0), {'bold': True}),
     (f" of sales and carries a {pct(M['channels'][B][2]['comm'], 2)} commission load.", {})],
    [(f"Weighted commission {'rises' if nfB < nfF else 'falls' if nfB > nfF else 'stays'} from ", {}), (f"{pct(1 - nfF)} to {pct(1 - nfB)}", {'bold': True}),
     (f": each $100 of rack now yields ${nfB * 100:.2f} net (was ${nfF * 100:.2f}).", {})]
    if HOTEL == 'CWL' or abs(nfB - nfF) > 1e-6 else
    [('Weighted commission stays at ', {}), (pct(1 - nfB), {'bold': True}),
     (f": each $100 of rack yields ${nfB * 100:.2f} net.", {})],
], 0.7, 4.55, 8.6, 2.3, size=13)

# 5 · Paquete
s = D.slide('Package Elements',
            notes='Package rates are the same in both FinPlan scenarios; revenue grows with guests, '
                  'and the parameters below (beverage ratio, non-consumption, non-paying guests) changed.')
sB, sF = M['sup'][B], M['sup'][F]
gnB, gnF = kB['GU'], kF['GU']
rows = [['Package element', 'Rate (rack)', 'Basis', 'Revenue line', LF, LB, 'Var %'],
        ['Meals (breakfast, lunch, dinner)', money(sB['food']), 'per guest per day', 'F&B Food',
         money(P(F, 'REV_FB')), money(P(B, 'REV_FB')), vp(P(B, 'REV_FB'), P(F, 'REV_FB'))],
        ['Beverage', f"{float(sB.get('bev_ratio') or BEV_A):.0f}% of food", f'monthly % in {YB}', 'F&B Beverage',
         money(P(F, 'REV_FB_BEV')), money(P(B, 'REV_FB_BEV')), vp(P(B, 'REV_FB_BEV'), P(F, 'REV_FB_BEV'))],
        ['Tours (signature activities)', money(sB['tours']), f"per stay ({sB['nights_per_stay']:.0f} nights)",
         'Tours', money(P(F, 'REV_TOURS')), money(P(B, 'REV_TOURS')), vp(P(B, 'REV_TOURS'), P(F, 'REV_TOURS'))],
        ['Transfer In & Out', money(sB['transport']), f"per stay ({sB['nights_per_stay']:.0f} nights)",
         'Transportation', money(P(F, 'REV_TRANSPORTATION')), money(P(B, 'REV_TRANSPORTATION')),
         vp(P(B, 'REV_TRANSPORTATION'), P(F, 'REV_TRANSPORTATION'))],
        ['Sustainability Fee', money(sB['sust_rate'], 2), 'per guest per night', 'Sustainability',
         money(P(F, 'REV_SUSTAINABILITY')), money(P(B, 'REV_SUSTAINABILITY')),
         vp(P(B, 'REV_SUSTAINABILITY'), P(F, 'REV_SUSTAINABILITY'))]]
D.table(s, rows, 0.3, 1.2, 9.4, [2.5, 1.05, 1.55, 1.25, 1.15, 1.15, 0.75], rh=0.42, fs=10.5)
D.text(s, f'{LB} parameters', 0.4, 4.05, 9.0, 0.3, 14, True, DRED)
# Owner, 2026-12-11: el cuadro de abajo compara los precios del paquete 2026 contra
# 2027 («es muy valiosa»). Los precios 2026 son los que dio el owner; FinPlan ya
# tiene los de 2027 en los dos escenarios. Formato fijo: no cambiarlo.
PKG_2026 = {'food': 108.0, 'transport': 105.0, 'tours': 303.0}
alza = lambda new, old: f"{(new / old - 1) * 100:.2f}%"
rows = [['Parameter', ''],
        [f"\u2022  Meals price increased from {money(PKG_2026['food'])} to {money(sB['food'])}   ($21+$42+$63)",
         alza(sB['food'], PKG_2026['food'])],
        [f"\u2022  Transportation price increase from {money(PKG_2026['transport'])} to {money(sB['transport'])}",
         alza(sB['transport'], PKG_2026['transport'])],
        [f"\u2022  Tours and Activities {money(PKG_2026['tours'])} to {money(sB['tours'])}",
         alza(sB['tours'], PKG_2026['tours'])],
        [f'\u2022  Sustainability Fee stays the same as {YF}', '']]
D.table(s, rows, 0.4, 4.45, 7.0, [5.0, 2.0], rh=0.33, fs=10.5)

# 6 · Guest totals
s = D.slide('Guest Totals')
f2 = lambda x: f"{x:.2f}"
rows = [['Description'] + LS3 + ['Var %\nStandard', 'Var %\nConsolidated'],
        row3('Available room nights', kF['AV'], kS['AV'], kV['AV'], kB['AV'], num),
        row3('Occupied room nights', kF['OC'], kS['OC'], kV['OC'], kB['OC'], num),
        row3('% Occupancy', kF['OCC'], kS['OCC'], kV['OCC'], kB['OCC'], occ=True),
        row3('Guests', kF['GU'], kS['GU'], kV['GU'], kB['GU'], num),
        row3('Guests per occupied room', kF['GPR'], kS['GPR'], kV['GPR'], kB['GPR'], f2)]
D.table(s, rows, 0.3, 1.15, 9.4, [2.6, 1.15, 1.1, 1.0, 1.15, 1.0, 1.1], rh=0.36, fs=11, hdr_fs=9.5)
D.bars(s, MO, [(LF, [kF['gu'][i] for i in OPEN]), (f'{LB} Standard', [kS['pax'][i] for i in OPEN]),
               (f'{LB} Villas', [kV['pax'][i] for i in OPEN])], 0.4, 3.6, 9.2, 3.35,
       colors=[GRAY, DRED, VCOL], title='Guests by month (October closed)', fmt='#,##0', label_fs=6.5, gap=40)

# 7 · ADR chart
s = D.slide('Average Daily Rate (ADR) by Month',
            notes='ADR = rooms revenue / occupied room nights, from the P&L of each scenario.')
D.bars(s, MO, [(LF, [kF['adr'][i] for i in OPEN]), (f'{LB} Standard', [kS['adr'][i] for i in OPEN]),
               (f'{LB} Consolidated', [kB['adr'][i] for i in OPEN])], 0.4, 1.0, 9.2, 3.25,
       kind='line', fmt='$#,##0', label_fs=8, colors=[GRAY, DRED, VCOL], spread=True,
       axis_min=100 * int(min(min(kF['adr'][i], kS['adr'][i], kB['adr'][i]) for i in OPEN) // 100 - 1))
rows = [['Indicator', LF, LB, 'Var $', 'Var %'],
        row('ADR – Standard rooms', kF['ADR'], kS['ADR']),
        ['ADR – Villas', '–', money(kV['ADR']), '', ''],
        row('ADR – Consolidated', kF['ADR'], kB['ADR']),
        row('RevPAR – Standard rooms', kF['REVPAR'], kS['REVPAR']),
        ['RevPAR – Villas', '–', money(kV['REVPAR']), '', ''],
        row('RevPAR – Consolidated', kF['REVPAR'], kB['REVPAR']),
        row('Total revenue per occupied room (TRevPOR)', kF['TREVPOR'], kB['TREVPOR']),
        row('Total revenue per available room (TRevPAR)', kF['TREVPAR'], kB['TREVPAR'])]
D.table(s, rows, 0.6, 4.35, 8.8, [3.8, 1.3, 1.3, 1.2, 1.0], rh=0.27, fs=10.5,
        kinds=['h', 'b', 'b', 'k', 'b', 'b', 'k', 'b', 'b'])

# 6g · Guest totals — genérico
s = D.slide('Guest Totals')
f2 = lambda x: f"{x:.2f}"
rows = [['Description', LF, LB, 'Var', 'Var %'],
        row('Available room nights', kF['AV'], kB['AV'], fmt=num),
        row('Occupied room nights', kF['OC'], kB['OC'], fmt=num),
        ['% Occupancy', pct(kF['OCC']), pct(kB['OCC']), pp(kB['OCC'], kF['OCC']), ''],
        row('Guests', kF['GU'], kB['GU'], fmt=num),
        ['Guests per occupied room', f2(kF['GPR']), f2(kB['GPR']), '', vp(kB['GPR'], kF['GPR'])]]
D.table(s, rows, 0.6, 1.15, 8.8, [3.2, 1.5, 1.5, 1.4, 1.2], rh=0.36, fs=11)
D.bars(s, MO, [(LF, [kF['gu'][i] for i in OPEN]), (LB, [kB['gu'][i] for i in OPEN])], 0.4, 3.6, 9.2, 3.35,
       colors=[GRAY, DRED], title=f'Guests by month{CERR_TXT}', fmt='#,##0', label_fs=6.5, gap=40)

# 7g · ADR chart — genérico
s = D.slide('Average Daily Rate (ADR) by Month')
_adr = [kF['adr'][i] for i in OPEN] + [kB['adr'][i] for i in OPEN]
D.bars(s, MO, [(LF, [kF['adr'][i] for i in OPEN]), (LB, [kB['adr'][i] for i in OPEN])], 0.4, 1.0, 9.2, 3.25,
       kind='line', fmt='$#,##0', label_fs=8, colors=[GRAY, DRED], spread=True,
       axis_min=max(0, 100 * int(min(x for x in _adr if x) // 100 - 1)) if any(_adr) else 0)
rows = [['Indicator', LF, LB, 'Var $', 'Var %'],
        row('ADR', kF['ADR'], kB['ADR']),
        row('RevPAR', kF['REVPAR'], kB['REVPAR']),
        row('Total revenue per occupied room (TRevPOR)', kF['TREVPOR'], kB['TREVPOR']),
        row('Total revenue per available room (TRevPAR)', kF['TREVPAR'], kB['TREVPAR'])]
D.table(s, rows, 0.6, 4.45, 8.8, [3.8, 1.3, 1.3, 1.2, 1.0], rh=0.32, fs=10.5)

# 8 · ADR trend + by room type (Jan–Oct, mismos meses)
s = D.slide('ADR Trend – Rate Repositioning',
            notes='By-type comparison uses January–October (the months the Forecast records by room type). '
                  f'November–December {YF} are only forecast at hotel level.')
JO = range(0, 10)
rows = [['Room type (Jan–Oct, like-for-like)', f'ADR {LF}', f'ADR {LB}', 'Var %', f'Occ. {LF}', f'Occ. {LB}']]
kinds = ['h']
acc = {}


def _jo(d, f_):
    return sum(d[f_][i] for i in JO)


for nset, lset in ((SN, 'Standard rooms'), ('Villas', None)):
    tF, tB = [0, 0, 0], [0, 0, 0]
    for c, v in hab[B].items():
        if v['set'] != nset or not v['units']:
            continue
        ocB, rvB, avB = _jo(v, 'oc'), _jo(v, 'rev'), _jo(v, 'av')
        tB = [tB[0] + ocB, tB[1] + rvB, tB[2] + avB]
        if c in hab[F]:
            w = hab[F][c]
            ocF, rvF, avF = _jo(w, 'oc'), _jo(w, 'rev'), _jo(w, 'av')
            tF = [tF[0] + ocF, tF[1] + rvF, tF[2] + avF]
            rows.append(['    ' + v['tipo'], money(rvF / ocF), money(rvB / ocB), vp(rvB / ocB, rvF / ocF),
                         pct(ocF / avF), pct(ocB / avB)])
        else:
            rows.append([v['tipo'] + '  (new)', '–', money(rvB / ocB), '', '–', pct(ocB / avB)])
        kinds.append('b')
    acc[nset] = (tF, tB)
    if lset:
        rows.append([lset, money(tF[1] / tF[0]), money(tB[1] / tB[0]), vp(tB[1] / tB[0], tF[1] / tF[0]),
                     pct(tF[0] / tF[2]), pct(tB[0] / tB[2])])
        kinds.append('k')
cF = acc[SN][0]
cB = [a + b for a, b in zip(acc[SN][1], acc['Villas'][1])]
rows.append(['Consolidated', money(cF[1] / cF[0]), money(cB[1] / cB[0]), vp(cB[1] / cB[0], cF[1] / cF[0]),
             pct(cF[0] / cF[2]), pct(cB[0] / cB[2])])
kinds.append('t')
D.table(s, rows, 0.4, 1.1, 9.2, [3.4, 1.15, 1.15, 0.9, 1.3, 1.3], rh=0.28, fs=10, kinds=kinds)
D.bullets(s, [
    [('Hotel ADR rises ', {}), (f"{money(kF['ADR'], 2)} → {money(kB['ADR'], 2)} ({var_pct(kB['ADR'], kF['ADR'])})", {'bold': True}),
     ('.', {})],
    [('Standard rooms: ', {}), (f"ADR {money(STD_RR / STD_OC)}", {'bold': True}),
     (f" on {num(STD_OC)} nights; Villas Deluxe: ", {}), (f"ADR {money(VIL_RR / VIL_OC)}", {'bold': True}),
     (f" on {num(VIL_OC)} nights ({pct(VIL_OC / VIL_AV)} occupancy).", {})],
    'Rack rates step up for high season (January–March and December); the weighted commission rises '
    f"to {pct(1 - nfB)}, so part of the rack increase is absorbed by distribution cost.",
], 0.5, 4.15, 9.0, 2.8, size=13, gap=6)

# 9 · Rate analysis
s = D.slide(f'Rate Analysis – Rack Rates {YB}',
            notes=f'Rack rates by room type and month from the {LB} rate card. Net = rack × net factor.')
rack = M['rack']
rows = [['Room type'] + MES]
for c, v in hab[B].items():
    if c in rack and any(rack[c]):
        rows.append([v['tipo']] + [money(x) if i != 9 else '–' for i, x in enumerate(rack[c])])
rows.append(['Villas Deluxe (net rate)'] + [money(1700) if i != 9 else '–' for i in range(12)])
D.table(s, rows, 0.25, 1.15, 9.5, [2.5] + [0.58] * 12, rh=0.33, fs=9)
rows = [['Room type', 'Avg rack (occupied-weighted)', f'Net factor {LB}', 'Net rate', f'ADR {LB} (full year)']]
for c, v in hab[B].items():
    if c in rack and any(rack[c]):
        oc = v['oc']
        ar = sum(rack[c][i] * oc[i] for i in range(12)) / sum(oc)
        rows.append([v['tipo'], money(ar), pct(nfB), money(ar * nfB), money(sum(v['rev']) / sum(oc))])
D.table(s, rows, 0.25, 4.15, 9.5, [3.0, 1.8, 1.4, 1.4, 1.9], rh=0.32, fs=10)
D.text(s, 'October: lodge closed. Villas Deluxe are budgeted at a manual net rate of $1,700 per night.',
       0.3, 6.55, 9.4, 0.3, 10, False, MUTED, italic=True)

# 10 · Volume analysis
s = D.slide('Volume Analysis – Rooms Occupied')
D.bars(s, MO, [(LF, [kF['oc'][i] for i in OPEN]), (f'{LB} Standard', [kS['oc'][i] for i in OPEN]),
               (f'{LB} Villas', [kV['oc'][i] for i in OPEN])], 0.4, 1.0, 9.2, 3.3,
       fmt='#,##0', title='Occupied room nights by month (October closed)', colors=[GRAY, DRED, VCOL],
       label_fs=6.5, gap=40)
rows = [['Occupancy'] + MO + ['Year'],
        [f'{LF} (standard only)'] + [pct(kF['occ'][i], 0) for i in OPEN] + [pct(kF['OCC'])],
        [f'{LB} Standard'] + [pct(kS['occ'][i], 0) for i in OPEN] + [pct(kS['OCC'])],
        [f'{LB} Villas'] + [pct(kV['occ'][i], 0) for i in OPEN] + [pct(kV['OCC'])],
        [f'{LB} Consolidated'] + [pct(kB['occ'][i], 0) for i in OPEN] + [pct(kB['OCC'])],
        ['Var Standard (pp)'] + [pp(kS['occ'][i], kF['occ'][i])[0].replace(' pp', '') for i in OPEN] +
        [pp(kS['OCC'], kF['OCC'])[0].replace(' pp', '')]]
D.table(s, rows, 0.3, 4.4, 9.4, [2.0] + [0.6] * 11 + [0.75], rh=0.27, fs=9,
        kinds=['h', 'b', 'b', 'b', 'k', 'b'])
hiF = sum(kF['oc'][i] for i in (0, 1, 2, 11))
hiB = sum(kB['oc'][i] for i in (0, 1, 2, 11))
loF = sum(kF['oc'][i] for i in range(4, 9))
loB = sum(kB['oc'][i] for i in range(4, 9))
D.bullets(s, [
    [('High season (Dec–Mar): ', {'bold': True}),
     (f"{num(hiF)} → {num(hiB)} nights ({var_pct(hiB, hiF)}). ", {}),
     ('Green season (May–Sep): ', {'bold': True}), (f"{num(loF)} → {num(loB)} nights ({var_pct(loB, loF)}).", {})],
], 0.3, 6.15, 9.4, 0.8, size=12)

# 11 · Quarters
s = D.slide('Rooms Sold by Quarter')
Q = ['Q1', 'Q2', 'Q3', 'Q4']
D.bars(s, Q, [(LF, [q(kF['oc'], i) for i in range(4)]), (f'{CB} Standard', [q(kS['oc'], i) for i in range(4)]),
               (f'{CB} Villas', [q(kV['oc'], i) for i in range(4)])],
       0.3, 1.05, 4.3, 4.4, fmt='#,##0', title='Occupied room nights', colors=[GRAY, DRED, VCOL], label_fs=7)
rows = [['Nights', CF, f'{CB} Std', f'{CB} Villas', f'{CB} Total', 'Var % Total']]
for i in range(4):
    rows.append([Q[i], num(q(kF['oc'], i)), num(q(kS['oc'], i)), num(q(kV['oc'], i)), num(q(kB['oc'], i)),
                 vp(q(kB['oc'], i), q(kF['oc'], i))])
rows.append(['Year', num(kF['OC']), num(kS['OC']), num(kV['OC']), num(kB['OC']), vp(kB['OC'], kF['OC'])])
D.table(s, rows, 4.75, 1.15, 4.95, [0.7, 0.8, 0.85, 0.85, 0.85, 0.9], rh=0.33, fs=10, kinds=['h', 'b', 'b', 'b', 'b', 't'])


def _qadr(d_rev, d_oc, i):
    o = q(d_oc, i)
    return q(d_rev, i) / o if o else 0


rows = [['ADR', CF, f'{CB} Std', f'{CB} Villas', f'{CB} Total', 'Var % Total']]
for i in range(4):
    aF, aS, aV, aB = _qadr(kF['rr'], kF['oc'], i), _qadr(kS['rev'], kS['oc'], i), _qadr(kV['rev'], kV['oc'], i), \
        _qadr(kB['rr'], kB['oc'], i)
    rows.append([Q[i], money(aF), money(aS), money(aV) if aV else '–', money(aB), vp(aB, aF)])
rows.append(['Year', money(kF['ADR']), money(kS['ADR']), money(kV['ADR']), money(kB['ADR']), vp(kB['ADR'], kF['ADR'])])
D.table(s, rows, 4.75, 3.35, 4.95, [0.7, 0.8, 0.85, 0.85, 0.85, 0.9], rh=0.33, fs=10, kinds=['h', 'b', 'b', 'b', 'b', 't'])
D.bullets(s, [f"Q2 and Q3 carry the largest volume gains; Q4 is held close to the Forecast "
              f"({var_pct(q(kB['oc'], 3), q(kF['oc'], 3))}) with December slightly below {YF}."],
          0.4, 5.75, 9.2, 1.0, size=12)

# 12 · Revenue by department
s = D.slide(f'Revenue by Department – {LB}')
rows = [['Department', LF, LB, 'Var $', 'Var %', '% of total']]
kinds = ['h']
IT = {'italic': True, 'color': DGRAY}
for n, ls in REV_LINES:
    f_, b_ = rev(F, ls), rev(B, ls)
    rows.append([n, money(f_), money(b_), vc(b_, f_), vp(b_, f_), pct(b_ / TR_B)])
    kinds.append('k' if n == 'Rooms' else 'b')
    if n == 'Rooms':
        rows.append([('    Standard rooms', IT), (money(f_), IT), (money(STD_RR), IT), vc(STD_RR, f_),
                     vp(STD_RR, f_), (pct(STD_RR / TR_B), IT)])
        rows.append([('    Villas Deluxe (new)', IT), ('–', IT), (money(VIL_RR), IT), vc(VIL_RR, 0), ('new', IT),
                     (pct(VIL_RR / TR_B), IT)])
        kinds += ['b', 'b']
rows.append(['Total Revenues', money(TR_F), money(TR_B), vc(TR_B, TR_F), vp(TR_B, TR_F), '100.0%'])
kinds.append('t')
D.table(s, rows, 0.4, 1.05, 9.2, [2.6, 1.4, 1.4, 1.3, 0.9, 0.9], rh=0.265, fs=10.5, kinds=kinds)
rows = [['Total revenue by quarter'] + Q + ['Year']]
rows.append([LF] + [money(q(kF['tr'], i)) for i in range(4)] + [money(TR_F)])
rows.append([LB] + [money(q(kB['tr'], i)) for i in range(4)] + [money(TR_B)])
rows.append(['Var %'] + [vp(q(kB['tr'], i), q(kF['tr'], i)) for i in range(4)] + [vp(TR_B, TR_F)])
D.table(s, rows, 0.4, 4.75, 9.2, [2.6, 1.3, 1.3, 1.3, 1.3, 1.4], rh=0.31, fs=10.5)
D.text(s, f'Other Revenue in the Forecast (miscellaneous income booked in {YF} actuals) is not budgeted for {YB}. '
          f'The Forecast {YF} has no villas: all of its rooms revenue is standard rooms.',
       0.4, 6.1, 9.2, 0.5, 10, False, MUTED, italic=True)

# 9g · Rate analysis — genérico
rack = M['rack']
_rk = [(c, v) for c, v in hab[B].items() if c in rack and any(rack[c])]
if _rk:
    s = D.slide(f'Rate Analysis – Rack Rates {YB}')
    rows = [['Room type'] + MES]
    for c, v in _rk:
        rows.append([v['tipo']] + [money(x) if i not in CERR else '–' for i, x in enumerate(rack[c])])
    D.table(s, rows, 0.25, 1.15, 9.5, [2.5] + [0.58] * 12, rh=0.33, fs=9)
    rows = [['Room type', 'Avg rack (occupied-weighted)', f'Net factor {LB}', 'Net rate', f'ADR {LB} (full year)']]
    for c, v in _rk:
        oc = v['oc']
        if not sum(oc):
            continue
        ar = sum(rack[c][i] * oc[i] for i in range(12)) / sum(oc)
        rows.append([v['tipo'], money(ar), pct(nfB), money(ar * nfB), money(sum(v['rev']) / sum(oc))])
    D.table(s, rows, 0.25, 1.15 + 0.33 * (len(_rk) + 1) + 0.4, 9.5, [3.0, 1.8, 1.4, 1.4, 1.9], rh=0.32, fs=10)

# 10g · Volume analysis — genérico
s = D.slide('Volume Analysis – Rooms Occupied')
D.bars(s, MO, [(LF, [kF['oc'][i] for i in OPEN]), (LB, [kB['oc'][i] for i in OPEN])], 0.4, 1.0, 9.2, 3.3,
       fmt='#,##0', title=f'Occupied room nights by month{CERR_TXT}', colors=[GRAY, DRED], label_fs=6.5, gap=40)
rows = [['Occupancy'] + MO + ['Year'],
        [LF] + [pct(kF['occ'][i], 0) for i in OPEN] + [pct(kF['OCC'])],
        [LB] + [pct(kB['occ'][i], 0) for i in OPEN] + [pct(kB['OCC'])],
        ['Var (pp)'] + [pp(kB['occ'][i], kF['occ'][i])[0].replace(' pp', '') for i in OPEN] +
        [pp(kB['OCC'], kF['OCC'])[0].replace(' pp', '')]]
_w = (9.4 - 2.0 - 0.75) / len(OPEN)
D.table(s, rows, 0.3, 4.45, 9.4, [2.0] + [_w] * len(OPEN) + [0.75], rh=0.3, fs=9)

# 11g · Quarters — genérico
s = D.slide('Rooms Sold by Quarter')
Q = ['Q1', 'Q2', 'Q3', 'Q4']
D.bars(s, Q, [(LF, [q(kF['oc'], i) for i in range(4)]), (LB, [q(kB['oc'], i) for i in range(4)])],
       0.3, 1.05, 4.3, 4.4, fmt='#,##0', title='Occupied room nights', colors=[GRAY, DRED], label_fs=7)
rows = [['Nights', CF, CB, 'Var %']]
for i in range(4):
    rows.append([Q[i], num(q(kF['oc'], i)), num(q(kB['oc'], i)), vp(q(kB['oc'], i), q(kF['oc'], i))])
rows.append(['Year', num(kF['OC']), num(kB['OC']), vp(kB['OC'], kF['OC'])])
D.table(s, rows, 4.75, 1.15, 4.95, [1.0, 1.3, 1.3, 1.35], rh=0.33, fs=10, kinds=['h', 'b', 'b', 'b', 'b', 't'])


def _qadr(d_rev, d_oc, i):
    o = q(d_oc, i)
    return q(d_rev, i) / o if o else 0


rows = [['ADR', CF, CB, 'Var %']]
for i in range(4):
    aF, aB = _qadr(kF['rr'], kF['oc'], i), _qadr(kB['rr'], kB['oc'], i)
    rows.append([Q[i], money(aF), money(aB), vp(aB, aF)])
rows.append(['Year', money(kF['ADR']), money(kB['ADR']), vp(kB['ADR'], kF['ADR'])])
D.table(s, rows, 4.75, 3.35, 4.95, [1.0, 1.3, 1.3, 1.35], rh=0.33, fs=10, kinds=['h', 'b', 'b', 'b', 'b', 't'])

# 12g · Revenue by department — genérico
s = D.slide(f'Revenue by Department – {LB}')
rows = [['Department', LF, LB, 'Var $', 'Var %', '% of total']]
for n, ls in REV_LINES:
    f_, b_ = rev(F, ls), rev(B, ls)
    if abs(f_) < 0.5 and abs(b_) < 0.5:
        continue
    rows.append([n, money(f_), money(b_), vc(b_, f_), vp(b_, f_), pct(b_ / TR_B)])
_otro_f = TR_F - sum(rev(F, ls) for _, ls in REV_LINES)
_otro_b = TR_B - sum(rev(B, ls) for _, ls in REV_LINES)
if abs(_otro_f) > 0.5 or abs(_otro_b) > 0.5:
    rows.append(['Other revenue lines', money(_otro_f), money(_otro_b), vc(_otro_b, _otro_f), vp(_otro_b, _otro_f),
                 pct(_otro_b / TR_B)])
rows.append(['Total Revenues', money(TR_F), money(TR_B), vc(TR_B, TR_F), vp(TR_B, TR_F), '100.0%'])
rh12 = 0.3 if len(rows) <= 11 else 0.265
D.table(s, rows, 0.4, 1.05, 9.2, [2.6, 1.4, 1.4, 1.3, 0.9, 0.9], rh=rh12, fs=10.5,
        kinds=['h'] + ['b'] * (len(rows) - 2) + ['t'])
rows = [['Total revenue by quarter'] + Q + ['Year']]
rows.append([LF] + [money(q(kF['tr'], i)) for i in range(4)] + [money(TR_F)])
rows.append([LB] + [money(q(kB['tr'], i)) for i in range(4)] + [money(TR_B)])
rows.append(['Var %'] + [vp(q(kB['tr'], i), q(kF['tr'], i)) for i in range(4)] + [vp(TR_B, TR_F)])
D.table(s, rows, 0.4, max(4.75, 1.05 + rh12 * 13 + 0.3), 9.2, [2.6, 1.3, 1.3, 1.3, 1.3, 1.4], rh=0.31, fs=10.5)

# 13 · Revenue drivers (1-3)
s = D.slide(f'Revenue by Department – {LB} Drivers')
fbF, fbB = rev(F, REV_LINES[1][1]), rev(B, REV_LINES[1][1])
D.bullets(s, [
    ('##', '1. Volume'),
    [('Room nights ', {}), (f"{num(kF['OC'])} → {num(kB['OC'])}", {'bold': True}),
     (f" (+{num(kB['OC'] - kF['OC'])} | {var_pct(kB['OC'], kF['OC'])}); occupancy {pct(kF['OCC'])} → {pct(kB['OCC'])} "
      f"on a larger inventory.", {})],
    [('Guests ', {}), (f"{num(kF['GU'])} → {num(kB['GU'])}", {'bold': True}),
     (f" ({var_pct(kB['GU'], kF['GU'])}); guests per room {kF['GPR']:.2f} → {kB['GPR']:.2f}.", {})],
    ('##', '2. Pricing & revenue quality'),
    [('ADR ', {}), (f"{money(kF['ADR'], 2)} → {money(kB['ADR'], 2)}", {'bold': True}),
     (f" ({var_pct(kB['ADR'], kF['ADR'])}); TRevPOR {money(kF['TREVPOR'])} → {money(kB['TREVPOR'])} "
      f"({var_pct(kB['TREVPOR'], kF['TREVPOR'])}).", {})],
    [('Villas Deluxe contribute ', {}), (money(VIL_RR), {'bold': True}),
     (f" of rooms revenue at {money(1700)} net per night.", {})],
    ('##', '3. Package elements & ancillary capture'),
    [('F&B revenue ', {}), (f"{money(fbF)} → {money(fbB)}", {'bold': True}),
     (f" ({var_pct(fbB, fbF)}); F&B per guest-night {money(fbF / kF['GU'])} → {money(fbB / kB['GU'])}.", {})],
    [('Tours ', {}), (f"{money(rev(F, REV_LINES[3][1]))} → {money(rev(B, REV_LINES[3][1]))}", {'bold': True}),
     (f" and Transportation {money(P(F, 'REV_TRANSPORTATION'))} → {money(P(B, 'REV_TRANSPORTATION'))}, "
      f"driven by the package ({money(sB['tours'])} tours and {money(sB['transport'])} transfer per stay).", {})],
], 0.5, 1.05, 9.0, 3.4, size=13, gap=5)
std_vol = (STD_OC - kF['OC']) * kF['ADR']
std_rate = STD_OC * (STD_RR / STD_OC - kF['ADR'])
nonroom = (TR_B - P(B, 'REV_ROOMS')) - (TR_F - P(F, 'REV_ROOMS') - P(F, 'REV_MISC_OTHER'))
bridge = [(f'Total revenue {LF}', TR_F), ('Standard rooms – volume', std_vol), ('Standard rooms – rate', std_rate),
          ('Villas – rooms revenue', VIL_RR), ('Villas – package revenue from villa guests', VAUX_T),
          ('Non-room revenue – standard guests (F&B, tours, transport, fees)', nonroom - VAUX_T),
          ('Other revenue not budgeted', -P(F, 'REV_MISC_OTHER'))]
assert abs(TR_F + sum(v for _, v in bridge[1:]) - TR_B) < 1
rws = [['Revenue bridge', 'USD']] + [[n, money(v) if i == 0 else (('+' if v >= 0 else '–') + money(abs(v)))] for i, (n, v) in enumerate(bridge)]
rws.append([f'Total revenue {LB}', money(TR_B)])
D.table(s, rws, 1.6, 4.5, 6.8, [5.0, 1.8], rh=0.26, fs=10.5, kinds=['h', 'k', 'b', 'b', 'b', 'b', 'b', 'b', 't'])

# 14 · Revenue drivers (4-5)
s = D.slide(f'Revenue by Department – {LB} Outcome')
D.bullets(s, [
    ('##', '4. Sustainability Fee'),
    [('Sustainability Fee ', {}), (f"{money(P(F, 'REV_SUSTAINABILITY'))} → {money(P(B, 'REV_SUSTAINABILITY'))}", {'bold': True}),
     (f" ({var_pct(P(B, 'REV_SUSTAINABILITY'), P(F, 'REV_SUSTAINABILITY'))}) at {money(sB['sust_rate'], 2)} per guest-night, "
      f"with {NP_A:.0f}% of guests exempt.", {})],
    'Higher volume converts directly into fee revenue with no operating cost attached.',
    ('##', '5. Overall revenue outcome'),
    [('Total revenue ', {}), (f"{money(TR_F)} → {money(TR_B)}", {'bold': True}),
     (f": +{money(TR_B - TR_F)} ({var_pct(TR_B, TR_F)}).", {})],
    f"Rooms revenue is {pct(P(B, 'REV_ROOMS') / TR_B)} of the total; non-room revenue reaches "
    f"{money(TR_B - P(B, 'REV_ROOMS'))} ({var_pct(TR_B - P(B, 'REV_ROOMS'), TR_F - P(F, 'REV_ROOMS'))}).",
    'Growth combines volume, rate, the Villas Deluxe and package revenue net of the monthly allowance for unused components; no miscellaneous income is assumed.',
], 0.5, 1.1, 9.0, 3.4, size=13, gap=6)
mix_lines = [(n, ls) for n, ls in REV_LINES if rev(B, ls) > 0]
D.bars(s, [n for n, _ in mix_lines], [(LF, [rev(F, ls) for _, ls in mix_lines]),
                                      (LB, [rev(B, ls) for _, ls in mix_lines])],
       0.4, 4.45, 9.2, 2.55, fmt='$#,##0,"K"', label_fs=7, fs=8)

# 14g · Revenue drivers — versión genérica (hoteles que no son CWL)
s = D.slide(f'Revenue by Department – {LB} Drivers')
nrF, nrB = TR_F - P(F, 'REV_ROOMS'), TR_B - P(B, 'REV_ROOMS')
D.bullets(s, [
    ('##', '1. Volume'),
    [('Room nights ', {}), (f"{num(kF['OC'])} → {num(kB['OC'])}", {'bold': True}),
     (f" ({var_pct(kB['OC'], kF['OC'])}); occupancy {pct(kF['OCC'])} → {pct(kB['OCC'])}.", {})],
    [('Guests ', {}), (f"{num(kF['GU'])} → {num(kB['GU'])}", {'bold': True}),
     (f" ({var_pct(kB['GU'], kF['GU'])}); guests per room {kF['GPR']:.2f} → {kB['GPR']:.2f}.", {})],
    ('##', '2. Pricing'),
    [('ADR ', {}), (f"{money(kF['ADR'], 2)} → {money(kB['ADR'], 2)}", {'bold': True}),
     (f" ({var_pct(kB['ADR'], kF['ADR'])}); TRevPOR {money(kF['TREVPOR'])} → {money(kB['TREVPOR'])} "
      f"({var_pct(kB['TREVPOR'], kF['TREVPOR'])}).", {})],
    ('##', '3. Non-room revenue'),
    [('Non-room revenue ', {}), (f"{money(nrF)} → {money(nrB)}", {'bold': True}),
     (f" ({var_pct(nrB, nrF)}); per guest-night {money(nrF / kF['GU'] if kF['GU'] else 0)} → "
      f"{money(nrB / kB['GU'] if kB['GU'] else 0)}.", {})],
], 0.5, 1.05, 9.0, 3.3, size=13, gap=5)
r_vol = (kB['OC'] - kF['OC']) * kF['ADR']
r_rate = kB['OC'] * (kB['ADR'] - kF['ADR'])
bridge = [(f'Total revenue {LF}', TR_F), ('Rooms – volume', r_vol), ('Rooms – rate', r_rate),
          ('Non-room revenue', nrB - nrF)]
assert abs(TR_F + sum(v for _, v in bridge[1:]) - TR_B) < 1
rws = [['Revenue bridge', 'USD']] + [[n, money(v) if i == 0 else (('+' if v >= 0 else '–') + money(abs(v)))]
                                     for i, (n, v) in enumerate(bridge)]
rws.append([f'Total revenue {LB}', money(TR_B)])
D.table(s, rws, 1.6, 4.55, 6.8, [5.0, 1.8], rh=0.3, fs=11, kinds=['h', 'k', 'b', 'b', 'b', 't'])

s = D.slide(f'Revenue by Department – {LB} Outcome')
D.bullets(s, [
    [('Total revenue ', {}), (f"{money(TR_F)} → {money(TR_B)}", {'bold': True}),
     (f": {'+' if TR_B >= TR_F else '–'}{money(abs(TR_B - TR_F))} ({var_pct(TR_B, TR_F)}).", {})],
    f"Rooms revenue is {pct(P(B, 'REV_ROOMS') / TR_B)} of the total; non-room revenue reaches "
    f"{money(nrB)} ({var_pct(nrB, nrF)}).",
], 0.5, 1.1, 9.0, 1.6, size=13, gap=6)
mix_lines = [(n, ls) for n, ls in REV_LINES if rev(B, ls) > 0 or rev(F, ls) > 0]
D.bars(s, [n for n, _ in mix_lines], [(LF, [rev(F, ls) for _, ls in mix_lines]),
                                      (LB, [rev(B, ls) for _, ls in mix_lines])],
       0.4, 2.9, 9.2, 4.0, fmt='$#,##0,"K"', label_fs=7, fs=8)

# 14v · Villas – a new business line
s = D.slide('Villas Deluxe – A New Business Line',
            notes=f'Standard = the 30 standard units; Villas = the 3 Villas Deluxe (SH07, new in {YB}); Consolidated = '
                  'the hotel. Package revenue (meals, beverage, tours, transfer, sustainability fee) is charged per guest '
                  'per night regardless of room type, so each month it is split by the share of guests in each set. '
                  'Spa, gift shop and laundry are budgeted as fixed monthly amounts and are not split.')
AUX_S = AUX_T - VAUX_T
rows = [[f'{LB}', 'Standard', 'Villas', 'Consolidated', 'Villas share'],
        ['Units', '30', '3', '33', pct(3 / 33)],
        ['Available room nights', num(kS['AV']), num(kV['AV']), num(kB['AV']), pct(kV['AV'] / kB['AV'])],
        ['Occupied room nights', num(kS['OC']), num(kV['OC']), num(kB['OC']), pct(kV['OC'] / kB['OC'])],
        ['% Occupancy', pct(kS['OCC']), pct(kV['OCC']), pct(kB['OCC']), ''],
        ['Guests (guest nights)', num(kS['GU']), num(kV['GU']), num(kB['GU']), pct(kV['GU'] / kB['GU'])],
        ['ADR', money(kS['ADR']), money(kV['ADR']), money(kB['ADR']), ''],
        ['RevPAR', money(kS['REVPAR']), money(kV['REVPAR']), money(kB['REVPAR']), ''],
        ['Rooms revenue', money(kS['RR']), money(kV['RR']), money(kB['RR']), pct(kV['RR'] / kB['RR'])],
        ['Package revenue from these guests', money(AUX_S), money(VAUX_T), money(AUX_T), pct(VAUX_T / AUX_T)],
        ['Rooms + package revenue', money(kS['RR'] + AUX_S), money(VREV), money(kB['RR'] + AUX_T),
         pct(VREV / (kB['RR'] + AUX_T))],
        ['Rooms + package revenue per occupied night', money((kS['RR'] + AUX_S) / kS['OC']), money(VREV / kV['OC']),
         money((kB['RR'] + AUX_T) / kB['OC']), '']]
D.table(s, rows, 0.4, 1.05, 9.2, [3.6, 1.4, 1.4, 1.5, 1.3], rh=0.29, fs=10.5,
        kinds=['h', 'b', 'b', 'b', 'b', 'b', 'b', 'b', 'k', 'b', 't', 'b'])
D.bullets(s, [
    [('Small inventory, large ticket: ', {'bold': True}),
     (f"the Villas are {pct(kV['AV'] / kB['AV'])} of available nights and {pct(kV['OC'] / kB['OC'])} of nights sold, "
      f"but {pct(kV['RR'] / kB['RR'])} of rooms revenue (ADR {money(kV['ADR'])} vs {money(kS['ADR'])}).", {})],
    [('Each villa night is worth ', {}), (money(VREV / kV['OC']), {'bold': True}),
     (f": {money(kV['ADR'])} of room plus {money(VAUX_T / kV['OC'])} of meals, beverage, tours, transfer and fee "
      f"from {kV['GPR']:.1f} guests.", {})],
    [('All of it is new business: ', {'bold': True}),
     (f"the Forecast {YF} has no villas. Together they bring {money(VREV)}, "
      f"{pct(VREV / (TR_B - TR_F))} of the revenue growth vs the Forecast.", {})],
], 0.5, 4.65, 9.0, 2.3, size=12.5, gap=5)

# 14w · Villas – revenue beyond the room and contribution
s = D.slide('Villas Deluxe – Revenue Beyond the Room',
            notes='Villa share of each package line = villa guests / total guests, month by month, applied to the Budget '
                  f'{YB} line. Cost of sales at the {LB} ratio of each line. Villas department (0115) payroll and '
                  f'operating expenses from the {LB} GL. Spa, gift shop and laundry are fixed monthly budgets and '
                  'are not attributed.')
rows = [['Revenue generated by villa guests', 'Villas', 'Hotel total', 'Villas share']]
rows.append(['Rooms revenue', money(VIL_RR), money(P(B, 'REV_ROOMS')), pct(VIL_RR / P(B, 'REV_ROOMS'))])
for n, lc, _c in AUX:
    rows.append([n, money(sum(VAUX[lc])), money(P(B, lc)), pct(sum(VAUX[lc]) / P(B, lc))])
rows.append(['Total', money(VREV), money(P(B, 'REV_ROOMS') + AUX_T), pct(VREV / (P(B, 'REV_ROOMS') + AUX_T))])
D.table(s, rows, 0.3, 1.05, 5.3, [2.3, 1.0, 1.1, 0.9], rh=0.29, fs=10.5,
        kinds=['h', 'k', 'b', 'b', 'b', 'b', 'b', 't'])
rows = [['Villa contribution', f'{LB}'],
        ['Revenue (rooms + package)', money(VREV)],
        ['Cost of sales on package revenue', money(-VCOS)],
        ['Villa commissions', money(-VCOMM)],
        ['Villa payroll', money(-VPAY)],
        ['Other villa operating expenses', money(-VOPX)],
        ['Contribution to GOP', money(VCONTRIB)],
        ['Share of hotel GOP', pct(VCONTRIB / GOP_B)]]
D.table(s, rows, 5.8, 1.05, 3.9, [2.6, 1.3], rh=0.29, fs=10.5, kinds=['h', 'k', 'b', 'b', 'b', 'b', 't', 'b'])
D.bullets(s, [
    [('The villa guest drives the auxiliary departments: ', {'bold': True}),
     (f"{money(VAUX_T)} of meals, beverage, tours, transfer and fee would not exist without the villa nights "
      f"({pct(VAUX_T / VREV)} of the villa revenue).", {})],
    [('Contribution: ', {'bold': True}),
     (f"after cost of sales, commissions, villa payroll and supplies, the 3 villas add {money(VCONTRIB)} to GOP, "
      f"{pct(VCONTRIB / GOP_B)} of the hotel GOP ({pct(VCONTRIB / VREV)} margin).", {})],
    [('Not counted here: ', {'bold': True}),
     ('spa, gift shop and laundry are budgeted as fixed monthly amounts; any extra spend from villa guests there is upside.', {})],
], 0.5, 3.55, 9.0, 1.6, size=12, gap=4)
D.bars(s, ['Standard room night', 'Villa night'],
       [('Room', [kS['ADR'], kV['ADR']]),
        ('Package (meals, beverage, tours, transfer, fee)', [AUX_S / kS['OC'], VAUX_T / kV['OC']])],
       1.5, 5.15, 7.0, 1.85, kind='stack', colors=[VCOL, GRAY], fmt='$#,##0', label_fs=9, gap=80,
       title=f'Revenue per occupied night, {LB}')

# 14x · Villas – monthly ramp-up
s = D.slide('Villas Deluxe – Monthly Ramp-up',
            notes=f'Villas Deluxe by month, {LB}. Package revenue from villa guests = villa share of guests × the '
                  'month package revenue (meals, beverage, tours, transfer, sustainability fee).')
V_TOT = [kV['rev'][m] + VAUX_M[m] for m in range(12)]
rows = [['Villas Deluxe'] + MES + ['Year'],
        ['Available nights'] + [num(x) if x else '–' for x in kV['av']] + [num(kV['AV'])],
        ['Occupied nights'] + [num(x) if x else '–' for x in kV['oc']] + [num(kV['OC'])],
        ['Occupancy %'] + [pct(x, 0) if x else '–' for x in kV['occ']] + [pct(kV['OCC'])],
        ['Guests'] + [num(x) if x else '–' for x in kV['pax']] + [num(kV['GU'])],
        ['Rooms revenue (000)'] + [kfmt(x) for x in kV['rev']] + [kfmt(kV['RR'])],
        ['Package revenue (000)'] + [kfmt(x) for x in VAUX_M] + [kfmt(VAUX_T)],
        ['Total villa revenue (000)'] + [kfmt(x) for x in V_TOT] + [kfmt(VREV)],
        ['Standard rooms occupancy %'] + [pct(x, 0) if x else '–' for x in kS['occ']] + [pct(kS['OCC'])]]
D.table(s, rows, 0.2, 1.0, 9.6, [2.0] + [0.53] * 12 + [0.75], rh=0.27, fs=8, hdr_fs=8.5,
        kinds=['h', 'b', 'b', 'k', 'b', 'b', 'b', 't', 's'])
D.bars(s, MO, [('Rooms revenue', [kV['rev'][i] for i in OPEN]), ('Package revenue from villa guests', [VAUX_M[i] for i in OPEN])],
       0.4, 3.55, 6.0, 3.4, kind='stack', colors=[VCOL, GRAY], fmt='$#,##0,"K"', label_fs=7,
       title='Villa revenue by month (October closed)')
cero = [MES[i] for i in OPEN if kV['oc'][i] < 0.05]
top4 = sorted(OPEN, key=lambda i: -V_TOT[i])[:4]
D.bullets(s, [
    f"No villa nights are budgeted in {', '.join(cero)}." if cero else 'Villa nights are budgeted every open month.',
    f"{', '.join(MES[i] for i in sorted(top4))} carry {pct(sum(V_TOT[i] for i in top4) / VREV, 0)} of the villa revenue.",
    f"Peak villa occupancy {pct(max(kV['occ']), 0)} ({MES[max(range(12), key=lambda i: kV['occ'][i])]}); "
    f"the year averages {pct(kV['OCC'])}, a ramp-up year.",
], 6.55, 3.65, 3.2, 3.3, size=11.5, gap=6)

# 14y · Villas – sensitivity
CASES = [villa_case(x) for x in (0.0, 0.25, 0.5, 0.75, 1.0)]
BE = 233
CASES.append(villa_case(BE / VIL_OC))
s = D.slide('Villas Deluxe – If the Villas Do Not Ramp Up',
            notes='Each column scales the budgeted villa nights (same rate and monthly pattern). Moving with revenue: '
                  'package cost of sales, villa commissions, management fee (3%, minimum $5,000 a month) and capital '
                  'reserve (4%). Fixed: villa payroll and other villa operating costs, and the rest of the hotel. '
                  'Income tax 30% of a positive pre-tax result. 233 nights = break-even used in the marketing plan.')
hdr = ['Villa nights achieved', 'None', '25%', '50%', '75%', 'Budget', f'{BE} nights']
rows = [hdr,
        ['Villa room nights'] + [num(c['oc']) for c in CASES],
        ['Villa occupancy'] + [pct(c['occ']) for c in CASES],
        ['Villa rooms revenue'] + [money(c['rr']) for c in CASES],
        ['Package revenue from villa guests'] + [money(c['aux']) for c in CASES],
        ['Total hotel revenue'] + [money(c['tr']) for c in CASES],
        ['Revenue vs Budget'] + [vc(c['tr'], TR_B) for c in CASES],
        ['Gross operating profit (GOP)'] + [money(c['gop']) for c in CASES],
        ['GOP margin'] + [pct(c['gop'] / c['tr']) for c in CASES],
        ['EBITDA after capital'] + [money(c['ea']) for c in CASES],
        ['Net profit'] + [money(c['np']) for c in CASES],
        ['Net profit vs Budget'] + [vc(c['np'], NP_B) for c in CASES]]
D.table(s, rows, 0.3, 1.05, 9.4, [2.8, 1.1, 1.1, 1.1, 1.1, 1.1, 1.1], rh=0.29, fs=10.5,
        kinds=['h', 'b', 'b', 'b', 'b', 'k', 'b', 't', 'b', 'k', 't', 'b'])
c50, c0 = CASES[2], CASES[0]
gop_n = (VREV - VCOS - VCOMM) / VIL_OC
D.bullets(s, [
    [('Every 10 villa nights missed ', {'bold': True}),
     (f"cost {money(10 * VREV / VIL_OC)} of revenue (rooms and package) and {money(10 * gop_n)} of GOP; "
      f"villa payroll and supplies stay in place.", {})],
    [('At half the villa nights, ', {'bold': True}),
     (f"net profit falls from {money(NP_B)} to {money(c50['np'])}; with no villa sales it falls to {money(c0['np'])}.", {})],
    [('Upside: ', {'bold': True}),
     (f"at {BE} villa nights the hotel adds {money(CASES[-1]['tr'] - TR_B)} of revenue "
      f"and {money(CASES[-1]['np'] - NP_B)} of net profit.", {})],
], 0.5, 4.65, 9.0, 2.3, size=12.5, gap=5)

# 14b · Revenue by month
filas = []
for n, ls in REV_LINES:
    mb = [rev(B, ls, m) for m in range(12)]
    if abs(sum(mb)) < 0.5 and abs(rev(F, ls)) < 0.5:
        continue
    if n == 'Rooms':
        filas.append(('Rooms – Standard', kS['rev'], rev(F, ls)))
        filas.append(('Rooms – Villas', kV['rev'], 0.0))
        continue
    filas.append((n, mb, rev(F, ls)))
trm = [P(B, 'TOTAL_REVENUES', m) for m in range(12)]
resto = [trm[m] - sum(f[1][m] for f in filas) for m in range(12)]
resto_f = TR_F - sum(f[2] for f in filas)
if any(abs(v) > 0.5 for v in resto) or abs(resto_f) > 0.5:
    filas.append(('Other revenue lines', resto, resto_f))
filas.append(('Total revenues', trm, TR_F))
hs = sum(trm[i] for i in (0, 1, 2, 3, 11))
pm, pv = pico(trm)
month_slide(f'Revenue by Month – {LB}', filas,
            'USD thousands. October closed. Food, beverage, tours and transfer reflect the monthly allowance for '
            'unused package components.', cost=False,
            extra=[['Occupancy % – Standard'] + [pct(o, 0) if o else '–' for o in kS['occ']] +
                   [pct(kS['OCC']), pct(kF['OCC']), pp(kS['OCC'], kF['OCC'])],
                   ['Occupancy % – Villas'] + [pct(o, 0) if o else '–' for o in kV['occ']] + [pct(kV['OCC']), '–', ''],
                   ['Occupancy % – Consolidated'] + [pct(o, 0) if o else '–' for o in kB['occ']] +
                   [pct(kB['OCC']), pct(kF['OCC']), pp(kB['OCC'], kF['OCC'])]],
            bullets=[f"High season (Dec–Apr) delivers {money(hs)}, {pct(hs / TR_B)} of the year; peak month {pm} at {money(pv)}.",
                     f"Green season (May–Sep) and November add {money(TR_B - hs)}; October is closed."])

# 14bg · Revenue by month — genérico
filas = []
for n, ls in REV_LINES:
    mb = [rev(B, ls, m) for m in range(12)]
    if abs(sum(mb)) < 0.5 and abs(rev(F, ls)) < 0.5:
        continue
    filas.append((n, mb, rev(F, ls)))
trm = [P(B, 'TOTAL_REVENUES', m) for m in range(12)]
resto = [trm[m] - sum(f[1][m] for f in filas) for m in range(12)]
resto_f = TR_F - sum(f[2] for f in filas)
if any(abs(v) > 0.5 for v in resto) or abs(resto_f) > 0.5:
    filas.append(('Other revenue lines', resto, resto_f))
filas.append(('Total revenues', trm, TR_F))
pm, pv = pico(trm)
month_slide(f'Revenue by Month – {LB}', filas, f'USD thousands.{CERR_TXT}'.rstrip(), cost=False,
            extra=[['Occupancy %'] + [pct(o, 0) if o else '–' for o in kB['occ']] +
                   [pct(kB['OCC']), pct(kF['OCC']), pp(kB['OCC'], kF['OCC'])]],
            bullets=[f"Peak month {pm} at {money(pv)}; the lowest open month is "
                     f"{MES[min(OPEN, key=lambda j: trm[j])]} at {money(min(trm[j] for j in OPEN))}."])

# 14c · Cost of sales by month
COS_N = [('COS_FB_FOOD', 'F&B – food cost'), ('COS_FB_BEV', 'F&B – beverage cost'), ('COS_FB_MISC', 'F&B – other'),
         ('COS_TOURS', 'Tours & activities'), ('COS_TRANSPORTATION', 'Transportation'), ('COS_SPA', 'Spa'),
         ('COS_RETAIL', 'Gift shop'), ('COS_TIENDA', 'Gift shop (store)'), ('COS_LAUNDRY', 'Laundry'),
         ('COH_INFORMATION_SYSTEM', 'Information systems'), ('COH_CAFETERIA', 'Cafeteria (staff meals)')]
cosm = gl_mes(B, 'COST_OF_SALES', 'linea')
cosf = gl_mes(F, 'COST_OF_SALES', 'linea')
filas, usados = [], set()
for lc, n in COS_N:
    mb, tf = cosm.get(lc, [0.0] * 12), sum(cosf.get(lc, [0.0] * 12))
    usados.add(lc)
    if abs(sum(mb)) < 0.5 and abs(tf) < 0.5:
        continue
    filas.append((n, mb, tf))
otros = [sum(v[m] for k_, v in cosm.items() if k_ not in usados) for m in range(12)]
otros_f = sum(sum(v) for k_, v in cosf.items() if k_ not in usados)
if abs(sum(otros)) > 0.5 or abs(otros_f) > 0.5:
    filas.append(('Other cost of sales', otros, otros_f))
COSM_B = [sum(f[1][m] for f in filas) for m in range(12)]
COS_TF = sum(f[2] for f in filas)
filas.append(('Total cost of sales', COSM_B, COS_TF))


def _pq(a, b):
    return pct(a / b) if b else '–'


def ratio(num_, den_):
    return [pct(a / b) if b else '–' for a, b in zip(num_, den_)]


food_m, bev_m = [P(B, 'REV_FB', m) for m in range(12)], [P(B, 'REV_FB_BEV', m) for m in range(12)]
fc, bc = cosm.get('COS_FB_FOOD', [0.0] * 12), cosm.get('COS_FB_BEV', [0.0] * 12)
fcf, bcf = sum(cosf.get('COS_FB_FOOD', [0.0] * 12)), sum(cosf.get('COS_FB_BEV', [0.0] * 12))
month_slide(f'Cost of Sales by Month – {LB}', filas,
            'USD thousands. Food, beverage, tours and transfer costs follow their revenue line each month.',
            extra=[r_ for r_ in [
                   ['Food cost % of food revenue'] + ratio(fc, food_m) +
                   [_pq(sum(fc), sum(food_m)), _pq(fcf, P(F, 'REV_FB')), ''],
                   ['Beverage cost % of beverage rev.'] + ratio(bc, bev_m) +
                   [_pq(sum(bc), sum(bev_m)), _pq(bcf, P(F, 'REV_FB_BEV')), ''],
                   ['Cost of sales % of total revenue'] + ratio(COSM_B, trm) +
                   [pct(sum(COSM_B) / TR_B), pct(COS_TF / TR_F), '']] if r_[-3] != '–' or r_[-2] != '–'],
            bullets=[f"Food cost is held at {_pq(sum(fc), sum(food_m))} and beverage cost at {_pq(sum(bc), sum(bev_m))} of "
                     f"their revenue every month (Forecast: {_pq(fcf, P(F, 'REV_FB'))} and {_pq(bcf, P(F, 'REV_FB_BEV'))}).",
                     f"October carries only fixed costs ({money(COSM_B[9])}: transport, staff meals, IT) while the lodge is closed."]
            if HOTEL == 'CWL' else [])

# 15-17 · Strategic initiatives (Strategy 2027 & Vision 2028)
s = D.slide(f'Key Strategic Initiatives – {LB}',
            notes=f'From the CWL {YB} Strategy & {YB + 1} Vision document.')
PIL = [('Rarity & Wilderness', 'Remote location, arrival by sea, intimate scale and extraordinary nature as the core of the identity.'),
       ('Exploration & Discovery', 'Private naturalists, signature expeditions and bespoke terrestrial and marine experiences.'),
       ('Science & Conservation', 'Scientist in Residence, research collaborations, citizen science and marine conservation.'),
       ('Exceptional Personal Hospitality', 'Personalized service from reservation to departure; Ocean Front Villas for higher-value travelers.'),
       ('Human Well-being & Connection', 'Restorative, nature-based experiences and boutique retreats; well-being extended to the team.')]
for i, (h, t) in enumerate(PIL):
    y = 1.15 + i * 1.12
    D.card(s, 0.5, y, 9.0, 0.98, '', '', None)
    D.text(s, f"{['I', 'II', 'III', 'IV', 'V'][i]}.", 0.65, y + 0.18, 0.7, 0.6, 24, True, DRED)
    D.text(s, h, 1.35, y + 0.1, 7.9, 0.35, 15, True, TXT)
    D.text(s, t, 1.35, y + 0.45, 7.9, 0.5, 12, False, DGRAY)

s = D.slide('Key Strategic Initiatives – Signature Experiences')
D.bullets(s, [
    ('##', 'Experiences as the product'),
    [('The Osa Expedition', {'bold': True}), (' – immersive multi-night wilderness journey with scientific interpretation.', {})],
    [('Scientist in Residence', {'bold': True}), (' – rotating specialists in terrestrial and marine ecology.', {})],
    [('Rainforest & Ocean', {'bold': True}), (' – a program connecting the biodiversity of both ecosystems.', {})],
    [('Wild Generations', {'bold': True}), (' – multigenerational experiences, suited to the Ocean Front Villas.', {})],
    [('Human Well-being in the Wilderness', {'bold': True}), (' – forest immersion and restorative sensory practices.', {})],
    [('The Osa Conversations', {'bold': True}), (' – intimate gatherings of scientists, explorers and guests.', {})],
    [('Wilderness Perspectives', {'bold': True}), (' – boutique corporate retreats and incentive experiences.', {})],
    ('##', f'How {YB} delivers it'),
    f'Signature experiences are piloted in {YB} with existing infrastructure, expertise and resources.',
    f'From {YB + 1} investment shifts toward international PR and experience development.',
], 0.5, 1.1, 9.0, 5.9, size=13, gap=5)

s = D.slide(f'Key Strategic Initiatives – Commercial Plan {YB}',
            notes=f'Marketing investment as per the {LB} Marketing & Sales budget; total S&M OPEX matches FinPlan.')
D.bullets(s, [
    ('##', 'Protect and grow the existing business'),
    'Agencies, DMCs and tour operators keep producing about half of net room revenue.',
    'Trade calendar: FITUR, ITB, WTM, LATA and targeted roadshows; PURE, REMOTE and Synergy for future positioning.',
    'Calliope representation (US & UK) renewed; main source of Ocean Front Villa bookings.',
    'Preferred Hotels retained, with a mid-year review of production and profitability.',
    ('##', 'Develop the future business'),
    'Independent international PR, content and specialized luxury travel advisors.',
], 0.4, 1.1, 5.2, 5.9, size=12, gap=5)
rows = [['Marketing investment', LB],
        ['Trade shows & B2B (17 events)', money(229069)], ['Digital, visibility & content', money(104410)],
        ['Affiliations (Preferred + local)', money(30100)], ['Representation (Calliope)', money(30000)],
        ['International PR', money(26750)], ['Marketing spend', money(420329)],
        ['Agency & social media contracts', money(61600)], ['Total S&M OPEX', money(481929)]]
D.table(s, rows, 5.75, 1.2, 3.9, [2.6, 1.3], rh=0.34, fs=10.5,
        kinds=['h', 'b', 'b', 'b', 'b', 'b', 'k', 'b', 't'])
D.text(s, f"Marketing spend = {pct(420329 / P(B, 'REV_ROOMS'))} of rooms revenue and {pct(420329 / TR_B)} of total revenue. "
          f"S&M OPEX {var_pct(481929, M['oh'][F]['Sales & Marketing']['opx'])} vs Forecast.",
       5.75, 4.45, 3.9, 1.0, 10.5, False, DGRAY)


# 17z · fichas de departamento (funciones; no arma láminas)
def m2(x):
    return money(x, 2) if abs(x) < 100 else money(x)


def prod_row(lab, a, b, cost):
    """Indicador de productividad; a=None cuando el Forecast no lo tiene (FTE por posicion solo en 2027)."""
    if isinstance(b, str):
        return [lab, a or '–', b, '', '']
    if a is None:
        return [lab, '–', m2(b) if cost is not None else f"{b:.1f}", '', '']
    if cost is None:
        return [lab, f"{a:.1f}", f"{b:.1f}", '', vp(b, a)]
    return [lab, m2(a), m2(b), vc(b, a, cost) if abs(b - a) >= 100 else (m2(b - a), vc(b, a, cost)[1]), vp(b, a, cost)]


DIAS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]


def fte_de(depts, puesto=None):
    return [sum(p['fte'][i] for dp in depts for p in M['pos'].get(dp, [])
                if puesto is None or p['puesto'].strip().upper() == puesto) for i in range(12)]


def por_fte_dia(volumen, ftes):
    den = sum(ftes[i] * DIAS[i] for i in range(12))
    return sum(volumen) / den if den else 0.0

def top_accounts(lineas, n=6):
    acc = collections.defaultdict(lambda: [0.0, 0.0])
    for i, k in enumerate((F, B)):
        for (l, c), v in M['acct'][k].items():
            if l in lineas:
                acc[c][i] += v[12]
    return sorted(acc.items(), key=lambda x: -abs(x[1][1] - x[1][0]))[:n], acc


def ops_slide(name, title, extra=None, prod=None):
    o = M['ops']
    f_, b_ = o[F][name], o[B][name]
    s = D.slide(title)
    rows = [['Description', LF, LB, 'Var $', 'Var %'],
            row('Revenue', f_['rev'], b_['rev'])]
    if f_['cos'] or b_['cos']:
        rows.append(row('Cost of sales', f_['cos'], b_['cos'], True))
    rows += [row('Payroll', f_['pay'], b_['pay'], True),
             row('Other operating expenses', f_['opx'], b_['opx'], True),
             row('Total department expenses', f_['exp'], b_['exp'], True),
             row('Department profit', f_['profit'], b_['profit'])]
    mF = f_['profit'] / f_['rev'] if f_['rev'] else 0
    mB = b_['profit'] / b_['rev'] if b_['rev'] else 0
    rows.append(['Department margin', pct(mF), pct(mB), pp(mB, mF), ''])
    rows.append(row('Expense per occupied room', f_['exp'] / kF['OC'], b_['exp'] / kB['OC'], True))
    kinds = ['h'] + ['b'] * (len(rows) - 5) + ['k', 't', 'b', 'b']
    for lab, a, b, cost in (prod or []):
        rows.append(prod_row(lab, a, b, cost))
        kinds.append('b')
    D.table(s, rows, 0.4, 1.05, 9.2, [3.2, 1.55, 1.55, 1.5, 1.0], rh=0.3, fs=11, kinds=kinds)
    yb = 1.05 + 0.3 * len(rows) + 0.25
    D.bars(s, MO, [(LF, [f_['revm'][i] for i in OPEN]), (LB, [b_['revm'][i] for i in OPEN])], 0.3, yb, 5.0,
           6.95 - yb, fmt='$#,##0' if HOTEL != 'CWL' and max(f_['revm'] + b_['revm']) < 20000 else '$#,##0,"K"',
           title='Monthly revenue', label_fs=7, fs=8, labels=False)
    ft = (b_['profit'] - f_['profit']) / (b_['rev'] - f_['rev']) if abs(b_['rev'] - f_['rev']) > 1 else None
    items = []
    if ft is not None and (HOTEL == 'CWL' or -1.5 <= ft <= 1.5):
        items.append([('Flow-through: ', {'bold': True}),
                      (f"{pct(ft)} of incremental revenue reaches department profit.", {})])
    items.append([('Margin ', {'bold': True}), (f"{pct(mF)} → {pct(mB)}.", {})])
    for t in (extra or []):
        items.append(t)
    D.bullets(s, items, 5.45, yb, 4.2, 6.95 - yb, size=11.5, gap=5)
    return s


POS_AREAS = {'Rooms': ['0111', '0112', '0113', '0114', '0115'], 'F&B': ['0122', '0123'], 'Spa': ['0132'],
             'Tours': ['0150'], 'Transportation': ['0152'], 'Maintenance': ['0200', '0205'],
             'Administration': ['0181', '0182', '0183', '0184', '0186'], 'Sales': ['0190'],
             'IT': ['0230'], 'Cafeteria': ['0220'], 'Laundry': ['0161']}


def pos_table_grouped(s, pos, y, pos_key, grupos, top_label):
    """Posiciones por sub-departamento con subtotal; la posicion mas cara va sola en su renglon."""
    top = max(pos, key=lambda p: p['costo_anual'])
    rows = [[f'{LB} positions ({pos_key})', 'Positions', 'Avg FTE', 'Peak FTE', 'Annual cost']]
    kinds = ['h']
    tot_fte, tot_n, tot_c = [0.0] * 12, 0, 0.0
    for gname, depts in grupos:
        gp = [p for p in pos if p['dept'] in depts]
        if not gp:
            continue
        gf = [sum(p['fte'][i] for p in gp) for i in range(12)]
        rows.append([gname, str(len(gp)), f"{sum(gf) / 12:.1f}", f"{max(gf):.1f}", money(sum(p['costo_anual'] for p in gp))])
        kinds.append('k')
        by = collections.OrderedDict()
        if top in gp:
            by[top_label or top['puesto'].title()] = {'n': 1, 'fte': list(top['fte']), 'cost': top['costo_anual']}
        for p in sorted(gp, key=lambda p: -p['costo_anual']):
            if p is top:
                continue
            x = by.setdefault(p['puesto'].strip().title(), {'n': 0, 'fte': [0] * 12, 'cost': 0})
            x['n'] += 1
            x['cost'] += p['costo_anual']
            for i, v in enumerate(p['fte']):
                x['fte'][i] += v
        for nm, x in by.items():
            rows.append(['    ' + nm, str(x['n']), f"{sum(x['fte']) / 12:.1f}", f"{max(x['fte']):.1f}", money(x['cost'])])
            kinds.append('b')
        tot_fte = [a + b for a, b in zip(tot_fte, gf)]
        tot_n += len(gp)
        tot_c += sum(p['costo_anual'] for p in gp)
    rows.append(['Total', str(tot_n), f"{sum(tot_fte) / 12:.1f}", f"{max(tot_fte):.1f}", money(tot_c)])
    kinds.append('t')
    # Owner: la tabla de posiciones NO lleva el costo anual, en ningún departamento.
    D.table(s, [r[:4] for r in rows], 0.4, y, 9.2, [5.0, 1.4, 1.4, 1.4], rh=0.25, fs=10, kinds=kinds)


def pay_slide(title, gl_depts, pos_key, grupos=None, top_label=None):
    s = D.slide(title, notes='Payroll by concept from the payroll checkbook of each scenario. '
                             '"Salary distribution & allocations" reconciles to the P&L (salaries shared between departments '
                             f'and, in {LB}, staff meals charged through the cafeteria allocation).')
    rF, tF = M['payroll_concepts'](F, gl_depts)
    rB, tB = M['payroll_concepts'](B, gl_depts)
    rows = [['Payroll concept', LF, LB, 'Var $', 'Var %']]
    # Filas por concepto, como las revisa el owner. Owner, 2026-12-11: en
    # Administración, Contract labour va dentro de Benefits, con el mismo nombre
    # y solo el neto ("eso es solo para administración").
    BEN = 'Benefits (meals, housing, transport, other)'
    lineas = [(g, dict(rF).get(g, 0.0), dict(rB).get(g, 0.0)) for g, _ in M['GRUPOS']]
    if pos_key in ('Administration', 'Rooms'):   # owner 2026-12-11: Admin y después Rooms
        cl = [x for x in lineas if x[0] == 'Contract labour'][0]
        lineas = [(g, a + (cl[1] if g == BEN else 0), b + (cl[2] if g == BEN else 0))
                  for g, a, b in lineas if g != 'Contract labour']
    for g, a, b in lineas:
        if abs(a) < 0.5 and abs(b) < 0.5:
            continue
        rows.append(row(g, a, b, True))
    dist = 'Salary distribution & allocations (net)'
    rows.append(row(dist, dict(rF)[dist], dict(rB)[dist], True)[:4] + [''])
    rows.append(row('Total payroll (P&L)', tF, tB, True))
    rh1 = 0.27
    D.table(s, rows, 0.4, 1.0, 9.2, [3.6, 1.4, 1.4, 1.4, 1.0], rh=rh1, fs=10.5,
            kinds=['h'] + ['b'] * (len(rows) - 2) + ['t'])
    y = 1.0 + rh1 * len(rows) + 0.22
    NOTA = (f'Salary distribution & allocations: salaries shared between departments; in {LB} staff meals are '
            'charged through the cafeteria allocation instead of the benefits line.')
    if HOTEL != 'CWL':
        NOTA = ('Salary distribution & allocations: salaries shared between departments and allocations; '
                'the total reconciles to the payroll line of the P&L.')
    pos = [p for dp in POS_AREAS[pos_key] for p in M['pos'].get(dp, []) if p['costo_anual'] or any(p['fte'])]
    if grupos:
        pos_table_grouped(s, pos, y, pos_key, grupos, top_label)
        D.text(s, NOTA, 0.4, 6.62, 9.2, 0.42, 8.5, False, MUTED, italic=True)
        return s
    by = collections.OrderedDict()
    for p in pos:
        x = by.setdefault(p['puesto'].strip().title().replace('Contruction', 'Construction'), {'n': 0, 'fte': [0] * 12, 'cost': 0})
        x['n'] += 1
        x['cost'] += p['costo_anual']
        for i, v in enumerate(p['fte']):
            x['fte'][i] += v
    items = sorted(by.items(), key=lambda x: -x[1]['cost'])
    nmax = max(3, int((6.55 - y) / 0.25) - 3)   # encabezado + otros + total: el total no puede tocar la nota
    rows = [[f'{LB} positions ({pos_key})', 'Positions', 'Avg FTE', 'Peak FTE', 'Annual cost']]
    for nm, x in items[:nmax]:
        rows.append([nm, str(x['n']), f"{sum(x['fte']) / 12:.1f}", f"{max(x['fte']):.1f}", money(x['cost'])])
    if len(items) > nmax:
        rest = items[nmax:]
        rows.append([f'Other positions ({len(rest)})', str(sum(x['n'] for _, x in rest)),
                     f"{sum(sum(x['fte']) for _, x in rest) / 12:.1f}", '', money(sum(x['cost'] for _, x in rest))])
    tf = [sum(x['fte'][i] for _, x in items) for i in range(12)]
    rows.append(['Total', str(sum(x['n'] for _, x in items)), f"{sum(tf) / 12:.1f}", f"{max(tf):.1f}",
                 money(sum(x['cost'] for _, x in items))])
    # Owner: la tabla de posiciones NO lleva el costo anual, en ningún departamento.
    D.table(s, [r[:4] for r in rows], 0.4, y, 9.2, [5.0, 1.4, 1.4, 1.4], rh=0.25, fs=10,
            kinds=['h'] + ['b'] * (len(rows) - 2) + ['t'])
    D.text(s, NOTA, 0.4, 6.62, 9.2, 0.42, 8.5, False, MUTED, italic=True)
    return s


def mov_bullets(lineas, n=3, cost=True):
    top, _ = top_accounts(lineas, n)
    out = []
    for c, (a, b) in top:
        if abs(b - a) < 500:
            continue
        nm = M['acct_name'].get(c, c)
        dd = b - a
        out.append([(f"{nm}: ", {'bold': True}), (f"{money(a)} → {money(b)} ({'+' if dd > 0 else '–'}{money(abs(dd))})", {})])
    return out


# 18-29 · Departamentos operados
oF, oB = M['ops'][F], M['ops'][B]
ra = fte_de(['0113'], 'ROOM ATTENDANT')
ops_slide('Rooms', 'Rooms Division', prod=[
    ('Payroll per occupied room', oF['Rooms']['pay'] / kF['OC'], oB['Rooms']['pay'] / kB['OC'], True),
    ('Occupied rooms per room attendant per day', None, por_fte_dia(kB['oc'], ra), None),
], extra=[
    [('Standard vs Villas: ', {'bold': True}),
     (f"standard rooms {money(STD_RR)}, Villas {money(VIL_RR)}; the Villas department carries "
      f"{money(VPAY)} of payroll and {money(VOPX + VCOMM)} of operating cost (incl. {money(VCOMM)} commissions).", {})],
    [('Payroll per occupied room ', {'bold': True}),
     (f"{money(oF['Rooms']['pay'] / kF['OC'])} → {money(oB['Rooms']['pay'] / kB['OC'])}.", {})],
] + mov_bullets(['OPEX_ROOMS'], 2))
pay_slide('Payroll Analysis – Rooms', ['0110', '0115'], 'Rooms')
ops_slide('F&B', 'Food & Beverage Division', prod=[
    ('F&B revenue per guest night', oF['F&B']['rev'] / kF['GU'], oB['F&B']['rev'] / kB['GU'], False),
    ('F&B payroll per guest night', oF['F&B']['pay'] / kF['GU'], oB['F&B']['pay'] / kB['GU'], True),
    ('Guest nights per F&B FTE per day', None, por_fte_dia(kB['gu'], fte_de(['0122', '0123'])), None),
], extra=[
    [('Food & beverage cost: ', {'bold': True}),
     (f"{pct(oF['F&B']['cos'] / oF['F&B']['rev'])} → {pct(oB['F&B']['cos'] / oB['F&B']['rev'])} of revenue.", {})],
] + mov_bullets(['OPEX_FB'], 2))
pay_slide('Payroll Analysis – Food & Beverage', ['0120'], 'F&B',
          grupos=[('Kitchen', ['0122']), ('Restaurant & bar', ['0123'])], top_label='Chef')
ops_slide('Spa', 'Spa', mov_bullets(['OPEX_SPA'], 3), prod=[
    ('Spa revenue per guest night', oF['Spa']['rev'] / kF['GU'], oB['Spa']['rev'] / kB['GU'], False),
    ('Spa revenue per therapist FTE (year)', None, oB['Spa']['rev'] / (sum(fte_de(['0132'])) / 12), True),
])
pay_slide('Payroll Analysis – Spa', ['0130', '0140'], 'Spa')
ops_slide('Tours & Activities', 'Tours & Activities', prod=[
    ('Tours revenue per guest night', oF['Tours & Activities']['rev'] / kF['GU'], oB['Tours & Activities']['rev'] / kB['GU'], False),
    ('Tours payroll per guest night', oF['Tours & Activities']['pay'] / kF['GU'], oB['Tours & Activities']['pay'] / kB['GU'], True),
    ('Guest nights per guide/captain FTE per day', None, por_fte_dia(kB['gu'], fte_de(['0150'])), None),
], extra=[
    [('Tour cost of sales: ', {'bold': True}),
     (f"{pct(oF['Tours & Activities']['cos'] / oF['Tours & Activities']['rev'])} → "
      f"{pct(oB['Tours & Activities']['cos'] / oB['Tours & Activities']['rev'])} of revenue.", {})],
    [('Innoceana: ', {'bold': True}),
     (f"marine program revenue ({money(P(F, 'REV_INNOCEANA'))} in {YF}) is included in Tours; not budgeted separately for {YB}.", {})],
] + mov_bullets(['OPEX_TOURS'], 1))
pay_slide('Payroll Analysis – Tours & Activities', ['0150'], 'Tours')
ops_slide('Transportation', 'Transportation', prod=[
    ('Transport revenue per guest night', oF['Transportation']['rev'] / kF['GU'], oB['Transportation']['rev'] / kB['GU'], False),
    ('Transport cost per guest night', oF['Transportation']['exp'] / kF['GU'], oB['Transportation']['exp'] / kB['GU'], True),
], extra=[
    [('Transport cost of sales: ', {'bold': True}),
     (f"{pct(oF['Transportation']['cos'] / oF['Transportation']['rev'])} → "
      f"{pct(oB['Transportation']['cos'] / oB['Transportation']['rev'])} of revenue.", {})],
] + mov_bullets(['OPEX_TRANSPORTATION'], 2))
pay_slide('Payroll Analysis – Transportation', ['0152'], 'Transportation')

# Otros operados
s = D.slide('Other Operated Departments')
rows = [['Department', f'Revenue {LF}', f'Revenue {LB}', f'Profit {LF}', f'Profit {LB}', 'Var profit']]
for n in ('Gift Shop', 'Laundry', 'Sustainability Fee', 'Other Revenue'):
    rows.append([n, money(oF[n]['rev']), money(oB[n]['rev']), money(oF[n]['profit']), money(oB[n]['profit']),
                 vc(oB[n]['profit'], oF[n]['profit'])])
tFr = sum(oF[n]['rev'] for n in ('Gift Shop', 'Laundry', 'Sustainability Fee', 'Other Revenue'))
tBr = sum(oB[n]['rev'] for n in ('Gift Shop', 'Laundry', 'Sustainability Fee', 'Other Revenue'))
tFp = sum(oF[n]['profit'] for n in ('Gift Shop', 'Laundry', 'Sustainability Fee', 'Other Revenue'))
tBp = sum(oB[n]['profit'] for n in ('Gift Shop', 'Laundry', 'Sustainability Fee', 'Other Revenue'))
rows.append(['Total', money(tFr), money(tBr), money(tFp), money(tBp), vc(tBp, tFp)])
D.table(s, rows, 0.4, 1.2, 9.2, [2.4, 1.4, 1.4, 1.4, 1.4, 1.2], rh=0.4, fs=11, kinds=['h', 'b', 'b', 'b', 'b', 't'])
D.bullets(s, [
    f"Gift shop revenue is budgeted at {pct(P(B, 'REV_RETAIL') / P(B, 'REV_ROOMS'), 2)} of rooms revenue, with merchandise cost of "
    f"{pct(oB['Gift Shop']['cos'] / oB['Gift Shop']['rev'])}.",
    'External laundry services remain a small operated line; internal laundry is allocated to departments (net $0).',
    'The Sustainability Fee is pure margin and grows with guest volume.',
    f'Miscellaneous income recorded in {YF} actuals is not budgeted for {YB}.',
], 0.5, 3.9, 9.0, 3.0, size=13, gap=6)

# 18g · Departamentos operados — versión genérica (hoteles que no son CWL)
oF, oB = M['ops'][F], M['ops'][B]
_umbral = 0.01 * max(TR_B, TR_F)
chicos = []
for n, c in M['OPS'].items():
    f_, b_ = oF[n], oB[n]
    tam = max(abs(f_['rev']), abs(b_['rev']), abs(f_['exp']), abs(b_['exp']))
    if tam < 1:
        continue
    if tam < _umbral:
        chicos.append(n)
        continue
    ops_slide(n, n, extra=mov_bullets(c['exp'], 3) if c['exp'] else [])
if chicos:
    s = D.slide('Other Operated Departments')
    rows = [['Department', f'Revenue {LF}', f'Revenue {LB}', f'Profit {LF}', f'Profit {LB}', 'Var profit']]
    for n in chicos:
        rows.append([n, money(oF[n]['rev']), money(oB[n]['rev']), money(oF[n]['profit']), money(oB[n]['profit']),
                     vc(oB[n]['profit'], oF[n]['profit'])])
    D.table(s, rows, 0.4, 1.2, 9.2, [2.4, 1.4, 1.4, 1.4, 1.4, 1.2], rh=0.4, fs=11)
# Planilla de cada departamento operado (los de overhead van en su sección)
for _nm, _roots in areas_planilla(False).items():
    planilla_de_area(_nm, _roots)

# 30-31 · Headcount
s = D.slide(f'Headcount Strategy – {LB} FTE by Department',
            notes=f'FTE from the {LB} payroll checkbook (positions × monthly FTE).', size=24)
fte = M['fte']
rows = [['Department'] + MES + ['Avg']]
tot = [0] * 12
for a, v in fte.items():
    if not any(v):
        continue
    rows.append([a] + [f"{x:.1f}" if x else '–' for x in v] + [f"{sum(v) / 12:.1f}"])
    tot = [t + x for t, x in zip(tot, v)]
rows.append(['Total FTE'] + [f"{x:.1f}" for x in tot] + [f"{sum(tot) / 12:.1f}"])
D.table(s, rows, 0.25, 1.0, 9.5, [2.0] + [0.56] * 12 + [0.62], rh=0.255, fs=8.5,
        kinds=['h'] + ['b'] * (len(rows) - 2) + ['t'])

s = D.slide('Headcount Strategy – Staffing vs Demand')
ocB = [kB['oc'][i] for i in OPEN]
D.bars(s, MO, [('Total FTE', [tot[i] for i in OPEN])], 0.4, 1.05, 9.2, 2.6, colors=[DRED], fmt='0',
       title=f'{LB} FTE by month')
payF, payB = sum(M['glpay'][F].values()), sum(M['glpay'][B].values())
rows = [['Indicator', LF, LB, 'Var $', 'Var %'],
        row('Total payroll (all departments)', payF, payB, True),
        row('Payroll per occupied room night', payF / kF['OC'], payB / kB['OC'], True),
        row('Payroll as % of total revenue', payF / TR_F, payB / TR_B, True, fmt=lambda x: pct(x))]
rows[3][3] = pp(payB / TR_B, payF / TR_F)
rows[3][3] = (rows[3][3][0], {'color': GOOD if payB / TR_B < payF / TR_F else BAD})
rows[3][4] = ''
rows.append(prod_row('Staff days per occupied room night', None, 1 / por_fte_dia(kB['oc'], tot), None))
rows.append(prod_row('Staff days per guest night', None, 1 / por_fte_dia(kB['gu'], tot), None))
rows.append(prod_row('Total revenue per average FTE (year)', None, TR_B / (sum(tot) / 12), True))
D.table(s, rows, 0.6, 3.8, 8.8, [3.6, 1.4, 1.4, 1.4, 1.0], rh=0.3, fs=10.5)
hi = sum(tot[i] for i in (0, 1, 2, 3, 11)) / 5
lo = sum(tot[i] for i in (4, 5, 6, 7, 8)) / 5
if HOTEL == 'CWL':
    _hc = [f"Average {sum(tot) / 12:.1f} FTE; {hi:.0f} FTE in high season (Dec–Apr) and {lo:.0f} FTE in green season (May–Sep).",
           f"Payroll grows {var_pct(payB, payF)} while revenue grows {var_pct(TR_B, TR_F)}: payroll falls to "
           f"{pct(payB / TR_B)} of revenue."]
else:
    _mx = max(range(12), key=lambda j: tot[j])
    _mn = min(OPEN, key=lambda j: tot[j])
    _hc = [(f"Average {sum(tot) / 12:.1f} FTE; peak {tot[_mx]:.1f} FTE in {MES_L[_mx]} and {tot[_mn]:.1f} FTE in {MES_L[_mn]}."
            if tot[_mx] - tot[_mn] >= 0.05 else f"A flat staffing plan of {tot[_mx]:.1f} FTE every month."),
           f"Payroll {var_pct(payB, payF)} against revenue {var_pct(TR_B, TR_F)}: payroll is "
           f"{pct(payB / TR_B)} of revenue (was {pct(payF / TR_F)})."]
D.bullets(s, _hc, 0.6, 3.8 + 0.3 * 8 + 0.1, 8.8, 1.0, size=11)

# 32 · Operating expenses summary
s = D.slide('Operating Expenses Summary',
            notes='Other operating expenses (class 7) by department, excluding payroll and cost of sales.')
oh = M['oh']
rows = [['Department', LF, LB, 'Var $', 'Var %']]
lst = [(n, oF[n]['opx'], oB[n]['opx']) for n in ('Rooms', 'F&B', 'Spa', 'Tours & Activities', 'Transportation', 'Gift Shop')]
lst += [(n, oh[F][n]['opx'], oh[B][n]['opx']) for n in oh[B]]
for n, a, b in lst:
    if abs(a) < 0.5 and abs(b) < 0.5:
        continue
    rows.append(row(n, a, b, True))
ta, tb = sum(a for _, a, _ in lst), sum(b for _, _, b in lst)
rows.append(row('Total operating expenses', ta, tb, True))
D.table(s, rows, 0.6, 1.1, 8.8, [3.2, 1.5, 1.5, 1.5, 1.1], rh=0.32, fs=11,
        kinds=['h'] + ['b'] * (len(rows) - 2) + ['t'])

# 32b · Operating expenses by month
OPX_N = [('OPEX_ROOMS', 'Rooms'), ('OPEX_FB', 'F&B'), ('OPEX_SPA', 'Spa'), ('OPEX_TOURS', 'Tours & activities'),
         ('OPEX_TRANSPORTATION', 'Transportation'), ('OPEX_RETAIL', 'Gift shop'), ('OPEX_TIENDA', 'Gift shop (store)'),
         ('OH_ADMIN', 'Administration'), ('OH_SALES_MARKETING', 'Sales & marketing'),
         ('OH_CC_COMMISSIONS', 'Credit card commissions'), ('OH_MAINTENANCE', 'Maintenance'),
         ('OH_INFORMATION_SYSTEM', 'Information systems'), ('OH_UTILITIES', 'Utilities'),
         ('OH_CAFETERIA', 'Cafeteria'), ('OH_LAUNDRY', 'Laundry (internal)')]
opm, opf = gl_mes(B, 'OPERATING_EXPENSES', 'linea'), gl_mes(F, 'OPERATING_EXPENSES', 'linea')
filas, usados = [], set()
for lc, n in OPX_N:
    mb, tf = opm.get(lc, [0.0] * 12), sum(opf.get(lc, [0.0] * 12))
    usados.add(lc)
    if abs(sum(mb)) < 0.5 and abs(tf) < 0.5:
        continue
    filas.append((n, mb, tf))
otros = [sum(v[m] for k_, v in opm.items() if k_ not in usados) for m in range(12)]
otros_f = sum(sum(v) for k_, v in opf.items() if k_ not in usados)
if abs(sum(otros)) > 0.5 or abs(otros_f) > 0.5:
    filas.append(('Other operating expenses', otros, otros_f))
OPXM_B = [sum(f[1][m] for f in filas) for m in range(12)]
OPX_TF = sum(f[2] for f in filas)
filas.append(('Total operating expenses', OPXM_B, OPX_TF))
month_slide(f'Operating Expenses by Month – {LB}', filas,
            'USD thousands. Class 7 operating expenses by department; payroll and cost of sales excluded.',
            extra=[['% of total revenue'] + ratio(OPXM_B, trm) + [pct(sum(OPXM_B) / TR_B), pct(OPX_TF / TR_F), '']],
            bullets=[] if HOTEL != 'CWL' else [f"October ({money(OPXM_B[9])}) concentrates the annual maintenance of the closure "
                     f"({money(opm.get('OH_MAINTENANCE', [0] * 12)[9])}) and pre-season sales activity.",
                     "Sales & marketing peaks in " + ', '.join(MES[i] for i in sorted(
                         sorted(range(12), key=lambda j: -opm.get('OH_SALES_MARKETING', [0] * 12)[j])[:3])) +
                     " with the trade-show calendar; utilities follow the operating months."])

# 33 · Payroll summary
s = D.slide('Payroll Expenses Summary')
AREAS = [('Rooms', ['0110', '0115'], 'Rooms'), ('F&B', ['0120'], 'F&B'), ('Spa', ['0130', '0140'], 'Spa'),
         ('Tours & Activities', ['0150'], 'Tours'), ('Transportation', ['0152'], 'Transportation'),
         ('Administration', ['0180'], 'Administration'), ('Sales & Marketing', ['0190'], 'Sales'),
         ('Maintenance', ['0200'], 'Maintenance'), ('Information Systems', ['0230'], 'IT'),
         ('Cafeteria (allocated)', ['0220'], 'Cafeteria'), ('Laundry (allocated)', ['0161'], 'Laundry')]
if HOTEL != 'CWL':   # departamentos raíz con planilla, nombrados desde el catálogo del hotel
    AREAS = []
    for _nm, _roots in areas_planilla(None).items():
        POS_AREAS.setdefault(_nm, [d_ for r_ in _roots for d_ in _hijos.get(r_, []) + [r_]])
        AREAS.append((_nm, _roots, _nm))
PAYSUM = _os.environ.get('PAYSUM', 'A')   # A = igual que el P&L · B = sin la comida de cafetería en los deptos
# 6025 que cada depto recibe de la cafetería (comida del personal), por escenario
_c6025 = {k: collections.defaultdict(float) for k in (F, B)}
for k in (F, B):
    for r in RAW[f'gl_{k}']['cuentas']:
        if r['categoria'] == 'PAYROLL' and r['cuenta'] == '6025' and r['dept'] != '0220':
            _c6025[k][r['dept']] += r['anual']
rows = [['Department', LF, LB, 'Var $', 'Var %', f'Avg FTE {LB}']]
for n, ds, pk in AREAS:
    a = sum(M['glpay'][F].get(x, 0) for x in ds)
    b = sum(M['glpay'][B].get(x, 0) for x in ds)
    if PAYSUM == 'B':
        a -= sum(_c6025[F].get(x, 0) for x in ds)
        b -= sum(_c6025[B].get(x, 0) for x in ds)
    ft_ = sum(sum(p['fte']) for dp in POS_AREAS[pk] for p in M['pos'].get(dp, [])) / 12
    rows.append(row(n, a, b, True) + [f"{ft_:.1f}"])
mF, mB = sum(_c6025[F].values()), sum(_c6025[B].values())
if PAYSUM == 'B':
    rows.append(row('Total payroll (team)', payF - mF, payB - mB, True) + [f"{sum(tot) / 12:.1f}"])
    nota = (f"Department payroll excludes the staff meals charged by the cafeteria ({money(mF)} in the Forecast, "
            f"{money(mB)} in {LB}). The P&L payroll line includes them: {money(payF)} and {money(payB)}.")
else:
    rows.append(row('Total payroll (P&L)', payF, payB, True) + [f"{sum(tot) / 12:.1f}"])
    nota = (f"Department payroll includes the staff meals charged by the cafeteria ({money(mF)} in the Forecast, "
            f"{money(mB)} in {LB}); the Cafeteria line is the cafeteria team's own payroll. "
            f"The total matches the payroll line of the P&L.")
    if HOTEL != 'CWL':
        nota = 'The total matches the payroll line of the P&L.'
D.table(s, rows, 0.4, 1.1, 9.2, [2.8, 1.4, 1.4, 1.3, 1.0, 1.3], rh=0.33, fs=11,
        kinds=['h'] + ['b'] * (len(rows) - 2) + ['t'])
D.text(s, nota, 0.4, 1.1 + 0.33 * len(rows) + 0.15, 9.2, 0.5, 10, False, MUTED, italic=True)


# 33b · Payroll by month
pym, pyf = gl_mes(B, 'PAYROLL', 'dept'), gl_mes(F, 'PAYROLL', 'dept')
filas, usados = [], set()
for n, ds, _pk in AREAS:
    mb = [sum(pym.get(x, [0.0] * 12)[m] for x in ds) for m in range(12)]
    tf = sum(sum(pyf.get(x, [0.0] * 12)) for x in ds)
    usados.update(ds)
    if abs(sum(mb)) < 0.5 and abs(tf) < 0.5:
        continue
    filas.append((n, mb, tf))
otros = [sum(v[m] for k_, v in pym.items() if k_ not in usados) for m in range(12)]
otros_f = sum(sum(v) for k_, v in pyf.items() if k_ not in usados)
if abs(sum(otros)) > 0.5 or abs(otros_f) > 0.5:
    filas.append(('Other departments', otros, otros_f))
PAYM_B = [sum(f[1][m] for f in filas) for m in range(12)]
PAY_TF = sum(f[2] for f in filas)
filas.append(('Total payroll', PAYM_B, PAY_TF))
month_slide(f'Payroll by Month – {LB}', filas,
            'USD thousands. Payroll and benefits by department before the cafeteria and laundry allocations.',
            extra=[['Total FTE'] + [f"{v:.1f}" for v in tot] + [f"{sum(tot) / 12:.1f} avg", '', ''],
                   ['% of total revenue'] + ratio(PAYM_B, trm) + [pct(sum(PAYM_B) / TR_B), pct(PAY_TF / TR_F), '']],
            bullets=[] if HOTEL != 'CWL' else [f"Payroll follows the staffing plan: {money(sum(PAYM_B[i] for i in (0, 1, 2, 3, 11)) / 5)} a month in high "
                     f"season (Dec–Apr) and {money(sum(PAYM_B[i] for i in (4, 5, 6, 7, 8)) / 5)} in green season (May–Sep).",
                     f"October keeps a reduced team ({tot[9]:.1f} FTE, {money(PAYM_B[9])}) for maintenance and pre-opening."])

# 34-42 · Overhead
def oh_slide(name, title, lineas, extra=None, accounts=True, prod=None, mes=None, nacc=7):
    f_, b_ = oh[F][name], oh[B][name]
    s = D.slide(title)
    rows = [['Description', LF, LB, 'Var $', 'Var %']]
    if f_['pay'] or b_['pay']:
        rows.append(row('Payroll', f_['pay'], b_['pay'], True))
    rows.append(row('Operating expenses', f_['opx'], b_['opx'], True))
    if f_['cos'] or b_['cos']:
        rows.append(row('Cost of sales', f_['cos'], b_['cos'], True))
    if f_['alloc'] or b_['alloc']:
        rows.append(row('Total gross cost', f_['gross'], b_['gross'], True))
        rows.append(row('Allocated to departments', f_['alloc'], b_['alloc'], False))
        rows[-1][4] = ''
    rows.append(row('Net department cost', f_['net'], b_['net'], True))
    rows.append(['% of total revenue', pct(f_['gross'] / TR_F), pct(b_['gross'] / TR_B),
                 pp(b_['gross'] / TR_B, f_['gross'] / TR_F), ''])
    rows[-1][3] = (rows[-1][3][0], {'color': GOOD if b_['gross'] / TR_B < f_['gross'] / TR_F else BAD})
    rows.append(row('Cost per occupied room', f_['gross'] / kF['OC'], b_['gross'] / kB['OC'], True))
    kinds = ['h'] + ['b'] * (len(rows) - 4) + ['t', 'b', 'b']
    rows.append(prod_row('Cost per guest night', f_['gross'] / kF['GU'], b_['gross'] / kB['GU'], True))
    kinds.append('b')
    for lab, a, b, cost in (prod or []):
        rows.append(prod_row(lab, a, b, cost))
        kinds.append('b')
    rh_ = 0.27 if mes else 0.3
    D.table(s, rows, 0.4, 1.05, 9.2, [3.2, 1.55, 1.55, 1.5, 1.0], rh=rh_, fs=10.5 if mes else 11, kinds=kinds)
    y = 1.05 + rh_ * len(rows) + 0.2
    if mes:
        ys = mes_strip(s, mes, f_, b_)
    else:
        ys = 6.95
    if not accounts:
        D.bullets(s, list(extra or []), 0.5, y, 9.0, ys - y - 0.1, size=12.5, gap=5)
        return s
    top, acc = top_accounts(lineas, 8)
    big = sorted(acc.items(), key=lambda x: -max(abs(x[1][0]), abs(x[1][1])))
    nmax = nacc
    rws = [['Main expense accounts', LF, LB, 'Var $']]
    for c, (a, b) in big[:nmax]:
        rws.append([f"{c} {M['acct_name'].get(c, '')}"[:46], money(a), money(b), vc(b, a, True)])
    if len(big) > nmax:
        ra, rb = sum(a for _, (a, _) in big[nmax:]), sum(b for _, (_, b) in big[nmax:])
        rws.append([f'Other accounts ({len(big) - nmax})', money(ra), money(rb), vc(rb, ra, True)])
    D.table(s, rws, 0.4, y, 5.6, [2.9, 0.95, 0.95, 0.85], rh=0.26, fs=9.5)
    items = list(extra or [])
    D.bullets(s, items, 6.2, y, 3.4, ys - y - 0.1, size=11.5, gap=5)
    return s


def mes_strip(s, mes, f_, b_):
    """Tira de 12 meses al pie: como se mueve el costo con la ocupacion.
    mes = (costo_B27[12], 'occ' | 'fte')."""
    cm, modo = mes
    hdr = ['By month'] + MES + [LB, LF]
    if modo == 'fte':
        ft = tot
        rows = [hdr,
                ['Total FTE'] + [f"{v:.0f}" for v in ft] + [f"{sum(ft) / 12:.0f}", '–'],
                ['Cost (USD 000)'] + [kfmt(v) for v in cm] + [kfmt(sum(cm)), kfmt(f_['gross'])],
                ['Cost per FTE per day'] + [m2(c / (f * d)) if f else '–' for c, f, d in zip(cm, ft, DIAS)] +
                [m2(sum(cm) / sum(f * d for f, d in zip(ft, DIAS))), '–']]
    else:
        rows = [hdr,
                ['Occupancy'] + [pct(v, 0) if v else '–' for v in kB['occ']] + [pct(kB['OCC']), pct(kF['OCC'])],
                ['Cost (USD 000)'] + [kfmt(v) for v in cm] + [kfmt(sum(cm)), kfmt(f_['gross'])],
                ['Per occupied room'] + [money(c / o) if o else '–' for c, o in zip(cm, kB['oc'])] +
                [money(sum(cm) / kB['OC']), money(f_['gross'] / kF['OC'])],
                ['Per guest night'] + [money(c / g) if g else '–' for c, g in zip(cm, kB['gu'])] +
                [money(sum(cm) / kB['GU']), money(f_['gross'] / kF['GU'])]]
    rh = 0.24
    y0 = 6.95 - rh * len(rows)
    D.table(s, rows, 0.3, y0, 9.4, [1.66] + [0.5] * 12 + [0.67, 0.67], rh=rh, fs=8,
            kinds=['h'] + ['b'] * (len(rows) - 1))
    if abs(sum(cm) - b_['gross']) > 5:
        print('AVISO tira mensual', round(sum(cm)), round(b_['gross']))
    return y0


_pym = gl_mes(B, 'PAYROLL', 'dept')
_opm = gl_mes(B, 'OPERATING_EXPENSES', 'linea')
_cosm = gl_mes(B, 'COST_OF_SALES', 'linea')


def _suma(*listas):
    return [sum(l[i] for l in listas) for i in range(12)]


if HOTEL == 'CWL':
    oh_slide('Maintenance', 'Maintenance', ['OH_MAINTENANCE'], nacc=4,
             prod=[('Cost per available room night', oh[F]['Maintenance']['gross'] / kF['AV'],
                    oh[B]['Maintenance']['gross'] / kB['AV'], True)],
             mes=(_suma(_pym['0200'], _pym['0205'], _opm['OH_MAINTENANCE'], _cosm['COH_MAINTENANCE']), 'occ'), extra=[
        f"Maintenance cost per available room night: {money(oh[F]['Maintenance']['gross'] / kF['AV'])} → "
        f"{money(oh[B]['Maintenance']['gross'] / kB['AV'])}.",
        f"Inventory grows {var_pct(kB['AV'], kF['AV'])} with the Villas Deluxe; maintenance cost grows "
        f"{var_pct(oh[B]['Maintenance']['gross'], oh[F]['Maintenance']['gross'])}."])
    pay_slide('Payroll Analysis – Maintenance', ['0200'], 'Maintenance')
    oh_slide('Administration', 'Administration', ['OH_ADMIN'], [
        f"Administration is {pct(oh[B]['Administration']['gross'] / TR_B)} of revenue "
        f"(was {pct(oh[F]['Administration']['gross'] / TR_F)}).",
        f"Credit card commissions (reported separately): {money(oh[F]['Credit Card Commissions']['opx'])} → "
        f"{money(oh[B]['Credit Card Commissions']['opx'])}, "
        f"{pct(oh[B]['Credit Card Commissions']['opx'] / TR_B)} of revenue."])
    pay_slide('Payroll Analysis – Administration', ['0180'], 'Administration')
    oh_slide('Sales & Marketing', 'Sales & Marketing', ['OH_SALES_MARKETING'], [
        f"S&M is {pct(oh[B]['Sales & Marketing']['gross'] / TR_B)} of revenue (was "
        f"{pct(oh[F]['Sales & Marketing']['gross'] / TR_F)}).",
        f'Trade shows carry the largest increase: 17 events plus agent relations in {YB}.',
        f"Commercial payroll {var_pct(M['glpay'][B].get('0190', 0), M['glpay'][F].get('0190', 0))} while rooms revenue "
        f"grows {var_pct(P(B, 'REV_ROOMS'), P(F, 'REV_ROOMS'))}."])
    pay_slide('Payroll Analysis – Sales & Marketing', ['0190'], 'Sales')
    oh_slide('Utilities', 'Utilities', ['OH_UTILITIES'], nacc=5,
             prod=[('Cost per available room night', oh[F]['Utilities']['gross'] / kF['AV'],
                    oh[B]['Utilities']['gross'] / kB['AV'], True)],
             mes=(_suma(_opm['OH_UTILITIES'], _cosm['COH_UTILITIES']), 'occ'), extra=[
        f"Utilities per occupied room: {money(oh[F]['Utilities']['gross'] / kF['OC'])} → "
        f"{money(oh[B]['Utilities']['gross'] / kB['OC'])}.",
        'Fuel (generator, boats and equipment) is the main utility cost of an off-grid lodge.',
        'Most of the cost is fixed: per occupied room it is highest in the low-occupancy months.'])
    caf = oh[B]['Cafeteria']
    oh_slide('Cafeteria', 'Employee Cafeteria', ['OH_CAFETERIA'],
             mes=(_suma(_pym['0220'], _opm['OH_CAFETERIA'], _cosm['COH_CAFETERIA']), 'fte'), extra=[
        f"Food for staff meals (cost of sales) is the main component: {money(oh[F]['Cafeteria']['cos'])} → {money(caf['cos'])}.",
        'The cafeteria accumulates its full cost and allocates it to the departments, so its net P&L cost is $0.',
        f"Gross cost per FTE: {money(caf['gross'] / (sum(tot) / 12))} a year "
        f"({money(caf['gross'] / (sum(tot) / 12) / 12)} a month)."], accounts=False)
    oh_slide('Information Systems', 'Information Systems', ['OH_INFORMATION_SYSTEM'], [
        f"IT cost per occupied room: {money(oh[F]['Information Systems']['gross'] / kF['OC'])} → "
        f"{money(oh[B]['Information Systems']['gross'] / kB['OC'])}."])
else:   # overhead de cualquier hotel: un renglón por línea del P&L con gasto, y su planilla
    for _n, _c in M['OH'].items():
        _f, _b = oh[F][_n], oh[B][_n]
        if abs(_f['gross']) + abs(_b['gross']) < 1:
            continue
        oh_slide(_n, _n, _c['lin'], [
            f"{_n} is {pct(_b['gross'] / TR_B)} of revenue (was {pct(_f['gross'] / TR_F)}).",
            f"Cost per occupied room: {money(_f['gross'] / kF['OC'] if kF['OC'] else 0)} → "
            f"{money(_b['gross'] / kB['OC'] if kB['OC'] else 0)}."])
    for _nm, _roots in areas_planilla(True).items():
        planilla_de_area(_nm, _roots)

# 43 · Other expenses (people-related)
s = D.slide('Other Expenses – Uniforms, Training and Travel',
            notes='Totals across all departments, from the general ledger accounts of each scenario.')
ACC = [('7680', 'Uniform costs'), ('7685', 'Uniform laundry'), ('7665', 'Training'),
       ('7670', 'Travel – meals and entertainment'), ('7675', 'Travel – other'),
       ('7100', 'Complimentary services and gifts'), ('7150', 'Dues and subscriptions'),
       ('7465', 'Payroll processing')]
rows = [['Account', LF, LB, 'Var $', 'Var %']]
sa = sb = 0
for c, n in ACC:
    a = sum(v[12] for (l, cc), v in M['acct'][F].items() if cc == c)
    b = sum(v[12] for (l, cc), v in M['acct'][B].items() if cc == c)
    sa += a
    sb += b
    rows.append(row(f"{c} {n}", a, b, True))
rows.append(row('Total', sa, sb, True))
D.table(s, rows, 0.6, 1.15, 8.8, [3.6, 1.4, 1.4, 1.3, 1.1], rh=0.36, fs=11,
        kinds=['h'] + ['b'] * (len(rows) - 2) + ['t'])
if HOTEL == 'CWL':
    D.bullets(s, [f'Training and uniforms increase with the larger {YB} team and the service standard of the Villas Deluxe.',
                  'Travel and entertainment are reduced versus the Forecast.'], 0.6, 5.0, 8.8, 1.8, size=13)

# 44 · Non-operating
s = D.slide('Other Expenses – Fees, Insurance, Rent and Capital')
rows = [['Below GOP', LF, LB, 'Var $', 'Var %'],
        row('Management fees', P(F, 'MGMT_FEE_3'), P(B, 'MGMT_FEE_3'), True),
        row('Rent (vehicles, boats, premises)' if HOTEL == 'CWL' else 'Rent', P(F, 'RENT'), P(B, 'RENT'), True),
        row('Property insurance', P(F, 'PROPERTY_INSURANCE'), P(B, 'PROPERTY_INSURANCE'), True),
        row('Other expenses', P(F, 'OTHER_EXPENSES'), P(B, 'OTHER_EXPENSES'), True),
        row('Total non-operating expenses', P(F, 'TOTAL_NON_OP_EXPENSES'), P(B, 'TOTAL_NON_OP_EXPENSES'), True),
        row('Capital reserve', P(F, 'CAPITAL_RESERVE'), P(B, 'CAPITAL_RESERVE'), True),
        row('Financial expenses', P(F, 'FINANCIAL_EXPENSES'), P(B, 'FINANCIAL_EXPENSES'), True),
        row('Depreciation', P(F, 'DEPRECIATION'), P(B, 'DEPRECIATION'), True),
        row('Income taxes', P(F, 'INCOME_TAXES'), P(B, 'INCOME_TAXES'), True)]
D.table(s, rows, 0.4, 1.05, 9.2, [3.4, 1.5, 1.5, 1.5, 1.0], rh=0.3, fs=11,
        kinds=['h', 'b', 'b', 'b', 'b', 't', 'b', 'b', 'b', 'b'])
GRP = [('RENT', 'Vehicle leases (Hilux, RAV4, replacement car)', ('Hilux', 'Rav4', 'Auto Sustituto')),
       ('RENT', 'Marine supply (CR Marine)', ('CR Marine',)),
       ('RENT', 'Premises and parking (Drake, La Hacienda)', ('Alquiler Drake', 'Franklin', 'Parqueo')),
       ('RENT', 'Other rentals (incl. ice machine)', ('otros', 'Hielo')),
       ('PROPERTY_INSURANCE', 'Property & general liability policies', ('0201RCG', 'Otras polizas', 'INS mensual')),
       ('PROPERTY_INSURANCE', 'Boats', ('Embarcaci',)),
       ('PROPERTY_INSURANCE', 'Vehicles', ('Veh',)),
       ('PROPERTY_INSURANCE', 'Umbrella policy', ('Umbrella',))]
if HOTEL != 'CWL':
    GRP = []
det = collections.OrderedDict((g[1], 0.0) for g in GRP)
for r in (M['raw']['nonop_B27']['lineas'] if GRP else []):
    if r['linea'] in ('RENT', 'PROPERTY_INSURANCE') and r['anual']:
        hit = [g for g in GRP if g[0] == r['linea'] and any(t.lower() in r['detalle_desc'].lower() for t in g[2])]
        assert len(hit) == 1, r
        det[hit[0][1]] += r['anual']
if GRP:
    assert abs(sum(det.values()) - P(B, 'RENT') - P(B, 'PROPERTY_INSURANCE')) < 1
    rws = [[f'{LB} detail', 'Annual']]
    for g in GRP:
        rws.append([('Rent – ' if g[0] == 'RENT' else 'Insurance – ') + g[1], money(det[g[1]])])
    D.table(s, rws, 0.4, 4.3, 5.5, [4.2, 1.3], rh=0.27, fs=9.5)
    D.bullets(s, [
        f"Management fee: {pct(P(B, 'MGMT_FEE_3') / TR_B, 2)} of revenue (Forecast {pct(P(F, 'MGMT_FEE_3') / TR_F, 2)}).",
        f"Capital reserve: {pct(P(B, 'CAPITAL_RESERVE') / TR_B, 1)} of revenue.",
        'Income tax at 30% of a positive pre-tax result; the Forecast has no tax on its loss.'],
        6.0, 4.35, 3.6, 2.6, size=11.5, gap=5)
else:
    D.bullets(s, [
        f"Management fee: {_pq(P(B, 'MGMT_FEE_3'), TR_B)} of revenue (Forecast {_pq(P(F, 'MGMT_FEE_3'), TR_F)}).",
        f"Capital reserve: {_pq(P(B, 'CAPITAL_RESERVE'), TR_B)} of revenue (Forecast {_pq(P(F, 'CAPITAL_RESERVE'), TR_F)})."],
        0.4, 4.35, 9.2, 1.5, size=12, gap=5)

# 45 · Executive summary P&L
s = D.slide(f'Executive Summary – {LB} Outlook')
lines = [('Total revenues', 'TOTAL_REVENUES', False, 't'), ('Department expenses', 'TOTAL_OPERATING_EXPENSES', True, 'b'),
         ('Operating profit', 'OPERATING_PROFIT', False, 'k'), ('Overhead expenses', 'TOTAL_OVERHEAD_EXPENSES', True, 'b'),
         ('Gross operating profit (GOP)', 'TOTAL_GOP', False, 't'), ('Non-operating expenses', 'TOTAL_NON_OP_EXPENSES', True, 'b'),
         ('EBITDA before capital', 'EBITDA_BEFORE_CAPITAL', False, 'k'), ('Capital reserve', 'CAPITAL_RESERVE', True, 'b'),
         ('EBITDA after capital', 'EBITDA_AFTER_CAPITAL', False, 'k'), ('Financial expenses', 'FINANCIAL_EXPENSES', True, 'b'),
         ('Depreciation', 'DEPRECIATION', True, 'b'), ('Earnings before taxes', 'EBT', False, 'k'),
         ('Income taxes', 'INCOME_TAXES', True, 'b'), ('Net profit', 'NET_PROFIT', False, 't')]
rows = [['Description', LF, '% rev', LB, '% rev', 'Var $', 'Var %']]
kinds = ['h']
for lab, lc, cost, kd in lines:
    a, b = P(F, lc), P(B, lc)
    rows.append([lab, money(a), pct(a / TR_F) if abs(a) > 0.5 else '0.0%', money(b), pct(b / TR_B) if abs(b) > 0.5 else '0.0%', vc(b, a, cost), vp(b, a, cost)])
    kinds.append(kd)
cosF = sum(oF[n]['cos'] for n in oF) + oh[F]['Information Systems']['cos'] + oh[F]['Cafeteria']['cos']
cosB = sum(oB[n]['cos'] for n in oB) + oh[B]['Information Systems']['cos'] + oh[B]['Cafeteria']['cos']
D.table(s, rows, 0.3, 1.0, 9.4, [2.7, 1.25, 0.75, 1.25, 0.75, 1.2, 0.85], rh=0.3, fs=10.5, kinds=kinds)
rws = [['Cost structure', LF, LB, 'Var %'],
       ['Total payroll and benefits', money(payF), money(payB), vp(payB, payF, True)],
       ['Total cost of sales', money(cosF), money(cosB), vp(cosB, cosF, True)],
       ['Total operating expenses (class 7)', money(ta), money(tb), vp(tb, ta, True)]]
D.table(s, rws, 0.3, 5.65, 6.0, [2.7, 1.15, 1.15, 0.8], rh=0.27, fs=10)
D.text(s, [[('GOP flow-through ', {'bold': True}), (pct(FT), {'bold': True, 'color': DRED})],
           f"GOP margin {pct(GOP_F / TR_F)} → {pct(GOP_B / TR_B)}"], 6.5, 5.7, 3.2, 1.0, 12)

# 45b · Monthly P&L summary
alm = gl_mes(B, 'ALLOCATIONS', 'linea')
ALM_B = [sum(v[m] for v in alm.values()) for m in range(12)]
gopm = [P(B, 'TOTAL_GOP', m) for m in range(12)]
for m in range(12):
    calc = trm[m] - COSM_B[m] - PAYM_B[m] - OPXM_B[m] - ALM_B[m]
    assert abs(calc - gopm[m]) < 5, ('GOP mensual no cuadra', m, calc, gopm[m])
# Owner 2026-12-11: hasta el Net Profit, y el Forecast 2026 en la misma lámina para comparar.
s = D.slide(f'Monthly P&L Summary – {LB} vs Forecast {YF}')
def _serie(k, cat):
    g = gl_mes(k, cat, 'linea')
    return [sum(v[m] for v in g.values()) for m in range(12)]
LINEAS_PL = [('Total revenues', 'TOTAL_REVENUES', 'k'), ('Cost of sales', 'COST_OF_SALES', 'b'),
             ('Payroll and benefits', 'PAYROLL', 'b'), ('Operating expenses', 'OPERATING_EXPENSES', 'b'),
             ('Allocations (net)', 'ALLOCATIONS', 'b'), ('Gross operating profit (GOP)', 'TOTAL_GOP', 'k'),
             ('Non-operating expenses', 'TOTAL_NON_OP_EXPENSES', 'b'), ('EBITDA before capital', 'EBITDA_BEFORE_CAPITAL', 'k'),
             ('Capital reserve', 'CAPITAL_RESERVE', 'b'), ('EBITDA after capital', 'EBITDA_AFTER_CAPITAL', 'k'),
             ('Financial expenses', 'FINANCIAL_EXPENSES', 'b'), ('Depreciation', 'DEPRECIATION', 'b'),
             ('Earnings before taxes', 'EBT', 'k'), ('Income taxes', 'INCOME_TAXES', 'b'), ('Net profit', 'NET_PROFIT', 't')]
CATS = ('COST_OF_SALES', 'PAYROLL', 'OPERATING_EXPENSES', 'ALLOCATIONS')
def _pl_mes(k):
    ser = {}
    for lab, lc, kd in LINEAS_PL:
        ser[lc] = _serie(k, lc) if lc in CATS else [P(k, lc, m) for m in range(12)]
    for m in range(12):   # la cadena cuadra mes a mes, de ingreso a Net Profit
        g = ser['TOTAL_REVENUES'][m] - sum(ser[c][m] for c in CATS)
        assert abs(g - ser['TOTAL_GOP'][m]) < 5, (k, 'gop', m, g, ser['TOTAL_GOP'][m])
        assert abs(ser['TOTAL_GOP'][m] - ser['TOTAL_NON_OP_EXPENSES'][m] - ser['EBITDA_BEFORE_CAPITAL'][m]) < 5, (k, 'nonop', m)
        assert abs(ser['EBITDA_BEFORE_CAPITAL'][m] - ser['CAPITAL_RESERVE'][m] - ser['EBITDA_AFTER_CAPITAL'][m]) < 5, (k, 'cap', m)
        assert abs(ser['EBITDA_AFTER_CAPITAL'][m] - ser['FINANCIAL_EXPENSES'][m] - ser['DEPRECIATION'][m] - ser['EBT'][m]) < 5, (k, 'ebt', m)
        assert abs(ser['EBT'][m] - ser['INCOME_TAXES'][m] - ser['NET_PROFIT'][m]) < 5, (k, 'np', m)
    if HOTEL == 'CWL':
        assert abs(sum(ser['NET_PROFIT']) - P(k, 'NET_PROFIT')) < 5, (k, 'np anual')
    return ser
SB, SF = _pl_mes(B), _pl_mes(F)
_dif = [(et_, ser_, k_) for et_, ser_, k_ in ((LB, SB, B), (LF, SF, F))
        if abs(sum(ser_['INCOME_TAXES']) - P(k_, 'INCOME_TAXES')) >= 5]
_rh = 0.175 if _dif else 0.185
y = 0.95
for etiqueta, ser in ((LB + ' – USD 000', SB), (LF + ' – USD 000', SF)):
    rows, kinds = [[etiqueta] + MES + ['Total']], ['h']
    for lab, lc, kd in LINEAS_PL:
        rows.append([lab] + [kfmt(v) for v in ser[lc]] + [kfmt(sum(ser[lc]))])
        kinds.append(kd)
    D.table(s, rows, 0.2, y, 9.6, [2.0] + [0.555] * 12 + [0.94], rh=_rh, fs=7, kinds=kinds, hdr_fs=7.5)
    y += _rh * len(rows) + 0.12
if _dif:   # el impuesto anual se calcula sobre el resultado del año; los meses traen el de cada mes
    D.text(s, '; '.join(f"{et_}: monthly income taxes add to {money(sum(ser_['INCOME_TAXES']))}; "
                        f"the annual P&L computes {money(P(k_, 'INCOME_TAXES'))} on the full-year result"
                        for et_, ser_, k_ in _dif) + '.', 0.2, y - 0.08, 9.6, 0.25, 8, False, MUTED, italic=True)

# 46 · On the Books — owner, 2026-12-11: comparable con el Budget en Rooms only
# (noches, ocupación, ADR, ingreso) y en Full revenue, con el gap.
otb = M['otb']
_capmax = 30 * 31 if HOTEL == 'CWL' else (META.get('rooms') or sum(v['units'] for v in hab[B].values() if v['units'])) * 31
assert max(x['cap'] for x in otb['meses']) <= _capmax, 'Opera ya tiene las villas: revisar esta lamina'
OM = [i for i in OPEN]
def _otb(i):
    return otb['meses'][i]['otb'], otb['meses'][i]['otb_rev']
s = D.slide(f'On the Books {YB} – Rooms Only')
rows = [['Month', 'Nights\nBudget', 'Nights\nOTB', 'Gap\nnights', 'Occ.\nBudget', 'Occ.\nOTB',
         'ADR\nBudget', 'ADR\nOTB', 'Rooms rev.\nBudget', 'Rooms rev.\nOTB', 'Gap\nrevenue']]
T = dict(bn=0, on=0, av=0, br=0, orv=0)
for i in OM:
    bn, av, br = kS['oc'][i], kS['av'][i], kS['rev'][i]
    on, orv = _otb(i)
    T['bn'] += bn; T['on'] += on; T['av'] += av; T['br'] += br; T['orv'] += orv
    rows.append([MES[i], num(bn), num(on), num(bn - on), pct(bn / av, 0) if av else '–', pct(on / av, 0) if av else '–',
                 money(br / bn) if bn else '–', money(orv / on) if on else '–', money(br), money(orv), money(br - orv)])
rows.append(['Total', num(T['bn']), num(T['on']), num(T['bn'] - T['on']), pct(T['bn'] / T['av'], 0),
             pct(T['on'] / T['av'], 0), money(T['br'] / T['bn']), money(T['orv'] / T['on']), money(T['br']),
             money(T['orv']), money(T['br'] - T['orv'])])
D.table(s, rows, 0.2, 1.0, 9.6, [0.55, 0.75, 0.75, 0.75, 0.75, 0.75, 0.85, 0.85, 1.2, 1.2, 1.2], rh=0.28, fs=9.5,
        kinds=['h'] + ['b'] * (len(rows) - 2) + ['t'], hdr_fs=9)
# Owner 2026-12-11: el cuadro va con estándar; abajo la porción de Villas y el total.
vn = sum(kV['oc'][i] for i in OM); va = sum(kV['av'][i] for i in OM); vr = sum(kV['rev'][i] for i in OM)
def _fila(n, bn, on, av, br, orv, avo):
    return [n, num(bn), num(on), num(bn - on), pct(bn / av, 0) if av else '–', pct(on / avo, 0) if avo else '–',
            money(br / bn) if bn else '–', money(orv / on) if on else '–', money(br), money(orv), money(br - orv)]
res = [[f'Year {YB}', 'Nights\nBudget', 'Nights\nOTB', 'Gap\nnights', 'Occ.\nBudget', 'Occ.\nOTB', 'ADR\nBudget',
        'ADR\nOTB', 'Rooms rev.\nBudget', 'Rooms rev.\nOTB', 'Gap\nrevenue'],
       _fila('Standard', T['bn'], T['on'], T['av'], T['br'], T['orv'], T['av']),
       _fila('Villas', vn, 0, va, vr, 0, va),
       _fila('Total', T['bn'] + vn, T['on'], T['av'] + va, T['br'] + vr, T['orv'], T['av'] + va)]
y_res = 1.0 + 0.28 * len(rows) + 0.12
D.table(s, res, 0.2, y_res, 9.6, [0.85, 0.7, 0.7, 0.7, 0.7, 0.7, 0.8, 0.8, 1.15, 1.15, 1.15], rh=0.26, fs=9.5,
        kinds=['h', 'b', 'b', 't'], hdr_fs=9)
q1b = sum(kS['oc'][i] for i in range(3)); q1o = sum(_otb(i)[0] for i in range(3))
q1br = sum(kS['rev'][i] for i in range(3)); q1or = sum(_otb(i)[1] for i in range(3))
REST = [i for i in OM if i >= 4]
rb_ = sum(kS['oc'][i] for i in REST); ro_ = sum(_otb(i)[0] for i in REST)
D.bullets(s, [
    [(f'Q1 {YB} is ', {}), (f"{pct(q1o / q1b, 0)} booked", {'bold': True}),
     (f" ({num(q1o)} of {num(q1b)} budget nights); OTB ADR {money(q1or / q1o)} vs budget ADR {money(q1br / q1b)}.", {})],
    [('May–December: ', {}), (f"{pct(ro_ / rb_, 0)} of budget nights on the books", {'bold': True}),
     (f"; {num(rb_ - ro_)} nights and {money(sum(kS['rev'][i] - _otb(i)[1] for i in REST))} of rooms revenue still to book.", {})],
], 0.4, y_res + 0.26 * len(res) + 0.14, 9.2, 0.7, size=11, gap=2)
D.text(s, 'Monthly detail: standard rooms. Villas bookings are not yet included on the books. Gap = Budget minus on the books.',
       0.4, 6.55, 9.2, 0.3, 9.5, False, MUTED, italic=True)

# 46b · On the Books — Full revenue (habitaciones estándar + lo que gastan esos huéspedes)
STD_FULL = [trm[m] - kV['rev'][m] - VAUX_M[m] for m in range(12)]
s = D.slide(f'On the Books {YB} – Full Revenue')
VIL_FULL = [kV['rev'][m] + VAUX_M[m] for m in range(12)]
rows = [['Month', 'Budget\nStandard', 'Budget\nVillas', 'Budget\nTotal', 'On the Books', 'Gap', '% on the\nbooks']]
TS = TV = TB = TO = 0
for i in OM:
    bs, bv, bt = STD_FULL[i], VIL_FULL[i], trm[i]
    bn = kS['oc'][i]
    on, orv = _otb(i)
    ofull = orv + ((bs - kS['rev'][i]) / bn * on if bn else 0)
    TS += bs; TV += bv; TB += bt; TO += ofull
    rows.append([MES[i], money(bs), money(bv) if bv else '–', money(bt), money(ofull), money(bt - ofull),
                 pct(ofull / bt, 0) if bt else '–'])
rows.append(['Total', money(TS), money(TV), money(TB), money(TO), money(TB - TO), pct(TO / TB, 0)])
assert abs(TB - TR_B) < 1, (TB, TR_B)
D.table(s, rows, 0.4, 1.0, 9.2, [0.7, 1.45, 1.25, 1.45, 1.45, 1.45, 1.05], rh=0.3, fs=10.5,
        kinds=['h'] + ['b'] * (len(rows) - 2) + ['t'], hdr_fs=10)
D.bullets(s, [
    [('Full revenue on the books: ', {}), (f"{money(TO)} of {money(TB)} ({pct(TO / TB, 0)})", {'bold': True}),
     (f"; {money(TB - TO)} still to book, including {money(TV)} of Villas.", {})],
], 0.4, 1.0 + 0.3 * len(rows) + 0.25, 9.2, 0.8, size=11.5, gap=3)
D.text(s, 'Full revenue = total hotel revenue: rooms, F&B, tours, transportation, spa, retail, sustainability fee and other. '
          f'On the books = booked rooms revenue of the standard rooms plus the {LB} other revenue per occupied night '
          'of each month; Villas bookings are not included yet.',
       0.4, 6.4, 9.2, 0.5, 9.5, False, MUTED, italic=True)

# 47 · Riesgos y próximos pasos
s = D.slide('Key Risks and Next Steps')
spa = oB['Spa']
D.bullets(s, [
    ('##', 'Risks to monitor'),
    [('Pick-up dependency: ', {'bold': True}),
     ('the growth sits in May–September and November, months that are thinly booked today.', {})],
    [('Villas ramp-up: ', {'bold': True}),
     (f"{num(VIL_OC)} nights ({pct(VIL_OC / VIL_AV)}) bring {money(VREV)} with their package revenue; at half the nights "
      f"net profit falls {money(NP_B - villa_case(0.5)['np'])}.", {})],
    [('Spa: ', {'bold': True}), (f"budgeted at a {money(spa['profit'])} result after operating expenses rise to {money(spa['opx'])}.", {})],
    [('Distribution cost: ', {'bold': True}), (f"weighted commission rises to {pct(1 - nfB)}.", {})],
    [('Shoulder months: ', {'bold': True}),
     (f"September GOP {money(gopm[8])} and October closure costs {money(-gopm[9])}; the year depends on "
      f"high-season GOP ({money(sum(gopm[i] for i in (0, 1, 2, 3, 11)))}).", {})],
    ('##', 'Next steps'),
    'Monthly pace review against Budget, with action plans for May–September and November.',
    'Mid-year review of Preferred Hotels production and Calliope contribution to Villa bookings.',
    'Track payroll and FTE monthly against occupied room nights to protect the GOP flow-through.',
], 0.5, 1.05, 9.0, 5.9, size=13, gap=5)

