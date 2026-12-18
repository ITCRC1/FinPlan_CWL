"""
Importador de MÁXIMO DETALLE — GL por cuenta × departamento × mes (Fase detalle).

A diferencia de pl_snapshot_importer (P&L por línea), este lee el archivo "upload"
con detalle de cuenta: col A=clase, col B=departamento (nombre), col C=código de
cuenta (4 díg), col D=nombre de cuenta, y valores mensuales en los 5 bloques
(rotulados en la fila 15, igual que el snapshot).

**Qué clases entran, al 2026-08-14.** Las CINCO financieras: 4xxx ingreso,
5xxx costo, 6xxx planilla, 7xxx opex y 8xxx below-GOP. `consolidate_block()` las
pasa por el mismo motor que los actuals y arma el P&L completo — el below-GOP
(renta, fee, impuesto) sale de las 8xxx reales vía el mapeo, validado al dólar
contra el Dashboard. Por eso «solo el detalle» produce el summary.

⚠️ Este encabezado decía que 4xxx y 8xxx **se ignoraban** «porque el P&L ya los
tiene por el snapshot de línea». Eso dejó de ser cierto cuando el detalle pasó a
ser la única carga, y quedó acá meses diciendo lo contrario de lo que hace el
código. Un comentario viejo miente con la misma cara que uno bueno.

De la clase 9 se leen las tres de siempre (9010/9020/9060) a `stats`, y **el
resto se recoge en `stats_9` pero HOY NADIE LO GUARDA** — ver `filas_clase9()`.

Parser PURO. `parse_gl_detail(bytes)` → bloques con filas {dept_code, account_code,
account_name, months[12]} por clase.
"""
import io
import re
from decimal import Decimal
import openpyxl

from app.importers.verificacion import codigo_de_verificacion as _codigo_de_verificacion

LABEL_COL = 4
DEPT_COL = 2
ACCT_COL = 3
ACCTNAME_COL = 4
FIRST_DATA_COL = 5
BLOCK_WIDTH = 12
VERSION_ROW = 15
MONTH_ROW = 14

_MONTH_NAMES = {
    "january": 1, "enero": 1, "february": 2, "febrero": 2, "march": 3, "marzo": 3,
    "april": 4, "abril": 4, "may": 5, "mayo": 5, "june": 6, "junio": 6,
    "july": 7, "julio": 7, "august": 8, "agosto": 8, "september": 9, "septiembre": 9,
    "october": 10, "octubre": 10, "november": 11, "noviembre": 11, "december": 12, "diciembre": 12,
}
_CLASE_WORDS = {"revenue", "payroll", "opex", "cost", "costs", "operating", "overhead",
                "ingreso", "ingresos", "nomina", "planilla", "gasto", "gastos"}


def _month_idx(v):
    if v is None:
        return None
    if hasattr(v, "month"):
        return v.month
    if isinstance(v, (int, float)):
        iv = int(v)
        return iv if 1 <= iv <= 12 else None
    return _MONTH_NAMES.get(str(v).strip().lower())


# Cuenta 6xxx → columna de concepto en PayrollConceptEntry
CONCEPT_BY_ACCT = {
    "6000": "c6000_sw", "6001": "c6001_overtime", "6002": "c6002_day_off",
    "6003": "c6003_working_holiday", "6004": "c6004_disabilities",
    "6010": "c6010_commissions", "6020": "c6020_ccss", "6021": "c6021_aguinaldo",
    "6022": "c6022_occ_hazard", "6023": "c6023_vacation_prov",
    "6024": "c6024_vacations_taken", "6025": "c6025_cafeteria",
    "6026": "c6026_severance", "6027": "c6027_incentive_bonus",
    "6028": "c6028_housing", "6029": "c6029_transport",
    "6030": "c6030_other", "6031": "c6031_contract_labour",
}

# Cuenta clase 9 (estadística) → campo de ScenarioStat. Rooms disponibles/ocupadas y
# huéspedes se suman por mes; ocupación (occ/avail) y ADR (rev rooms/occ) se derivan.
STAT_BY_ACCT = {"9010": "rooms_available", "9020": "rooms_occupied", "9060": "guests"}


# Departamentos de ALLOCATION (confirmado con el usuario 2026-06-27): su gasto se
# reparte vía el crédito "Distribución" (4xxx negativo) y NO va a los totales operativos.
# - 0220 (Employee Dining/comida): allocation TOTAL → su 5xxx+6xxx+7xxx netea a 0.
# - 0161 (Laundry): SPLIT. La lavandería interna (planilla 6xxx + insumos 7xxx) es
#   allocation (netea a 0). Pero el "Laundry Services" que vende afuera es OPERATIVO:
#   su ingreso (4xxx) y su costo de venta (5xxx) SE QUEDAN. → excluir solo 6,7.
# Mapeo {dept: clases a excluir}. Validado: el profit por categorías = Net del P&L exacto.
ALLOCATION_EXCLUDE = {"0220": {"5", "6", "7"}, "0161": {"6", "7"}}
# Sets derivados por clase (para los reportes).
ALLOC_EXCL_COST = {d for d, cs in ALLOCATION_EXCLUDE.items() if "5" in cs}     # {0220}
ALLOC_EXCL_PAYROLL = {d for d, cs in ALLOCATION_EXCLUDE.items() if "6" in cs}  # {0220, 0161}
ALLOC_EXCL_OPEX = {d for d, cs in ALLOCATION_EXCLUDE.items() if "7" in cs}     # {0220, 0161}


