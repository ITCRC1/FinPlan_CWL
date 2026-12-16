# -*- coding: utf-8 -*-
"""Subir los dos reportes de Opera que sólo usa la Revisión del Mes.

Aparte de `revision_mes_api.py` a propósito: aquél sólo lee, y hay una prueba que
lo cuida. Ver `app/importers/opera_revision.py`.
"""
from __future__ import annotations

from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db import get_db
from app.errores import ErrorApi
from app.hotel_actual import HOTEL_ID, HOTEL_NAME
from app.importers import opera_revision as lector
from app.importers.registro_dep import registro_de_subida
from app.models.revision_anexo import RevisionAnexo

router = APIRouter(tags=["revision-mes"])


async def _guardar(db, tipo: str, clave: str, archivo: str | None, datos: dict, user) -> bool:
    """Guarda y dice si reemplazó a uno anterior."""
    a = (await db.execute(select(RevisionAnexo).where(
        RevisionAnexo.hotel_id == HOTEL_ID, RevisionAnexo.tipo == tipo,
        RevisionAnexo.clave == clave))).scalar_one_or_none()
    habia = a is not None
    if a is None:
        a = RevisionAnexo(hotel_id=HOTEL_ID, tipo=tipo, clave=clave)
        db.add(a)
    a.archivo, a.datos = (archivo or "")[:255], datos
    a.subido_en, a.subido_por = datetime.now(timezone.utc), getattr(user, "email", None)
    await db.commit()
    return habia


@router.post("/revision-mes/trial-balance/", dependencies=[Depends(registro_de_subida)])
async def subir_trial_balance(file: UploadFile = File(...), db: AsyncSession = Depends(get_db),
                              user=Depends(get_current_user)):
    """El Trial Balance de un día. La fecha sale del archivo."""
    try:
        r = lector.leer_trial_balance(await file.read(), HOTEL_NAME)
    except lector.ArchivoNoReconocido as e:
        raise ErrorApi(422, "revision_mes.archivo_no_reconocido", detalle=str(e)) from e
    return {**r, "reemplazo": await _guardar(db, "saldos", r["fecha"], file.filename, r, user)}


@router.post("/revision-mes/ajustes/", dependencies=[Depends(registro_de_subida)])
async def subir_ajustes(file: UploadFile = File(...), anio: int = Form(...), mes: int = Form(...),
                        db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """El reporte de ajustes con usuario. Se guardan sólo las líneas del mes pedido.

    Con otro mes adentro no se adivina: guardar noviembre por tener dos líneas de
    noviembre en un archivo de diciembre borraría el noviembre bueno.
    """
    try:
        date(anio, mes, 1)
    except ValueError as e:
        raise ErrorApi(422, "precierre.mes_invalido") from e
    try:
        filas = lector.leer_ajustes(await file.read())
    except lector.ArchivoNoReconocido as e:
        raise ErrorApi(422, "revision_mes.archivo_no_reconocido", detalle=str(e)) from e
    clave = f"{anio}-{mes:02d}"
    mias = [f for f in filas if f["f"].startswith(clave)]
    if len(mias) * 2 < len(filas) or not filas:
        hay = ", ".join(sorted({f["f"][:7] for f in filas})) or "ninguno"
        raise ErrorApi(422, "revision_mes.archivo_no_reconocido",
                       detalle=f"El reporte no es de {clave}. Meses con ajustes en el archivo: {hay}.")
    habia = await _guardar(db, "ajustes", clave, file.filename, {"filas": mias}, user)
    return {"mes": clave, "filas": len(mias), "fuera_del_mes": len(filas) - len(mias),
            "usuarios": len({f["u"] for f in mias}), "reemplazo": habia}
