# -*- coding: utf-8 -*-
"""LA CESANTÍA CARGADA POR DEPARTAMENTO NO SE PIERDE AL RECALCULAR.

Owner, 2026-12-11, con los US$ 51,000 de cesantía (6026) del Budget 2027 en marzo
y abril: «esto es departamental, no es por persona» y «asegúrate que no se borre
cuando se recalcule por otra cosa… me pasó que en el recálculo se pierde y queda
en 0».

Se corre el recálculo de planilla de verdad con una sesión de mentira (la misma
técnica que `test_el_recalculo_no_pisa_el_mes_cerrado`) y se mide al centavo.
"""
from decimal import Decimal

import pytest

from app.engine import recalculate as recalc
from app.models.exchange_rate import ExchangeRate
from app.models.payroll_position import PayrollPosition
from app.models.payroll_concept_entry import PayrollConceptEntry
from app.models.payroll_params import PayrollParams
from app.models.payroll_dept_manual import PayrollDeptManual, CUENTAS_DEPTO

MESES = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]


class _Res:
    def __init__(self, f):
        self._f = list(f)

    def scalars(self):
        return self

    def all(self):
        return list(self._f)

    def scalar_one_or_none(self):
        return self._f[0] if self._f else None

    def scalar_one(self):
        return self._f[0] if self._f else 0


class _Ses:
    def __init__(self, filas, **por_modelo):
        self.filas = filas            # {(position_id, mes): PayrollConceptEntry}
        self.datos = por_modelo
        self.agregados = []

    async def execute(self, stmt):
        ent = stmt.column_descriptions[0]["entity"]
        nombre = getattr(ent, "__name__", "")
        if nombre == "PayrollConceptEntry":
            pid = mes = None
            for c in stmt.whereclause.clauses:
                k = getattr(c.left, "key", "")
                if k == "month":
                    mes = c.right.value
                if k == "position_id":
                    pid = c.right.value
            f = self.filas.get((pid, mes))
            return _Res([f] if f else [])
        return _Res(self.datos.get(nombre, []))

    async def flush(self):
        pass

    def add(self, obj):
        self.agregados.append(obj)


class _Esc:
    id = "esc"
    year = 2027
    type = "BUDGET"
    version = "Working"
    hotel_id = "CWL"
    actuals_through = 0


def _pos(pid, dept, fte_mar=Decimal("1"), contrato=False):
    fte = {f"fte_{m}": Decimal("1") for m in MESES}
    fte["fte_mar"] = fte_mar
    return PayrollPosition(id=pid, scenario_id="esc", dept_code=dept, position_code=pid,
                           position_name=pid, salary_amount=Decimal("500000"),
                           salary_currency="CRC", contract_labour=contrato, **fte)


def _filas(posiciones):
    return {(p.id, m): PayrollConceptEntry(scenario_id="esc", position_id=p.id,
                                           dept_code=p.dept_code, month=m, year=2027)
            for p in posiciones for m in range(1, 13)}


def _monto(dept, mes, valor, cuenta="6026"):
    return PayrollDeptManual(scenario_id="esc", dept_code=dept, account=cuenta,
                             month=mes, amount_usd=Decimal(str(valor)))


async def _recalcular(posiciones, filas, montos, params=None, cerrados=None):
    ses = _Ses(filas,
               ExchangeRate=[ExchangeRate(scenario_id="esc", hotel_id="CWL", month=m, year=2027,
                                          tc_crc_usd=Decimal("500")) for m in range(1, 13)],
               PayrollPosition=posiciones, PayrollParams=[params] if params else [],
               BenefitAllocationConfig=[], PayrollDeptManual=montos)
    avisos: list[str] = []
    await recalc._recalc_payroll(ses, _Esc(), avisos, cerrados=cerrados or set())
    return avisos


def _total(filas, dept_pids, mes):
    return sum(filas[(pid, mes)].c6026_severance or 0 for pid in dept_pids)