def excluida_del_archivo(dept_code: str, account_code: str,
                         en_overhead: bool = False) -> bool:
    """¿Esta cuenta, en este departamento, la DEJA FUERA el parser?

    Es `ALLOCATION_EXCLUDE` dicho desde el otro lado: no «qué se excluye del
    P&L», sino **«qué no puede venir en el archivo»**. Y esa es la pregunta que
    tiene que hacerse el ESCRITOR antes de poner una fila en cero.

    ⚠️ **El archivo no puede borrar lo que el archivo no puede traer.** Es la
    misma regla que ya protege las contrapartidas de reparto
    (`es_contrapartida_de_allocation`), y se escapaba por este otro agujero.

    Owner, 2026-10-06, subiendo el Forecast de setiembre con la plantilla recién
    bajada: *«API 409 … cambiar OpexEntry.jun: 30.0000 → 0 · 7400 en 0220»*. La
    plantilla **ofrece** el 7400 de Cafetería —está en su propia lista de orden,
    `orden_plantilla.json`— y la trae con su monto; al volver a subirla el parser
    la salta por ALLOCATION_EXCLUDE y el escritor dejaba la fila en cero. Bajar y
    subir sin tocar nada borraba el gasto de Cafetería y Lavandería.

    En un mes abierto eso pasaba **en silencio**: esas clases no entran a los
    totales operativos, así que ningún número cambiaba y el P&L seguía cuadrando
    consigo mismo. Apareció sólo porque en un mes cerrado el candado lo frena.

    ⚠️ **Protege el CHECKBOOK, no el mayor.** La raya va justo ahí, y costó un
    segundo intento encontrarla:

    * `OpexEntry`, `CostEntry`, los conceptos de planilla → **se protegen.** Son
      lo que el owner DIGITA. El archivo no los puede reponer, así que ponerlos
      en cero los borra para siempre.
    * `ActualEntry` (la consolidación del mayor) → **no.** Ahí el parser es la
      autoridad de qué pertenece: por la regla permanente, las clases 5/6/7 de
      0220 y 0161 **no van** en el mayor fuera del Pre-Cierre. Una fila así es
      residuo —de una carga vieja o de una copia—, y dejarla viva le sumaba
      US$62.315 de overhead al Forecast de setiembre 2026 (owner, 2026-10-06:
      la verificación lo frenó, bien frenado). Limpiarla es el trabajo.

    `en_overhead` (el espejo del Pre-Cierre) no excluye nada, así que ahí no hay
    nada que proteger: el archivo sí las trae y manda el archivo.
    """
    if en_overhead:
        return False
    clase = str(account_code or "")[:1]
    return clase in ALLOCATION_EXCLUDE.get(str(dept_code or ""), set())


def allocation_en_overhead(sc) -> bool:
    """¿Este escenario ENSEÑA el gasto de allocation como overhead en vez de esconderlo?

    Solo el espejo del PRE-CIERRE (`es_precierre`). Owner, 2026-09-10: «los
    allocations en overhead […] esta regla es solo para este tab».

    Mientras la 4999 no está posteada el gasto de 0220/0161 no se reparte, y la
    regla permanente lo deja FUERA del P&L: en agosto 2026 son $40,700.78
    ($36,378.28 de Cafetería + $4,322.50 de Lavandería) que no aparecen en
    ninguna línea. En el P&L de verdad eso es correcto —netea a 0 cuando se
    reparte—, pero la pantalla de REVISIÓN existe para que no se escape plata:
    ahí el gasto tiene que verse.

    No hace falta línea nueva: el mapeo ya manda las clases 5/6/7 de esos deptos
    a COH_CAFETERIA/OH_CAFETERIA y COS_LAUNDRY/OH_LAUNDRY, y la 4999 cae en LA
    MISMA línea. El día que posteen la distribución, la línea netea a cero sola
    y no hay nada que deshacer ni ninguna regla que volver a cambiar.

    El Actual/Budget/Forecast no se tocan: ahí sigue mandando ALLOCATION_EXCLUDE.
    """
    return bool(getattr(sc, "es_precierre", False))


def _acct_code(v) -> str | None:
    """Normaliza el código de cuenta venga como número (6020) o texto ('6000')."""
    if isinstance(v, (int, float)):
        s = str(int(v))
    elif isinstance(v, str):
        s = v.strip()
    else:
        return None
    return s if re.fullmatch(r"\d{4}", s) else None


#: Un codigo de departamento al PRINCIPIO de la celda: «0165 · Gift Shop».
#: Tres o cuatro digitos, porque el Club (260), el Area Recreativa (270) y
#: Miscelaneos (280) son de tres.
_CODIGO_AL_INICIO = re.compile(r"^\s*(\d{3,4})\s*(?:[·\-–—:|]|\s|$)")



#: Las palabras clave que adivinan el departamento, en ORDEN: gana la
#: PRIMERA que pegue, asi que lo especifico va antes que lo generico.
#: «Restaurante A&B» tiene que dar 0123, no 0120.
#:
#: ⚠️ Vive a nivel de MODULO porque `app/departamentos.py` la lee para
#: saber cuales departamentos son de tres digitos, y eso corre dentro de un
#: `flush` donde no se puede consultar la base.
_POR_PALABRA: list[tuple[str, str]] = [
    ("habitaci", "0110"),
    # Outlets de A&B. Los dos departamentos ya existen y cuelgan del 0120,
    # así que la plata cae en A&B igual que hoy — lo que se gana es que el
    # detalle por outlet NO se pierde. Hasta ahora un GL que dijera
    # «Restaurante» caía en «sin departamento» y se omitía (la Vista previa
    # lo avisa, pero omitido igual).
    #
    # Bar y Room Service NO están acá a propósito: todavía no existen como
    # departamento. Apuntar una palabra clave a un código inexistente sería
    # peor que omitir. Entran cuando se diseñe B2 — y ojo con «bar» como
    # subcadena, que pega en cualquier palabra que la contenga.
    ("restaurante", "0123"), ("restaurant", "0123"),
    ("cocina", "0122"), ("kitchen", "0122"),
    ("a&b", "0120"), ("alimentos", "0120"),
    # ⚠️ El Gift Shop es el 0165 y la Tienda el 0151: son dos locales
    # separados desde el 2026-08-13, con linea propia cada uno. Este
    # importador mandaba «gift» al 0151 y el del resumen al 0165.
    ("spa", "0140"), ("tours", "0150"), ("gift", "0165"), ("tienda", "0151"),
    ("transport", "0152"), ("innocean", "0155"), ("crowther", "0156"),
    ("crowler", "0156"), ("lavander", "0161"), ("administ", "0180"),
    ("ventas", "0190"), ("mercadeo", "0190"), ("marketing", "0190"),
    ("mantenim", "0200"), ("maintenance", "0200"), ("claro", "0205"),
    ("utility", "0210"), ("utilit", "0210"), ("cafeter", "0220"),
    # Employee Benefits es el 0181, no la Cafeteria. Ademas el 0220 se
    # descarta entero en el camino legacy: el gasto desaparecia.
    ("beneficios", "0181"),
    ("property", "0250"), ("propiedad", "0250"),  # Property/below-GOP (8xxx)
    ("miscel", "280"), ("sostenib", "280"),   # Miscelaneos (ingresos 48xx + Sustainability)
    ("madresal", "260"),     # Club Madresal (operativo)
    ("recreativa", "270"),   # Área Recreativa (operativo)
]

