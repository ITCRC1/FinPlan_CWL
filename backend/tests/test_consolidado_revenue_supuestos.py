# -*- coding: utf-8 -*-
"""Los supuestos del ingreso para el Master File (owner, 2026-11-28).

«como puedo mantener este excel para correr cuando yo quiera pero que la
informacion se calcule en forma automatica» · «metelo en el master file».

El libro reconstruye cada línea con fórmulas a partir de esta tabla larga, así
que lo que importa es que cada clave exista con el nombre que el libro busca.
"""
import pathlib

from app.api import consolidado_rooms_api as cr

FUENTE = (pathlib.Path(__file__).resolve().parents[1] / "app" / "api"
          / "consolidado_rooms_api.py").read_text(encoding="utf-8")

TIPOS = [
    {"codigo": "BL01", "nombre": "Corcovado Deluxe", "depto": "", "unidades": 6},
    {"codigo": "SH07", "nombre": "Villas Deluxe", "depto": "0115", "unidades": 3},
]


def _filas(**kw):
    base = dict(
        info={"escenario": "BUDGET Working 2027", "fuente": "checkbook"},
        tipos=TIPOS,
        por_tipo_mes={("BL01", 1): {"occ": 0.8, "rack": 825, "pax": 2, "neta": 657.52, "manual": False},
                      ("SH07", 2): {"occ": 0.15, "rack": 0, "pax": 2, "neta": 1700, "manual": True}},
        dias=[31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31],
        abiertos=[1] * 9 + [0] + [1, 1],
        canales=[{"channel": "TA", "mix": [0.55] * 12, "comm": [0.3] * 12}],
        factor_neto=[0.797] * 12,
        perillas={"food": 126.0, "no_consume_pct": 5.0},
        checkbook={"ROOMS": [100.0] * 12},
        otros={"RETAIL": [7.0] * 12},
    )
    base.update(kw)
    filas = cr.filas_supuestos(**base)
    return {f["clave"]: f for f in filas}


def test_las_categorias_salen_en_orden_con_su_set():
    d = _filas()
    assert d["ORDEN|1|0"]["texto"] == "BL01" and d["ORDEN|2|0"]["texto"] == "SH07"
    assert d["SET|BL01|0"]["texto"] == "Standard"
    assert d["SET|SH07|0"]["texto"] == "Villas"
    assert d["UNID|SH07|0"]["valor"] == 3


def test_sin_dept_code_cae_en_standard_como_en_el_checkbook():
    assert cr.nombre_del_set("") == "Standard"
    assert cr.nombre_del_set(None) == "Standard"
    assert cr.nombre_del_set("0116") == "Residences"


def test_la_neta_a_mano_solo_sale_donde_esta_fijada():
    """Sin NETMAN el libro usa rack x factor neto; con NETMAN, el monto."""
    d = _filas()
    assert d["NETMAN|SH07|2"]["valor"] == 1700
    assert "NETMAN|BL01|1" not in d


def test_un_mes_sin_tarjeta_vale_cero_no_falta():
    """El libro busca las 12 claves de cada categoría: que falte una daría #N/A."""
    d = _filas()
    for c in ("BL01", "SH07"):
        for m in range(1, 13):
            for k in ("OCC", "RACK", "PAX"):
                assert f"{k}|{c}|{m}" in d
    assert d["OCC|BL01|5"]["valor"] == 0


def test_mes_cerrado_perillas_checkbook_y_otros():
    d = _filas()
    assert d["ABRE|-|10"]["valor"] == 0 and d["ABRE|-|1"]["valor"] == 1
    assert d["NF|-|3"]["valor"] == 0.797
    assert d["PERILLA|no_consume_pct|0"]["valor"] == 5.0
    assert d["CB|ROOMS|12"]["valor"] == 100.0
    assert d["OTRO|RETAIL|1"]["valor"] == 7.0
    assert d["MIX|TA|1"]["valor"] == 0.55 and d["CANAL|1|0"]["texto"] == "TA"


def test_las_perillas_siguen_el_orden_de_la_pantalla():
    """Semilla, luego paquete, luego guardadas: el mismo orden del checkbook."""
    i_sem = FUENTE.index('semilla("driver_rates")', FUENTE.index("def revenue_supuestos"))
    i_paq = FUENTE.index("tarifas_del_paquete(await", i_sem)
    i_gua = FUENTE.index("_perillas_guardadas(sm)", i_paq)
    assert i_sem < i_paq < i_gua


