# -*- coding: utf-8 -*-
"""Arma el modelo de cifras de la presentación de junta (Budget contra el Forecast vigente)
desde data.json (extraido de FinPlan, solo lectura). Todo numero de la presentacion sale de aca."""
import json, collections

F, B = 'F26', 'B27'
MES = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']


def cargar(path):
    d = json.load(open(path, encoding='utf-8'))
    M = {'raw': d}
    # CWL es la referencia: su mapa de líneas y departamentos queda tal cual. En los
    # otros hoteles se completa con lo que traiga su P&L (Club, Área Recreativa, …).
    CWL = (d.get('meta') or {}).get('hotel', 'CWL') == 'CWL'
    # ── P&L por linea (anual y mensual) ───────────────────────────────────
    pl = {}
    for k in (F, B):
        pl[k] = {l['line_code']: {'anual': l['anual'], 'meses': l['meses'], 'name': l['line_name']}
                 for l in d[f'propia_{k}']['lineas']}
    M['pl'] = pl

    def P(k, lc, mes=None):
        x = pl[k].get(lc)
        if not x:
            return 0.0
        return x['anual'] if mes is None else x['meses'][mes]
    M['P'] = P

    # ── GL por (linea, categoria) y por cuenta ────────────────────────────
    gl = {}
    acct = {}
    for k in (F, B):
        g = collections.defaultdict(lambda: [0.0] * 13)
        a = collections.defaultdict(lambda: [0.0] * 13)
        for r in d[f'gl_{k}']['cuentas']:
            s = 1.0
            key = (r['linea'], r['categoria'])
            for i, v in enumerate(r['meses']):
                g[key][i] += v * s
            g[key][12] += r['anual'] * s
            if r['categoria'] in ('OPERATING_EXPENSES',):
                ka = (r['linea'], r['cuenta'])
                for i, v in enumerate(r['meses']):
                    a[ka][i] += v
                a[ka][12] += r['anual']
        gl[k] = g
        acct[k] = a
    M['gl'] = gl
    M['acct'] = acct
    nombres = {}
    for k in (F, B):   # B27 manda en el nombre
        for r in d[f'gl_{k}']['cuentas']:
            nombres[r['cuenta']] = r['nombre']
    M['acct_name'] = nombres

    def G(k, lineas, cat, mes=12):
        if isinstance(lineas, str):
            lineas = [lineas]
        if isinstance(cat, str):
            cat = [cat]
        return sum(gl[k].get((l, c), [0.0] * 13)[mes] for l in lineas for c in cat)
    M['G'] = G

    # ── KPIs ────────────────────────────────────────────────────────────
    kp = {}
    for k in (F, B):
        km = d[f'propia_{k}']['kpis_mes']
        av = [x['rooms_available'] for x in km]
        oc = [x['rooms_occupied'] for x in km]
        gu = [x['guests'] for x in km]
        rr = pl[k]['REV_ROOMS']['meses']
        tr = pl[k]['TOTAL_REVENUES']['meses']
        kp[k] = {'av': av, 'oc': oc, 'gu': gu, 'rr': rr, 'tr': tr,
                 'AV': sum(av), 'OC': sum(oc), 'GU': sum(gu), 'RR': sum(rr), 'TR': sum(tr)}
        z = kp[k]
        z['OCC'] = z['OC'] / z['AV']
        z['ADR'] = z['RR'] / z['OC']
        z['REVPAR'] = z['RR'] / z['AV']
        z['TREVPOR'] = z['TR'] / z['OC']
        z['TREVPAR'] = z['TR'] / z['AV']
        z['GPR'] = z['GU'] / z['OC']
        z['adr'] = [r / o if o else 0 for r, o in zip(rr, oc)]
        z['occ'] = [o / a if a else 0 for o, a in zip(oc, av)]
    M['kpi'] = kp

    # ── habitaciones por tipo ───────────────────────────────────────────
    hab = {}
    for k in (F, B):
        t = collections.OrderedDict()
        if f'hab_{k}' not in d:   # repos sin /consolidado/habitaciones: tipos de rooms_escenario
            for mm in (d.get(f'rooms_{k}') or {}).get('by_room_type', {}).get('months', []):
                m = mm['month'] - 1
                for r in mm['rows']:
                    x = t.setdefault(r['room_type_code'], {'tipo': r['room_type_name'], 'set': 'Habitaciones estándar',
                                                           'units': r['units'], 'av': [0] * 12, 'oc': [0] * 12,
                                                           'pax': [0] * 12, 'rev': [0] * 12})
                    x['av'][m] += r['nights_available'] or 0
                    x['oc'][m] += r['nights_occupied'] or 0
                    x['pax'][m] += r['pax'] or 0
                    x['rev'][m] += r['revenue'] or 0
            hab[k] = t
            continue
        for r in d[f'hab_{k}']['filas']:
            if r['nivel'] != 'Tipo':
                continue
            x = t.setdefault(r['codigo'], {'tipo': r['tipo'], 'set': r['set'], 'units': r['unidades'],
                                           'av': [0] * 12, 'oc': [0] * 12, 'pax': [0] * 12, 'rev': [0] * 12})
            m = r['mes'] - 1
            x['av'][m] += r['disponibles'] or 0
            x['oc'][m] += r['ocupadas'] or 0
            x['pax'][m] += r['pax'] or 0
            x['rev'][m] += r['ingreso'] or 0
        hab[k] = t
    M['hab'] = hab

    # ── canales y paquete ───────────────────────────────────────────────
    ch = {}
    for k in (F, B):
        ch[k] = [{'label': c['label'], 'mix': float(c['mix'][0]), 'comm': float(c['comm'][0])}
                 for c in d[f'rooms_{k}']['channels']['channels']]
    M['channels'] = ch
    sup = {}
    for k in (F, B):
        s = {}
        for f in (d.get(f'supuestos_{k}') or {'filas': []})['filas']:
            p = f['clave'].split('|')
            if p[0] == 'PERILLA':
                s[p[1]] = f['valor']
            if p[0] == 'NF' and p[2] == '1':
                s['nf'] = f['valor']
        if 'nf' not in s and ch.get(k):   # sin supuestos: el factor neto sale de los canales
            s['nf'] = 1 - sum(c['mix'] * c['comm'] for c in ch[k])
        sup[k] = s
    M['sup'] = sup
    rack = {r['code']: [float(r[m]) for m in 'jan feb mar apr may jun jul aug sep oct nov dec'.split()]
            for r in ((d.get('rooms_B27') or {}).get('rack_rates') or {}).get('rooms', [])}
    M['rack'] = rack

    # ── departamentos operados ──────────────────────────────────────────
    OPS = collections.OrderedDict([
        ('Rooms', dict(rev=['REV_ROOMS'], cos=[], exp=['OPEX_ROOMS'], pay_depts=['0110', '0115'])),
        ('F&B', dict(rev=['REV_FB', 'REV_FB_BEV', 'REV_FB_MISC', 'REV_PRIVATE_BAR'],
                     cos=['COS_FB_FOOD', 'COS_FB_BEV', 'COS_FB_MISC'], exp=['OPEX_FB'], pay_depts=['0120'])),
        ('Spa', dict(rev=['REV_SPA'], cos=[], exp=['OPEX_SPA'], pay_depts=['0130', '0140'])),
        ('Tours & Activities', dict(rev=['REV_TOURS', 'REV_INNOCEANA'], cos=['COS_TOURS'], exp=['OPEX_TOURS'],
                                    pay_depts=['0150'])),
        ('Transportation', dict(rev=['REV_TRANSPORTATION'], cos=['COS_TRANSPORTATION'], exp=['OPEX_TRANSPORTATION'],
                                pay_depts=['0152'])),
        ('Gift Shop', dict(rev=['REV_RETAIL', 'REV_TIENDA'], cos=['COS_RETAIL', 'COS_TIENDA'],
                           exp=['OPEX_RETAIL', 'OPEX_TIENDA'], pay_depts=[])),
        ('Laundry', dict(rev=['REV_LAUNDRY'], cos=['COS_LAUNDRY'], exp=[], pay_depts=[])),
        ('Sustainability Fee', dict(rev=['REV_SUSTAINABILITY'], cos=[], exp=[], pay_depts=[])),
        ('Other Revenue', dict(rev=['REV_MISC_OTHER'], cos=[], exp=[], pay_depts=[])),
    ])
    lineas = {l: nm for k in (F, B) for l, nm in ((x, pl[k][x]['name']) for x in pl[k])}

    def hay(lc):
        return any(abs(P(k, lc)) > 0.5 for k in (F, B))
    if not CWL:
        usadas = {l for c in OPS.values() for l in c['rev']}
        for c in OPS.values():   # el costo y el gasto de cada línea de ingreso del depto
            for r_ in c['rev']:
                sf = r_[4:]
                for pre, key in (('COS_', 'cos'), ('OPEX_', 'exp')):
                    if pre + sf in lineas and pre + sf not in c[key]:
                        c[key].append(pre + sf)
        for lc in sorted(lineas):
            if lc.startswith('PROFIT_') and 'REV_' + lc[7:] not in usadas:
                sf = lc[7:]
                cs = [x for x in ('REV_' + sf, 'COS_' + sf, 'OPEX_' + sf) if x in lineas]
                if any(hay(x) for x in cs):
                    nm = lineas.get('REV_' + sf) or lineas[lc].replace('Profit', '').strip()
                    OPS[nm] = dict(rev=[x for x in cs if x.startswith('REV_')], cos=[x for x in cs if x.startswith('COS_')],
                                   exp=[x for x in cs if x.startswith('OPEX_')], pay_depts=[])
    ops = {}
    for k in (F, B):
        o = collections.OrderedDict()
        for n, c in OPS.items():
            rev = sum(P(k, l) for l in c['rev'])
            cos = sum(P(k, l) for l in c['cos'])
            pay = G(k, c['exp'], 'PAYROLL')
            opx = G(k, c['exp'], 'OPERATING_EXPENSES')
            revm = [sum(P(k, l, m) for l in c['rev']) for m in range(12)]
            o[n] = {'rev': rev, 'cos': cos, 'pay': pay, 'opx': opx, 'exp': cos + pay + opx,
                    'profit': rev - cos - pay - opx, 'revm': revm}
        ops[k] = o
        tot = sum(v['profit'] for v in o.values())
        if not CWL and abs(tot - P(k, 'OPERATING_PROFIT')) >= 1:
            raise AssertionError(f"{k}: departamentos {tot:,.0f} vs Operating profit {P(k, 'OPERATING_PROFIT'):,.0f}")
        assert abs(tot - P(k, 'OPERATING_PROFIT')) < 1, (k, tot, P(k, 'OPERATING_PROFIT'))
    M['OPS'] = OPS
    M['ops'] = ops

    # ── overhead ────────────────────────────────────────────────────────
    OH = collections.OrderedDict([
        # La comision de tarjeta va dentro de Administracion (owner 2026-12-17).
        ('Administration', dict(lin=['OH_ADMIN', 'OH_CC_COMMISSIONS'], cos=[], pay_depts=['0180'])),
        ('Sales & Marketing', dict(lin=['OH_SALES_MARKETING'], cos=[], pay_depts=['0190'])),
        ('Maintenance', dict(lin=['OH_MAINTENANCE'], cos=[], pay_depts=['0200'])),
        ('Information Systems', dict(lin=['OH_INFORMATION_SYSTEM'], cos=['COH_INFORMATION_SYSTEM'], pay_depts=['0230'])),
        ('Utilities', dict(lin=['OH_UTILITIES'], cos=[], pay_depts=[])),
        ('Cafeteria', dict(lin=['OH_CAFETERIA'], cos=['COH_CAFETERIA'], pay_depts=['0220'])),
        ('Laundry (internal)', dict(lin=['OH_LAUNDRY'], cos=[], pay_depts=['0161'])),
    ])
    if not CWL:
        usadas = {l for c in OH.values() for l in c['lin']}
        for c in OH.values():
            for l_ in c['lin']:
                if 'C' + l_ in lineas and 'C' + l_ not in c['cos']:
                    c['cos'].append('C' + l_)
        for lc in sorted(lineas):
            if lc.startswith('OH_') and lc not in usadas and (hay(lc) or hay('C' + lc)):
                OH[lineas[lc]] = dict(lin=[lc], cos=['C' + lc] if 'C' + lc in lineas else [], pay_depts=[])
    oh = {}
    for k in (F, B):
        o = collections.OrderedDict()
        for n, c in OH.items():
            pay = G(k, c['lin'], 'PAYROLL')
            opx = G(k, c['lin'], 'OPERATING_EXPENSES')
            cos = G(k, c['cos'], 'COST_OF_SALES')
            alo = G(k, c['lin'], 'ALLOCATIONS')
            o[n] = {'pay': pay, 'opx': opx, 'cos': cos, 'alloc': alo, 'gross': pay + opx + cos,
                    'net': pay + opx + cos + alo}
        oh[k] = o
        tot = sum(v['net'] for v in o.values())
        assert abs(tot - P(k, 'TOTAL_OVERHEAD_EXPENSES')) < 2, (k, tot, P(k, 'TOTAL_OVERHEAD_EXPENSES'))
    M['OH'] = OH
    M['oh'] = oh

    # ── planilla por concepto y por area ────────────────────────────────
    GRUPOS = [('Salaries & wages', ['6000']), ('Overtime & worked holidays', ['6001', '6002', '6003']),
              ('Commissions', ['6010']), ('Employer charges (CCSS, INS)', ['6020', '6022']),
              ('Aguinaldo, vacation & severance', ['6021', '6023', '6024', '6026']),
              ('Benefits (meals, housing, transport, other)', ['6025', '6028', '6029', '6030', '6004', '6027']),
              ('Contract labour', ['6031'])]
    M['GRUPOS'] = GRUPOS
    pc = {}
    for k in (F, B):
        t = collections.defaultdict(lambda: collections.defaultdict(float))
        for r in d[f'planilla_{k}']['lineas']:
            dg = r.get('dept_gl') or ((d.get('deptos') or {}).get(r['dept'], {}).get('padre') or r['dept'])
            t[dg][r['cuenta']] += r['anual']
        pc[k] = t
    glpay = {}
    for k in (F, B):
        t = collections.defaultdict(float)
        for r in d[f'gl_{k}']['cuentas']:
            if r['categoria'] == 'PAYROLL':
                t[r['dept']] += r['anual']
        glpay[k] = t

    def payroll_concepts(k, depts):
        rows = []
        tot_c = 0.0
        for g, cs in GRUPOS:
            v = sum(pc[k][dp].get(c, 0.0) for dp in depts for c in cs)
            rows.append((g, v))
            tot_c += v
        gl_t = sum(glpay[k].get(dp, 0.0) for dp in depts)
        rows.append(('Salary distribution & allocations (net)', gl_t - tot_c))
        return rows, gl_t
    M['payroll_concepts'] = payroll_concepts
    M['glpay'] = glpay

    # ── FTE B27 ─────────────────────────────────────────────────────────
    AREA_FTE = collections.OrderedDict([
        ('Front Desk', ['0111']), ('Reservations', ['0112']), ('Housekeeping', ['0113']), ('Concierge', ['0114']),
        ('Villas', ['0115']), ('Kitchen', ['0122']), ('Restaurant & Bar', ['0123']), ('Spa', ['0132']),
        ('Tours & Activities', ['0150']), ('Transportation', ['0152']), ('Laundry', ['0161']),
        ('General Management', ['0181']), ('Finance', ['0182']), ('Purchasing', ['0183']),
        ('Human Resources', ['0184']), ('Security', ['0186']), ('Sales & Marketing', ['0190']),
        ('Maintenance', ['0200', '0205']), ('Cafeteria', ['0220']), ('Information Systems', ['0230'])])
    fte = collections.defaultdict(lambda: [0.0] * 12)
    pos = collections.defaultdict(list)
    for p in d['posiciones_B27']['posiciones']:
        for i, v in enumerate(p['fte']):
            fte[p['dept']][i] += v
        pos[p['dept']].append(p)
    if not CWL:   # departamentos que el mapa de CWL no nombra
        cub = {dp for ds in AREA_FTE.values() for dp in ds}
        resto = sorted(dp for dp in fte if dp not in cub and any(fte[dp]))
        if resto:
            AREA_FTE['Other departments'] = resto
    M['AREA_FTE'] = AREA_FTE
    M['fte'] = {a: [sum(fte[dp][i] for dp in ds) for i in range(12)] for a, ds in AREA_FTE.items()}
    M['pos'] = pos

    # ── OTB 2027 ────────────────────────────────────────────────────────
    M['otb'] = d.get('pacing')
    return M


def money(x, dec=0):
    if x is None:
        return ''
    s = f"{abs(x):,.{dec}f}"
    return f"(${s})" if x < -0.5 * 10 ** -dec else f"${s}"


def num(x, dec=0):
    s = f"{abs(x):,.{dec}f}"
    return f"({s})" if x < -0.5 * 10 ** -dec else s


def pct(x, dec=1):
    return f"{x * 100:.{dec}f}%"


def var_pct(b, f):
    if abs(f) < 0.5:
        return 'n/a'
    return f"{(b - f) / abs(f) * 100:+.1f}%"