def dept_code_from_name(name: str) -> str | None:
    """Departamento del archivo → código oficial.

    **Primero busca el CÓDIGO al inicio de la celda.** La plantilla que genera la
    app escribe «0165 · Gift Shop», así que un archivo bajado y vuelto a subir
    resuelve EXACTO, sin adivinar.

    Eso importa por dos motivos. Uno: adivinar por palabra clave es fragil —
    «Restaurante A&B» tiene que dar 0123 y no 0120, y eso depende del orden de
    una tabla. Dos, y peor: un departamento SIN nombre en el catálogo —el 0240,
    por ejemplo— no tiene ninguna palabra que adivinar, así que al volver a subir
    la fila se quedaba sin departamento y se perdía. El código siempre está.

    Si no hay código al inicio, cae al fuzzy de siempre para los archivos que
    escribe el owner a mano.
    """
    m = _CODIGO_AL_INICIO.match(str(name or ""))
    if m:
        return m.group(1)
    n = (name or "").lower()
    # ORDEN IMPORTANTE: gana la PRIMERA que pegue, así que lo específico va
    # antes que lo genérico. «Restaurante A&B» tiene que dar 0123, no 0120.
    table = _POR_PALABRA
    for kw, code in table:
        if kw in n:
            return code
    if re.search(r"\bti\b", n) or "tecnolog" in n:   # Departamento de TI
        return "0230"
    return None


def _num(v) -> Decimal | None:
    if v is None or isinstance(v, str):
        return None
    try:
        return Decimal(str(v))
    except Exception:
        return None


def _parse_version(label: str) -> tuple[str | None, int | None]:
    up = label.upper()
    typ = ("ACTUAL" if "ACTUAL" in up else "FORECAST" if "FORECAST" in up
           else "BUDGET" if "BUDGET" in up else None)
    ym = re.search(r"(20\d{2})", up)
    return typ, (int(ym.group(1)) if ym else None)


