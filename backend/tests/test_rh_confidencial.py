# -*- coding: utf-8 -*-
"""Personal y liquidaciones no lo ve nadie que el owner no haya autorizado.

Owner, 2026-12-16: «que esté protegido y no lo vea nadie… esta información es
confidencial». Todos los datos de estas pruebas son inventados.
"""
import io
import os
import pathlib
import re
from datetime import datetime

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

pytest.importorskip("aiosqlite")

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.auth import create_access_token, hash_password  # noqa: E402
from app.db import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models.user import User  # noqa: E402

APP = pathlib.Path(__file__).resolve().parents[1] / "app"
MESES = "ENE FEB MAR ABR MAY JUN JUL AGO SEP OCT NOV".split()


@pytest_asyncio.fixture
async def cli():
    eng = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool,
                              connect_args={"check_same_thread": False})
    async with eng.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    hacer = async_sessionmaker(eng, class_=AsyncSession, expire_on_commit=False)

    async def _db():
        async with hacer() as s:
            yield s

    async with hacer() as s:
        for id_, rh in (("duenio", True), ("otroadmin", False)):
            s.add(User(id=id_, email=f"{id_}@x.test", name=id_, role="admin", active=True,
                       password_hash=hash_password("clave-vieja"), acceso_rh=rh))
        await s.commit()
    app.dependency_overrides[get_db] = _db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t/api") as c:
        yield c
    app.dependency_overrides.pop(get_db)
    await eng.dispose()


def h(id_):
    return {"Authorization": "Bearer " + create_access_token(id_, "admin", f"{id_}@x.test")}


YO, OTRO = h("duenio"), h("otroadmin")


def excel(encabezado, *filas) -> bytes:
    from openpyxl import Workbook
    wb = Workbook()
    wb.active.append(encabezado)
    for f in filas:
        wb.active.append(list(f))
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def lista(*filas):
    return excel(["GRUPO", "CÓDIGO", "COLABORADOR", "CÉDULA", "INGRESO", "SALARIO"], *filas)


ANA = ("COCINA", "00000001", "PRUEBA ANA", "1-0000-0001", datetime(2024, 1, 1), 500000)
LUIS = ("SALON", "00000002", "PRUEBA LUIS", "1-0000-0002", datetime(2026, 11, 16), 400000)
EVA = ("SALON", "00000003", "PRUEBA EVA", "1-0000-0003", datetime(2026, 12, 2), 400000)


async def subir(c, contenido, aplicar=True, **d):
    r = await c.post("/rh/cargar/", headers=YO, files={"file": ("x.xlsx", contenido)},
                     data={"aplicar": str(aplicar).lower(), **d})
    assert r.status_code == 200, r.text
    return r.json()


# ── El candado ───────────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_ninguna_ruta_contesta_sin_permiso_ni_a_otro_admin(cli):
    from app.api.rh_api import router
    rutas = [(m, r.path) for r in router.routes for m in r.methods]
    assert len(rutas) >= 13
    for m, p in rutas:
        p = re.sub(r"\{\w+\}", "x", p)
        assert (await cli.request(m, p, headers=OTRO)).status_code == 404, (m, p)
        assert (await cli.request(m, p)).status_code == 401, (m, p)


def test_no_aparece_en_la_documentacion_publica():
    assert not [p for p in app.openapi()["paths"] if p.startswith("/api/rh")]


def test_nadie_mas_lee_estas_tablas():
    """Ni reportes, ni consolidado, ni consulta libre, ni el conector de Claude."""
    permitidos = {"api/rh_api.py", "rh_servicio.py", "export/rh_excel.py", "models/rh.py",
                  "models/__init__.py", "importers/rh_importer.py"}
    malos = [str(p.relative_to(APP)) for p in APP.rglob("*.py")
             if p.relative_to(APP).as_posix() not in permitidos
             and re.search(r"models\.rh\b|\brh_(empleados|salarios|fotos|liquidaciones)\b|rh_servicio",
                           p.read_text(encoding="utf-8"))]
    assert malos == []


