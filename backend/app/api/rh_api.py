"""Personal y liquidaciones — CONFIDENCIAL.

Owner, 2026-12-16: «necesito un tab para poder calcular rápido las terminaciones…
todos los meses yo te subo los salarios del mes y la lista de los empleados. Y con
eso vamos a ir recalculando el actuarial del hotel… total aguinaldo a la fecha,
total vacaciones a la fecha, empleados nuevos, empleados salientes… headcounts por
departamento y por posiciones».

⚠️ El candado va en el ROUTER: una ruta nueva nace protegida. Nada de esto se
exporta al consolidado, a los reportes ni al conector de Claude.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import rh_servicio as srv
from app.auth import get_acceso_rh
from app.db import get_db
from app.engine.liquidacion import METODOS, MOTIVOS, fin_de_mes, r2
from app.errores import ErrorApi
from app.hotel_actual import HOTEL_ID
from app.importers.rh_importer import ArchivoIlegible, leer
from app.models.rh import (RhBitacora, RhEmpleado, RhFoto, RhLiquidacion, RhParametros,
                           RhSalario)
from app.models.user import User

router = APIRouter(prefix="/rh", tags=["rh"], include_in_schema=False,
                   dependencies=[Depends(get_acceso_rh)])


def _json(x: Any) -> Any:
    """Decimal → número con 2 decimales; fechas → ISO."""
    if isinstance(x, Decimal):
        return float(r2(x))
    if isinstance(x, date):
        return x.isoformat()
    if isinstance(x, dict):
        return {k: _json(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_json(v) for v in x]
    return x


def _anotar(db: AsyncSession, quien: User, accion: str, detalle: dict | None = None) -> None:
    db.add(RhBitacora(hotel_id=HOTEL_ID, usuario=quien.email, accion=accion, detalle=detalle))


async def _empleado(db: AsyncSession, id_: str) -> RhEmpleado:
    e = await db.get(RhEmpleado, id_)
    if e is None or e.hotel_id != HOTEL_ID:
        raise ErrorApi(404, "rh.no_encontrado")
    return e


def _corte_o_default(d: srv.Datos, corte: date | None) -> date | None:
    """Sin corte: el último cierre de mes con salarios cargados."""
    if corte:
        return corte
    um = d.ultimo_mes()
    return fin_de_mes(*um) if um else None


@router.get("/")
async def tablero(corte: date | None = None, db: AsyncSession = Depends(get_db)):
    d = await srv.Datos.de(db)
    corte = _corte_o_default(d, corte)
    if corte is None:
        return {"vacio": True, "parametros": d.parametros, "cortes": []}
    filas = d.al_corte(corte)
    cortes = srv.cortes_disponibles(d)
    evolucion = []
    for c in cortes:
        fs = filas if c["fecha"] == corte else d.al_corte(c["fecha"])
        evolucion.append({**c, **srv.totales(fs)})
    nuevos = [{"id": e.id, "codigo": e.codigo, "nombre": e.nombre, "departamento": e.departamento,
               "puesto": e.puesto, "ingreso": e.ingreso, "salario_base": e.salario_base,
               "activo": e.activo,
               "reingreso": any(am < (e.ingreso.year, e.ingreso.month)
                                for am in d.salarios.get(e.id, {}))}
              for e in d.gente if e.ingreso and e.ingreso.year == corte.year]
    liq = {}
    for q in (await db.execute(select(RhLiquidacion).order_by(RhLiquidacion.creado))).scalars():
        liq[q.empleado_id] = {"id": q.id, "total": q.total, "motivo": q.motivo}
    salientes = [{"id": e.id, "codigo": e.codigo, "nombre": e.nombre,
                  "departamento": e.departamento, "puesto": e.puesto, "ingreso": e.ingreso,
                  "salida": e.salida, "confirmada": e.salida_confirmada,
                  "motivo": e.motivo_salida, "liquidacion": liq.get(e.id)}
                 for e in d.gente if e.salida]
    ultimo = d.ultimo_mes()
    meses = sorted({am for s in d.salarios.values() for am in s})
    return _json({
        "vacio": False, "corte": corte, "cortes": cortes, "parametros": d.parametros,
        "ultimo_mes": ultimo, "ultima_lista": (d.fechas_de_listas() or [None])[-1],
        "personas": filas, "totales": srv.totales(filas),
        "por_departamento": srv.agrupar(filas, "departamento"),
        "por_puesto": srv.agrupar(filas, "puesto"),
        "evolucion": evolucion,
        "nuevos": sorted(nuevos, key=lambda x: x["ingreso"], reverse=True),
        "salientes": sorted(salientes, key=lambda x: x["salida"], reverse=True),
        "salarios": {"meses": meses, "filas": [
            {"id": e.id, "codigo": e.codigo, "nombre": e.nombre, "departamento": e.departamento,
             "activo": e.activo,
             "valores": {f"{a}-{m:02d}": [v, f] for (a, m), (v, f) in d.salarios[e.id].items()}}
            for e in d.gente if d.salarios.get(e.id)]},
    })


@router.get("/empleados/")
async def lista_corta(db: AsyncSession = Depends(get_db)):
    return [{"id": e.id, "codigo": e.codigo, "nombre": e.nombre, "activo": e.activo,
             "departamento": e.departamento, "puesto": e.puesto}
            for e in await srv.empleados(db)]


@router.get("/empleados/{id_}/")
async def ficha(id_: str, db: AsyncSession = Depends(get_db)):
    e = await _empleado(db, id_)
    ss = (await db.execute(select(RhSalario).where(RhSalario.empleado_id == id_)
                           .order_by(RhSalario.anio, RhSalario.mes))).scalars()
    return _json({c: getattr(e, c) for c in (
        "id", "codigo", "nombre", "cedula", "sexo", "nacimiento", "ingreso", "antiguedad_desde",
        "departamento", "puesto", "cuenta_bancaria", "direccion", "salario_base", "activo",
        "salida", "salida_confirmada", "motivo_salida", "nota")} | {
        "salarios": [{"anio": s.anio, "mes": s.mes, "contractual": s.contractual,
                      "devengado": s.devengado} for s in ss]})


class FichaCambio(BaseModel):
    puesto: str | None = None
    departamento: str | None = None
    ingreso: date | None = None
    antiguedad_desde: date | None = None
    salida: date | None = None
    motivo_salida: str | None = None
    nota: str | None = None


@router.patch("/empleados/{id_}/")
async def cambiar_ficha(id_: str, body: FichaCambio, quien: User = Depends(get_acceso_rh),
                        db: AsyncSession = Depends(get_db)):
    """Solo toca lo que viene en el cuerpo; `null` borra (por ejemplo, la salida)."""
    e = await _empleado(db, id_)
    cambios = body.model_dump(exclude_unset=True)
    if cambios.get("motivo_salida") and cambios["motivo_salida"] not in MOTIVOS:
        raise ErrorApi(422, "rh.valor_invalido", campo="motivo_salida")
    for k, v in cambios.items():
        setattr(e, k, (v.strip() or None) if isinstance(v, str) else v)
    if e.salida and e.ingreso and e.salida < e.ingreso:
        raise ErrorApi(422, "rh.fecha_invalida")
    if "salida" in cambios:
        e.activo, e.salida_confirmada = e.salida is None, e.salida is not None
        if e.salida is None:
            e.motivo_salida = None
    if {"puesto", "departamento"} & set(cambios):
        # La foto más reciente manda en los cortes: se corrige junto con la ficha.
        f = (await db.execute(select(RhFoto).where(RhFoto.empleado_id == id_)
                              .order_by(RhFoto.fecha.desc()).limit(1))).scalar_one_or_none()
        if f:
            f.puesto, f.departamento = e.puesto, e.departamento
    _anotar(db, quien, "FICHA", {"campos": sorted(cambios)})
    await db.commit()
    return await ficha(id_, db)


class SalarioCambio(BaseModel):
    anio: int
    mes: int
    devengado: Decimal | None = None


@router.put("/empleados/{id_}/salario/")
async def corregir_salario(id_: str, body: SalarioCambio, quien: User = Depends(get_acceso_rh),
                           db: AsyncSession = Depends(get_db)):
    """Corrige a mano lo devengado de un mes. `null` lo quita y vuelve al contractual."""
    await _empleado(db, id_)
    if not (1 <= body.mes <= 12 and 2000 < body.anio < 2100) or (body.devengado or 0) < 0:
        raise ErrorApi(422, "rh.valor_invalido", campo="mes")
    s = (await db.execute(select(RhSalario).where(
        RhSalario.empleado_id == id_, RhSalario.anio == body.anio,
        RhSalario.mes == body.mes))).scalar_one_or_none()
    if s is None:
        s = RhSalario(empleado_id=id_, anio=body.anio, mes=body.mes)
        db.add(s)
    s.devengado = None if body.devengado is None else r2(body.devengado)
    _anotar(db, quien, "SALARIO", {"anio": body.anio, "mes": body.mes})
    await db.commit()
    return await ficha(id_, db)


# ── La terminación ───────────────────────────────────────────────────────────
class Terminacion(BaseModel):
    empleado_id: str
    fecha_salida: date
    motivo: str
    preaviso_trabajado: bool = False
    #: Sin valor: el saldo de la última carga.
    vacaciones_dias: Decimal | None = None
    #: ¿Ya se le pagó el aguinaldo que cerró en noviembre? Sin valor: lo que digan los parámetros.
    aguinaldo_anterior_pagado: bool | None = None
    #: Otros montos: positivo se paga, negativo se rebaja.
    otros: Decimal = Decimal(0)
    otros_detalle: str = ""


async def _calcular(db: AsyncSession, b: Terminacion) -> dict:
    e = await _empleado(db, b.empleado_id)
    if b.motivo not in MOTIVOS:
        raise ErrorApi(422, "rh.valor_invalido", campo="motivo")
    if e.ingreso and b.fecha_salida < e.ingreso:
        raise ErrorApi(422, "rh.fecha_invalida")
    d = await srv.Datos.de(db)
    kw: dict = {"motivo": b.motivo, "preaviso_trabajado": b.preaviso_trabajado}
    if b.vacaciones_dias is not None:
        kw["vacaciones_dias"] = b.vacaciones_dias
    if b.aguinaldo_anterior_pagado is not None:
        kw["aguinaldos_pagados"] = (b.fecha_salida.year,) if b.aguinaldo_anterior_pagado else ()
    c = d.calculo(e, b.fecha_salida, **kw)
    c["otros"], c["otros_detalle"] = r2(b.otros), b.otros_detalle.strip()
    c["total"] += c["otros"]
    return _json({
        "empleado": {k: getattr(e, k) for k in (
            "id", "codigo", "nombre", "cedula", "departamento", "puesto", "ingreso",
            "antiguedad_desde", "salario_base", "cuenta_bancaria")},
        "fecha_salida": b.fecha_salida, "motivo": b.motivo,
        "preaviso_trabajado": b.preaviso_trabajado,
        "metodo_cesantia": d.parametros["metodo_cesantia"], "tc": d.parametros["tc"], **c})


@router.post("/terminacion/calcular/")
async def calcular_terminacion(body: Terminacion, db: AsyncSession = Depends(get_db)):
    return await _calcular(db, body)


@router.post("/terminacion/")
async def guardar_terminacion(body: Terminacion, quien: User = Depends(get_acceso_rh),
                              db: AsyncSession = Depends(get_db)):
    """Guarda el cálculo y marca la salida de la persona."""
    c = await _calcular(db, body)
    e = await _empleado(db, body.empleado_id)
    e.activo, e.salida, e.salida_confirmada, e.motivo_salida = (
        False, body.fecha_salida, True, body.motivo)
    q = RhLiquidacion(empleado_id=e.id, fecha_salida=body.fecha_salida, motivo=body.motivo,
                      total=Decimal(str(c["total"])), calculo=c)
    db.add(q)
    _anotar(db, quien, "TERMINACION", {"codigo": e.codigo})
    await db.commit()
    return {"id": q.id, **c}


@router.get("/terminacion/{id_}/")
async def ver_terminacion(id_: str, db: AsyncSession = Depends(get_db)):
    q = await db.get(RhLiquidacion, id_)
    if q is None:
        raise ErrorApi(404, "rh.no_encontrado")
    return {"id": q.id, **q.calculo}


@router.delete("/terminacion/{id_}/")
async def borrar_terminacion(id_: str, quien: User = Depends(get_acceso_rh),
                             db: AsyncSession = Depends(get_db)):
    """Borra el cálculo guardado. La fecha de salida de la persona no se toca."""
    q = await db.get(RhLiquidacion, id_)
    if q is None:
        raise ErrorApi(404, "rh.no_encontrado")
    await db.delete(q)
    _anotar(db, quien, "TERMINACION_BORRADA")
    await db.commit()
    return {"ok": True}


# ── La carga del mes ─────────────────────────────────────────────────────────
@router.post("/cargar/")
async def cargar(file: UploadFile = File(...), corte: date | None = Form(default=None),
                 serie: str = Form(default="contractual"), aplicar: bool = Form(default=False),
                 quien: User = Depends(get_acceso_rh), db: AsyncSession = Depends(get_db)):
    if serie not in ("contractual", "devengado"):
        raise ErrorApi(422, "rh.valor_invalido", campo="serie")
    try:
        leido = leer(await file.read(), (corte or date.today()).year)
    except ArchivoIlegible as e:
        raise ErrorApi(422, e.args[0]) from e
    r = await srv.cargar(db, leido, corte or leido.fecha or date.today(), serie)
    r["aplicado"] = aplicar
    if aplicar:
        _anotar(db, quien, "CARGA", {
            "archivo": file.filename, "tipo": r["tipo"], "corte": r["corte"],
            "serie": r["serie"], "personas": r["personas"],
            "meses": [f"{m['anio']}-{m['mes']:02d}" for m in r["meses"]],
            "nuevos": len(r["nuevos"]), "salientes": len(r["salientes"])})
        await db.commit()
    else:
        await db.rollback()
    return r


@router.get("/cargas/")
async def cargas(db: AsyncSession = Depends(get_db)):
    """Las últimas acciones: qué se subió, cuándo y quién."""
    xs = (await db.execute(select(RhBitacora).where(RhBitacora.hotel_id == HOTEL_ID)
                           .order_by(RhBitacora.cuando.desc()).limit(60))).scalars()
    return [{"cuando": b.cuando.isoformat() if b.cuando else None, "usuario": b.usuario,
             "accion": b.accion, "detalle": b.detalle} for b in xs]


class Parametros(BaseModel):
    metodo_cesantia: str | None = None
    aguinaldos_pagados: list[int] | None = None
    tc: Decimal | None = None


@router.put("/parametros/")
async def guardar_parametros(body: Parametros, quien: User = Depends(get_acceso_rh),
                             db: AsyncSession = Depends(get_db)):
    if body.metodo_cesantia is not None and body.metodo_cesantia not in METODOS:
        raise ErrorApi(422, "rh.valor_invalido", campo="metodo_cesantia")
    if body.tc is not None and body.tc <= 0:
        raise ErrorApi(422, "rh.valor_invalido", campo="tc")
    p = await db.get(RhParametros, HOTEL_ID)
    if p is None:
        p = RhParametros(hotel_id=HOTEL_ID, valores={})
        db.add(p)
    cambios = body.model_dump(exclude_unset=True)
    if cambios.get("tc") is not None:
        cambios["tc"] = float(cambios["tc"])
    p.valores = {**(p.valores or {}), **cambios}
    _anotar(db, quien, "PARAMETROS", {"campos": sorted(cambios)})
    await db.commit()
    return await srv.parametros(db)


@router.get("/excel/")
async def excel(corte: date | None = None, quien: User = Depends(get_acceso_rh),
                db: AsyncSession = Depends(get_db)):
    from app.export.rh_excel import libro
    d = await srv.Datos.de(db)
    corte = _corte_o_default(d, corte)
    if corte is None:
        raise ErrorApi(404, "rh.no_encontrado")
    contenido = libro(d, corte)
    _anotar(db, quien, "EXCEL", {"corte": corte.isoformat()})
    await db.commit()
    return Response(contenido, media_type="application/vnd.openxmlformats-officedocument"
                    ".spreadsheetml.sheet", headers={
        "Content-Disposition": f'attachment; filename="{corte}_{HOTEL_ID}_Actuarial.xlsx"',
        "Cache-Control": "no-store"})