def parse_gl_detail(data: bytes, en_overhead: bool = False) -> list[dict]:
    """Returns [{label, type, year, opex:[...], costs:[...], unmapped:set, skipped:{...}}].

    Cada fila de opex/costs: {dept_code, dept_name, account_code, account_name,
    months: {1..12: float}} (solo meses con valor).

    `en_overhead=True` NO aplica ALLOCATION_EXCLUDE: el gasto de los deptos de
    allocation entra y cae en su propia línea de overhead. Es el modo del
    Pre-Cierre y de nadie más — ver `allocation_en_overhead`."""
    wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    ws = _pick_gl_sheet(wb)
    # max_col evita materializar miles de columnas fantasma (dimensión inflada).
    rows = list(ws.iter_rows(values_only=True, max_col=300))
    ncols = max((len(r) for r in rows), default=0)

    def cell(r0, c1):
        c = c1 - 1
        return rows[r0][c] if 0 <= r0 < len(rows) and 0 <= c < len(rows[r0]) else None

    # 1) primera columna de datos = la 1ª con MES en fila 14 y rótulo en fila 15
    first_col = None
    for c in range(1, ncols + 1):
        if _month_idx(cell(MONTH_ROW - 1, c)) is not None and str(cell(VERSION_ROW - 1, c) or "").strip():
            first_col = c
            break
    if first_col is None:
        first_col = FIRST_DATA_COL

    # 2) detectar columnas de meta (cuenta/depto/nombre) por CONTENIDO
    acct_col, dept_col, name_col = _detect_gl_columns(cell, len(rows), first_col)
    outlet_col = _detect_outlet_col(cell, first_col)

    # 3) bloques por (rótulo fila 15 + mes fila 14)
    blocks = []
    cur = None
    for c in range(first_col, ncols + 1):
        lbl = cell(VERSION_ROW - 1, c)
        mi = _month_idx(cell(MONTH_ROW - 1, c))
        if not lbl or not str(lbl).strip() or mi is None:
            continue
        s = str(lbl).strip()
        if cur is None or cur["label"] != s:
            typ, year = _parse_version(s)
            cur = {"label": s, "type": typ, "year": year, "colmap": {},
                   "revenue": [], "opex": [], "costs": [], "payroll": [], "belowgop": [],
                   "stats": {}, "unmapped": set(),
                   # Filas que TRAEN MONTO y no traen numero de cuenta. Ver el
                   # comentario del descarte, mas abajo: esto no es estadistica,
                   # es plata que no tiene a donde ir.
                   "sin_cuenta": [],
                   # TODAS las filas de clase 9 con monto, conocidas o no. Antes
                   # las desconocidas se tiraban calladas; ahora se recogen y
                   # quien llama decide.
                   "stats_9": [],
                   # Las contrapartidas de reparto QUE TRAE EL ARCHIVO.
                   #
                   # ⚠️ No suman en ningun total: fuera del Pre-Cierre se
                   # saltan, como siempre. Se anotan porque su PRESENCIA es un
                   # dato: significa que el mayor ya postea el reparto de ese
                   # departamento, y entonces la contrapartida vieja —la que
                   # alguien cargo a mano cuando el archivo no las traia— no
                   # puede sobrevivir encima, o el credito queda dos veces.
                   #
                   # Owner, 2026-09-15, cerrando agosto: la verificacion
                   # bloqueo por US$16.974,00, que es exactamente el reparto
                   # del mes contado dos veces.
                   "contrapartidas": [],
                   # El bloque de VERIFICACION de arriba: {codigo: {mes: monto}}.
                   # Es un CONTROL, no un origen — no suma en ningun total y
                   # nadie lo escribe en la base. Ver `app/importers/verificacion.py`.
                   "verificacion": {},
                   "skipped": {"payroll_noconcept": 0, "nodept": 0}}
            blocks.append(cur)
        cur["colmap"].setdefault(mi, c)

    meta_cols = list(range(1, max(first_col, 2)))
    for r0 in range(len(rows)):
        code = _acct_code(cell(r0, acct_col))
        # ── El bloque de VERIFICACION, arriba del encabezado ─────────────────
        #
        # Owner (2026-08-16): «que el upload tenga la verificacion arriba versus
        # el detalle abajo». Son los totales de control —ingresos, GOP, EBITDA,
        # utilidad neta y el desglose por bucket— contra los que se compara lo
        # que consolide el detalle de abajo.
        #
        # Se leen SOLO arriba del encabezado y SOLO si la fila no trae un codigo
        # de cuenta de cuatro digitos. Las dos condiciones son de seguridad:
        #
        #  · Arriba: un subtotal escrito DENTRO del detalle («TOTAL INGRESOS»)
        #    sigue siendo plata sin cuenta y se sigue rechazando. Si se aceptara
        #    en cualquier lado, una fila de subtotal se convertiria en un control
        #    y su monto dejaria de reclamarse: el agujero de los $40.613 otra vez.
        #  · Sin cuenta: una fila de cuenta nunca puede volverse un control.
        #
        # El monto NO entra a ninguna lista de plata. Se guarda aparte y quien
        # importa lo usa para comparar; nada lo escribe.
        if not code and r0 < VERSION_ROW - 1:
            ctrl = None
            for c in meta_cols:
                ctrl = _codigo_de_verificacion(cell(r0, c))
                if ctrl:
                    break
            if ctrl:
                for blk in blocks:
                    for m, cc in blk["colmap"].items():
                        v = _num(cell(r0, cc))
                        if v is not None:
                            blk["verificacion"].setdefault(ctrl, {})[m] = float(v)
                continue
        if not code:
            # Una fila sin codigo de cuatro digitos suele ser un encabezado, un
            # subtotal o una linea en blanco: saltarla esta bien.
            #
            # **Pero si TRAE MONTO es otra cosa.** Es plata que no tiene a donde
            # ir, y descartarla callado es como se perdieron los $40,613.30 del
            # gasto de Habitaciones en el Actual 2024 (owner, 2026-08-14): dos
            # renglones sin cuenta, en noviembre y diciembre, que el importador
            # se trago sin decir nada. El P&L siguio cuadrando consigo mismo y el
            # descuadre solo aparecio meses despues, comparando contra el
            # auxiliar a ojo.
            #
            # Se registran por bloque —cada version del archivo tiene sus propias
            # columnas de mes— y quien llama decide: hoy, el importador se NIEGA.
            dept_sc = str(cell(r0, dept_col) or "").strip()
            nombre_sc = str(cell(r0, name_col) or "").strip()
            for blk in blocks:
                montos = {}
                for m, c in blk["colmap"].items():
                    v = _num(cell(r0, c))
                    if v is not None and v != 0:
                        montos[m] = float(v)
                if montos:
                    blk["sin_cuenta"].append({
                        "fila": r0 + 1,
                        "departamento": dept_sc,
                        "descripcion": nombre_sc,
                        "meses": montos,
                        "total": sum(montos.values()),
                    })
            continue
        cls = code[0]
        dept_name = cell(r0, dept_col)
        acct_name = str(cell(r0, name_col) or "").strip()
        # clean "X CostCostos Y" style noise
        acct_name = re.sub(r"Costos.*$", "", acct_name).strip() or acct_name

        # Cuenta 4xxx de "Distribución" = allocation interna para dejar el depto en
        # cero; NO es ingreso → fuera del revenue (confirmado con el usuario 2026-06-27).
        #
        # ⚠️ En Pre-Cierre (`en_overhead`) NO se salta: se enruta a GASTO.
        #
        # El modo Pre-Cierre deja entrar el gasto de 0220/0161 para que se vea en
        # su línea de overhead. Si además se tira el crédito, la línea queda coja:
        # el gasto bruto se ve una vez en overhead y otra vez repartido (6025,
        # 7310, 7685) dentro de cada departamento. En agosto 2026 eso infló el
        # gasto en US$27.414,69 y hundió la utilidad neta en lo mismo.
        #
        # Se enruta a `opex` y no a `revenue` a propósito: el monto es un crédito
        # (negativo) y su regla de mapeo apunta a OH_CAFETERIA / OH_LAUNDRY, que
        # son líneas de GASTO. Metido en revenue sería un ingreso negativo — el
        # total cuadraría igual y estaría en la sección equivocada.
        #
        # Fuera del Pre-Cierre nada cambia: ALLOCATION_EXCLUDE saca el gasto y
        # este `continue` saca el crédito, que es el par que siempre funcionó.
        reparto_a_overhead = es_contrapartida_de_allocation(code, acct_name)

        for blk in blocks:
            # Clase 9 = estadísticas. Las tres de siempre (9010/9020/9060)
            # alimentan ScenarioStat, sin depto; ocupación y ADR se derivan al
            # consolidar.
            #
            # ⚠️ Todas las demás se recogen APARTE, en `stats_9`, en vez de
            # tirarse. Hasta 2026-08-14 este bloque hacía `continue` sin más:
            # una cuenta clase 9 que no fuera una de esas tres se descartaba en
            # silencio absoluto —no entraba a `unmapped`, no entraba a
            # `sin_cuenta`, no salía en la vista previa— y el catálogo tiene
            # miles de ellas. Es el espejo del bug de los $40,613: allá la fila
            # no traía cuenta y hoy truena; acá traía cuenta y aun así se perdía.
            #
            # Acá solo se RECOGEN. Quién es conocida y quién no lo decide la capa
            # que tiene la base delante, contra `stat_accounts`.
            if cls == "9":
                smonths = {}
                for m, c in blk["colmap"].items():
                    v = _num(cell(r0, c))
                    if v is not None:
                        smonths[m] = float(v)
                if not smonths:
                    continue
                field = STAT_BY_ACCT.get(code)
                if field:
                    blk["stats"].setdefault(field, {}).update(smonths)
                blk["stats_9"].append({
                    "fila": r0 + 1,
                    "account_code": code,
                    "descripcion": acct_name,
                    "departamento": str(dept_name or "").strip(),
                    "dept_code": dept_code_from_name(str(dept_name or "")) or "",
                    "meses": smonths,
                    "legado": field or "",
                })
                continue
            if cls not in ("4", "5", "6", "7", "8"):
                continue
            dcode = dept_code_from_name(str(dept_name or ""))
            if not dcode and cls == "8":
                # El below-GOP sin departamento va al 0250, que es donde viven
                # sus reglas. El 0240 NO EXISTE en el catalogo ni tiene una sola
                # regla: todo lo suyo resolvia por descarte y funcionaba de
                # casualidad, porque el 0250 es el unico depto con cuentas 8xxx.
                dcode = "0250"
            if not dcode:
                blk["unmapped"].add(str(dept_name)); blk["skipped"]["nodept"] += 1
                continue
            # Deptos de allocation: se excluyen las clases que se reparten (ver
            # ALLOCATION_EXCLUDE). 0220 = todo (5,6,7); 0161 = solo planilla+insumos
            # (6,7), conservando su Laundry Services operativo (ingreso 4xxx + costo 5xxx).
            # La única excepción es `en_overhead` (Pre-Cierre): ahí no se excluye
            # nada y el gasto se ve en su línea de overhead.
            if not en_overhead and cls in ALLOCATION_EXCLUDE.get(dcode, set()):
                blk["skipped"]["allocation"] = blk["skipped"].get("allocation", 0) + 1
                # Se anota lo que se excluye: con la contrapartida del mismo mes
                # da el residuo cambiario del reparto (`repartir_residuo_de_reparto`).
                acc = blk.setdefault("reparto_excluido", {}).setdefault(dcode, {})
                for m, c in blk["colmap"].items():
                    v = _num(cell(r0, c))
                    if v:
                        acc[m] = acc.get(m, 0.0) + float(v)
                continue
            months = {}
            for m, c in blk["colmap"].items():
                v = _num(cell(r0, c))
                if v is not None and v != 0:
                    months[m] = float(v)
            if not months:
                continue
            # La contrapartida de reparto, fuera del Pre-Cierre: se ANOTA y se
            # salta. Anotarla es lo que permite que la vieja ceda el lugar; ver
            # `contrapartidas` arriba y `contrapartidas_del_archivo`.
            if reparto_a_overhead and not en_overhead:
                blk["contrapartidas"].append({
                    "dept_code": dcode, "account_code": code,
                    "account_name": acct_name, "months": months})
                continue
            if cls == "6":
                concept = CONCEPT_BY_ACCT.get(code)
                if not concept:
                    blk["skipped"]["payroll_noconcept"] += 1; continue
                blk["payroll"].append({"dept_code": dcode, "dept_name": str(dept_name),
                                       "concept": concept, "months": months,
                                       "fila": r0 + 1})
                continue
            # Outlet: el punto de venta dentro del departamento. Solo A&B lo
            # trae; en el resto viene vacío. Se guarda tal cual lo rotula el GL.
            outlet = ""
            if outlet_col:
                outlet = str(cell(r0, outlet_col) or "").strip()
            row = {"dept_code": dcode, "dept_name": str(dept_name),
                   "account_code": code, "account_name": acct_name,
                   "outlet": outlet, "months": months,
                   # La fila del Excel del owner. Se guarda para devolverle la
                   # plantilla EN SU ORDEN: la base no tiene otra forma de saber
                   # como venia ordenado el archivo, y reordenar por criterio
                   # propio le obliga a cruzar dos listas cada vez que compara.
                   "fila": r0 + 1}
            target_list = ("opex" if reparto_a_overhead else
                           {"4": "revenue", "5": "costs", "7": "opex", "8": "belowgop"}[cls])
            blk[target_list].append(row)

    for blk in blocks:
        if not en_overhead:
            repartir_residuo_de_reparto(blk)
        blk.pop("colmap", None)
        blk.pop("reparto_excluido", None)
        blk["unmapped"] = sorted(blk["unmapped"])
    return blocks