@pytest.mark.asyncio
async def test_otro_admin_no_se_lo_puede_dar_ni_se_entera(cli):
    us = (await cli.get("/auth/users", headers=OTRO)).json()
    assert all("acceso_rh" not in u for u in us)
    r = await cli.patch("/auth/users/otroadmin", headers=OTRO, json={"acceso_rh": True})
    assert r.status_code == 404
    assert (await cli.get("/rh/", headers=OTRO)).status_code == 404
    # quien lo tiene sí puede darlo, pero no quitárselo a sí mismo
    assert (await cli.patch("/auth/users/duenio", headers=YO, json={"acceso_rh": False})).status_code == 409
    assert (await cli.patch("/auth/users/otroadmin", headers=YO, json={"acceso_rh": True})).status_code == 200
    assert (await cli.get("/rh/", headers=OTRO)).status_code == 200


@pytest.mark.asyncio
async def test_cambiarle_la_clave_al_duenio_no_abre_la_puerta(cli):
    """Un admin puede ponerle clave a otro y entrar como él: eso apaga Personal."""
    await cli.patch("/auth/users/duenio", headers=OTRO, json={"password": "clave-nueva"})
    assert (await cli.get("/rh/", headers=YO)).status_code == 404


@pytest.mark.asyncio
async def test_invitar_de_nuevo_al_duenio_tampoco(cli):
    inv = (await cli.post("/auth/users/duenio/invitacion", headers=OTRO)).json()["invitacion"]
    assert (await cli.get("/rh/", headers=YO)).status_code == 200      # invitar no saca a nadie
    await cli.post(f"/auth/invitacion/{inv['token']}", json={"password": "clave-nueva"})
    assert (await cli.get("/rh/", headers=YO)).status_code == 404


# ── La carga del mes ─────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_la_vista_previa_no_guarda(cli):
    r = await subir(cli, lista(ANA), aplicar=False, corte="2026-11-30")
    assert r["nuevos"] == ["PRUEBA ANA"] and r["aplicado"] is False
    assert (await cli.get("/rh/", headers=YO)).json()["vacio"] is True


@pytest.mark.asyncio
async def test_entran_salen_y_los_salarios_se_acumulan(cli):
    await subir(cli, lista(ANA, LUIS), corte="2026-11-30")
    enc = ["CÓDIGO", "COLABORADOR", "DEPARTAMENTO", "SALARIO BRUTO MENSUAL ACTUAL",
           "VACACIONES PENDIENTES (DÍAS)"]
    await subir(cli, excel(enc + MESES, ["00000001", "ANA PRUEBA", "COCINA", 500000, 12] + [500000] * 11,
                           ["00000002", "LUIS PRUEBA", "SALON", 400000, 1] + [None] * 10 + [400000],
                           ["TOTAL", None, None, None, None] + [500000] * 10 + [900000]), corte="2026-11-30")
    j = (await cli.get("/rh/?corte=2026-11-30", headers=YO)).json()
    assert j["totales"]["personas"] == 2 and j["totales"]["vacaciones_dias"] == 13
    ana = next(p for p in j["personas"] if p["codigo"] == "1")
    assert ana["nombre"] == "PRUEBA ANA"
    assert ana["vacaciones"] == pytest.approx(12 * 16666.67, abs=0.1)

    # Diciembre: sale Luis, entra Eva. Y el mes nuevo NO borra los anteriores.
    r = await subir(cli, lista(ANA, EVA), corte="2026-12-31")
    assert r["nuevos"] == ["PRUEBA EVA"] and r["salientes"] == ["PRUEBA LUIS"]
    r = await subir(cli, excel(["CÓDIGO", "SALARIO DIC 2026"], ["00000001", 650000]),
                    corte="2026-12-31", serie="devengado")
    assert r["meses_nuevos"] == 1
    j = (await cli.get("/rh/?corte=2026-12-31", headers=YO)).json()
    assert {p["codigo"] for p in j["personas"]} == {"1", "3"}
    ana = next(f for f in j["salarios"]["filas"] if f["codigo"] == "1")
    assert len(ana["valores"]) == 12 and ana["valores"]["2026-12"] == [650000, "D"]
    # y noviembre se puede volver a ver como era
    j = (await cli.get("/rh/?corte=2026-11-30", headers=YO)).json()
    assert {p["codigo"] for p in j["personas"]} == {"1", "2"}


@pytest.mark.asyncio
async def test_lo_devengado_manda_sobre_lo_contractual(cli):
    await subir(cli, lista(ANA), corte="2026-11-30")
    for serie, v in (("devengado", 700000), ("contractual", 500000)):
        await subir(cli, excel(["CÓDIGO", "SALARIO NOV 2026"], ["1", v]), corte="2026-11-30", serie=serie)
    j = (await cli.get("/rh/?corte=2026-11-30", headers=YO)).json()
    assert j["salarios"]["filas"][0]["valores"]["2026-11"] == [700000, "D"]


