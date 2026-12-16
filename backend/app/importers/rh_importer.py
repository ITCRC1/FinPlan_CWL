"""Lee los archivos de personal que el owner sube cada mes.

Reconoce cuál es por sus columnas, no por el nombre del archivo:

- **LISTA**: «Empleados activos» de Integrity (código, cédula, ingreso, salario).
  Quien deja de venir en la lista es un saliente.
- **SALARIOS**: «Salario por mes y vacaciones por colaborador» (ENE, FEB… y saldo
  de vacaciones). No dice quién entró ni quién salió.
- **BASE**: las dos unidas en una hoja (tiene INGRESO y también meses).
- **COMPLEMENTO**: cualquier otra hoja con CÓDIGO o CÉDULA más PUESTO, INGRESO o
  meses. Solo completa lo que falta y los meses que trae.

Los encabezados se buscan en las primeras 15 filas: Integrity los mueve de lugar.
"""
from __future__ import annotations

import io
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

MESES = {n: i + 1 for i, n in enumerate(
    "ENE FEB MAR ABR MAY JUN JUL AGO SEP OCT NOV DIC".split())}
_LARGOS = {n: i + 1 for i, n in enumerate(
    "ENERO FEBRERO MARZO ABRIL MAYO JUNIO JULIO AGOSTO SEPTIEMBRE OCTUBRE NOVIEMBRE DICIEMBRE".split())}
_LARGOS["SETIEMBRE"], _LARGOS["SET"] = 9, 9
TODOS = {**MESES, **_LARGOS}

CAMPOS = {
    "codigo": ("CODIGO", "N EMPLEADO", "NO EMPLEADO", "NUMERO DE EMPLEADO"),
    "nombre": ("COLABORADOR", "NOMBRE", "EMPLEADO", "NOMBRE COMPLETO", "TRABAJADOR"),
    "cedula": ("CEDULA", "IDENTIFICACION"),
    "departamento": ("DEPARTAMENTO", "GRUPO"),
    "puesto": ("PUESTO", "POSICION", "OCUPACION"),
    "sexo": ("SEXO",),
    "nacimiento": ("NACIMIENTO", "FECHA DE NACIMIENTO"),
    "ingreso": ("INGRESO", "FECHA DE INGRESO", "FECHA DE ENTRADA"),
    "cuenta_bancaria": ("CUENTA BANCARIA",),
    "direccion": ("DIRECCION",),
    "salario_base": ("SALARIO BASE", "SALARIO BRUTO MENSUAL ACTUAL", "SALARIO", "SALARIO MENSUAL"),
    "vacaciones": ("VACACIONES PENDIENTES DIAS", "VACACIONES PENDIENTES", "VACACIONES DIAS"),
}


class ArchivoIlegible(ValueError):
    """El archivo no se reconoce. `args[0]` es la clave del mensaje."""


@dataclass
class Leido:
    tipo: str
    filas: list[dict]
    fecha: date | None = None          # «Generado» de Integrity, si viene
    meses: list[tuple[int, int]] = field(default_factory=list)
    total_meses: dict[tuple[int, int], Decimal] = field(default_factory=dict)
    repetidos: list[str] = field(default_factory=list)