#: La cuenta con que cada departamento de reparto le cobra a los demás: el
#: débito del asiento de distribución en el departamento que recibe. Son las de
#: `allocation_calculator` (CAFETERIA_ACCOUNT y la de lencería).
CUENTA_RECEPTORA = {"0220": "6025", "0161": "7310"}

#: Hasta qué fracción del crédito se considera residuo cambiario. Noviembre
#: 2026: 0,65 % en Lavandería y 0,40 % en Cafetería. Un residuo mayor no es
#: tipo de cambio sino un reparto incompleto, y se deja para que lo vea la
#: verificación en vez de esconderlo.
TOPE_RESIDUO_REPARTO = 0.05


def repartir_residuo_de_reparto(blk: dict) -> None:
    """Reparte, sobre los departamentos que recibieron el reparto, lo que no neteó.

    Owner, 2026-12-18: *«la contabilidad está bien, lo que está mal es FinPlan»*.
    Integrity reparte en colones y en colones Cafetería y Lavandería quedan en
    cero. En dólares no: el gasto se postea en el mes al tipo de cambio de cada
    día y el reparto al del último (nov-2026: 5420 a ~449,96 y la 4999 a 447,41),
    así que el crédito sale un poco mayor — US$119,21 en noviembre.

    La carga saca esos dos departamentos completos (`ALLOCATION_EXCLUDE`) junto
    con su crédito, suponiendo que netean. El residuo se perdía y el Actual
    quedaba lejos del P&L de contabilidad justo por esa cifra. Se suma acá a la
    cuenta receptora (6025 / 7310) de cada departamento que recibió, en la
    proporción del reparto: el crédito de distribución nunca aparece solo
    (regla del owner), queda dentro del gasto de quien lo recibió.
    """
    excl = blk.get("reparto_excluido") or {}
    blk.setdefault("residuo_reparto", [])
    for dept, cuenta in CUENTA_RECEPTORA.items():
        cred: dict = {}
        for c in blk.get("contrapartidas", []):
            if c["dept_code"] == dept:
                for m, v in c["months"].items():
                    cred[m] = cred.get(m, 0.0) + float(v)
        concepto = CONCEPT_BY_ACCT.get(cuenta)
        receptoras = ([f for f in blk.get("payroll", []) if f.get("concept") == concepto]
                      if cuenta.startswith("6") else
                      [f for f in blk.get("opex", []) if f.get("account_code") == cuenta])
        receptoras = [f for f in receptoras if f["dept_code"] not in ALLOCATION_EXCLUDE]
        for m, cr in cred.items():
            residuo = round(excl.get(dept, {}).get(m, 0.0) + cr, 2)
            if abs(residuo) < 0.01 or abs(residuo) > TOPE_RESIDUO_REPARTO * abs(cr):
                continue
            filas = [f for f in receptoras if f["months"].get(m)]
            base = sum(f["months"][m] for f in filas)
            if not filas or abs(base) < 0.01:
                continue
            puesto = 0.0
            for f in filas:
                parte = round(residuo * f["months"][m] / base, 2)
                f["months"][m] += parte
                puesto += parte
            # El centavo del redondeo, a la receptora más grande.
            grande = max(filas, key=lambda f: abs(f["months"][m]))
            grande["months"][m] += round(residuo - puesto, 2)
            blk["residuo_reparto"].append({"dept_code": dept, "mes": m, "cuenta": cuenta,
                                           "residuo": residuo, "receptoras": len(filas)})


def es_contrapartida_de_allocation(account_code, account_name) -> bool:
    """El credito del asiento con que Cafeteria y Lavanderia reparten su costo.

    Son clase 4 pero NO son ingreso: contarlas como tal duplicaria el reparto.
    Por eso el parser las salta.

    ⚠️ **Esta funcion es la unica definicion de la regla.** La importacion la usa
    ademas para NO borrarlas al reemplazar (`scenarios_api`): como el archivo
    nunca las trae, un reemplazo completo se las llevaba — bajar la plantilla,
    corregir una celda y volver a subir borraba $196 mil de allocations, y el P&L
    seguia cuadrando consigo mismo. Si esta regla y la del borrado se separan,
    vuelve el mismo agujero.
    """
    # «distribu» y no «distribuci»: la misma cuenta esta rotulada en los dos
    # idiomas — «Distribuciòn» (4900/4901) y «Expense Distribution» (4999)—, y
    # con la regla en español la inglesa se colaba bajo INGRESO, aparentando ser
    # un ingreso mas. Owner (2026-08-14): «hay 2 cuentas, debe haber una».
    #
    # Se verifico contra el catalogo: ninguna cuenta de ingreso REAL lleva
    # «distribu» en el nombre, asi que ensanchar la regla no se lleva plata por
    # delante — que es el error que seria peor que el original.
    return (str(account_code or "").startswith("4")
            and "distribu" in str(account_name or "").lower())


TOLERANCIA_BLOQUE = Decimal("0.05")


def _mes_de(fila, m: int):
    """El monto del mes `m` de una fila del mayor, sea `ActualEntry` o dict."""
    if hasattr(fila, "get_month"):
        return fila.get_month(m)
    return fila.get(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug",
                     "sep", "oct", "nov", "dec")[m - 1])


