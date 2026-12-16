# -*- coding: utf-8 -*-
"""Dos reportes de Opera para la Revisión del Mes.

**Trial Balance (PDF).** Verificado con dos reales del 2026-12-08. Trae los
saldos de ayer y de hoy de cada ledger, y se puede pedir para un día PASADO (uno
de esos dos es de julio, sacado en diciembre). El Deposit Ledger no da esa
seguridad: es la foto del día en que se corre.

**Ajustes con usuario (XML, Excel o CSV).** ⚠️ Escrito SIN haber visto el archivo
real: nadie lo había bajado. Por eso no espera un formato fijo: reconoce las
columnas por su nombre y, si le falta una, dice cuál y lista las que encontró.
El día que llegue el primero, lo que haya que agregar es un nombre en `COLUMNAS`.
"""
from __future__ import annotations

import csv
import io
import re
import unicodedata
import xml.etree.ElementTree as ET
from datetime import date, datetime

_MES = {m: i % 12 + 1 for i, m in enumerate(
    "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC ENE FEB MAR ABR MAY JUN JUL AGO SET OCT NOV DIC".split())}


class ArchivoNoReconocido(ValueError):
    """El archivo no es el reporte que se esperaba. El mensaje es para el usuario."""


def numero(v) -> float | None:
    """`- 1,048.00`, `(1,048.00)`, `1,048.00-` y `-1048` son el mismo número."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r"[\s$,]|USD", "", str(v))
    neg = s.startswith("-") or s.endswith("-") or (s.startswith("(") and s.endswith(")"))
    s = s.strip("-()")
    if not re.fullmatch(r"\d*\.?\d+|\d+\.", s):
        return None
    return -float(s) if neg else float(s)


def fecha(v) -> date | None:
    """Opera escribe día-mes-año (`07-12-26`, `07-DEC-26`). ISO también se acepta."""
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v or "").strip().upper()
    if m := re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})", s):
        a, b, c = (int(x) for x in m.groups())
    elif m := re.match(r"(\d{1,2})[-/. ]([A-Z]{3}|\d{1,2})[A-Z]*[-/. ](\d{4}|\d{2})(?!\d)", s):
        c, a = int(m[1]), int(m[3])
        b = int(m[2]) if m[2].isdigit() else _MES.get(m[2], 0)
        a += 2000 if a < 100 else 0
    else:
        return None
    try:
        return date(a, b, c)
    except ValueError:
        return None


# ── Trial Balance ────────────────────────────────────────────────────────────

LEDGERS = {"guest": "Guest Ledger", "ar": "AR Ledger", "deposito": "Deposit Ledger", "paquete": "Package Ledger"}


def _plano(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def leer_trial_balance(pdf: bytes, hotel: str = "") -> dict:
    """`{"fecha": "2026-11-30", "ledgers": {"deposito": {"ayer":, "hoy":}, …}}`.

    Los signos son los de Opera: un depósito en custodia es NEGATIVO.
    """
    import pypdf

    try:
        paginas = pypdf.PdfReader(io.BytesIO(pdf)).pages
        texto = "\n".join(p.extract_text(extraction_mode="layout") for p in paginas)
    except Exception as e:
        raise ArchivoNoReconocido("No se pudo leer el PDF. Bajalo otra vez de Opera.") from e
    if "trial balance" not in texto.lower():
        raise ArchivoNoReconocido("Este PDF no es un Trial Balance de Opera.")
    if hotel and _plano(hotel) not in _plano(texto):
        raise ArchivoNoReconocido(f"Este Trial Balance no es de {hotel}.")
    m = re.search(r"\bDate:?\s*(\d{1,2}-\w{2,3}-\d{2,4})", texto)
    f = fecha(m[1]) if m else None
    if f is None:
        raise ArchivoNoReconocido("El Trial Balance no dice de qué fecha es (línea «Filter Date»).")

    ledgers: dict[str, dict] = {}
    actual = None
    for ln in texto.splitlines():
        t = ln.strip()
        k = next((k for k, n in LEDGERS.items() if t.lower() == n.lower()), None)
        if k:
            actual = ledgers.setdefault(k, {})
            continue
        if actual is None:
            continue
        for rot, campo in (("Balance Yesterday", "ayer"), ("Balance Today", "hoy")):
            if t.lower().startswith(rot.lower()):
                v = numero(t[len(rot):])
                if v is not None:
                    actual[campo] = v
    faltan = [LEDGERS[k] for k in ("guest", "ar", "deposito") if set(ledgers.get(k, {})) != {"ayer", "hoy"}]
    if faltan:
        raise ArchivoNoReconocido(f"El Trial Balance no trae el saldo de {', '.join(faltan)}. Bajalo con todas las secciones.")
    return {"fecha": f.isoformat(), "ledgers": ledgers}


# ── Ajustes con usuario ──────────────────────────────────────────────────────

#: Campo → nombres con que puede venir, en orden de preferencia y sin espacios ni
#: guiones: `TRX_CODE`, `Trx. Code` y `trx code` son el mismo.
COLUMNAS = {
    "codigo": "trxcode transactioncode trncode trxno codigo code",
    "que": "trxdesc trxdescription transactiondescription trxcodedescription transactioncodedescription descripcion description desc",
    "fecha": "trxdate transactiondate businessdate postingdate postdate fecha date insertdate",
    "hora": "trxtime transactiontime postingtime inserttime hora time",
    "usuario": "appuser applicationuser insertusername username insertuser postedby createdby usuario user cashiername userid cashier cashierid cajero",
    "monto": "netamount trxamount transactionamount postedamount amount monto importe",
    "debito": "cashierdebit guestaccountdebit debitamount debit debito",
    "credito": "cashiercredit guestaccountcredit creditamount credit credito",
    "hab": "room roomno roomnumber habitacion",
    "motivo": "adjustmentreason reasondescription reasondesc reason reasoncode motivo remark remarks comment comments trxremark supplement reference referencia",
    "huesped": "guestfullname guestname fullname guest huesped name",
}
COLUMNAS = {k: v.split() for k, v in COLUMNAS.items()}
NOMBRE = {"fecha": "fecha", "usuario": "usuario", "monto": "monto", "codigo": "código de transacción"}
_PAGO = re.compile(r"^37\d\d$")
_AJUSTE = re.compile(r"^6\d{3}$")


def _clave(s) -> str:
    return _plano(str(s or "")).replace(" ", "")


def _campos(encabezados) -> dict[str, str]:
    """`{campo: encabezado tal cual}` de lo que se reconoce."""
    hay = {}
    for h in encabezados:
        hay.setdefault(_clave(h), h)
    return {c: hay[n] for c, ns in COLUMNAS.items() if (n := next((n for n in ns if n in hay), None))}


def _de_xml(datos: bytes) -> tuple[list[dict], list[str]]:
    """Cada grupo del último nivel es una fila y hereda lo que digan sus padres.

    Los reportes de Oracle ponen el código arriba (`G_TRX_CODE`) y los
    movimientos adentro: leer sólo el último nivel perdería el código.
    """
    try:
        raiz = ET.fromstring(datos)
    except ET.ParseError as e:
        raise ArchivoNoReconocido("El XML está incompleto o dañado. Bajalo otra vez de Opera.") from e
    filas, vistos = [], {}

    def bajar(n, heredado):
        propio = {h.tag: (h.text or "").strip() for h in n if len(h) == 0}
        vistos.update(dict.fromkeys(propio))
        junto = {**heredado, **propio}
        hijos = [h for h in n if len(h)]
        for h in hijos:
            bajar(h, junto)
        if not hijos and propio:
            filas.append(junto)
    bajar(raiz, {})
    return filas, list(vistos)


def _de_tabla(tabla: list[list]) -> tuple[list[dict], list[str]]:
    """El encabezado es la fila, entre las primeras 40, donde más columnas se reconocen."""
    if not tabla:
        raise ArchivoNoReconocido("El archivo está vacío.")
    i = max(range(min(40, len(tabla))), key=lambda i: len(_campos(tabla[i])))
    enc = [str(x).strip() if x not in (None, "") else "" for x in tabla[i]]
    return [dict(zip(enc, f)) for f in tabla[i + 1:] if any(x not in (None, "") for x in f)], [e for e in enc if e]


def _filas(datos: bytes) -> tuple[list[dict], list[str]]:
    if datos[:5] == b"%PDF-":
        raise ArchivoNoReconocido("El reporte de ajustes tiene que venir en XML o Excel: del PDF no se pueden leer las columnas con seguridad.")
    if datos[:2] == b"PK":
        import openpyxl

        try:
            libro = openpyxl.load_workbook(io.BytesIO(datos), read_only=True, data_only=True)
        except Exception as e:
            raise ArchivoNoReconocido("No se pudo abrir el Excel.") from e
        hojas = [[list(f) for f in ws.iter_rows(values_only=True)] for ws in libro.worksheets]
        return _de_tabla(max((h for h in hojas if h), key=lambda h: max(len(_campos(f)) for f in h[:40]), default=[]))
    if datos.lstrip(b"\xef\xbb\xbf \r\n\t")[:1] == b"<":
        return _de_xml(datos)
    try:
        texto = datos.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = datos.decode("cp1252", "replace")
    sep = max("\t;,", key=texto[:5000].count)
    return _de_tabla([f for f in csv.reader(io.StringIO(texto), delimiter=sep)])


def _sin_nombre(texto: str, huesped: str) -> str:
    """El motivo a veces repite el nombre del huésped. Ese nombre no se guarda."""
    for p in re.findall(r"[^\W\d_]{3,}", huesped):
        texto = re.sub(rf"\b{re.escape(p)}\b", "(huésped)", texto, flags=re.I)
    return re.sub(r"(\(huésped\)[\s,/]*)+", "(huésped) ", texto).strip()


def leer_ajustes(datos: bytes) -> list[dict]:
    """Las líneas que ajustan o reversan algo: `f, h, c, d, m, u, r, q, t`.

    `m` con el signo de Opera: negativo baja el ingreso. Si el archivo es el
    diario completo se queda sólo con lo que interesa:

    * **Ajuste**: códigos 6000 a 6999.
    * **Reverso**: una línea de venta en negativo con su código normal.
    * **Pago devuelto**: un código 37xx con el signo contrario al de un cobro.
    """
    crudas, encontradas = _filas(datos)
    k = _campos(encontradas)
    tiene_monto = "monto" in k or ("debito" in k and "credito" in k)
    faltan = [NOMBRE[c] for c in ("fecha", "usuario", "codigo") if c not in k] + ([] if tiene_monto else [NOMBRE["monto"]])
    if faltan:
        raise ArchivoNoReconocido(
            f"Al reporte le falta: {', '.join(faltan)}. Columnas que trae: {', '.join(encontradas[:25]) or 'ninguna'}.")

    todas = []
    for x in crudas:
        txt = lambda c: str(x.get(k[c]) if x.get(k[c]) is not None else "").strip() if c in k else ""   # noqa: B023,E731
        f = fecha(x.get(k["fecha"]))
        m = numero(x.get(k["monto"])) if "monto" in k else None
        if m is None and "debito" in k and "credito" in k:
            a, b = numero(x.get(k["debito"])), numero(x.get(k["credito"]))
            m = None if a is None and b is None else (a or 0.0) - (b or 0.0)
        cod = re.sub(r"\.0$", "", txt("codigo"))
        # Sin fecha, código o monto es un subtotal o el pie del reporte.
        if f is None or not m or not re.fullmatch(r"\d{3,6}", cod):
            continue
        h = txt("huesped")
        todas.append(dict(f=f.isoformat(), h=txt("hora")[:8], c=cod, d=_sin_nombre(txt("que").lstrip("- "), h)[:120], m=round(m, 2),
                          u=txt("usuario")[:80] or "Sin usuario", r=txt("hab")[:10], q=_sin_nombre(txt("motivo"), h)[:160]))
    if not todas:
        raise ArchivoNoReconocido("El reporte no trae ningún movimiento con fecha, código y monto.")

    # En el Trial Balance un cobro es negativo. Hay reportes que lo ponen en
    # positivo: se sabe porque en un diario completo casi todos los pagos son cobros.
    pagos = [x for x in todas if _PAGO.match(x["c"])]
    diario = any(x["m"] > 0 and not _PAGO.match(x["c"]) and not _AJUSTE.match(x["c"]) for x in todas)
    volteados = diario and sum(x["m"] > 0 for x in pagos) * 2 > len(pagos)
    salen = []
    for x in todas:
        if _PAGO.match(x["c"]):
            m = -x["m"] if volteados else x["m"]
            t = "Pago devuelto" if m > 0 else ""
            x["m"] = m
        else:
            t = "Ajuste" if _AJUSTE.match(x["c"]) else "Reverso" if x["m"] < 0 else ""
        if t:
            salen.append({**x, "t": t})
    return sorted(salen, key=lambda x: (x["f"], x["h"], x["c"]))
