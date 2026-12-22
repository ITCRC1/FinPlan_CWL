# -*- coding: utf-8 -*-
"""Hotel y Villas: consolidado = Hotel + Villas, y cada peso en una sola.

Lo que se rompe callado acá es el reparto: las tres columnas cuadran consigo mismas
aunque una parte esté contada dos veces o en la unidad equivocada.
"""
import inspect
from decimal import Decimal
from types import SimpleNamespace

from app.engine import recalculate as R
from app.engine import unidades as U
from app.engine.revenue_calculator import RevenueResult

D = Decimal


def _mes(noches, huespedes, comida, disponibles=990):
    r = RevenueResult(month=1, year=2027)
    r.rooms_available, r.rooms_occupied, r.guests = disponibles, D(noches), D(huespedes)
    r.food = D(comida)
    return r


TODO = _mes(100, 200, "10000")
SIN = _mes(90, 180, "9000", disponibles=900)      # el hotel sin Villas


def test_el_ingreso_de_villas_es_la_diferencia():
    v = U.ingreso_de_villas(TODO, SIN)
    assert v["food"] == D("1000")
    assert v["spa"] == 0, "un monto fijo no depende del huésped: es del Hotel"


def test_las_noches_de_las_dos_suman_el_total():
    h, v = U.noches(TODO, SIN, U.HOTEL), U.noches(TODO, SIN, U.VILLAS)
    for k in ("rooms_available", "rooms_occupied", "guests"):
        assert h[k] + v[k] == getattr(TODO, k)


def test_las_lineas_de_ingreso_son_las_del_motor():
    """Una línea nueva en el motor que no esté acá le quedaría al Hotel sin avisar."""
    assert set(U.LINEAS) == set(R.revenue_line_dict(TODO))


def _version(**k):
    base = dict(type="BUDGET", source_mode="checkbook", revenue_source="drivers", actuals_through=0)
    return SimpleNamespace(**{**base, **k})


def test_solo_se_separa_lo_que_se_puede_separar():
    assert U.separable(_version())
    assert not U.separable(_version(type="ACTUAL"))
    assert not U.separable(_version(source_mode="imported"))
    assert not U.separable(_version(revenue_source="checkbook"))
    assert not U.separable(_version(type="FORECAST", actuals_through=3))


def test_quitar_villas_no_le_cambia_la_tarifa_al_resto():
    """El factor neto sale de las tarifas. Si `sin_tipos` las filtrara, el paquete de
    los demás huéspedes cambiaría de precio y la diferencia se la llevaría Villas."""
    src = inspect.getsource(R.load_revenue_results)
    assert "o.room_type_id not in sin_tipos" in src
    assert "rc.room_type_id not in sin_tipos" not in src


def test_el_impuesto_de_la_unidad_no_lleva_piso_de_cero():
    """Con piso por unidad, Hotel (en pérdida) + Villas pagaría más que la empresa."""
    from app.api import pl_api
    assert "subido or bool(unidad)" in inspect.getsource(pl_api.get_pl_monthly)


# ── El cash flow con o sin Villas (owner, 2026-12-15) ────────────────────────────

def test_el_vecino_que_no_se_abre_pierde_la_misma_proporcion():
    """Budget 2028 es importado: no dice qué es de Villas. Si se dejara entero, los
    depósitos de fin de 2027 traerían los de sus huéspedes en el flujo sin ellas."""
    from app.api._cashflow_criterios import con_la_proporcion
    con, sin = [100.0] * 6 + [0.0] * 6, [80.0] * 6 + [0.0] * 6
    assert con_la_proporcion([200.0] * 12, con, sin) == [160.0] * 6 + [200.0] * 6
    assert con_la_proporcion(None, con, sin) is None


def _flujo(**k):
    from app.engine.cashflow_budget import compute_cashflow_budget
    mes = {"TOTAL_REVENUES": 100.0, "TOTAL_OPEXP": 30.0, "TOTAL_OVERHEAD": 20.0, "TOTAL_NON_OP": 5.0}
    cf = compute_cashflow_budget({m: dict(mes) for m in range(1, 13)}, {}, 0.0, **k)
    return {r["key"]: r["full_year"] for r in cf["rows"]}


def test_lo_cobrado_a_villas_entra_a_la_caja_y_en_cero_no_agrega_renglon():
    antes = _flujo()
    assert "VILLAS_CHARGE" not in antes
    assert "VILLAS_CHARGE" not in _flujo(cobrado_a_villas=[0.0] * 12)
    con = _flujo(cobrado_a_villas=[7.0] * 12)
    assert con["VILLAS_CHARGE"] == 84.0
    assert con["OPEX"] == antes["OPEX"], "el proveedor se paga completo"
    assert con["ENDING_CASH"] == antes["ENDING_CASH"] + 84.0