def _campo(fila, nombre: str):
    return getattr(fila, nombre, None) if not isinstance(fila, dict) else fila.get(nombre)


def bloques_de_allocation_que_sobreviven(filas, tocados, trae_contrapartida=None,
                                         en_overhead: bool = False) -> set[tuple[str, int]]:
    """`{(departamento, mes)}` donde el detalle de Cafeteria/Lavanderia SOBREVIVE a la carga.

    El detalle de un departamento de reparto —las clases que el archivo no puede
    traer (`excluida_del_archivo`) mas su contrapartida «Distribucion»— es UN
    bloque: o se queda entero o se va entero. Nunca la mitad.

    ## Lo que paso

    Owner, 2026-12-08: el reporte de Cafeteria del Forecast 2026 decia $98.314 y
    eran $181.861. Enero a octubre salen del ACTUAL, y el ACTUAL solo tenia el
    detalle de 0220 de enero a mayo. Se cargo junio-octubre a mano (costo,
    planilla, opex y salida, neto 0 cada mes) — y ahi quedo expuesto: al volver
    a subir uno de esos meses, el escritor ponia en cero el costo (el archivo no
    lo trae) y RESPETABA la salida (`es_contrapartida_de_allocation`). Media
    contrapartida sin su costo es un credito suelto en el overhead: el GOP sube
    en silencio por el reparto entero del mes, y el P&L sigue cuadrando consigo
    mismo.

    ## La regla

    El detalle de (depto, mes) sobrevive si:
      * hay detalle con monto en ese mes,
      * su contrapartida tambien sobrevive (el archivo no trae una para ese
        depto y ese mes — ver `contrapartidas_del_archivo`), y
      * el bloque cuadra: detalle + contrapartida = 0 (± 5 centavos).

    Si no cuadra, es residuo de una carga vieja —el caso de los US$62.315 de
    overhead del Forecast de setiembre (ver `excluida_del_archivo`)— y se limpia
    como siempre. En el Pre-Cierre (`en_overhead`) el archivo SI trae esas
    clases, asi que manda el archivo y no se protege nada.
    """
    if en_overhead:
        return set()
    trae = trae_contrapartida or {}
    tocados = set(tocados or [])
    detalle: dict[tuple[str, int], Decimal] = {}
    contra: dict[tuple[str, int], Decimal] = {}
    for f in filas:
        dept = str(_campo(f, "dept_code") or "")
        if dept not in ALLOCATION_EXCLUDE:
            continue
        cuenta = _campo(f, "account_code")
        es_detalle = excluida_del_archivo(dept, cuenta)
        es_contra = es_contrapartida_de_allocation(cuenta, _campo(f, "account_name"))
        if not (es_detalle or es_contra):
            continue
        for m in range(1, 13):
            v = Decimal(str(_mes_de(f, m) or 0))
            if not v:
                continue
            destino = detalle if es_detalle else contra
            destino[(dept, m)] = destino.get((dept, m), Decimal("0")) + v
    return {k for k, v in detalle.items()
            if not (k[1] in trae.get(k[0], set()) and k[1] in tocados)
            and abs(v + contra.get(k, Decimal("0"))) <= TOLERANCIA_BLOQUE}


def contrapartidas_del_archivo(blk: dict) -> dict[str, set[int]]:
    """`{departamento: {meses}}` donde el ARCHIVO ya trae su contrapartida.

    Es la senal de que el mayor empezo a postear el reparto de ese
    departamento. Mientras no la traia, FinPlan sostenia la contrapartida a
    mano y por eso sobrevive a cada carga (`_filas_que_sobreviven`). Cuando el
    archivo la trae, sostener tambien la vieja cuenta el credito DOS VECES.

    Agosto 2026 fue el primer mes: la verificacion de cierre bloqueo por
    US$16.974,00 — el reparto del mes, exacto, duplicado.

    En modo Pre-Cierre la lista viene vacia a proposito: ahi la contrapartida
    no se salta, entra como gasto y netea sola. Devolver algo haria que el
    espejo tambien borrara la vieja, y el espejo no escribe el Actual.
    """
    fuera: dict[str, set[int]] = {}
    for r in blk.get("contrapartidas") or []:
        if not r.get("dept_code"):
            continue
        fuera.setdefault(r["dept_code"], set()).update(int(m) for m in r["months"])
    return fuera


def filas_sin_cuenta(blocks: list[dict]) -> list[dict]:
    """Todas las filas con monto y sin numero de cuenta, de todos los bloques.

    Se devuelve plano y con el rotulo del bloque, porque el que las tiene que
    corregir abre el Excel una sola vez: separarlas por version lo obligaria a
    cruzar dos listas.
    """
    fuera = []
    for blk in blocks:
        for f in blk.get("sin_cuenta", []):
            fuera.append({**f, "version": blk.get("label", "")})
    return fuera


def filas_clase9(blocks: list[dict]) -> list[dict]:
    """Todas las filas de clase 9 con monto, de todos los bloques.

    Incluye las tres de siempre (llevan `legado` lleno) y las que no. Quien
    llama compara contra `stat_accounts` para saber cuáles reconoce: acá no hay
    base de datos.

    ⚠️ **HOY NADIE LLAMA A ESTA FUNCIÓN.** El parser recoge las clase 9 del
    archivo y el endpoint de importación no las lee, así que se pierden al
    terminar el request. En la práctica: si alguien llena las estadísticas en el
    archivo del GL, **la importación dice que salió bien y las estadísticas
    quedan vacías**. Antes se descartaban en el parser; ahora se descartan una
    capa más adelante. El arreglo quedó a medias.

    La otra puerta —Master Data → Estadísticas, con su propia plantilla— sí las
    guarda. Antes de cablear esta, hay que decidir si se quieren DOS puertas para
    el mismo dato: dos caminos que escriben lo mismo terminan discrepando.
    """
    fuera = []
    for blk in blocks:
        for f in blk.get("stats_9", []):
            fuera.append({**f, "version": blk.get("label", "")})
    return fuera


#: La cuenta de la que sale el ADR. Es la renta de habitacion y nada mas: la
#: 4001 (Cancellations) y la 4002 (No Show) NO ocupan habitacion, asi que su
#: ingreso no puede estar en el numerador de una tarifa por noche ocupada.
CUENTA_ADR = "4000"

