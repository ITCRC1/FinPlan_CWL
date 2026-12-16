"""Liquidación laboral de Costa Rica: preaviso, cesantía, vacaciones y aguinaldo.

Puro cálculo, sin base de datos. Sigue el «Reporte de obligaciones laborales» del
grupo (corte 16/11/2026), verificado contra sus propias filas:

- **Salario diario** = promedio de los últimos 6 meses ÷ 30 (art. 30).
- **Preaviso** (art. 28): 7 días de 3 a 6 meses, 15 de 6 a 12, 30 con más de un año.
- **Cesantía** (art. 29): 7, 14, y con más de un año la tabla por año; una fracción
  mayor a seis meses cuenta como año. Tope de 8 años.
- **Aguinaldo** = lo devengado del 1 de diciembre al 30 de noviembre ÷ 12.
- **Vacaciones** = días pendientes × salario diario.

⚠️ **Dos lecturas de la cesantía**, y el grupo ha usado las dos. `ACUMULADO` suma la
fila de cada año (19,5 + 20 + 20,5…), como el reporte de noviembre 2026.
`FILA_POR_ANIOS` multiplica la fila alcanzada por los años (3 años = 20,5 × 3), como
el actuarial de agosto 2025, y da un poco más. La elige el owner; la pantalla
muestra la diferencia para que nadie liquide sin saber que existe.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

CERO = Decimal("0")
TOPE_ANIOS = 8
TABLA = [Decimal(x) for x in ("19.5", "20", "20.5", "21", "21.24", "21.5", "22", "22", "22",
                              "21.5", "21", "20.5", "20")]
METODOS = ("ACUMULADO", "FILA_POR_ANIOS")

#: motivo -> (lleva preaviso, lleva cesantía). Aguinaldo y vacaciones van siempre.
MOTIVOS: dict[str, tuple[bool, bool]] = {
    "DESPIDO_CON_RESPONSABILIDAD": (True, True),
    "DESPIDO_SIN_RESPONSABILIDAD": (False, False),
    "RENUNCIA": (False, False),
    "FIN_DE_CONTRATO": (False, False),
    "PENSION_O_FALLECIMIENTO": (False, True),
}


def r2(x) -> Decimal:
    return Decimal(x).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def fin_de_mes(anio: int, mes: int) -> date:
    return date(anio, mes, calendar.monthrange(anio, mes)[1])


def _suma_meses(f: date, n: int) -> date:
    t = f.year * 12 + f.month - 1 + n
    a, m = divmod(t, 12)
    return date(a, m + 1, min(f.day, calendar.monthrange(a, m + 1)[1]))


def antiguedad(desde: date, hasta: date) -> tuple[int, int, int]:
    """Años, meses y días cumplidos."""
    if hasta <= desde:
        return 0, 0, 0
    n = (hasta.year - desde.year) * 12 + hasta.month - desde.month
    if _suma_meses(desde, n) > hasta:
        n -= 1
    return n // 12, n % 12, (hasta - _suma_meses(desde, n)).days


def dias_preaviso(a: int, m: int, d: int) -> Decimal:
    if a >= 1:
        return Decimal(30)
    if m < 3:
        return CERO
    return Decimal(15) if (m, d) > (6, 0) else Decimal(7)


def dias_cesantia(a: int, m: int, d: int, metodo: str = "ACUMULADO") -> Decimal:
    if a < 1:
        if m < 3:
            return CERO
        return Decimal(14) if (m, d) > (6, 0) else Decimal(7)
    n = a + (1 if (m, d) > (6, 0) else 0)
    fila = lambda k: TABLA[min(k, len(TABLA)) - 1]
    if metodo == "FILA_POR_ANIOS":
        return fila(n) * min(n, TOPE_ANIOS)
    return sum((fila(k) for k in range(max(1, n - TOPE_ANIOS + 1), n + 1)), CERO)


@dataclass
class Persona:
    ingreso: date | None
    salario_base: Decimal
    #: (año, mes) -> (monto, "D" devengado | "C" contractual)
    salarios: dict[tuple[int, int], tuple[Decimal, str]] = field(default_factory=dict)
    antiguedad_desde: date | None = None


def _meses(desde: tuple[int, int], hasta: tuple[int, int]):
    a, m = desde
    while (a, m) <= hasta:
        yield a, m
        a, m = (a + 1, 1) if m == 12 else (a, m + 1)


def _salario_del_mes(p: Persona, am: tuple[int, int], corte: date) -> tuple[Decimal, str]:
    """Lo ganado ese mes hasta el corte. Si el mes no está cargado se ESTIMA con el
    salario base. El contractual viene por el mes completo aunque la persona haya
    entrado el 26: en el mes de ingreso se toma solo la parte trabajada."""
    monto, fuente = p.salarios.get(am, (p.salario_base, "E"))
    parte = Decimal(1)
    if fuente != "D" and p.ingreso and am == (p.ingreso.year, p.ingreso.month):
        parte = Decimal(31 - min(p.ingreso.day, 30)) / 30
    if am == (corte.year, corte.month) and corte != fin_de_mes(*am):
        parte = max(CERO, parte - Decimal(30 - min(corte.day, 30)) / 30)
    return monto * parte, fuente


def calcular(p: Persona, corte: date, *, vacaciones_dias: Decimal = CERO,
             motivo: str = "DESPIDO_CON_RESPONSABILIDAD", metodo: str = "ACUMULADO",
             preaviso_trabajado: bool = False,
             aguinaldos_pagados: tuple[int, ...] = ()) -> dict:
    """Todo lo que se le debería a la persona si saliera en `corte`."""
    lleva_pre, lleva_ces = MOTIVOS[motivo]
    avisos: list[str] = []
    cm = (corte.year, corte.month)
    if p.ingreso is None:
        avisos.append("SIN_INGRESO")
    desde = p.antiguedad_desde or p.ingreso
    a, m, d = antiguedad(desde, corte) if desde else (0, 0, 0)

    # Primer mes que cuenta: el de ingreso; sin fecha, el primero cargado. Los
    # salarios ANTERIORES al ingreso son de una relación ya liquidada, salvo que
    # el owner haya dicho que la antigüedad se respeta desde antes.
    if desde:
        primero = min((desde.year, desde.month), (p.ingreso or desde).timetuple()[:2])
    else:
        primero = min(p.salarios, default=cm)
    if p.ingreso and not p.antiguedad_desde and any(k < primero for k in p.salarios):
        avisos.append("SALARIOS_ANTES_DEL_INGRESO")

    usados: dict[tuple[int, int], tuple[Decimal, str]] = {}

    def mes(am):
        if am not in usados:
            usados[am] = _salario_del_mes(p, am, corte)
        return usados[am][0]

    # ── Promedio de los últimos seis meses COMPLETOS ─────────────────────────
    ultimo = cm if corte == fin_de_mes(*cm) else _am(_suma_meses(date(*cm, 1), -1))
    inicio6 = max(primero, _am(_suma_meses(date(*ultimo, 1), -5)))
    ventana = list(_meses(inicio6, ultimo))
    entro_a_medias = p.ingreso and p.ingreso.day > 1 and not p.antiguedad_desde
    if entro_a_medias and len(ventana) > 1 and ventana[0] == _am(p.ingreso):
        ventana = ventana[1:]
    elif entro_a_medias and ventana == [_am(p.ingreso)]:
        ventana = []
    valores = [(am, mes(am)) for am in ventana]
    valores = [(am, v) for am, v in valores if v > 0]
    if valores:
        promedio = sum((v for _, v in valores), CERO) / len(valores)
    else:
        promedio = Decimal(p.salario_base)
    diario = r2(promedio / 30)

    # ── Aguinaldo: el período va de diciembre a noviembre ────────────────────
    def periodo(anio_pago: int) -> list[tuple[int, int]]:
        ini = max(primero, (anio_pago - 1, 12))
        return list(_meses(ini, min(cm, (anio_pago, 11))))

    anio_pago = corte.year + 1 if corte.month == 12 else corte.year
    actual = [(am, mes(am)) for am in periodo(anio_pago)]
    aguinaldo = r2(sum((v for _, v in actual), CERO) / 12)
    # En diciembre el del período que cerró el 30 de noviembre se debe hasta pagarlo.
    anterior, meses_ant = CERO, []
    if corte.month == 12 and corte.year not in aguinaldos_pagados:
        meses_ant = [(am, mes(am)) for am in periodo(corte.year)]
        anterior = r2(sum((v for _, v in meses_ant), CERO) / 12)

    dp = dias_preaviso(a, m, d) if lleva_pre and not preaviso_trabajado else CERO
    dc = dias_cesantia(a, m, d, metodo) if lleva_ces else CERO
    otro = METODOS[1] if metodo == METODOS[0] else METODOS[0]
    dc_otro = dias_cesantia(a, m, d, otro) if lleva_ces else CERO
    vac = Decimal(vacaciones_dias or 0)
    lin = {"vacaciones": r2(vac * diario), "cesantia": r2(dc * diario),
           "preaviso": r2(dp * diario), "aguinaldo": aguinaldo, "aguinaldo_anterior": anterior}

    cuenta = {f: sum(1 for _, x in usados.values() if x == f) for f in "DCE"}
    if cuenta["E"]:
        avisos.append("SALARIO_ESTIMADO")
    if cuenta["C"]:
        avisos.append("SALARIO_CONTRACTUAL")
    det = lambda xs: [{"anio": k[0], "mes": k[1], "monto": float(r2(v)), "fuente": usados[k][1]}
                      for k, v in xs]
    return {
        "anios": a, "meses": m, "dias": d,
        "promedio": r2(promedio), "salario_diario": diario,
        "vacaciones_dias": vac, "cesantia_dias": dc, "preaviso_dias": dp,
        **lin, "total": sum(lin.values(), CERO),
        "cesantia_otro_metodo": r2(dc_otro * diario), "cesantia_dias_otro_metodo": dc_otro,
        "aguinaldo_acumulado": r2(sum((v for _, v in actual), CERO)),
        "aguinaldo_anio_pago": anio_pago,
        "detalle_promedio": det(valores), "detalle_aguinaldo": det(actual),
        "detalle_aguinaldo_anterior": det(meses_ant),
        "meses_estimados": cuenta["E"], "meses_contractuales": cuenta["C"],
        "avisos": avisos,
    }


def _am(f: date) -> tuple[int, int]:
    return f.year, f.month