def test_el_flujo_sin_villas_se_edita_como_con_villas():
    """Owner, 2026-12-20: «favor libéralo». Lo editable es de la versión: sin Villas
    se guarda igual, y lo que vuelve del servidor (corrido con Villas) no se pinta
    bajo el título «sin Villas»."""
    from pathlib import Path
    from app.api import pl_api, cashflow_directo_api
    assert 'r["editable"] = False' not in inspect.getsource(pl_api._cashflow_budget_payload)
    assert 'r["editable"] = False' not in inspect.getsource(cashflow_directo_api)
    raiz = Path(__file__).parents[2] / "frontend/app/reports"
    pag = (raiz / "cashflow-budget/page.tsx").read_text(encoding="utf-8")
    assert "sinVillas || data?.sin_villas) return;" not in pag
    # Todo lo que guarda pasa por `recibir`: un `ingest` directo de la respuesta
    # pintaría el flujo con Villas en la vista sin ellas.
    assert pag.count("ingest(") == 2, "solo la carga y `recibir` llaman a ingest"
    dire = (raiz / "cashflow-directo/page.tsx").read_text(encoding="utf-8")
    assert "sinVillas || data?.sin_villas) return;" not in dire


def test_el_paquete_completo_tambien_sale_sin_villas():
    """Owner, 2026-12-21: «por qué no puede generar el reporte de full package sin
    villas». El botón se ve en las dos vistas y pide el libro de la vista. Owner, el
    mismo día: sin Villas también lleva Balance Sheet — el real de nov-26 es todo del
    Hotel y 2027 se proyecta con el cash flow sin Villas y el P&L de la unidad Hotel."""
    from pathlib import Path
    from app.api import pl_api
    from app.export import cf_paquete
    pag = (Path(__file__).parents[2] / "frontend/app/reports/cashflow-budget/page.tsx").read_text(encoding="utf-8")
    assert "{!sinVillas && <button onClick={bajarPaquete}" not in pag
    assert 'cashflow-paquete.xlsx${sinVillas ? "?sin_villas=true" : ""}' in pag
    assert "sin_villas" in inspect.signature(pl_api.get_cashflow_paquete).parameters
    src = inspect.getsource(cf_paquete.armar_paquete)
    assert "_dump(ids[0], meses, sin_villas)" in src, "sin Villas también se proyecta el balance"
    assert "sin_villas" in inspect.signature(pl_api.get_balance_sheet_projection).parameters
    fuente = inspect.getsource(pl_api.get_balance_sheet_projection)
    assert "pl_de_la_unidad(session, scn, \"hotel\")" in fuente, "sin Villas el balance usa el P&L del Hotel"
    assert "_vecino(" in src, "el año vecino sin Villas va por la regla de la pantalla"
    libro = (Path(cf_paquete.__file__).parent / "libro_budget.py").read_text(encoding="utf-8")
    assert "if BS:" in libro


def test_la_caja_inicial_es_la_misma_con_y_sin_villas():
    """Owner, 2026-12-15: las Villas abren en 2027, así que no le bajan la caja inicial."""
    from pathlib import Path
    raiz = Path(__file__).resolve().parents[1] / "app" / "api"
    fuente = (raiz / "pl_api.py").read_text(encoding="utf-8")
    assert "opening -=" not in fuente
    for archivo in ("pl_api.py", "cashflow_directo_api.py"):
        assert "hay_que_sacar_villas" in (raiz / archivo).read_text(encoding="utf-8")


def test_lo_cobrado_a_villas_llega_tambien_al_metodo_directo():
    from app.api.cashflow_directo_api import _movimientos_del_indirecto
    filas = [{"key": "VILLAS_CHARGE", "section": "Operating Performance", "values": [5.0] * 12}]
    assert _movimientos_del_indirecto({"rows": filas})["otros"] == [5.0] * 12
    assert _movimientos_del_indirecto({"rows": []})["otros"] == [0.0] * 12


def test_los_dos_metodos_abren_con_la_misma_caja():
    from pathlib import Path
    fuente = (Path(__file__).resolve().parents[1] / "app" / "api" / "cashflow_directo_api.py").read_text(encoding="utf-8")
    assert 'opening = indirecto["opening_cash"]' in fuente
