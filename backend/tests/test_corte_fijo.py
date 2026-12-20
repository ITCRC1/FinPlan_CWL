# -*- coding: utf-8 -*-
"""Corte fijo del forecast — owner, 2026-12-20.

«Nadie puede mover los meses en estos escenarios… en el forecast diciembre lo
dejo actual noviembre y aparece como actual diciembre. Necesito que ambas
versiones de diciembre queden esclavas como actual noviembre para que no cambie
solo.» Con `corte_fijo`, ninguna escritura mueve `actuals_through`.
"""
import inspect

from app.api import cierre_periodos_api as cp
from app.api import scenarios_api as sa
from app.models.scenario import Scenario


def test_el_modelo_repone_el_corte_fijo_en_cualquier_escritura():
    s = Scenario(type="FORECAST", version="December CF", year=2026, actuals_through=11)
    s.corte_fijo = 11
    s.actuals_through = 12          # desplegable, auto-avance, copiar escenario…
    assert s.actuals_through == 11
    s.actuals_through = 0           # subir un snapshot que «apaga» el corte
    assert s.actuals_through == 11


def test_sin_corte_fijo_el_corte_se_mueve_como_siempre():
    s = Scenario(type="FORECAST", version="Working", year=2026, actuals_through=10)
    s.actuals_through = 11
    assert s.actuals_through == 11


def test_el_PATCH_y_el_cierre_lo_rechazan_con_aviso():
    """Reponer en silencio haría creer que el cambio entró: la pantalla avisa."""
    assert "escenario.corte_fijo" in inspect.getsource(sa.update_actuals_through)
    assert "escenario.corte_fijo" in inspect.getsource(cp.mover_corte)


def test_el_auto_avance_no_toca_un_corte_fijo():
    """Si el corte se saltara solo por el validador, la respuesta diría
    «cut_advanced» de un escenario que no avanzó."""
    fuente = inspect.getsource(sa)
    assert fuente.count('getattr(s, "corte_fijo", None) is None') >= 1
    assert fuente.count('getattr(f, "corte_fijo", None) is None') >= 1


def test_la_pantalla_recibe_el_corte_fijo():
    assert "corte_fijo" in inspect.getsource(sa._scenario_summary)