#: Rango en que un ADR en DOLARES es creible para esta propiedad.
#:
#: ⚠️ **El techo es DELIBERADAMENTE alto y todavia no esta medido.** Las otras
#: propiedades usan 2.000 porque su ADR real anda entre 274 y 400; aca no se
#: pudo medir —la base local esta vacia y a produccion no se entra sin acuerdo—
#: y el tarifario de referencia llega a 8.000. Un techo apretado le rechazaria
#: al owner una subida legitima con un 409, que es peor que no tener la guarda.
#:
#: **Y detecta igual lo que tiene que detectar**: un archivo en colones infla
#: por ~500, asi que hasta un ADR de 2.000 daria 1.000.000 y se cae del rango
#: por dos ordenes de magnitud. La guarda esta para atrapar un error de ESCALA,
#: no para opinar sobre la tarifa.
#:
#: Cuando se pueda medir el ADR real de esta propiedad, bajarlo.
ADR_USD_MIN = Decimal("50")
ADR_USD_MAX = Decimal("20000")


def aviso_de_moneda(stats: dict[int, dict]) -> str | None:
    """¿El archivo parece venir en COLONES en vez de dolares?

    **Por que existe.** La contabilidad de la propiedad se lleva en QuickBooks y
    en colones; la app reporta en dolares. Pero el importador del mayor **no
    convierte nada ni tiene columna de moneda**: `actual_entries` es `jan..dec` y
    punto. Un archivo exportado en colones entra 1:1, multiplica todo por el tipo
    de cambio (~500), y **no falla nada**: el P&L cierra consigo mismo porque
    todo esta inflado igual, la verificacion de arriba contra abajo tambien
    cuadra —los dos lados salen del mismo archivo—, y nadie se entera.

    A diferencia del resto del sistema, aca no hay un total contra el cual
    cuadrar. Lo unico que delata la escala es el **ADR**, que tiene un rango
    conocido: en colones daria ~200.000 en vez de ~400.

    Devuelve el aviso, o `None` si no hay nada que decir. Funcion PURA.
    """
    medidos = [(m, d["adr"]) for m, d in sorted(stats.items()) if d.get("adr")]
    if not medidos:
        return None
    fuera = [(m, a) for m, a in medidos if not (ADR_USD_MIN <= a <= ADR_USD_MAX)]
    if not fuera:
        return None

    detalle = ", ".join(f"mes {m}: {a:,.2f}" for m, a in fuera[:6])
    if all(a > ADR_USD_MAX for _, a in fuera):
        causa = ("Da como si el archivo estuviera en COLONES: al tipo de cambio "
                 "esos valores equivalen a una tarifa normal en dolares.")
    else:
        causa = ("Puede ser el ingreso de habitaciones o las noches ocupadas lo "
                 "que esta mal en el archivo.")
    return (f"El ADR que sale del archivo no es creible en dolares "
            f"({len(fuera)} de {len(medidos)} meses fuera de "
            f"{ADR_USD_MIN:,.0f}-{ADR_USD_MAX:,.0f}): {detalle}. {causa}")


def consolidate_block(blk: dict, mappings: list[dict], report_lines: list[dict],
                      filas_extra: dict[int, list[dict]] | None = None) -> dict:
    """Consolida un bloque del GL (cuentas 4-8 + planilla) al P&L por línea usando
    el MISMO motor que los actuals (`calculate_pl_from_mapping`), mes a mes, y deriva
    las estadísticas. Función PURA (sin DB) → reutilizable en import y en dry-run.

    Devuelve {'lines': {mes: {line_code: Decimal}}, 'stats': {mes: {campo: Decimal}}}.
    Así "solo el detalle" produce el summary: el below-GOP (renta, fee, impuesto) sale
    de las cuentas 8xxx reales vía el mapeo, tal como se validó contra el Dashboard.

    ⚠️ `filas_extra` — {mes: [{account_code, dept_code, amount}]} — son las filas
    que el archivo NO trae y el reporte SÍ cuenta: las contrapartidas de los
    repartos (`4900`/`4901`/`4999`, «Distribución») las escribe el MOTOR y
    sobreviven al reemplazo justamente porque el archivo no puede traerlas.

    Sin ellas, consolidar «solo lo que subiste» da un número que el reporte
    nunca va a dar, y la verificación fallaría sin que haya un solo error: en
    Rooms del Budget Working 2027 son −92.176,74 y en las dos contrapartidas de
    Lavandería y Cafetería −196.326,17. Medir donde se digita, y no donde
    escribe el motor, ya costó eso dos veces.
    """
    from app.engine import pl_engine

    per_month: dict[int, list[dict]] = {}
    def add(month, code, dcode, amt):
        per_month.setdefault(month, []).append(
            {"account_code": code, "dept_code": dcode, "amount": Decimal(str(amt))})
    for key in ("revenue", "costs", "opex", "belowgop"):
        for r in blk.get(key, []):
            for m, v in r["months"].items():
                add(m, r["account_code"], r["dept_code"], v)
    for r in blk.get("payroll", []):
        acct = pl_engine.payroll_account_for_column(r["concept"])
        if not acct:
            continue
        for m, v in r["months"].items():
            add(m, acct, r["dept_code"], v)
    for m, filas in (filas_extra or {}).items():
        for f in filas:
            add(m, f["account_code"], f["dept_code"], f["amount"])

    lines: dict[int, dict] = {}
    for m, arows in per_month.items():
        res = pl_engine.calculate_pl_from_mapping(arows, mappings, report_lines)
        lines[m] = {L.line_code: L.amount_usd for L in res}

    # Estadísticas: disponibles/ocupadas/huéspedes directos; ocupación y ADR derivados.
    st = blk.get("stats", {})
    stat_months = set()
    for f in ("rooms_available", "rooms_occupied", "guests"):
        stat_months |= set(st.get(f, {}).keys())
    stats: dict[int, dict] = {}
    for m in stat_months:
        avail = st.get("rooms_available", {}).get(m)
        occ = st.get("rooms_occupied", {}).get(m)
        guests = st.get("guests", {}).get(m)
        d: dict[str, Decimal] = {}
        if avail is not None:
            d["rooms_available"] = Decimal(str(avail))
        if occ is not None:
            d["rooms_occupied"] = Decimal(str(occ))
        if guests is not None:
            d["guests"] = Decimal(str(guests))
        if avail and occ:
            d["occupancy_pct"] = Decimal(str(occ)) / Decimal(str(avail))
        if occ:
            # ADR = renta de habitación / ocupadas.
            #
            # ⚠️ SIEMPRE la cuenta 4000, en todo año y toda versión.
            #
            # Owner, 2026-09-08: «el ADR debe ser siempre con la cuenta 4000,
            # rooms only». Antes había dos reglas: hasta 2025 —y en todo
            # BUDGET— se calculaba sobre TODO el ingreso del departamento
            # Rooms, y de 2026 en adelante solo sobre la cuenta de Rooms.
            # Un mismo indicador calculado de dos formas segun el año hace que
            # la serie no se pueda comparar consigo misma, que es justo para lo
            # que sirve un ADR.
            #
            # ⚠️ Y se identifica por CODIGO, no por nombre. Esto comparaba
            # `account_name.lower() == "rooms"`, y funcionó mientras el archivo
            # del owner rotulara así esa fila. Al pasar a la plantilla que
            # genera el app, la fila se llamó «Room Revenue» —el nombre canonico
            # del mapeo—, la suma dio CERO, y el ADR y el RevPAR quedaron en
            # blanco en los cinco meses del ACTUAL 2026 sin que nada avisara: el
            # P&L cuadra igual porque ninguna linea depende de ellos.
            #
            # El nombre ya había cambiado tres veces en esta misma cuenta
            # («Cancellations» en 2024, «No Show» en 2025, «Rooms» en el Budget
            # 2026 Final): es el dato menos estable del archivo.
            #
            # La 4001 (Cancellations) y la 4002 (No Show) quedan fuera: son
            # ingreso del departamento, pero no renta de habitación vendida.
            rooms_rev = sum(
                (Decimal(str(v)) for r in blk.get("revenue", [])
                 for mm, v in r["months"].items()
                 if mm == m and str(r.get("account_code") or "").strip() == CUENTA_ADR
                 and pl_engine.group_for_dept(r["dept_code"]) == "ROOMS"),
                Decimal(0))
            if not rooms_rev:
                # Respaldo para un archivo viejo SIN número de cuenta en esa
                # fila: el criterio por nombre. Es peor criterio —el nombre lo
                # pone el archivo— pero es mejor que un cero, que se lee como
                # «no hubo tarifa» en vez de «no supe calcularla».
                rooms_rev = sum(
                    (Decimal(str(v)) for r in blk.get("revenue", [])
                     for mm, v in r["months"].items()
                     if mm == m
                     and not str(r.get("account_code") or "").strip()
                     and (r.get("account_name") or "").strip().lower() == "rooms"
                     and pl_engine.group_for_dept(r["dept_code"]) == "ROOMS"),
                    Decimal(0))
            if rooms_rev:
                d["adr"] = rooms_rev / Decimal(str(occ))
        stats[m] = d
    return {"lines": lines, "stats": stats}