def test_la_ruta_es_de_solo_lectura_y_usa_la_llave():
    cuerpo = FUENTE[FUENTE.index("async def revenue_supuestos"):]
    assert "lector_del_consolidado" in cuerpo
    for escribe in ("db.add(", ".commit(", ".delete(", "flush("):
        assert escribe not in cuerpo


# ── Lo que el motor usa cada mes (owner, 2026-12-15) ─────────────────────────
MOTOR = {"food": 126.0, "tours": 114.0, "transport": 50.0, "sust_rate": 27.873, "bev": 34.0}
CTX = {"np_anual": 10, "racks": {"food": 126, "tours": 342, "transport": 150, "sust_rate": 30.97}}


def _por_mes(**sup):
    from app.engine import supuestos_ingreso as SI
    return SI.perillas_por_mes(SI.validar(sup), MOTOR, CTX, 3)


def test_sin_supuestos_mensuales_cada_mes_es_el_anual():
    d = _por_mes(no_consume_pct=5)
    assert d["food"] == [126.0] * 12 and d["bev_ratio"] == [34.0] * 12
    assert d["tours"] == [342.0] * 12 and d["transport"] == [150.0] * 12   # por estadía
    assert d["no_consume_pct"] == [5.0] * 12 and d["sust_non_pay"] == [10.0] * 12
    assert all(abs(v - 30.97) < 1e-9 for v in d["sust_rate"])              # sin el 10 % ya descontado


def test_el_mes_escrito_manda_y_el_vacio_hereda():
    d = _por_mes(mensual={"bev_pct": [29] + [None] * 11, "no_consume_pct": [None, 15] + [None] * 10,
                          "food_rate": [None] * 11 + [140]})
    assert d["bev_ratio"][:2] == [29.0, 34.0]
    assert d["no_consume_pct"][:3] == [0.0, 15.0, 0.0]
    assert d["food"][0] == 126.0 and abs(d["food"][11] - 140) < 1e-9


def test_perillas_por_mes_reproduce_el_motor():
    """Con esas perillas, la cuenta del libro da lo mismo que `aplicar`."""
    from decimal import Decimal as D
    from app.engine import supuestos_ingreso as SI
    from app.engine.revenue_calculator import RevenueResult
    sup = SI.validar({"no_consume_pct": 5, "mensual": {
        "bev_pct": [29] + [None] * 11, "no_consume_pct": [15] + [None] * 11,
        "tours_rate": [300] + [None] * 11, "sust_no_paga_pct": [20] + [None] * 11}})
    pax, nf = 1000, 0.8
    r = {m: RevenueResult(month=m, year=2027, food=D("100800"), beverage=D("34272"), activities=D("91200"),
                          transport=D("40000"), sustainability=D("27873")) for m in (1, 2)}
    SI.aplicar(r, sup, ctx=CTX)
    p = SI.perillas_por_mes(sup, MOTOR, CTX, 3)
    for m in (1, 2):
        i, k = m - 1, 1 - p["no_consume_pct"][m - 1] / 100
        food = pax * p["food"][i] * nf * k
        esperado = {"food": food, "beverage": food * p["bev_ratio"][i] / 100,
                    "activities": pax / 3 * p["tours"][i] * nf * k,
                    "transport": pax / 3 * p["transport"][i] * nf * k,
                    "sustainability": pax * p["sust_rate"][i] * (1 - p["sust_non_pay"][i] / 100)}
        for linea, v in esperado.items():
            assert abs(float(getattr(r[m], linea)) - v) < 0.011, (m, linea)


def test_las_efectivas_bajan_por_mes_y_solo_si_vienen():
    assert not [k for k in _filas() if k.startswith("EFECT|")]
    d = _filas(efectivas={"bev_ratio": [29.0] + [34.0] * 11})
    assert d["EFECT|bev_ratio|1"]["valor"] == 29.0 and d["EFECT|bev_ratio|12"]["valor"] == 34.0


def test_la_ocupacion_reproduce_las_noches_guardadas():
    from app.api.consolidado_rooms_api import ocupacion_exacta
    v = ocupacion_exacta(0.151757, 36.4216, 8, 30)
    assert round(v * 240, 4) == 36.4216 and round(v, 6) == 0.151757
    assert ocupacion_exacta(0.5, 10, 8, 30) == 0.5      # no dicen lo mismo: manda el %
    assert ocupacion_exacta(0.5, None, 8, 30) == 0.5 and ocupacion_exacta(None, 0, 0, 30) == 0