@pytest.mark.asyncio
async def test_una_lista_vieja_no_despide_a_nadie(cli):
    await subir(cli, lista(ANA, LUIS), corte="2026-12-31")
    r = await subir(cli, lista(ANA), corte="2026-10-31")
    assert r["salientes"] == [] and r["lista_vieja"] is True


@pytest.mark.asyncio
async def test_una_lista_incompleta_se_avisa(cli):
    await subir(cli, lista(ANA, LUIS, EVA), corte="2026-12-16")
    assert (await subir(cli, lista(ANA), aplicar=False, corte="2026-12-31"))["lista_parcial"] is True


@pytest.mark.asyncio
async def test_el_orden_de_los_dos_archivos_no_importa(cli):
    """El reporte de salarios trae gente que no está en la lista, o que aún no está."""
    await subir(cli, lista(ANA), corte="2026-11-30")
    enc = ["CÓDIGO", "COLABORADOR", "DEPARTAMENTO", "SALARIO BRUTO MENSUAL ACTUAL",
           "VACACIONES PENDIENTES (DÍAS)", "DIC"]
    await subir(cli, excel(enc, ["1", "ANA PRUEBA", "COCINA", 500000, 13, 500000],
                           ["3", "EVA PRUEBA", "SALON", 400000, 0, 400000]), corte="2026-12-31")
    r = await subir(cli, lista(ANA, EVA), corte="2026-12-31")
    assert r["nuevos"] == ["PRUEBA EVA"] and r["reingresos"] == []
    j = (await cli.get("/rh/?corte=2026-12-31", headers=YO)).json()
    assert {p["codigo"] for p in j["personas"]} == {"1", "3"}


@pytest.mark.asyncio
async def test_un_archivo_que_no_es_se_rechaza_con_un_mensaje(cli):
    for malo in (b"no soy un excel", excel(["A", "B"], [1, 2])):
        r = await cli.post("/rh/cargar/", headers=YO, files={"file": ("x.xlsx", malo)})
        assert r.status_code == 422 and r.json()["clave"].startswith("rh.")


# ── La terminación ───────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_calcular_y_guardar_una_terminacion(cli):
    await subir(cli, lista(ANA), corte="2026-11-30")
    id_ = (await cli.get("/rh/empleados/", headers=YO)).json()[0]["id"]
    b = {"empleado_id": id_, "fecha_salida": "2026-12-15", "motivo": "RENUNCIA",
         "vacaciones_dias": 10, "otros": -5000, "otros_detalle": "préstamo"}
    c = (await cli.post("/rh/terminacion/calcular/", headers=YO, json=b)).json()
    assert c["cesantia"] == 0 and c["preaviso"] == 0 and c["aguinaldo_anterior"] == 500000
    assert c["total"] == pytest.approx(c["vacaciones"] + c["aguinaldo"] + 500000 - 5000)
    assert (await cli.get("/rh/empleados/", headers=YO)).json()[0]["activo"] is True
    g = (await cli.post("/rh/terminacion/", headers=YO, json=b)).json()
    j = (await cli.get("/rh/?corte=2026-11-30", headers=YO)).json()
    s = j["salientes"][0]
    assert s["confirmada"] and s["liquidacion"]["id"] == g["id"] and j["totales"]["personas"] == 1
    assert (await cli.get(f"/rh/terminacion/{g['id']}/", headers=YO)).json()["total"] == c["total"]
    b["fecha_salida"] = "2020-01-01"
    assert (await cli.post("/rh/terminacion/calcular/", headers=YO, json=b)).status_code == 422


GRUPO = {"fecha_salida": "2026-12-15", "motivo": "DESPIDO_CON_RESPONSABILIDAD"}


@pytest.mark.asyncio
async def test_el_grupo_va_del_mas_nuevo_al_mas_antiguo(cli):
    """Owner: «que escoja los más nuevos». Y quien entra después de esa fecha no está."""
    tarde = ("SALON", "00000004", "PRUEBA TARDE", "1-0000-0004", datetime(2026, 12, 16), 400000)
    await subir(cli, lista(ANA, LUIS, EVA, tarde), corte="2026-12-16")
    fs = (await cli.post("/rh/grupo/", headers=YO, json=GRUPO)).json()
    assert [f["nombre"] for f in fs] == ["PRUEBA EVA", "PRUEBA LUIS", "PRUEBA ANA"]
    # A un reingreso con la antigüedad reconocida no le toca primero.
    await cli.patch(f"/rh/empleados/{fs[0]['id']}/", headers=YO, json={"antiguedad_desde": "2020-01-01"})
    fs = (await cli.post("/rh/grupo/", headers=YO, json=GRUPO)).json()
    assert [f["nombre"] for f in fs] == ["PRUEBA LUIS", "PRUEBA ANA", "PRUEBA EVA"]