def _pick_gl_sheet(wb):
    """Elige la hoja con detalle GL: se PRUEBA cada hoja con el parser y se queda
    con la que mapea más cuentas a departamento (menos 'nodept'). Así funciona
    tanto si el detalle está en la hoja del P&L (debajo del resumen) como en una
    hoja aparte ('Data'), sin depender del layout de columnas."""
    best, best_mapped = None, -1
    for ws in wb.worksheets:
        rows = list(ws.iter_rows(values_only=True, max_col=300))
        ncols = max((len(r) for r in rows), default=0)
        if ncols < FIRST_DATA_COL:
            continue
        mapped = _count_gl_mapped(rows, ncols)
        if mapped > best_mapped:
            best, best_mapped = ws, mapped
    return best or wb.active


def _count_gl_mapped(rows, ncols) -> int:
    """Cuántas filas de cuenta mapean a un departamento con la detección de
    columnas — heurística barata para elegir la hoja de detalle correcta."""
    def cell(r0, c1):
        c = c1 - 1
        return rows[r0][c] if 0 <= r0 < len(rows) and 0 <= c < len(rows[r0]) else None
    first_col = None
    for c in range(1, ncols + 1):
        if _month_idx(cell(MONTH_ROW - 1, c)) is not None and str(cell(VERSION_ROW - 1, c) or "").strip():
            first_col = c
            break
    if first_col is None:
        return 0
    acct_col, dept_col, _ = _detect_gl_columns(cell, len(rows), first_col)
    n = 0
    for r0 in range(len(rows)):
        if _acct_code(cell(r0, acct_col)) and dept_code_from_name(str(cell(r0, dept_col) or "")):
            n += 1
    return n


def _detect_outlet_col(cell, first_col: int):
    """Columna de OUTLET (punto de venta), si el archivo la trae. None si no.

    Va aparte de `_detect_gl_columns` a propósito: esa función la llaman dos
    lugares y cambiarle la firma para una columna opcional es más riesgo que
    beneficio. Acá solo se busca el rótulo, sin heurística por contenido — si
    alguien renombra la columna, se prefiere no capturar outlet antes que
    adivinar mal y meter basura en la llave única.
    """
    for c in range(1, max(first_col, 2)):
        if "outlet" in str(cell(VERSION_ROW - 1, c) or "").strip().lower():
            return c
    return None


def _detect_gl_columns(cell, nrows: int, first_col: int):
    """Detecta qué columna es cuenta / departamento / nombre de cuenta. Primero por
    ENCABEZADO (fila 15 de las columnas meta) si el archivo los trae; si no, por
    CONTENIDO. Soporta el layout reconstruido (dept2·cuenta3·nombre4), el 'Data' del
    owner (cuenta3·nombre5·dept10) y el archivo con encabezados Clase/…/Nombre."""
    meta = list(range(1, max(first_col, 2)))
    # 1) Por encabezado en la fila VERSION_ROW (solo si están los tres rótulos).
    hdr = {c: str(cell(VERSION_ROW - 1, c) or "").strip().lower() for c in meta}
    h_name = next((c for c in meta if "nombre" in hdr[c]), None)
    h_dept = next((c for c in meta if "departamento" in hdr[c] or hdr[c] == "depto"), None)
    h_acct = next((c for c in meta if hdr[c] == "cuenta" or hdr[c].startswith("cuenta")
                   or hdr[c] in ("codigo", "código", "account")), None)
    if h_name and h_dept and h_acct and len({h_name, h_dept, h_acct}) == 3:
        return h_acct, h_dept, h_name
    # 2) Fallback por CONTENIDO (filas de datos).
    score_acct = {c: 0 for c in meta}
    score_dept = {c: 0 for c in meta}
    text_cols = {c: 0 for c in meta}
    for r0 in range(15, min(nrows, 415)):
        for c in meta:
            v = cell(r0, c)
            if v is None:
                continue
            if _acct_code(v):
                s0 = str(int(v)) if isinstance(v, float) else str(v).strip()
                if re.match(r"^\d{4}$", s0):
                    score_acct[c] += 1
            s = str(v).strip()
            if "departamento" in s.lower() or dept_code_from_name(s):
                score_dept[c] += 1
            if isinstance(v, str) and s and not s.replace(".", "").isdigit():
                text_cols[c] += 1
    pick = lambda sc, default: (max(sc, key=sc.get) if sc and max(sc.values()) > 0 else default)
    acct_col = pick(score_acct, ACCT_COL)
    dept_col = pick(score_dept, DEPT_COL)
    for c in (acct_col, dept_col):
        text_cols.pop(c, None)
    name_col = pick(text_cols, ACCTNAME_COL)
    return acct_col, dept_col, name_col