def plano(x) -> str:
    s = unicodedata.normalize("NFD", str(x or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Z0-9]+", " ", s.upper()).strip()


def clave_codigo(x) -> str:
    if isinstance(x, float) and x.is_integer():
        x = int(x)
    return str(x or "").strip().lstrip("0")


def clave_cedula(x) -> str:
    return re.sub(r"\W", "", str(x or "")).upper().lstrip("0")


def _texto(x) -> str | None:
    """El texto de la celda. «(sin puesto)», «NA» y «-» son formas de escribir vacío:
    guardadas tal cual, el headcount las contaba como un puesto más."""
    s = str(x).strip() if x is not None else ""
    vacio = plano(s) in ("", "NA", "N A") or (s.startswith("(") and plano(s).startswith("SIN "))
    return None if vacio else s


def _num(x) -> Decimal | None:
    if x is None or x == "" or isinstance(x, bool):
        return None
    if isinstance(x, (int, float, Decimal)):
        return Decimal(str(round(x, 4)))
    s = re.sub(r"[^\d.,\-]", "", str(x))
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif s.count(",") == 1 and len(s.split(",")[1]) <= 2:
        s = s.replace(",", ".")
    else:
        s = s.replace(",", "")
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


def _fecha(x) -> date | None:
    if isinstance(x, datetime):
        return x.date()
    if isinstance(x, date):
        return x
    m = re.match(r"\s*(\d{1,2})[/\-](\d{1,2})[/\-](\d{4})", str(x or ""))
    if m:
        d, mm, a = map(int, m.groups())
        try:
            return date(a, mm, d)
        except ValueError:
            return None
    m = re.match(r"\s*(\d{4})-(\d{2})-(\d{2})", str(x or ""))
    return date(*map(int, m.groups())) if m else None


def _mes_de(h, anio: int) -> tuple[int, int] | None:
    """«ENE», «SALARIO ENE», «SALARIO DIC 2025», o una fecha."""
    if isinstance(h, (datetime, date)):
        return h.year, h.month
    t = plano(h).split()
    if t and t[0] == "SALARIO":
        t = t[1:]
    if not t or t[0] not in TODOS or len(t) > 2:
        return None
    if len(t) == 2:
        return (int(t[1]), TODOS[t[0]]) if re.fullmatch(r"20\d\d", t[1]) else None
    return anio, TODOS[t[0]]


def leer(contenido: bytes, anio: int) -> Leido:
    """`anio` es el de los meses que vienen sin año; si el archivo dice el período,
    manda el archivo."""
    import openpyxl
    try:
        wb = openpyxl.load_workbook(io.BytesIO(contenido), data_only=True, read_only=True)
        hojas = {ws.title: [list(r) for r in ws.iter_rows(values_only=True)] for ws in wb}
    except Exception as e:
        raise ArchivoIlegible("rh.archivo_ilegible") from e

    fecha = None
    for filas in hojas.values():
        for r in filas[:20]:
            k, v = plano(r[0] if r else ""), (r[1] if len(r) > 1 else None)
            if k == "GENERADO":
                fecha = _fecha(v)
            if k == "PERIODO" and (m := re.search(r"20\d\d", str(v or ""))):
                anio = int(m.group())

    for filas in hojas.values():
        for i, h in enumerate(filas[:15]):
            nombres = [plano(c) for c in h]
            if not {"CODIGO", "CEDULA", "IDENTIFICACION"} & set(nombres):
                continue
            return _armar(filas, i, h, nombres, anio, fecha)
    raise ArchivoIlegible("rh.sin_encabezado")


def _armar(filas, i, h, nombres, anio, fecha) -> Leido:
    col: dict[str, int] = {}
    for campo, alias in CAMPOS.items():
        for a in alias:
            if a in nombres:
                col[campo] = nombres.index(a)
                break
    meses = {k: am for k, c in enumerate(h) if (am := _mes_de(c, anio))}
    if len(set(meses.values())) != len(meses):
        raise ArchivoIlegible("rh.mes_repetido")

    if "ingreso" in col and "salario_base" in col:
        tipo = "BASE" if meses else "LISTA"
    elif "vacaciones" in col and meses:
        tipo = "SALARIOS"
    elif meses or {"puesto", "ingreso"} & set(col):
        tipo = "COMPLEMENTO"
    else:
        raise ArchivoIlegible("rh.sin_encabezado")

    sal = Leido(tipo=tipo, filas=[], fecha=fecha, meses=sorted(meses.values()))
    vistos: set[str] = set()
    for r in filas[i + 1:]:
        g = lambda c: r[col[c]] if c in col and col[c] < len(r) else None
        cod, ced = clave_codigo(g("codigo")), clave_cedula(g("cedula"))
        if plano(g("codigo")).startswith("TOTAL") or plano(g("nombre")).startswith("TOTAL"):
            sal.total_meses = {am: v for k, am in meses.items()
                               if k < len(r) and (v := _num(r[k])) is not None}
            continue
        if not cod and not ced:
            continue
        ll = cod or "c" + ced
        if ll in vistos:
            sal.repetidos.append(ll)
            continue
        vistos.add(ll)
        txt = lambda c: _texto(g(c))
        sal.filas.append({
            "codigo": cod, "cedula": txt("cedula"), "nombre": txt("nombre"),
            "departamento": txt("departamento"), "puesto": txt("puesto"), "sexo": txt("sexo"),
            "nacimiento": _fecha(g("nacimiento")), "ingreso": _fecha(g("ingreso")),
            "cuenta_bancaria": txt("cuenta_bancaria"), "direccion": txt("direccion"),
            "salario_base": _num(g("salario_base")), "vacaciones": _num(g("vacaciones")),
            "meses": {am: v for k, am in meses.items()
                      if k < len(r) and (v := _num(r[k])) is not None},
        })
    if not sal.filas:
        raise ArchivoIlegible("rh.sin_filas")
    return sal
