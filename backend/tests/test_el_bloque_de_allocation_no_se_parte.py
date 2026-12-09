# -*- coding: utf-8 -*-
"""El detalle de Cafetería/Lavandería y su salida son UN bloque: se quedan o se van juntos.

## Lo que pasó

Owner, 2026-12-08: el reporte de Cafetería del Forecast 2026 decía $98.314 y
eran $181.861. El Forecast toma del ACTUAL los meses cerrados, y el ACTUAL solo
tenía el detalle de 0220 de enero a mayo. Se cargó junio–octubre (costo,
planilla, opex y salida, neto 0 cada mes) y quedó expuesto un agujero: al
volver a subir uno de esos meses, el escritor ponía en cero el costo —el
archivo de Integrity no lo trae— y RESPETABA la salida (`4901`/`4999`
«Distribución»). Un crédito suelto en el overhead: el GOP sube en silencio por
el reparto entero del mes, y el P&L sigue cuadrando consigo mismo.

## La regla

`bloques_de_allocation_que_sobreviven`: el detalle de (depto, mes) se queda si
cuadra con su contrapartida y la contrapartida también se queda. Si no cuadra
es residuo y se limpia como siempre. En el Pre-Cierre manda el archivo.
"""
import inspect
from decimal import Decimal

from app.importers.gl_detail_importer import bloques_de_allocation_que_sobreviven as bloques

MESES = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")


def fila(dept, cuenta, nombre="", **meses):
    return {"dept_code": dept, "account_code": cuenta, "account_name": nombre,
            **{m: Decimal(str(meses.get(m, 0))) for m in MESES}}


# Junio 2026 de Cafetería, como quedó en el ACTUAL (redondeado).
CAFETERIA_JUNIO = [
    fila("0220", "5700", "Costo", jun=8536.83),
    fila("0220", "6000", "Salario", jun=1761.17),
    fila("0220", "6025", "Cafetería", jun=473.80),
    fila("0220", "4901", "Distribución", jun=-10771.80),
]


def test_el_bloque_que_cuadra_se_queda_al_subir_el_mes():
    assert bloques(CAFETERIA_JUNIO, [6]) == {("0220", 6)}


def test_si_el_archivo_trae_la_salida_el_bloque_se_va_entero():
    """Desde agosto 2026 Integrity postea la 4999: la salida vieja cede
    (`contrapartidas_del_archivo`), y el detalle se va con ella."""
    assert bloques(CAFETERIA_JUNIO, [6], {"0220": {6}}) == set()


def test_la_salida_que_cede_en_otro_mes_no_suelta_este():
    assert bloques(CAFETERIA_JUNIO, [6], {"0220": {8}}) == {("0220", 6)}


def test_el_residuo_que_no_cuadra_se_limpia():
    """El caso de los US$62.315 del Forecast de setiembre: costo sin su salida."""
    residuo = [fila("0220", "5700", "Costo", jun=8536.83)]
    assert bloques(residuo, [6]) == set()


def test_medio_bloque_no_alcanza():
    """Costo y salida que no netean (le falta la planilla): no es un bloque."""
    medio = [fila("0220", "5700", "Costo", jun=8536.83),
             fila("0220", "4901", "Distribución", jun=-10771.80)]
    assert bloques(medio, [6]) == set()


def test_cinco_centavos_de_redondeo_se_toleran():
    casi = CAFETERIA_JUNIO + [fila("0220", "6030", "Otros", jun=0.04)]
    assert bloques(casi, [6]) == {("0220", 6)}


def test_en_pre_cierre_manda_el_archivo():
    assert bloques(CAFETERIA_JUNIO, [6], en_overhead=True) == set()


def test_lavanderia_solo_protege_planilla_e_insumos():
    """El servicio externo de Lavandería (4700 y su costo 5xxx) es operativo:
    no es parte del bloque, ni para sumarlo ni para protegerlo."""
    lav = [fila("0161", "6000", "Salario", jul=900.0),
           fila("0161", "7065", "Limpieza", jul=600.0),
           fila("0161", "4900", "Distribución", jul=-1500.0),
           fila("0161", "4700", "Laundry Services", jul=-400.0),
           fila("0161", "5501", "Laundry Costs", jul=150.0)]
    assert bloques(lav, [7]) == {("0161", 7)}


def test_otro_departamento_no_entra():
    otro = [fila("0110", "7065", "Limpieza", jun=500.0)]
    assert bloques(otro, [6]) == set()


def test_acepta_filas_del_modelo():
    """El escritor le pasa `ActualEntry`, no dicts."""
    from app.models.actual_entry import ActualEntry
    filas = []
    for f in CAFETERIA_JUNIO:
        e = ActualEntry(dept_code=f["dept_code"], account_code=f["account_code"],
                        account_name=f["account_name"], **{m: f[m] for m in MESES})
        filas.append(e)
    assert bloques(filas, [6]) == {("0220", 6)}


def test_el_escritor_y_el_que_calcula_usan_la_misma_regla():
    """«Esto tiene que decir EXACTAMENTE lo que hace el escritor»
    (`_filas_que_sobreviven`). Si uno protege el bloque y el otro no, la
    verificación compara contra un consolidado que el reporte nunca va a dar."""
    from app.api import scenarios_api
    escritor = inspect.getsource(scenarios_api.import_gl_detail)
    calc = inspect.getsource(scenarios_api._filas_que_sobreviven)
    assert escritor.count("bloques_de_allocation_que_sobreviven(") >= 2, (
        "la subida por mes y el reemplazo completo tienen que proteger el bloque")
    assert "bloques_de_allocation_que_sobreviven(" in calc


def test_el_reemplazo_completo_no_borra_el_detalle_que_cuadra():
    from app.api import scenarios_api
    escritor = inspect.getsource(scenarios_api.import_gl_detail)
    assert "~_excluida_del_archivo_sql(ActualEntry, en_overhead)" in escritor


def test_la_pantalla_avisa_lo_que_se_limpio():
    from app.api import scenarios_api
    from pathlib import Path
    assert 'res["allocation_limpiado"]' in inspect.getsource(scenarios_api.import_gl_detail)
    raiz = Path(__file__).resolve().parents[2] / "frontend"
    pantalla = (raiz / "app" / "admin" / "import-actuals" / "page.tsx").read_text(encoding="utf-8")
    assert "allocation_limpiado" in pantalla and 't("allocationCleaned"' in pantalla


def test_el_respaldo_del_repo_cuadra_cada_mes():
    """El detalle guardado para reponerlo tiene que netear a 0 cada mes, o el
    script lo rechaza."""
    import json
    from pathlib import Path
    p = (Path(__file__).resolve().parents[1] / "app" / "seed_data" / "CWL"
         / "allocation_detalle" / "2026_actual.json")
    filas = json.loads(p.read_text(encoding="utf-8"))["filas"]
    for m in MESES:
        assert abs(sum(Decimal(f[m]) for f in filas)) <= Decimal("0.01"), m