@pytest.mark.asyncio
async def test_la_cesantia_vuelve_aunque_las_filas_esten_en_cero():
    """El caso del owner: las filas quedaron en 0 por otro camino y se recalcula."""
    ps = [_pos("a", "0200"), _pos("b", "0200"), _pos("c", "0200")]
    filas = _filas(ps)
    await _recalcular(ps, filas, [_monto("0200", 3, 6000), _monto("0200", 4, 6000)])
    for mes in (3, 4):
        assert _total(filas, ["a", "b", "c"], mes) == Decimal("6000.00")
    assert _total(filas, ["a", "b", "c"], 5) == 0


@pytest.mark.asyncio
async def test_el_total_del_depto_queda_al_centavo_con_fte_desiguales():
    ps = [_pos("a", "0122", Decimal("1")), _pos("b", "0122", Decimal("0.5")),
          _pos("c", "0122", Decimal("0.3333"))]
    filas = _filas(ps)
    await _recalcular(ps, filas, [_monto("0122", 3, 4500)])
    assert _total(filas, ["a", "b", "c"], 3) == Decimal("4500.00")
    assert filas[("a", 3)].c6026_severance > filas[("b", 3)].c6026_severance


@pytest.mark.asyncio
async def test_no_se_duplica_al_recalcular_dos_veces():
    ps = [_pos("a", "0150"), _pos("b", "0150")]
    filas = _filas(ps)
    montos = [_monto("0150", 4, 3750)]
    await _recalcular(ps, filas, montos)
    await _recalcular(ps, filas, montos)
    assert _total(filas, ["a", "b"], 4) == Decimal("3750.00")


@pytest.mark.asyncio
async def test_la_tasa_automatica_no_le_gana_al_monto_del_depto():
    """Si alguien pone una tasa de cesantía, la fórmula llena la 6026 de todo el año;
    el mes cargado por departamento sigue valiendo lo cargado."""
    ps = [_pos("a", "0111"), _pos("b", "0111")]
    filas = _filas(ps)
    pp = PayrollParams(scenario_id="esc", severance_annual_rate=Decimal("0.05"),
                       ccss_rate=Decimal("0.2683"), aguinaldo_divisor=Decimal("12"))
    await _recalcular(ps, filas, [_monto("0111", 3, 2250)], params=pp)
    assert _total(filas, ["a", "b"], 3) == Decimal("2250.00")


@pytest.mark.asyncio
async def test_posicion_sin_gente_o_de_contrato_no_recibe():
    ps = [_pos("a", "0113"), _pos("b", "0113", Decimal("0")), _pos("c", "0113", contrato=True)]
    filas = _filas(ps)
    await _recalcular(ps, filas, [_monto("0113", 3, 2250)])
    assert filas[("a", 3)].c6026_severance == Decimal("2250.00")
    assert not filas[("b", 3)].c6026_severance
    assert not filas[("c", 3)].c6026_severance


@pytest.mark.asyncio
async def test_depto_sin_nadie_avisa_con_la_cifra():
    ps = [_pos("a", "0132", Decimal("0"))]
    filas = _filas(ps)
    avisos = await _recalcular(ps, filas, [_monto("0132", 3, 750)])
    assert any("750.00" in a and "NO se pudieron poner" in a for a in avisos), avisos


@pytest.mark.asyncio
async def test_mes_cerrado_no_se_toca():
    ps = [_pos("a", "0115")]
    filas = _filas(ps)
    filas[("a", 3)].c6026_severance = Decimal("10")
    await _recalcular(ps, filas, [_monto("0115", 3, 2250)], cerrados={1, 2, 3})
    assert filas[("a", 3)].c6026_severance == Decimal("10")


def test_solo_cuentas_que_no_entran_a_la_base_de_ccss():
    """Si una cuenta de la base (6001, 6002, 6003, 6010, 6024, 6027) entrara aquí,
    ponerla después del cálculo dejaría la CCSS y el aguinaldo desfasados."""
    base = {"6000", "6001", "6002", "6003", "6010", "6024", "6027", "6020", "6021", "6031"}
    assert not base & set(CUENTAS_DEPTO)
    assert CUENTAS_DEPTO["6026"] == "c6026_severance"
