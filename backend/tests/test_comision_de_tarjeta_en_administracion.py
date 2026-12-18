"""La comisión de tarjeta es OPEX de Administración; solo SCP la separa.

Owner, 2026-12-17: *«las comisiones de tarjetas deben aparecer como opex en
administracion. nunca solo en overhead»* y *«solo deja igual en el reporte para
scp»*.

La cuenta 7120 (depto 0180) va a `OH_ADMIN` en todo FinPlan, todos los meses. El
reporte a SCP —el único que pide el mapeo de un período (`reporte_scp=True`)—
sigue viendo su fila `OH_CC_COMMISSIONS` desde jul-2026, y hasta jun-2026 la ve
en A&G, como se le envió.

Y las tres cuentas que dejaban el net profit de noviembre $1,918.55 lejos del
del owner (−$187,777.84): 5223 de la tienda, 8050 del propietario, y el 0156
que el puente de Integrity no traducía (va a Tours, 0150).
"""
import json
from pathlib import Path

import pytest
import pytest_asyncio

pytest.importorskip("aiosqlite")

SEED = Path(__file__).resolve().parents[1] / "app" / "seed_data"


def _seed():
    return json.loads((SEED / "mapping_pl.json").read_text(encoding="utf-8"))


@pytest_asyncio.fixture
async def db():
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from app.models.mapping import AccountMapping, ReportLineConfig

    eng = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with eng.begin() as c:
        for m in (AccountMapping, ReportLineConfig):
            await c.run_sync(lambda s, m=m: m.__table__.create(s))
    hacer = async_sessionmaker(eng, expire_on_commit=False)
    datos = _seed()
    async with hacer() as s:
        import uuid
        for f in datos["report_line_config"]:
            s.add(ReportLineConfig(id=str(uuid.uuid4()), **f))
        for f in datos["account_mapping"]:
            if f["account_code"] == "7120":
                s.add(AccountMapping(id=str(uuid.uuid4()), **f))
        await s.commit()
        yield s
    await eng.dispose()


async def _linea_7120(db, periodo=None, reporte_scp=False):
    from app.engine import pl_engine
    from app.engine.recalculate import load_active_account_mappings
    maps = await load_active_account_mappings(db, periodo=periodo, reporte_scp=reporte_scp)
    return pl_engine.construir_resolvedor(maps)("0180", "7120")[0]["report_line_code"]


@pytest.mark.asyncio
async def test_en_finplan_la_comision_va_a_administracion(db):
    assert await _linea_7120(db) == "OH_ADMIN"


@pytest.mark.asyncio
async def test_scp_la_sigue_viendo_aparte_desde_julio(db):
    assert await _linea_7120(db, "2026-07", reporte_scp=True) == "OH_CC_COMMISSIONS"
    assert await _linea_7120(db, "2026-12", reporte_scp=True) == "OH_CC_COMMISSIONS"
    assert await _linea_7120(db, "2027-03", reporte_scp=True) == "OH_CC_COMMISSIONS"


@pytest.mark.asyncio
async def test_scp_hasta_junio_queda_como_se_envio(db):
    assert await _linea_7120(db, "2026-06", reporte_scp=True) == "OH_ADMIN"


@pytest.mark.asyncio
async def test_un_periodo_sin_scp_no_ve_la_fila_de_scp(db):
    """El Excel del mayor pide enero y diciembre para marcar cuentas que cambian
    de línea en el año. Sin ser SCP, 7120 no cambia."""
    assert await _linea_7120(db, "2026-12") == "OH_ADMIN"


@pytest.mark.asyncio
async def test_la_linea_aparte_solo_existe_para_scp(db):
    from app.engine.recalculate import load_report_line_config
    finplan = {r["line_code"] for r in await load_report_line_config(db)}
    scp = {r["line_code"] for r in await load_report_line_config(db, reporte_scp=True)}
    assert "OH_CC_COMMISSIONS" not in finplan
    assert "OH_CC_COMMISSIONS" in scp and "OH_ADMIN" in finplan


def test_ningun_reporte_la_muestra_como_fila_suelta():
    """Los reportes que nombran la línea a mano la suman a Administración."""
    raiz = Path(__file__).resolve().parents[2]
    junta = (raiz / "frontend/app/reports/junta/page.tsx").read_text(encoding="utf-8")
    assert '{ codes: ["OH_ADMIN", "OH_CC_COMMISSIONS"], label: "Administración" }' in junta
    master = (raiz / "backend/scripts/master_file/build_master.py").read_text(encoding="utf-8")
    assert '("Credit card commissions", ["OH_CC_COMMISSIONS"])' not in master
    modelo = (raiz / "backend/scripts/presentacion_junta/modelo.py").read_text(encoding="utf-8")
    assert "'Credit Card Commissions'" not in modelo
    from app.engine import reparto_villas as RV
    assert "CC" not in RV.POR_CODIGO
    assert "OH_CC_COMMISSIONS" in RV.POR_CODIGO["ADMIN"].lineas


def test_las_cuentas_que_faltaban_en_noviembre_tienen_regla():
    m = {(r.get("dept_code"), r["account_code"]): r["report_line_code"]
         for r in _seed()["account_mapping"] if r["active_status"] == "YES"}
    assert m[("0165", "5223")] == "COS_RETAIL"
    assert m[("0250", "8050")] == "OTHER_EXPENSES"
    assert m[("0150", "6010")] == "OPEX_TOURS"
    puente = json.loads((SEED / "CWL" / "mapd_integrity.json").read_text(encoding="utf-8"))
    filas = puente["departamentos"]
    # Owner, 2026-12-17: «lo de 6010 0156 debe quedar en tours».
    assert {"codigo": "0156", "nombre_integrity": "Departamento 0156 (comisiones de Tours)",
            "destino_finplan": "0150"} in filas


@pytest.mark.asyncio
async def test_en_scp_la_linea_aparte_llega_activa_al_motor(db):
    """El motor salta las líneas con `active` falso: si la de SCP llegara apagada,
    la comisión desaparecería del reporte a SCP (ni en A&G ni en su fila).
    Pasó en el ensayo contra producción del 2026-12-17."""
    from app.engine.recalculate import load_report_line_config
    cc = [r for r in await load_report_line_config(db, reporte_scp=True)
          if r["line_code"] == "OH_CC_COMMISSIONS"]
    assert cc and cc[0]["active"] is True