@pytest.mark.asyncio
async def test_el_grupo_paga_lo_mismo_que_uno_por_uno_y_se_deshace(cli):
    from openpyxl import load_workbook
    await subir(cli, lista(ANA, LUIS, EVA), corte="2026-12-16")
    fs = (await cli.post("/rh/grupo/", headers=YO, json=GRUPO)).json()
    uno = [(await cli.post("/rh/terminacion/calcular/", headers=YO, json={
        **GRUPO, "empleado_id": f["id"]})).json()["total"] for f in fs]
    assert [f["total"] for f in fs] == uno
    b = {**GRUPO, "ids": [fs[0]["id"], fs[2]["id"]]}
    ws = load_workbook(io.BytesIO((await cli.post("/rh/grupo/excel/", headers=YO, json=b)).content))["Terminaciones"]
    assert sum(float(ws.cell(r, c).value) for r in (4, 5) for c in (10, 12, 14, 15, 16)) == \
        pytest.approx(uno[0] + uno[2])
    g = (await cli.post("/rh/grupo/guardar/", headers=YO, json=b)).json()
    assert g["personas"] == 2 and g["total"] == pytest.approx(uno[0] + uno[2])
    assert (await cli.get(f"/rh/terminacion/{g['ids'][0]}/", headers=YO)).json()["total"] in uno
    # Repetirlo no los termina dos veces, ni a medias.
    b["ids"].append(fs[1]["id"])
    assert (await cli.post("/rh/grupo/guardar/", headers=YO, json=b)).status_code == 409
    assert len((await cli.post("/rh/grupo/", headers=YO, json=GRUPO)).json()) == 1
    assert (await cli.post("/rh/grupo/deshacer/", headers=YO, json={"ids": g["ids"]})).json()["personas"] == 2
    assert len((await cli.post("/rh/grupo/", headers=YO, json=GRUPO)).json()) == 3


@pytest.mark.asyncio
async def test_la_lista_del_mes_no_borra_una_salida_futura(cli):
    """Se firma hoy una salida para enero; en la lista de diciembre todavía aparece."""
    await subir(cli, lista(ANA, LUIS), corte="2026-11-30")
    fs = (await cli.post("/rh/grupo/", headers=YO, json=GRUPO)).json()
    await cli.post("/rh/grupo/guardar/", headers=YO, json={
        **GRUPO, "fecha_salida": "2027-01-15", "ids": [fs[0]["id"]]})
    r = await subir(cli, lista(ANA, LUIS), corte="2026-12-31")
    assert r["reingresos"] == []
    j = (await cli.get("/rh/?corte=2026-12-31", headers=YO)).json()
    assert j["salientes"][0]["salida"] == "2027-01-15" and j["totales"]["personas"] == 2
    # Si en la de enero, ya pasada la fecha, sigue estando, sí volvió.
    assert len((await subir(cli, lista(ANA, LUIS), corte="2027-01-31"))["reingresos"]) == 1


@pytest.mark.asyncio
async def test_el_excel_suma_lo_mismo(cli):
    from openpyxl import load_workbook
    await subir(cli, lista(ANA, LUIS), corte="2026-11-30")
    r = await cli.get("/rh/excel/?corte=2026-11-30", headers=YO)
    ws = load_workbook(io.BytesIO(r.content))["Actuarial"]
    j = (await cli.get("/rh/?corte=2026-11-30", headers=YO)).json()
    assert sum(float(ws.cell(f, c).value) for f in (4, 5) for c in (9, 11, 13, 14, 15)) == pytest.approx(
        j["totales"]["total"])
    assert ws["P6"].value == "=SUM(P4:P5)"


def test_sin_puesto_escrito_es_vacio():
    """La base trae «(sin puesto)» escrito: contarlo como un puesto más partía el headcount."""
    from app.importers.rh_importer import _texto
    assert [_texto(x) for x in ("(sin puesto)", " NA ", "N/A", "", None, "-")] == [None] * 6
    assert _texto("SALONERO ") == "SALONERO"
