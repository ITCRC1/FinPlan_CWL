# -*- coding: utf-8 -*-
"""Pre-Cierre — subir el Integrity crudo, revisarlo, y recién ahí cerrar.

## Qué resuelve

Hasta hoy el cierre mensual se armaba a mano en un libro de Excel de 104 MB en
Drive: de Integrity baja sólo la hoja `Final` hasta la columna U, y todo lo
demás —signo, tipo de cambio, departamento, división— se pedía con fórmulas
hasta que cuadrara. Recién entonces se llenaba la plantilla y se subía.

El trabajo manual era determinístico. El problema de fondo no: **la revisión de
los actuales pasaba por el ojo de una persona**, y por ahí podía entrar
cualquier cosa —una cuenta que USALI no contempla, un departamento nuevo, un
gasto que nadie presupuestó—. Si nadie lo miraba, entraba igual y el P&L
cuadraba consigo mismo.

## ⚠️ Es una antesala, no una segunda puerta

`pasar-a-final` **no escribe**. Arma la plantilla de upload con
`export/detail_excel` y se la da a `import_gl_detail`, que es el único camino
que escribe actuales en este sistema. Este repo ya se quemó con dos puertas al
mismo dato; no se abre una tercera.

Y un pre-cierre **no es un escenario**: ningún reporte lo lee. Si se filtrara
habría dos versiones del mismo mes conviviendo.
"""
from __future__ import annotations

import pathlib
import functools
import re
import unicodedata
import hashlib
import io
import json
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import StreamingResponse
import sqlalchemy as sa
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db import get_db
from app.engine import pl_engine
from app.errores import ErrorApi
from app.export import precierre_xlsx, revision_mes_xlsx as revision
from app.hotel_actual import HOTEL_ID
from app.models.actual_entry import ActualEntry
from app.importers import integrity_final
from app.revision import (nivel1_estructura, nivel2_coherencia,
                          nivel3_fuentes, nivel4_expectativa)
from app.importers.registro_dep import registro_de_subida
from app.models.department_catalog import DepartmentCatalog
from app.models.payroll_position import PayrollPosition
from app.models.payroll_concept_entry import PayrollConceptEntry
from app.models.opex_entry import OpexEntry
from app.models.precierre import Precierre, PrecierreFila, PrecierrePosicion
from app.models.scenario import Scenario
from app.textos import Idioma

router = APIRouter()

MESES = ["January", "February", "March", "April", "May", "June", "July",
         "August", "September", "October", "November", "December"]


# ─── El puente y la clasificación ─────────────────────────────────────────────

async def _puente() -> dict:
    """El mapeo Integrity → FinPlan de esta propiedad."""
    from app.seed_data import semilla_cruda
    # Sin extensión: `semilla_cruda` la agrega. Y es `_cruda` a propósito —
    # `semilla()` convierte a Decimal lo que parece número y «0113» se vuelve
    # 113: el departamento perdería el cero de adelante y dejaría de existir.
    datos = semilla_cruda("mapd_integrity")
    if not datos:
        raise ErrorApi(422, "precierre.sin_puente")
    return {d["codigo"]: d for d in datos["departamentos"]}


async def _clasificador(db: AsyncSession):
    """`destino de FinPlan → grupo del P&L`, según el catálogo.

    Devuelve `None` para los departamentos que el catálogo deja SIN grupo a
    propósito: los que se abren por cuenta (`280` Misceláneos). Ahí no se
    inventa nada — el fallback los rotularía como overhead y son ingreso.
    """
    filas = (await db.execute(select(DepartmentCatalog))).scalars().all()
    pl_engine.set_dept_catalog([{"dept_code": r.dept_code,
                                 "default_pl_group": r.default_pl_group,
                                 "parent_dept_code": r.parent_dept_code}
                                for r in filas])
    sin_grupo = {r.dept_code for r in filas if not (r.default_pl_group or "")}

    def resolver(destino: str):
        if not destino or destino in sin_grupo:
            return None
        return pl_engine.group_for_dept(destino)
    return resolver


async def _traer(db: AsyncSession, precierre_id: str) -> Precierre:
    pc = await db.get(Precierre, precierre_id)
    if pc is None:
        raise ErrorApi(404, "precierre.no_encontrado")
    return pc


async def _filas(db: AsyncSession, precierre_id: str) -> list[dict]:
    filas = (await db.execute(select(PrecierreFila).where(
        PrecierreFila.precierre_id == precierre_id))).scalars().all()
    return [{"fila": f.fila, "cuenta": f.cuenta, "cuenta_base": f.cuenta_base,
             "descripcion": f.descripcion, "depto": f.depto,
             "destino_finplan": f.destino_finplan, "grupo": f.grupo or None,
             "categoria": f.categoria, "mes_usd": f.mes_usd,
             "acumulado_usd": f.acumulado_usd,
             # Nulo en lo subido antes del 2026-09-15: no habia donde guardarlo.
             "mes_crc": f.mes_crc, "acumulado_crc": f.acumulado_crc}
            for f in filas]


# ─── Subir ────────────────────────────────────────────────────────────────────

# ─── El espejo que hace legible el borrador ───────────────────────────────────
#
# Owner, 2026-09-10: los 19 sub-tabs del cierre tienen que poder mirar el mes
# que se está revisando, sin pasarlo a Final.
#
# ⚠️ **No se toca ninguno de los ocho cargadores del P&L.** Cada uno consulta
# por `scenario_id` en sus propias tablas y no hay punto único donde
# interceptar; enseñarles una fuente nueva son ocho reescrituras y ocho
# oportunidades de que el mismo mes dé un número distinto según el sub-tab.
# El borrador se materializa en un escenario y los ocho lo leen sin saberlo.
#
# Ver migración 140 para el porqué de la bandera y sus tres límites.

#: La versión del espejo. Es un nombre y no un id: se busca por
#: (hotel, año, es_precierre), y esto es lo que se lee en pantalla.
VERSION_ESPEJO = "Pre-Cierre"


async def _espejo(db: AsyncSession, anio: int) -> Scenario:
    """El escenario espejo de este año. Se crea la primera vez y se reusa.

    **Uno por año, no uno por vuelta.** El owner avisó que «seguro se suban
    varias antes de llegar a final»: con uno por vuelta, a la quinta habría
    cinco ACTUAL del mismo año y Pre-Closing tendría que adivinar cuál mirar.
    Con uno solo, la última subida sobreescribe el mes y no hay nada que
    elegir.
    """
    esp = (await db.execute(select(Scenario).where(
        Scenario.hotel_id == HOTEL_ID, Scenario.year == anio,
        Scenario.es_precierre.is_(True)))).scalars().first()
    if esp is not None:
        return esp
    esp = Scenario(hotel_id=HOTEL_ID, year=anio, type="ACTUAL",
                   version=VERSION_ESPEJO, status="draft",
                   es_precierre=True, source_mode="imported",
                   source_file="pre-cierre", created_by="sistema")
    db.add(esp)
    await db.flush()
    return esp


#: Las columnas de mes de `ActualEntry`, en orden. Mismo vocabulario que
#: `scenarios_api._GL_MONTHS`: si se separan, la verificación leería otro mes.
_COL_MES = ["jan", "feb", "mar", "apr", "may", "jun",
            "jul", "aug", "sep", "oct", "nov", "dec"]


class EspejoNoCuadra(Exception):
    """El espejo no quedó escrito, o quedó escrito con otra plata.

    Tiene nombre propio para que la subida pueda distinguirla de un error
    cualquiera y contarla como lo que es: la razón por la que el tab de
    Pre-Closing no puede mostrar este mes.
    """


CLAVE_SIGNOS = "signo_corregido_con_el_mayor"


EN_PALABRAS = {"CRC": "colones", "USD": "USD"}      # se lee igual en los dos idiomas


async def _mayor_del_mes(db: AsyncSession, anio: int, mes: int,
                         moneda: str = "CRC") -> tuple[dict, bool] | None:
    """`({cuenta: débito − crédito en `moneda`}, exacto)` del mayor guardado, o None.

    `exacto` es que los dos reportes están en colones. Si alguno viene en dólares hay
    una conversión de por medio —la de Integrity o la de acá, con el TC de cada línea—
    y el mismo asiento no da el mismo monto al centavo.
    """
    from app.models.mayor_movimiento import MayorMovimiento as M
    neto = M.debito - M.credito
    en_dolares = func.upper(func.coalesce(M.moneda_archivo, "COL")).like("DOL%")
    tc = func.nullif(M.tc, 0)
    monto = (case((en_dolares, neto), else_=neto / tc) if moneda == "USD"
             else case((en_dolares, neto * tc), else_=neto))
    filas = (await db.execute(select(
        M.cuenta, func.sum(monto), func.max(case((en_dolares, 1), else_=0))).where(
        M.hotel_id == HOTEL_ID, M.anio == anio, M.mes == mes).group_by(M.cuenta))).all()
    if not filas:
        return None
    return ({c: Decimal(str(v or 0)) for c, v, _d in filas},
            moneda == "CRC" and not any(d for _c, _v, d in filas))


#: Cuántas veces más grande o más chico que el último mes subido se vuelve sospechoso.
#: Equivocarse de moneda es ~450 veces; un mes malo contra uno bueno no llega a diez.
ESCALA_DUDOSA = 20


async def _moneda_dudosa(db: AsyncSession, anio: int, mes: int, filas: list[dict],
                         moneda: str) -> dict | None:
    """Los datos del aviso si el mes queda fuera de escala contra el último subido, o None.

    Elegir mal la moneda no da error: da un P&L 450 veces más grande o más chico, que
    además cuadra consigo mismo. Sin otro mes contra qué medir, no se opina.
    """
    nuevo = sum((abs(f["mes_usd"]) for f in filas), Decimal(0))
    otro = (await db.execute(select(Precierre).where(
        Precierre.hotel_id == HOTEL_ID, Precierre.estado != "descartado",
        ~((Precierre.anio == anio) & (Precierre.mes == mes)))
        .order_by(Precierre.anio.desc(), Precierre.mes.desc(),
                  Precierre.creado_en.desc()))).scalars().first()
    if otro is None or not nuevo:
        return None
    previo = Decimal(str((await db.execute(select(
        func.sum(func.abs(PrecierreFila.mes_usd))).where(
        PrecierreFila.precierre_id == otro.id))).scalar() or 0))
    if not previo or previo / ESCALA_DUDOSA <= nuevo <= previo * ESCALA_DUDOSA:
        return None
    return {"elegida": EN_PALABRAS[moneda],
            "parece": EN_PALABRAS["USD" if moneda == "CRC" else "CRC"],
            "nuevo": f"{nuevo:,.0f}", "previo": f"{previo:,.0f}",
            "mes_previo": f"{otro.mes:02d}/{otro.anio}"}


async def corregir_signos_del_borrador(db: AsyncSession, pc: Precierre) -> dict:
    """Corrige con el mayor del mes las filas del borrador que entraron con el
    signo del acumulado en vez del suyo (ver `integrity_final.corregir_signos`).

    Owner, 2026-11-13, sobre octubre: «si dale» al arreglo de la regla del signo.

    Se llama al subir el Pre-Cierre Y al subir el mayor: el owner suele subirlos
    con un minuto de diferencia y en cualquier orden (octubre: el Pre-Cierre
    17:13, el mayor 17:14). Si solo corriera en una de las dos puertas, el orden
    de las subidas decidiría el resultado.

    Deja un hallazgo «aviso» en el borrador con cada cuenta corregida, para que
    se vea en la revisión, y lo reemplaza en cada vuelta (no se duplica). NO
    escribe el espejo: eso lo hace quien llama, después.
    """
    leido = await _mayor_del_mes(db, pc.anio, pc.mes, pc.moneda)
    if leido is None:
        return {"verificado": False, "motivo": "sin_mayor_del_mes", "corregidas": 0}
    mayor, exacto = leido
    holgura = Decimal(0) if exacto else integrity_final.HOLGURA_CAMBIARIA
    tc = Decimal(str(pc.tc))
    corregidas: list[dict] = []
    for modelo in (PrecierreFila, PrecierrePosicion):
        objs = (await db.execute(select(modelo).where(
            modelo.precierre_id == pc.id))).scalars().all()
        vista = [{"cuenta": o.cuenta, "mes_crc": o.mes_crc, "mes_usd": o.mes_usd,
                  "depto": getattr(o, "depto", ""), "descripcion": getattr(o, "descripcion", ""),
                  "_o": o, "_total": modelo is PrecierreFila and getattr(o, "cuenta_base", None) is not None}
                 for o in objs if o.mes_crc is not None]
        for c in integrity_final.corregir_signos(
                vista, mayor, tc, moneda=pc.moneda, holgura=holgura):
            v = c["fila"]
            v["_o"].mes_crc = v["mes_crc"]
            v["_o"].mes_usd = v["mes_usd"]
            if modelo is PrecierreFila:
                corregidas.append({**c, "_total": v["_total"]})

    # ⚠️ Sin correcciones NUEVAS no se toca el hallazgo: la segunda pasada (subir
    # el mayor después del Pre-Cierre) ya no encuentra nada que corregir —la
    # primera lo corrigió— y borrarlo dejaba el mes corregido sin el aviso que
    # dice qué se corrigió (octubre 2026, 18:09). Un Pre-Cierre nuevo arranca con
    # sus hallazgos de cero, así que un aviso viejo nunca sobrevive a otro archivo.
    if not corregidas:
        return {"verificado": True, "corregidas": 0, "cuentas": []}
    otros = [h for h in json.loads(pc.hallazgos_archivo or "[]") if h.get("clave") != CLAVE_SIGNOS]
    if corregidas:
        efecto = sum((Decimal(str(c["despues_usd"])) - Decimal(str(c["antes_usd"] or 0))
                      for c in corregidas if c["_total"]), Decimal(0))
        de_total = [c for c in corregidas if c["_total"]]
        from app.revision.hallazgo import hallazgo
        h = hallazgo(
            CLAVE_SIGNOS,
            f"{len(de_total)} cuentas entraron con el signo cambiado y se corrigieron con el mayor",
            "aviso",
            "Integrity entrega «Mes Actual» sin signo y el cargador le pone el del acumulado del "
            "año. En estas cuentas el mes fue al revés que el año (una reversa) y el mayor del "
            "mismo mes, con débito y crédito, da el mismo monto con el signo contrario: manda el "
            "mayor. Efecto en el resultado del mes (gasto +, ingreso −): "
            f"{float(efecto):,.2f} USD.",
            porque="Sin esta corrección la reversa se suma como gasto (o como ingreso) en vez de "
                   "restarse, y el mes queda mal por el doble del monto.",
            que_hacer="Revisar que cada cuenta sea una reversa real en Integrity. No hace falta "
                      "tocar el archivo: la corrección ya está en el borrador.",
            monto=efecto, nivel=2,
            referencias=[{"cuenta": c["cuenta"], "depto": c["depto"],
                          "antes_usd": float(c["antes_usd"] or 0),
                          "despues_usd": float(c["despues_usd"])} for c in de_total])
        otros.append(h.como_dict())
    pc.hallazgos_archivo = json.dumps(otros, ensure_ascii=False)
    await db.flush()
    return {"verificado": True, "corregidas": len([c for c in corregidas if c["_total"]]),
            "cuentas": [c["cuenta"] for c in corregidas if c["_total"]]}


async def _reflejar(db: AsyncSession, pc: Precierre, idioma: str) -> dict:
    """Escribe el mes del borrador en el espejo, por la puerta de siempre.

    Usa `_plantilla_para_importar` + `import_gl_detail`, igual que
    `pasar-a-final`. No hay un segundo camino de escritura: es el mismo, con
    otro destino.

    ⚠️ **Un espejo roto no puede tumbar una subida que funcionó.** El borrador
    es la fuente de verdad y ya está guardado; si esto falla, se devuelve el
    error en la respuesta y la revisión sigue disponible en su propia pantalla.
    """
    from app.api.scenarios_api import import_gl_detail

    esp = await _espejo(db, pc.anio)
    datos = await _plantilla_para_importar(db, pc)

    class _Archivo:
        filename = f"precierre_espejo_{pc.anio}_{pc.mes:02d}.xlsx"

        async def read(self):
            return datos

    # `mes_de_cierre` recorta al mes del borrador: un espejo de agosto no puede
    # tocar julio. `merge=True` deja los otros meses como estaban.
    # `confirmar_diferencias=True` a propósito: el espejo es para MIRAR, y un
    # mes que todavía no cuadra es justamente el que hay que poder mirar. El
    # bloqueo por cuadre sigue vivo donde importa, en `pasar-a-final`.
    resultado = await import_gl_detail(
        file=_Archivo(), dry_run=False, merge=True, scenario_id=esp.id,
        confirmar_diferencias=True, mes_de_cierre=pc.mes, db=db, idioma=idioma)
    bloques = resultado.get("blocks") or resultado.get("results") or []
    if not any(b.get("matched") for b in bloques):
        raise EspejoNoCuadra("el importador no apareó ninguna cuenta")

    # ── Verificar, no confiar ───────────────────────────────────────────────
    #
    # Que no haya explotado no prueba que haya escrito. Se relee lo que quedó en
    # el espejo y se compara contra el borrador: si no cuadran, esto NO se
    # escribió, por mucho que la llamada haya vuelto sin error.
    #
    # La tolerancia es de un dólar. El borrador guarda cada fila redondeada a dos
    # decimales y el espejo agrupa por (departamento, cuenta), así que unos
    # centavos de diferencia son aritmética normal — en agosto 2026, tres
    # centavos sobre 247 filas. Un dólar deja pasar eso y no deja pasar nada que
    # importe.
    del_borrador = sum((f["mes_usd"] for f in await _filas(db, pc.id)), Decimal(0))
    del_espejo = (await db.execute(select(
        func.sum(getattr(ActualEntry, _COL_MES[pc.mes - 1]))).where(
        ActualEntry.scenario_id == esp.id))).scalar() or Decimal(0)
    dif = abs(Decimal(str(del_espejo)) - del_borrador)
    if dif > Decimal("1.00"):
        raise EspejoNoCuadra(
            f"el espejo quedó en {float(del_espejo):,.2f} y el borrador dice "
            f"{float(del_borrador):,.2f} — difieren en {float(dif):,.2f}")

    return {"escenario_id": esp.id, "version": esp.version, "escrito": True,
            "total": float(del_borrador)}


@router.post("/precierre/", dependencies=[Depends(registro_de_subida)])
async def crear(
    file: UploadFile = File(...),
    tc: Decimal = Query(..., gt=0, description="Tipo de cambio CRC/USD del mes"),
    moneda: str = Query("CRC", pattern="^(CRC|USD)$",
                        description="En qué moneda vienen los montos del archivo"),
    confirmar_moneda: bool = Query(False, description="Subirlo aunque la moneda parezca otra"),
    mes: int = Query(..., ge=1, le=12),
    anio: int = Query(...),
    db: AsyncSession = Depends(get_db),
    usuario=Depends(get_current_user),
    idioma: str = Idioma,
):
    """Sube el estado de resultados CRUDO de Integrity y lo deja en revisión.

    **Subir de nuevo es el flujo normal, no la excepción.** Durante la revisión
    el mismo mes se sube muchas veces: aparece un error de posteo, se corrige en
    Integrity, se vuelve a bajar y se sube otra vez, hasta llegar al cierre
    acordado. Por eso cada subida **reemplaza** el borrador anterior sin
    preguntar — pedir confirmación en cada vuelta convertiría el camino principal
    en una molestia, y a la quinta nadie lee el aviso.

    La **moneda** la elige quien sube (owner, 2026-12-17). Con `USD` los dólares entran
    tal cual y el TC sólo sirve para calcular los colones y convertir el mayor.

    No se pierde nada: el borrador anterior queda `descartado`, con su archivo y
    su hora, y la respuesta dice a cuál reemplazó. La cuenta de vueltas es parte
    de la historia del mes.

    El **tipo de cambio es obligatorio** y no tiene default: cambia todos los
    meses y es un dato del cierre, no una constante del sistema. Inventarlo
    pondría todo el P&L a un TC que nadie decidió, y cuadraría igual.
    """
    data = await file.read()
    if not data:
        raise ErrorApi(422, "precierre.archivo_vacio")

    ya = (await db.execute(select(Precierre).where(
        Precierre.hotel_id == HOTEL_ID, Precierre.anio == anio,
        Precierre.mes == mes, Precierre.estado == "borrador"))).scalars().first()
    reemplazado = None
    if ya is not None:
        reemplazado = {"id": ya.id, "archivo": ya.archivo_nombre,
                       "subido_en": ya.creado_en.isoformat() if ya.creado_en else None}
    # ⚠️ **El borrador anterior NO se descarta todavía.** Antes se marcaba
    # `descartado` con un `flush()` acá arriba, ANTES de leer el archivo — y
    # `get_db()` no hace rollback al fallar. Si el archivo nuevo no se podía
    # leer, la subida devolvía error y el mes se quedaba SIN borrador: el
    # trabajo bueno se iba a la basura por un intento que nunca llegó a
    # reemplazarlo. Pasó con el cierre de agosto 2026.
    #
    # Se descarta más abajo, recién cuando el archivo nuevo ya se leyó.
    vueltas = len((await db.execute(select(Precierre.id).where(
        Precierre.hotel_id == HOTEL_ID, Precierre.anio == anio,
        Precierre.mes == mes))).all()) + 1

    puente = await _puente()
    grupo_de = await _clasificador(db)
    try:
        leido = integrity_final.leer(data, tc, puente, grupo_de, moneda)
    except integrity_final.FormatoInesperado as e:
        raise ErrorApi(422, "precierre.formato", detalle=str(e))
    if not confirmar_moneda:
        duda = await _moneda_dudosa(db, anio, mes, leido["filas"], moneda)
        if duda:
            raise ErrorApi(409, "precierre.moneda_dudosa", **duda)

    # El archivo nuevo se leyó: ahora sí el anterior queda reemplazado.
    if ya is not None:
        ya.estado = "descartado"
        await db.flush()

    # ── Los hallazgos DEL ARCHIVO se calculan ahora ─────────────────────────
    #
    # Los niveles 1 y 2 dependen de lo que el lector descarta —las filas sin
    # cuenta, el subdetalle, los departamentos que el puente no traduce— y eso
    # no se guarda. Recalcularlos después exigiría volver a leer el archivo, que
    # ya no está. Los niveles 3 y 4 sí se recalculan en cada consulta: dependen
    # de los auxiliares y de los escenarios, que cambian.
    from app.engine.recalculate import load_active_account_mappings
    resolver = pl_engine.construir_resolvedor(await load_active_account_mappings(db))

    def linea_de(depto: str, cuenta: str) -> str:
        regla, _como = resolver(depto, cuenta)
        return (regla or {}).get("report_line_code", "") if regla else ""

    def como_de(depto: str, cuenta: str) -> tuple[str, str]:
        """La línea Y por qué camino se llegó a ella.

        `linea_de` sola no alcanza para el hallazgo de renglón prestado: una
        cuenta que resuelve por descarte TIENE línea, así que por ahí se ve
        igual que una bien mapeada. La diferencia está en el `como`.
        """
        regla, como = resolver(depto, cuenta)
        return ((regla or {}).get("report_line_code", "") if regla else "",
                como or "")

    fuentes = {r.dept_code for r in
               (await db.execute(select(DepartmentCatalog).where(
                   DepartmentCatalog.is_allocation_source.is_(True)))).scalars().all()}
    vistas = await _cuentas_de_meses_anteriores(db, anio, mes)
    del_archivo = (
        nivel1_estructura.revisar(leido["filas"], linea_de=linea_de,
                                  como_de=como_de,
                                  sin_mapeo=leido["sin_mapeo"],
                                  vistas_antes=vistas)
        + nivel2_coherencia.revisar(leido["filas"], tc=tc,
                                    sin_cuenta=leido["sin_cuenta"],
                                    subdetalle=leido["subdetalle"],
                                    fuentes_de_reparto=fuentes))

    pc = Precierre(hotel_id=HOTEL_ID, anio=anio, mes=mes, tc=tc, moneda=moneda,
                   hallazgos_archivo=json.dumps(
                       [h.como_dict() for h in del_archivo], ensure_ascii=False),
                   archivo_nombre=(file.filename or "")[:255],
                   # El checksum se guarda para poder decir DE QUE archivo salió
                   # este mes. El anti-reimport NO vive acá: lo hace
                   # `registro_de_subida`, enganchado en el decorador, que es UN
                   # mecanismo para las veinticuatro puertas y no veinticuatro.
                   checksum=hashlib.sha256(data).hexdigest(),
                   subido_por=getattr(usuario, "email", "") or "")
    db.add(pc)
    await db.flush()
    for f in leido["filas"]:
        db.add(PrecierreFila(
            precierre_id=pc.id, fila=f["fila"], cuenta=f["cuenta"],
            cuenta_base=f["cuenta_base"], descripcion=f["descripcion"][:200],
            depto=f["depto"], destino_finplan=f["destino_finplan"],
            grupo=f["grupo"] or "", categoria=f["categoria"],
            mes_usd=f["mes_usd"], acumulado_usd=f["acumulado_usd"],
            # El colón TAL COMO VIENE DEL MAYOR. El importador siempre lo tuvo
            # —es de donde sale el dólar— y hasta hoy lo tiraba. Ver la nota del
            # modelo: `usd × tc` no lo reconstruye.
            mes_crc=f.get("mes_crc"), acumulado_crc=f.get("acumulado_crc")))
    # La planilla abierta por POSICIÓN — el tercer nivel de las cuentas 6.
    #
    # No entra a ningún total: el nivel `concepto-departamento` de arriba ya
    # suma esta misma plata. Se guarda para poder abrirla por quién la cobra
    # (owner, 2026-09-10). Ver `PrecierrePosicion`.
    for pz in leido.get("posiciones", []):
        db.add(PrecierrePosicion(
            precierre_id=pc.id, fila=pz["fila"], cuenta=pz["cuenta"],
            cuenta_base=pz["cuenta_base"], posicion=pz["posicion"],
            depto=pz["depto"], destino_finplan=pz["destino_finplan"],
            descripcion=pz["descripcion"][:200], mes_usd=pz["mes_usd"],
            mes_crc=pz.get("mes_crc")))
    await db.commit()

    # El signo del mes contra el mayor del mismo mes, ANTES del espejo: el
    # espejo y «Pasar a Final» leen estas filas. Si falla, la subida ya está.
    try:
        signos = await corregir_signos_del_borrador(db, pc)
        await db.commit()
    except Exception as e:            # noqa: BLE001 — no puede tumbar la subida
        await db.rollback()
        await db.refresh(pc)          # el rollback lo vence, y abajo se vuelve a leer
        signos = {"verificado": False, "motivo": "error", "error": str(e)[:300], "corregidas": 0}

    # El espejo, para que los 19 sub-tabs puedan mirar este mes sin pasarlo a
    # Final. Si falla, la subida ya está: se dice y se sigue.
    espejo: dict = {"escrito": False, "error": None}
    try:
        espejo = await _reflejar(db, pc, idioma)
        await db.commit()
    except Exception as e:            # noqa: BLE001 — ver docstring de _reflejar
        await db.rollback()
        await db.refresh(pc)          # sin esto la respuesta moría en 500 y el aviso no llegaba
        espejo = {"escrito": False, "error": str(e)[:300]}

    # Control del Budget: con el gasto del día ya cargado, avisar a los
    # responsables de lo que se pasó. En segundo plano y sin poder tumbar nada.
    from app.api.control_budget_api import lanzar_avisos
    lanzar_avisos(anio)

    return {"id": pc.id, "anio": anio, "mes": mes, "tc": float(tc), "moneda": moneda,
            "filas": len(leido["filas"]), "espejo": espejo,
            # A cuál reemplazó y cuántas vueltas lleva el mes. Reemplazar sin
            # decirlo sería pisar en silencio; decirlo lo vuelve historia.
            "reemplaza_a": reemplazado, "vuelta": vueltas,
            # Las cuentas que entraron con el signo del acumulado y el mayor corrigió.
            "signos": signos,
            # Los departamentos que nadie mapeó, CON su monto: sin eso no hay
            # forma de saber si es ruido o si falta media operación.
            "sin_mapeo": [{"depto": x["depto"], "mes_usd": float(x["mes_usd"]),
                           "cuentas": x["cuentas"][:8]}
                          for x in leido["sin_mapeo"]],
            "hallazgos": [h.como_dict() for h in del_archivo]}


async def _cuentas_de_meses_anteriores(db: AsyncSession, anio: int, mes: int) -> set:
    """`(cuenta_base, depto)` de los meses ya pasados por Pre-Cierre este año.

    Es contra lo que se decide si una cuenta es NUEVA. Se miran los borradores y
    los pasados a final: un mes que se revisó cuenta como visto aunque todavía no
    se haya cerrado."""
    filas = (await db.execute(
        select(PrecierreFila.cuenta_base, PrecierreFila.depto)
        .join(Precierre, Precierre.id == PrecierreFila.precierre_id)
        .where(Precierre.hotel_id == HOTEL_ID, Precierre.anio == anio,
               Precierre.mes < mes,
               Precierre.estado.in_(("borrador", "pasado_a_final"))))).all()
    return {(c, d) for c, d in filas}


# ─── Ver ──────────────────────────────────────────────────────────────────────

@router.get("/precierre/")
async def listar(db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    """Las vueltas, **la más nueva primero**.

    ⚠️ El orden tiene que incluir `creado_en`. Sin él, entre las vueltas del
    MISMO mes el orden lo decidía Postgres —o sea, ninguno— y la pantalla, que
    muestra sólo las primeras ocho, podía dejar afuera el borrador vivo.

    Owner, 2026-09-11, con diez vueltas de agosto: los ocho chips decían
    «descartado» y no había forma de abrir el que estaba en revisión. Parecía
    que la subida no se había aplicado; se había aplicado y no se podía ver.

    `id` de segundo criterio: dos vueltas del mismo segundo existen —subir dos
    veces seguidas es el flujo normal acá— y empatar volvería a dejar el orden
    en manos del motor.
    """
    filas = (await db.execute(select(Precierre).where(
        Precierre.hotel_id == HOTEL_ID).order_by(
        Precierre.anio.desc(), Precierre.mes.desc(),
        Precierre.creado_en.desc(), Precierre.id.desc()))).scalars().all()
    return {"precierres": [
        {"id": p.id, "anio": p.anio, "mes": p.mes, "estado": p.estado,
         "tc": float(p.tc), "moneda": p.moneda, "archivo": p.archivo_nombre,
         "subido_por": p.subido_por,
         "creado_en": p.creado_en.isoformat() if p.creado_en else None,
         "hallazgos_abiertos": p.hallazgos_abiertos} for p in filas]}


@router.get("/precierre/{precierre_id}/")
async def detalle(precierre_id: str,
                  moneda: str = Query("USD", pattern="^(USD|CRC)$",
                                      description="En qué moneda ver la hoja"),
                  db: AsyncSession = Depends(get_db),
                  _=Depends(get_current_user)):
    """La hoja de revisión del mes, en la misma forma que el tab del owner.

    ## `moneda=CRC` — la misma hoja, tal como viene del mayor

    Owner, 2026-09-15: *«qué tal si queremos ver pre-cierre en colones
    también… una vez subido, una parte donde yo pueda verlo en CRC o en USD»*.

    No es una conversión de la pantalla: son los colones que trajo Integrity,
    guardados fila por fila (ver `PrecierreFila.mes_crc`). Por eso el total en
    colones cuadra contra el mayor al céntimo, cosa que `usd × tc` no haría.

    `hay_crc` dice si esta vuelta los tiene. Las subidas anteriores al
    2026-09-15 no, y la hoja sale en cero: la pantalla lo avisa en vez de
    mostrar un cero que se leería como «no hubo movimiento». Se arregla
    subiendo el mes otra vez.
    """
    pc = await _traer(db, precierre_id)
    filas = await _filas(db, precierre_id)
    campo = "mes_crc" if moneda == "CRC" else "mes_usd"
    hay_crc = any(f.get("mes_crc") is not None for f in filas)
    valores = revision.valores_completos(filas, campo)
    return {
        "id": pc.id, "anio": pc.anio, "mes": pc.mes, "estado": pc.estado,
        "tc": float(pc.tc),
        # La que trajo el archivo. Si fue USD, los colones de la hoja son calculados.
        "moneda_archivo": pc.moneda,
        "moneda": moneda,
        # ⚠️ Con `moneda=CRC` y `hay_crc=false` la hoja viene en CERO. No es un
        # error ni un mes vacío: es una vuelta subida antes de que hubiera dónde
        # guardar el colón.
        "hay_crc": hay_crc,
        "hoja": [{"fila": f, "etiqueta": e, "clave": c,
                  "actual": float(valores.get(c, 0)) if c else None}
                 for f, e, c in revision.PLAN],
        "filas": len(filas),
    }


# ─── Qué cambió respecto de la vuelta anterior ────────────────────────────────
#
# Owner, 2026-09-10: «necesito tener la opción de subir N cantidad de veces» ·
# «y que el sistema me diga qué cambió versus lo que estaba».
#
# La revisión es iterativa por diseño: se sube, se mira, se corrige el posteo en
# Integrity, se vuelve a subir. Lo que faltaba era cerrar el lazo — decir qué se
# movió entre una vuelta y la siguiente, para no tener que compararlo a ojo
# contra la vuelta anterior que ya no está en pantalla.

#: Por debajo de esto no es un cambio, es la división por el tipo de cambio.
#: Los montos se guardan con seis decimales a propósito (ver el modelo).
RUIDO = Decimal("0.01")


@router.get("/precierre/{anio}/{mes}/espejo/")
async def espejo_al_dia(anio: int, mes: int, db: AsyncSession = Depends(get_db),
                        _=Depends(get_current_user)):
    """¿El tab de Pre-Closing está mostrando ESTA subida, o una anterior?

    ## Por qué existe

    Pre-Closing no lee el borrador: lee el **espejo**, un escenario aparte que
    se escribe después de guardar. Esa escritura puede fallar, y al fallar no
    rompe nada visible — la subida responde bien, el borrador queda con los
    números nuevos, y el tab sigue mostrando los viejos. Nadie se entera.

    Owner, 2026-09-11: *«me da la impresión que a veces subo y los cambios no se
    reflejan»* · *«necesito que cada vez que suba se aplique… sino no haga nada
    con ese tab»*.

    No se puede lograr que una escritura nunca falle. Lo que sí se puede es que
    **el tab no pueda mentir**: se comparan los dos totales y, si no coinciden,
    la pantalla lo dice en vez de dibujar números viejos como si tal cosa.

    ## Compara PLATA, no una marca

    Un sello —«este espejo salió de la subida X»— se puede quedar pegado aunque
    la escritura haya entrado a medias. El total del mes no: si el espejo tiene
    otra plata que el borrador, algo pasó, sea lo que sea.

    Tolerancia de un dólar, por la misma razón que en `_reflejar`: el redondeo a
    dos decimales de cada fila da centavos de diferencia — tres, sobre 247 filas,
    en agosto 2026.
    """
    if not 1 <= mes <= 12:
        raise ErrorApi(422, "precierre.mes_invalido")
    pc = (await db.execute(select(Precierre).where(
        Precierre.hotel_id == HOTEL_ID, Precierre.anio == anio,
        Precierre.mes == mes, Precierre.estado.in_(("borrador", "pasado_a_final")))
        .order_by(Precierre.creado_en.desc(), Precierre.id.desc()))).scalars().first()
    if pc is None:
        return {"anio": anio, "mes": mes, "hay_borrador": False, "al_dia": True}

    filas = await _filas(db, pc.id)
    del_borrador = sum((f["mes_usd"] for f in filas), Decimal(0))
    sin_dept = sum((f["mes_usd"] for f in filas if not f["destino_finplan"]), Decimal(0))
    esp = (await db.execute(select(Scenario).where(
        Scenario.hotel_id == HOTEL_ID, Scenario.year == anio,
        Scenario.es_precierre.is_(True)))).scalars().first()
    del_espejo = Decimal(0)
    if esp is not None:
        del_espejo = Decimal(str((await db.execute(select(
            func.sum(getattr(ActualEntry, _COL_MES[mes - 1]))).where(
            ActualEntry.scenario_id == esp.id))).scalar() or 0))
    dif = del_espejo - del_borrador
    return {
        "anio": anio, "mes": mes, "hay_borrador": True,
        # Lo que no puede entrar al espejo: departamentos que FinPlan no conoce.
        "sin_departamento": float(sin_dept),
        "al_dia": bool(esp is not None and abs(dif) <= Decimal("1.00")),
        "borrador": {"id": pc.id, "archivo": pc.archivo_nombre, "tc": float(pc.tc),
                     "subido_en": pc.creado_en.isoformat() if pc.creado_en else None,
                     "total": float(del_borrador)},
        "espejo": {"id": esp.id if esp else None, "total": float(del_espejo)},
        "diferencia": float(dif),
    }


@router.get("/precierre/{precierre_id}/cambios/")
async def cambios(precierre_id: str,
                  contra: str = Query("", description="id de la vuelta contra la "
                                      "que comparar; vacío = la anterior"),
                  db: AsyncSession = Depends(get_db),
                  _=Depends(get_current_user)):
    """Qué cambió respecto de OTRA subida del MISMO mes.

    Se compara cuenta por cuenta, que es la llave del mayor. Tres clases de
    cambio, y las tres importan por razones distintas:

    * **movidas** — la cuenta está en las dos y el monto cambió. Es la
      corrección que se fue a buscar.
    * **nuevas** — aparecieron. Un posteo que faltaba, o una cuenta que nadie
      esperaba: por eso se listan aunque el monto sea chico.
    * **ausentes** — estaban y ya no. ⚠️ Es la más peligrosa: un renglón que
      desaparece no hace ruido en ningún total, porque el total también baja.

    Si es la primera vuelta del mes, `anterior` viene en `null` y las tres
    listas vacías: no hay contra qué comparar y no se inventa una base.

    ## Contra CUÁL vuelta

    Por defecto, la inmediatamente anterior. Pero `contra` permite elegir
    cualquiera del mismo mes, y eso es lo que vuelve útil la comparación cuando
    el mes lleva muchas vueltas.

    Owner, 2026-09-11, con veintiuna vueltas de agosto: las dos últimas tenían
    el mismo archivo y el mismo TC, así que la comparación decía «sin cambios»
    —y tenía razón—, mientras el cambio que le importaba (el TC de 453,06 a
    453,68) había quedado cinco vueltas atrás. *«No lo veo… la diferencia.»*

    La lista de vueltas contra las que se puede comparar viaja en `vueltas`, así
    que la pantalla no tiene que ir a buscarla aparte.
    """
    pc = await _traer(db, precierre_id)

    # Las otras vueltas del mismo mes, la más nueva primero. Se devuelven
    # siempre: son las opciones del selector.
    hermanas = (await db.execute(
        select(Precierre)
        .where(Precierre.hotel_id == pc.hotel_id, Precierre.anio == pc.anio,
               Precierre.mes == pc.mes, Precierre.id != pc.id)
        .order_by(Precierre.creado_en.desc(), Precierre.id.desc()))).scalars().all()
    vueltas = [{"id": h.id, "archivo": h.archivo_nombre, "estado": h.estado,
                "tc": h.tc, "moneda": h.moneda,
                "creado_en": h.creado_en.isoformat() if h.creado_en else None}
               for h in hermanas]

    if contra:
        prev = next((h for h in hermanas if h.id == contra), None)
        if prev is None:
            raise ErrorApi(404, "precierre.vuelta_desconocida")
    else:
        # La anterior EN EL TIEMPO, no cualquiera: comparar contra una posterior
        # daría los deltas al revés y nadie lo notaría.
        prev = next((h for h in hermanas
                     if h.creado_en and pc.creado_en and h.creado_en <= pc.creado_en),
                    None)

    if prev is None:
        return {"precierre_id": precierre_id, "anterior": None, "vueltas": vueltas,
                "movidas": [], "nuevas": [], "ausentes": [],
                "total_antes": None, "total_ahora": None, "delta_total": None}

    def por_cuenta(filas):
        return {f["cuenta"]: f for f in filas}

    ahora = por_cuenta(await _filas(db, pc.id))
    antes = por_cuenta(await _filas(db, prev.id))

    movidas, nuevas, ausentes = [], [], []
    for cuenta, f in ahora.items():
        viejo = antes.get(cuenta)
        if viejo is None:
            nuevas.append({**_resumen(f), "mes_usd_antes": None})
        elif abs(f["mes_usd"] - viejo["mes_usd"]) >= RUIDO:
            movidas.append({**_resumen(f),
                            "mes_usd_antes": viejo["mes_usd"],
                            "delta": f["mes_usd"] - viejo["mes_usd"]})
    for cuenta, viejo in antes.items():
        if cuenta not in ahora:
            ausentes.append({**_resumen(viejo), "mes_usd_antes": viejo["mes_usd"],
                             "mes_usd": Decimal("0")})

    # El orden es por tamaño del movimiento: lo que más plata mueve, primero.
    movidas.sort(key=lambda x: -abs(x["delta"]))
    nuevas.sort(key=lambda x: -abs(x["mes_usd"]))
    ausentes.sort(key=lambda x: -abs(x["mes_usd_antes"]))

    total_antes = sum((f["mes_usd"] for f in antes.values()), Decimal("0"))
    total_ahora = sum((f["mes_usd"] for f in ahora.values()), Decimal("0"))

    # ── El P&L lado a lado ──────────────────────────────────────────────────
    #
    # Owner, 2026-09-11: «espero ver una tabla comparativa y la varianza».
    #
    # La comparación por CUENTA de arriba contesta «qué se movió» —es la que
    # sirve para ir a buscar el posteo—, pero no se lee de un vistazo: son
    # códigos del mayor. Esto es la misma hoja de revisión que él mira a ojo
    # (Rooms, F&B, … GOP, Net Profit), con las dos vueltas al lado y la
    # varianza en plata y en porcentaje.
    #
    # Se calcula con `valores_completos`, el mismo que arma la pestaña «Month
    # review». Si se calculara distinto, las dos pestañas podrían discrepar
    # sobre el mismo mes y no habría forma de saber cuál creer.
    v_antes = revision.valores_completos(list(antes.values()))
    v_ahora = revision.valores_completos(list(ahora.values()))
    hoja = []
    for fila_, etiqueta, clave in revision.PLAN:
        if not clave:
            # Los títulos de sección viajan igual: sin ellos la tabla pierde la
            # estructura que hace que se lea sola.
            hoja.append({"fila": fila_, "etiqueta": etiqueta, "clave": None,
                         "antes": None, "ahora": None, "var": None, "var_pct": None})
            continue
        a = Decimal(str(v_antes.get(clave, 0) or 0))
        b = Decimal(str(v_ahora.get(clave, 0) or 0))
        var = b - a
        hoja.append({
            "fila": fila_, "etiqueta": etiqueta, "clave": clave,
            "antes": float(a), "ahora": float(b), "var": float(var),
            # Sin base no hay porcentaje. Devolver 100% o infinito seria
            # inventar una variacion que nadie puede interpretar.
            "var_pct": (float(var / abs(a)) if a else None),
        })

    return {
        "precierre_id": precierre_id,
        "hoja": hoja,
        "vueltas": vueltas,
        "anterior": {"id": prev.id, "archivo": prev.archivo_nombre,
                     "estado": prev.estado, "tc": prev.tc,
                     "creado_en": prev.creado_en.isoformat() if prev.creado_en else None},
        "tc_cambio": (pc.tc != prev.tc),
        "moneda_cambio": (pc.moneda != prev.moneda),
        "movidas": movidas, "nuevas": nuevas, "ausentes": ausentes,
        "total_antes": total_antes, "total_ahora": total_ahora,
        "delta_total": total_ahora - total_antes,
    }


def _resumen(f: dict) -> dict:
    """Lo mínimo para identificar la fila en pantalla y poder ir a mirarla."""
    return {"cuenta": f["cuenta"], "descripcion": f["descripcion"],
            "depto": f["depto"], "categoria": f["categoria"],
            "fila": f["fila"], "mes_usd": f["mes_usd"]}


@router.get("/precierre/{precierre_id}/hoja.xlsx")
async def hoja(precierre_id: str, db: AsyncSession = Depends(get_db),
               _=Depends(get_current_user)):
    """La hoja de revisión, con el layout exacto del tab que el owner revisa a
    ojo — mismas filas, mismas columnas, mismas etiquetas."""
    pc = await _traer(db, precierre_id)
    valores = revision.valores_desde_precierre(await _filas(db, precierre_id))
    wb = revision.construir(MESES[pc.mes - 1], pc.anio, {}, valores)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    nombre = f"Revision_{MESES[pc.mes - 1]}_{pc.anio}.xlsx"
    return StreamingResponse(
        buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'})


def _sin_revisar(stats: dict, noches_opera, comp: dict) -> list[str]:
    """Los cruces que esta corrida NO pudo hacer, y por qué.

    Se listan aunque no sea culpa de nadie. Una lista de hallazgos vacía puede
    significar «está todo bien» o «no se miró nada», y desde afuera se ven igual.
    """
    faltan = []
    # Todavía sin conectar: el mayor contra los auxiliares del mes. Los chequeos
    # están escritos y probados (`nivel3_fuentes`), pero falta identificar de
    # dónde sale la planilla y el checkbook de un mes de ACTUALES — los que hay
    # hoy cuelgan de un escenario, y un pre-cierre no es un escenario.
    faltan.append("planilla contra el mayor (falta conectar el auxiliar del mes)")
    faltan.append("checkbook de gastos contra el mayor (idem)")
    if not stats:
        faltan.append("coherencia de las estadísticas (no se cargaron)")
    if noches_opera is None:
        faltan.append("noches contra Opera (no se pasó el dato)")
    if "forecast" not in comp:
        faltan.append("varianzas contra el Forecast (no hay uno marcado como "
                      "vigente para el año)")
    if "budget" not in comp:
        faltan.append("varianzas contra el Budget (no hay Budget del año)")
    return faltan


async def _valores_de_escenario(db: AsyncSession, escenario, mes: int) -> dict:
    """El P&L de un escenario en las MISMAS claves que la hoja de revisión."""
    from app.engine import recalculate as recalc
    lineas = await recalc.compute_pl_month(db, escenario, mes)
    return revision.valores_desde_lineas_pl(
        {ln.line_code: ln.amount_usd for ln in lineas})


async def _comparativos(db: AsyncSession, anio: int, mes: int) -> dict:
    """El Forecast vigente y el Budget del año, si existen.

    El Forecast es el marcado `is_current_forecast` — el vivo. Si no hay
    ninguno, no se elige uno por descarte: comparar contra un forecast que nadie
    designó daría varianzas que no significan nada.
    """
    escs = (await db.execute(select(Scenario).where(
        Scenario.year == anio))).scalars().all()
    fcst = next((e for e in escs
                 if e.type == "FORECAST" and e.is_current_forecast), None)
    bud = next((e for e in escs if e.type == "BUDGET"), None)
    out = {}
    if fcst is not None:
        out["forecast"] = {"escenario": f"{fcst.type} {fcst.version}",
                           "valores": await _valores_de_escenario(db, fcst, mes)}
    if bud is not None:
        out["budget"] = {"escenario": f"{bud.type} {bud.version}",
                         "valores": await _valores_de_escenario(db, bud, mes)}
    return out


@router.get("/precierre/{precierre_id}/hallazgos/")
async def hallazgos(
    precierre_id: str,
    umbral_monto: Decimal = Query(nivel4_expectativa.UMBRAL_MONTO, ge=0),
    umbral_pct: Decimal = Query(nivel4_expectativa.UMBRAL_PCT, ge=0),
    rooms_disponibles: int | None = Query(None),
    rooms_ocupadas: int | None = Query(None),
    huespedes: int | None = Query(None),
    noches_opera: int | None = Query(None),
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    """El informe de la revisión — varianzas y discrepancias, los cuatro niveles.

    **Ninguno rechaza la carga.** Bloquear es potestad de los cuatro controles de
    la verificación, y de nadie más: un hallazgo que rechazara enseñaría a
    esquivarlo. Lo que se pide es que no se calle nada.

    Los del **archivo** (niveles 1 y 2) se calcularon al subir y se leen tal
    cual. Los de **contexto** (3 y 4) se recalculan acá, porque los auxiliares y
    los escenarios cambian — y porque los umbrales se ajustan sin volver a subir.
    """
    pc = await _traer(db, precierre_id)
    filas = await _filas(db, precierre_id)
    del_archivo = json.loads(pc.hallazgos_archivo or "[]")

    stats = {k: v for k, v in (("rooms_disponibles", rooms_disponibles),
                               ("rooms_ocupadas", rooms_ocupadas),
                               ("huespedes", huespedes)) if v is not None}
    valores = revision.valores_completos(filas)
    contexto = nivel3_fuentes.revisar(
        filas, stats=stats,
        ingreso_habitaciones=valores.get("rev.Rooms"),
        noches_opera=noches_opera)

    comp = await _comparativos(db, pc.anio, pc.mes)
    contexto += nivel4_expectativa.revisar(
        valores,
        forecast=comp.get("forecast", {}).get("valores"),
        budget=comp.get("budget", {}).get("valores"),
        umbral_monto=umbral_monto, umbral_pct=umbral_pct)

    todos = del_archivo + [h.como_dict() for h in contexto]
    orden = {"critico": 0, "aviso": 1, "info": 2}
    todos.sort(key=lambda h: (orden.get(h["gravedad"], 9), -abs(h["monto"])))
    return {
        "id": pc.id, "anio": pc.anio, "mes": pc.mes,
        "umbrales": {"monto": float(umbral_monto), "pct": float(umbral_pct)},
        "comparativos": {k: v["escenario"] for k, v in comp.items()},
        "hallazgos": todos,
        "resumen": {g: len([h for h in todos if h["gravedad"] == g])
                    for g in ("critico", "aviso", "info")},
        # ⚠️ Lo que NO se pudo mirar, dicho. Importa tanto como el hallazgo:
        # «no se revisó» y «está bien» se ven IGUAL en una lista vacía, y esa
        # confusión es justo la que este módulo viene a eliminar.
        "sin_revisar": _sin_revisar(stats, noches_opera, comp),
    }


def _descarga(contenido: bytes, nombre: str) -> StreamingResponse:
    return StreamingResponse(
        io.BytesIO(contenido),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'})


@router.get("/precierre/{precierre_id}/detalle.xlsx")
async def detalle_xlsx(precierre_id: str, db: AsyncSession = Depends(get_db),
                       _=Depends(get_current_user)):
    """El mes en el formato ESTÁNDAR de FinPlan — el mismo que la app baja y
    vuelve a leer.

    Se edita y se sube por la puerta de siempre (`import-gl-detail`), sin pasar
    por Pre-Cierre. Es también el archivo que `pasar-a-final` le va a dar al
    importador: una sola forma del dato, no dos parecidas.
    """
    from app.engine.recalculate import load_active_account_mappings
    pc = await _traer(db, precierre_id)
    filas = await _filas(db, precierre_id)
    valores = revision.valores_completos(filas)

    resolver = pl_engine.construir_resolvedor(await load_active_account_mappings(db))

    def linea_de(depto: str, cuenta: str) -> str:
        regla, _como = resolver(depto, cuenta)
        return (regla or {}).get("report_line_code", "") if regla else ""

    nombres = {r.dept_code: r.dept_name for r in
               (await db.execute(select(DepartmentCatalog))).scalars().all()}
    etiqueta = f"Actual {pc.anio}"
    datos = precierre_xlsx.plantilla_finplan(pc.mes, pc.anio, etiqueta, filas,
                                             valores, nombres, linea_de)
    return _descarga(datos, f"Detalle_{MESES[pc.mes - 1]}_{pc.anio}.xlsx")


@router.get("/precierre/{precierre_id}/filas.xlsx")
async def filas_xlsx(precierre_id: str, db: AsyncSession = Depends(get_db),
                     _=Depends(get_current_user)):
    """El detalle traducido, con la fila del Excel de origen de cada número."""
    pc = await _traer(db, precierre_id)
    datos = precierre_xlsx.filas_editables(await _filas(db, precierre_id))
    return _descarga(datos, f"Traducido_{MESES[pc.mes - 1]}_{pc.anio}.xlsx")


@router.get("/precierre/listado.xlsx")
async def listado_xlsx(db: AsyncSession = Depends(get_db),
                       _=Depends(get_current_user)):
    """Las vueltas de cada mes: quién subió qué, cuándo, y en qué quedó."""
    filas = (await db.execute(select(Precierre).where(
        Precierre.hotel_id == HOTEL_ID).order_by(
        Precierre.anio.desc(), Precierre.mes.desc(),
        Precierre.creado_en.desc()))).scalars().all()
    datos = precierre_xlsx.listado([
        {"anio": p.anio, "mes": p.mes, "estado": p.estado, "tc": p.tc, "moneda": p.moneda,
         "archivo": p.archivo_nombre, "subido_por": p.subido_por,
         "creado_en": p.creado_en.strftime("%Y-%m-%d %H:%M") if p.creado_en else "",
         "hallazgos_abiertos": p.hallazgos_abiertos} for p in filas])
    return _descarga(datos, "Pre-cierres.xlsx")


async def _plantilla_para_importar(db: AsyncSession, pc: Precierre) -> bytes:
    """El mes en el formato estándar de FinPlan, listo para el importador.

    Es EXACTAMENTE el mismo archivo que baja `detalle.xlsx`. Que sean el mismo
    importa: lo que se revisa y lo que se escribe no pueden ser dos cosas
    parecidas.
    """
    from app.engine.recalculate import load_active_account_mappings
    filas = await _filas(db, pc.id)
    valores = revision.valores_completos(filas)
    resolver = pl_engine.construir_resolvedor(await load_active_account_mappings(db))

    def linea_de(depto: str, cuenta: str) -> str:
        regla, _como = resolver(depto, cuenta)
        return (regla or {}).get("report_line_code", "") if regla else ""

    nombres = {r.dept_code: r.dept_name for r in
               (await db.execute(select(DepartmentCatalog))).scalars().all()}
    return precierre_xlsx.plantilla_finplan(
        pc.mes, pc.anio, f"Actual {pc.anio}", filas, valores, nombres, linea_de)


@router.get("/precierre/{precierre_id}/contra-actual/")
async def contra_actual(
    precierre_id: str,
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    """¿Quedó escrito lo mismo que revisé? Línea por línea.

    Owner, 2026-09-16: *«dejá una mejoría»*. Esta es: que la pregunta
    **«¿quedó igual que lo que revisé?»** la conteste la aplicación, en vez de
    un cálculo a mano cada vez.

    Compara el borrador —lo que se ve en la pantalla de revisión— contra los dos
    destinos que escribe el mismo camino:

    * **el espejo**, que es lo que miran los sub-tabs de Pre-Closing;
    * **el ACTUAL**, que es donde queda el mes cuando se pasa a final.

    ## Por qué los dos

    Porque fallan distinto. La subida escribe el borrador y después el espejo, y
    **no es todo-o-nada**: si el espejo falla, el borrador queda igual y la
    respuesta lo dice — pero un rato después nadie se acuerda. Esto lo vuelve
    una pregunta que se puede hacer en cualquier momento.

    Y el ACTUAL responde la otra mitad: que pasar a final no haya cambiado nada
    en el camino.

    ## La comparación

    El borrador se agrupa por `(destino_finplan, cuenta_base)` —el departamento
    de FinPlan y la cuenta de cuatro dígitos— y el destino por
    `actual_rows_for_month`, que es **lo que leen todos los reportes**. No es
    una tercera forma de sumar: es la del borrador contra la de los reportes.

    Verificado contra producción con setiembre 2026: 195 pares de (departamento,
    cuenta) en los dos lados, **195 coinciden, cero difieren**.

    ⚠️ Tolerancia de un centavo. El borrador guarda seis decimales y el destino
    cuatro; exigir igualdad exacta marcaría el redondeo como diferencia, que es
    el mismo error que disparaba el 409 de la plantilla.
    """
    from collections import defaultdict

    from app.engine import recalculate as recalc
    from app.api.gasto_por_clase_api import CUENTAS_DE_REPARTO, EXCLUIR_DE_GASTO
    from app.engine.recalculate import load_active_account_mappings
    from app.importers.gl_detail_importer import excluida_del_archivo

    # ⚠️ **La pregunta que de verdad importa: ¿cambió de RENGLÓN?**
    #
    # Una cuenta distinta no siempre mueve plata. En agosto 2026 el borrador
    # tenía `0152/4500` y el ACTUAL `0152/4400`: códigos distintos que el mapeo
    # manda a la MISMA línea —`REV_TRANSPORTATION`—, así que el P&L dice lo
    # mismo. Pero `0165/4316` (REV_RETAIL) contra `0151/4304` (REV_TIENDA) sí
    # cambia el renglón, y ahí la plata se movió de línea.
    #
    # Sin separarlas, las dos se ven igual de graves y el cuadro no se usa.
    resolver = pl_engine.construir_resolvedor(await load_active_account_mappings(db))

    def linea_de(dept: str, cuenta: str) -> str:
        regla, _como = resolver(dept, cuenta)
        return (regla or {}).get("report_line_code", "") if regla else ""

    #: Dos centavos. El borrador guarda seis decimales y el destino cuatro, y
    #: cada par (departamento, cuenta) es la suma de hasta cientos de filas
    #: redondeadas: la deriva se acumula. Medido en setiembre 2026, el peor par
    #: difiere en UN centavo (6021 de Administracion, 1.723,33 contra 1.723,34).
    #:
    #: Exigir igualdad exacta marcaria el redondeo como diferencia — el mismo
    #: error que disparaba el 409 de la plantilla, y por el que
    #: `candado_meses.TOLERANCIA` existe.
    TOLERANCIA = 0.02
    pc = await _traer(db, precierre_id)

    izq: dict[tuple, float] = defaultdict(float)
    desc: dict[tuple, str] = {}
    for f in (await db.execute(select(PrecierreFila).where(
            PrecierreFila.precierre_id == pc.id))).scalars().all():
        k = (f.destino_finplan or "", str(f.cuenta_base or ""))
        izq[k] += float(f.mes_usd or 0)
        desc.setdefault(k, f.descripcion or "")
    izq = {k: v for k, v in izq.items() if abs(v) > TOLERANCIA}

    async def comparar(scenario) -> dict:
        if scenario is None:
            return {"hay": False, "motivo": "no existe ese escenario"}
        espejo_mode = bool(getattr(scenario, "es_precierre", False))
        der: dict[tuple, float] = defaultdict(float)
        for r in await recalc.actual_rows_for_month(db, scenario.id, pc.mes):
            der[(str(r.get("dept_code") or ""), str(r["account_code"]))] +=                 float(r["amount"] or 0)
        der = {k: v for k, v in der.items() if abs(v) > TOLERANCIA}

        if not der:
            # ⚠️ Decir que el destino esta vacio, y no listar 195 diferencias.
            # Un mes que todavia no se paso a final no tiene 195 problemas:
            # tiene uno, y es que no se paso. Medido en setiembre 2026: contra
            # el ACTUAL salian 195 «solo en el borrador», que es ruido con
            # forma de hallazgo.
            return {"hay": True, "vacio": True,
                    "escenario": f"{scenario.type} {scenario.version} {scenario.year}",
                    "scenario_id": scenario.id,
                    "motivo": f"{scenario.type} {scenario.version} no tiene nada "
                              f"escrito en el mes {pc.mes}",
                    "pares_borrador": len(izq), "pares_destino": 0,
                    "coinciden": 0, "difieren": 0, "cuadra": False,
                    "total_borrador": round(sum(izq.values()), 2),
                    "total_destino": 0.0, "diferencias": [], "recortado": False}

        # ⚠️ **La regla permanente de allocation.** Fuera del espejo, las clases
        # 5/6/7 de Cafeteria y Lavanderia —y el credito 4999— NO entran al
        # destino: `ALLOCATION_EXCLUDE` las deja fuera a proposito. Compararlas
        # igual marcaria esas lineas como diferencia TODOS los meses.
        #
        # Medido en agosto 2026: de 44 diferencias contra el ACTUAL, la mayoria
        # eran esto. Una revision que llora lobo todos los meses deja de
        # mirarse, y entonces el dia que tenga razon tampoco.
        def fuera_del_destino(k) -> bool:
            if espejo_mode:
                return False
            # Las clases 5/6/7 de los departamentos de allocation…
            if excluida_del_archivo(k[0], k[1]):
                return True
            # …y su CREDITO de reparto, que es clase 4 y por eso no lo agarra la
            # regla de arriba. Fuera del espejo tampoco entra al destino.
            return k[1] in CUENTAS_DE_REPARTO and k[0] in EXCLUIR_DE_GASTO

        difs = []
        omitidas = 0
        for k in sorted(set(izq) | set(der)):
            if fuera_del_destino(k):
                omitidas += 1
                continue
            a, b = izq.get(k, 0.0), der.get(k, 0.0)
            if abs(a - b) <= TOLERANCIA:
                continue
            difs.append({
                "dept_code": k[0], "cuenta": k[1],
                "descripcion": desc.get(k, ""),
                "linea_pl": linea_de(k[0], k[1]),
                "borrador": round(a, 2), "destino": round(b, 2),
                "diferencia": round(a - b, 2),
                "donde": ("solo en el borrador" if abs(b) <= TOLERANCIA
                          else "solo en el destino" if abs(a) <= TOLERANCIA
                          else "distinto monto"),
            })
        difs.sort(key=lambda x: -abs(x["diferencia"]))

        # Y el mismo saldo agrupado por LÍNEA del P&L. Si una línea queda en
        # cero, las diferencias de adentro son de código y no de plata: el
        # renglón dice lo mismo. Si no queda en cero, la plata se movió.
        por_linea: dict[str, float] = defaultdict(float)
        for x in difs:
            por_linea[x["linea_pl"] or "(sin línea)"] += x["diferencia"]
        lineas = sorted(
            ({"linea_pl": L, "diferencia": round(v, 2)}
             for L, v in por_linea.items() if abs(v) > 1.0),
            key=lambda x: -abs(x["diferencia"]))
        #: Un dolar es la tolerancia de la casa para este tipo de comparacion
        #: —la misma que usa la verificacion de `_reflejar`—. Las de centavos se
        #: siguen LISTANDO, para que nada se esconda, pero no tumban el «cuadra»:
        #: un mes que difiere en dos centavos no es un mes con un problema.
        relevantes = [x for x in difs if abs(x["diferencia"]) > 1.0]
        return {
            "hay": True,
            "escenario": f"{scenario.type} {scenario.version} {scenario.year}",
            "scenario_id": scenario.id,
            "pares_borrador": len(izq), "pares_destino": len(der),
            # Las de allocation no son ni coincidencia ni diferencia: no se
            # comparan. Se dicen aparte para que el total siga sumando.
            "omitidas_por_allocation": omitidas,
            "coinciden": len(set(izq) | set(der)) - len(difs) - omitidas,
            "difieren": len(difs),
            "difieren_relevantes": len(relevantes),
            "cuadra": not relevantes,
            "total_borrador": round(sum(izq.values()), 2),
            "total_destino": round(sum(der.values()), 2),
            # Se recortan a 200: una lista de miles no se revisa, y si hay miles
            # el problema no es cuál línea sino que no se escribió nada.
            "diferencias": difs[:200],
            "recortado": len(difs) > 200,
            #: Las líneas del P&L que de verdad cambiaron de monto. Vacía
            #: significa que todo lo de arriba es diferencia de CÓDIGO: el
            #: estado de resultados dice lo mismo.
            "lineas_movidas": lineas,
        }

    espejo = await _espejo(db, pc.anio)
    actual = (await db.execute(select(Scenario).where(
        Scenario.hotel_id == pc.hotel_id, Scenario.year == pc.anio,
        Scenario.type == "ACTUAL",
        sa.or_(Scenario.es_precierre.is_(False),
               Scenario.es_precierre.is_(None))))).scalars().first()

    return {
        "precierre_id": pc.id, "anio": pc.anio, "mes": pc.mes,
        "estado": pc.estado,
        "archivo": pc.archivo_nombre,
        "espejo": await comparar(espejo),
        "actual": await comparar(actual),
    }


@router.post("/precierre/{precierre_id}/pasar-a-final/")
async def pasar_a_final(
    precierre_id: str,
    dry_run: bool = Query(False, description="Sólo reporta qué se escribiría"),
    confirmar_diferencias: bool = Query(
        False, description="Escribir aunque la verificación no cuadre"),
    db: AsyncSession = Depends(get_db),
    usuario=Depends(get_current_user),
    idioma: str = Idioma,
):
    """Declara el mes final y lo escribe.

    ## No escribe acá

    Arma la plantilla estándar y se la da a `import_gl_detail`, que es **el
    único camino que escribe actuales en este sistema**. Este repo ya se quemó
    con dos puertas al mismo dato: el pre-cierre es una antesala, no un atajo.

    De ahí salen gratis las protecciones que ese importador ya tiene: la
    verificación por buckets que bloquea si ingresos, GOP, EBITDA o utilidad
    neta no cuadran contra el detalle; el recorte al mes de cierre; y la negativa
    a escribir una fila con monto y sin cuenta.

    ## Los hallazgos abiertos no lo impiden — pero quedan escritos

    Ninguno bloquea: bloquear enseñaría a esquivarlos. Pero al pasar a final se
    guarda **con cuántos se cerró el mes y cuáles eran**. Ignorar uno es una
    decisión, y una decisión sin registro no se puede revisar después.
    """
    pc = await _traer(db, precierre_id)
    if pc.estado == "pasado_a_final":
        raise ErrorApi(409, "precierre.ya_paso_a_final")
    if pc.estado == "descartado":
        raise ErrorApi(409, "precierre.esta_descartado")

    datos = await _plantilla_para_importar(db, pc)

    # El importador de siempre. Se le pasa `mes_de_cierre` para que escriba SOLO
    # este mes y descarte el resto — un pre-cierre es de un mes, no de un año.
    from app.api.scenarios_api import import_gl_detail

    class _Archivo:
        """Lo mínimo que `import_gl_detail` necesita de un `UploadFile`."""
        filename = f"precierre_{pc.anio}_{pc.mes:02d}.xlsx"

        async def read(self):
            return datos

    resultado = await import_gl_detail(
        file=_Archivo(), dry_run=dry_run, merge=True, scenario_id=None,
        confirmar_diferencias=confirmar_diferencias,
        mes_de_cierre=pc.mes, db=db, idioma=idioma)

    if dry_run:
        return {"dry_run": True, "importacion": resultado}

    # ⚠️ Que haya devuelto 200 no quiere decir que haya escrito.
    #
    # `import_gl_detail` empareja cada bloque del archivo con un escenario por
    # (tipo, año). Si no encuentra ninguno —no existe el ACTUAL del año, o se
    # renombró— **no falla**: devuelve el bloque con `matched: null` y sigue.
    # Marcar el mes como final ahí sería declarar un cierre que no ocurrió, y el
    # pre-cierre quedaría cerrado con la base intacta.
    bloques = resultado.get("blocks") or resultado.get("results") or []
    if not any(b.get("matched") for b in bloques):
        raise ErrorApi(409, "precierre.sin_escenario_destino",
                       anio=pc.anio,
                       bloques=", ".join(str(b.get("label") or "?") for b in bloques))

    # Con cuántos hallazgos abiertos se cerró el mes, y cuáles.
    abiertos = json.loads(pc.hallazgos_archivo or "[]")
    pc.hallazgos = json.dumps(abiertos, ensure_ascii=False)
    pc.hallazgos_abiertos = len(abiertos)
    pc.estado = "pasado_a_final"
    pc.pasado_por = getattr(usuario, "email", "") or ""
    pc.pasado_en = datetime.now(timezone.utc)
    await db.commit()
    return {"id": pc.id, "estado": pc.estado,
            "hallazgos_abiertos": pc.hallazgos_abiertos,
            "importacion": resultado}


@router.delete("/precierre/{precierre_id}/")
async def descartar(precierre_id: str, db: AsyncSession = Depends(get_db),
                    _=Depends(get_current_user)):
    """Se marca descartado, no se borra: queda la traza de que se intentó."""
    pc = await _traer(db, precierre_id)
    if pc.estado == "pasado_a_final":
        raise ErrorApi(409, "precierre.ya_paso_a_final")
    pc.estado = "descartado"
    await db.commit()
    return {"id": pc.id, "estado": pc.estado}


# ⚠️ El año y el mes van en el PATH, no en el query.
#
# `/precierre/{precierre_id}/` se registra antes que esto, y FastAPI resuelve
# por orden: una ruta `/precierre/planilla-por-posicion/` habría entrado por
# ahí con `precierre_id="planilla-por-posicion"` y contestado 404 sin que nada
# dijera por qué.
#: Los conceptos de nómina, tal como los escribe Integrity al principio de la
#: descripción. No es una lista de adorno: es lo que hay que quitar para que
#: quede el nombre del puesto. Integrity escribe el mismo concepto de varias
#: formas —«SALARIES AND WAGES» y «SALARY AND WAGES»—, así que no se puede
#: deducir de un prefijo común: se declara.
_CONCEPTOS_AL_FRENTE = (
    "SALARIES AND WAGES", "SALARY AND WAGES", "WAGES AND SALARIES",
    "OVERTIME", "DAYS OFF LAB", "DAY OFF", "WORKED HOLIDAYS", "DISABILITIES",
    "COMMISSIONS", "CCSS", "SOCIAL SECURITY", "13TH SALARY", "AGUINALDO",
    "OCCUPATIONAL HAZARDS", "OCCUPATIONAL RISKS OF THE",
    "PROVISION VACATIONS", "PROVISION VACATION", "VACATIONS TAKEN",
    "CAFETERIA", "NOTICE AND SEVERANCE", "SEVERANCE", "INCENTIVE BONUS",
    "HOUSING", "TRANSPORTATION", "OTHER BENEFITS",
)


def _sin_el_concepto(descripcion: str) -> str:
    """La descripción del asiento sin el concepto de nómina adelante.

    «SALARIES AND WAGES FRONT DESK AGENT» → «FRONT DESK AGENT».
    «OVERTIME» → «» (esa fila no nombra a nadie).
    """
    t = " ".join((descripcion or "").split())
    arriba = t.upper()
    for c in sorted(_CONCEPTOS_AL_FRENTE, key=len, reverse=True):
        if arriba.startswith(c):
            return t[len(c):].strip(" -/")
    return t


@functools.lru_cache(maxsize=1)
def _catalogo_de_posiciones() -> dict[str, str]:
    """`501` → «FRONT DESK AGENT / RECEPTIONIST».

    Sale de `seed_data/posiciones_integrity.json`, extraído de la hoja
    `Planning` del catálogo del grupo. Es un ARCHIVO y no un join porque el
    checkbook de planilla de la app usa su propio código de posición
    (`0112-01`) — owner, 2026-09-10: *«acá en planning se nombra la posición
    pero tiene otro control»*. Los dos sistemas no comparten espacio de
    códigos.
    """
    from app.seed_data import semilla_del_grupo
    try:
        return (semilla_del_grupo("posiciones_integrity") or {})["posiciones"]
    except Exception:      # noqa: BLE001 — sin catálogo se cae al nombre del mayor
        return {}


def _llave_de_puesto(nombre: str) -> str:
    """El nombre del puesto, normalizado para poder aparearlo entre versiones.

    ⚠️ Se aparea por NOMBRE y no por código, y eso hay que decirlo.

    El Actual trae la posición del mayor de Integrity —el tercer nivel,
    `501`—. El Budget y el Forecast se SUBEN con el código del checkbook
    (`0112-01`): owner, 2026-09-10, *«acá en planning se nombra la posición
    pero tiene otro control»*. Los dos sistemas no comparten espacio de
    códigos, así que aparear por número emparejaría puestos distintos **sin
    fallar** — el modo de falla más caro que tiene esta app.

    Lo único que comparten es cómo se llama el puesto. Se normaliza lo que
    varía sin cambiar el significado —mayúsculas, tildes, dobles espacios,
    barras y guiones— y nada más: «Reservations Agent» y «RESERVATIONS AGENT»
    son el mismo puesto; «Reservations Agent Supervisora» NO lo es, y tiene que
    seguir sin serlo.
    """
    t = unicodedata.normalize("NFKD", (nombre or "").strip().upper())
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"[/\-]+", " ", t)
    return " ".join(t.split())


async def _planilla_por_cuenta_dep(
        db: AsyncSession, scenario_id: str,
        meses: set[int]) -> dict[tuple[str, str], float]:
    """{(departamento, cuenta): monto} de una versión del checkbook.

    ⚠️ Este corte NO necesita aparear nada: el departamento y la cuenta son
    los mismos en los dos sistemas. Por eso es el que se muestra en los
    subtotales, y el del puesto —que sí depende de que el nombre coincida—
    queda para la línea de detalle.

    Owner, 2026-09-10, viendo la columna de Budget en cero: *«por qué no está
    acá al menos el total»*. Tenía razón: que el nombre del puesto no apareje
    no es razón para no mostrar lo que sí se sabe.
    """
    from app.api.consulta_api import CONCEPTOS
    out: dict[tuple[str, str], float] = {}
    for e in (await db.execute(select(PayrollConceptEntry).where(
            PayrollConceptEntry.scenario_id == scenario_id))).scalars().all():
        if (e.month or 0) not in meses:
            continue
        dep = (e.dept_code or "").strip()
        for campo, codigo, _r in CONCEPTOS:
            v = getattr(e, campo, None)
            if v:
                k = (dep, codigo)
                out[k] = out.get(k, 0.0) + float(v)
    return out


async def _planilla_por_puesto(db: AsyncSession, scenario_id: str,
                               meses: set[int]) -> dict[tuple[str, str], float]:
    """{(cuenta, llave de puesto): monto} de una versión del checkbook.

    Es el mismo corte que el del mayor —cuenta × puesto— armado desde
    `PayrollConceptEntry`, que es de donde sale el reporte de planilla por
    departamento. Misma fuente, mismo filtro: si saliera de otro lado, los dos
    cuadros dirían cosas distintas.
    """
    from app.api.consulta_api import CONCEPTOS

    posiciones = {p.id: p for p in (await db.execute(select(PayrollPosition).where(
        PayrollPosition.scenario_id == scenario_id))).scalars().all()}
    out: dict[tuple[str, str], float] = {}
    for e in (await db.execute(select(PayrollConceptEntry).where(
            PayrollConceptEntry.scenario_id == scenario_id))).scalars().all():
        if (e.month or 0) not in meses:
            continue
        p = posiciones.get(e.position_id)
        # La posición sintética del GL no nombra a nadie: no se puede aparear.
        if p is None or (p.position_code or "").strip() == "GL":
            continue
        llave = _llave_de_puesto(p.position_name)
        if not llave:
            continue
        for campo, codigo, _rotulo in CONCEPTOS:
            v = getattr(e, campo, None)
            if v:
                k = (codigo, llave)
                out[k] = out.get(k, 0.0) + float(v)
    return out


@router.get("/precierre/planilla-por-posicion/{anio}/{mes}/")
async def planilla_por_posicion(
    anio: int,
    mes: int,
    scenarios: str = Query("", description="ids a comparar, separados por coma"),
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    """La planilla del mes en revisión, abierta por DEPARTAMENTO · CUENTA · POSICIÓN.

    Owner, 2026-09-10: *«le metemos departamento, cuenta y posición — la
    posición en las cuentas 6 es el tercer nivel»* · *«eso solo para actuales
    del mes»* · *«y pones el nombre de la posición»*.

    Sale del BORRADOR más reciente de ese mes, que es lo que significa «los
    actuales del mes» en esta pantalla: lo último que se subió, todavía sin
    pasar a Final.

    ⚠️ **No es un total nuevo, es el mismo abierto.** Las filas suman
    exactamente la planilla del nivel cuenta — verificado sobre agosto 2026:
    244 filas, US$227.497,60, al centavo. Por eso el `total` viaja aparte y la
    pantalla no lo recalcula sumando lo que dibuja.

    Un mes subido ANTES de la migración 143 no tiene este detalle: se llena al
    leer el archivo. La respuesta lo dice con `hay_detalle: false` en vez de
    devolver una tabla vacía que parecería «no hubo planilla».
    """
    pc = (await db.execute(select(Precierre).where(
        Precierre.hotel_id == HOTEL_ID, Precierre.anio == anio,
        Precierre.mes == mes).order_by(
        Precierre.creado_en.desc()))).scalars().first()
    if pc is None:
        return {"anio": anio, "mes": mes, "precierre_id": None,
                "hay_detalle": False, "filas": [], "total": 0.0,
                "motivo": "sin_borrador"}

    # ⚠️ SOLO las cuentas 6. La tabla guarda el tercer nivel de las clases
    # 5, 6 y 7 —es el mismo segmento— y sin este filtro este reporte mostraba
    # tambien el gasto: planilla y opex mezclados en el mismo cuadro.
    #
    # Paso de verdad. La consulta se escribio cuando la tabla solo tenia
    # cuentas 6, y al ampliar el lector a las 5 y 7 (para Opex x Detalle) no
    # se ajusto el filtro. El owner lo vio en pantalla: «ahora tengo planilla y
    # gastos opex, en que momento los metimos».
    filas = (await db.execute(select(PrecierrePosicion).where(
        PrecierrePosicion.precierre_id == pc.id,
        PrecierrePosicion.cuenta_base >= 6000,
        PrecierrePosicion.cuenta_base < 7000).order_by(
        PrecierrePosicion.destino_finplan, PrecierrePosicion.cuenta_base,
        PrecierrePosicion.posicion))).scalars().all()

    nombres = {d.dept_code: d.dept_name for d in
               (await db.execute(select(DepartmentCatalog))).scalars().all()}
    from app.api.consulta_api import CONCEPTOS
    rotulo_cuenta = {c: r for _campo, c, r in CONCEPTOS}
    catalogo_pos = _catalogo_de_posiciones()

    # El nombre que trae el propio mayor, para los códigos que el catálogo no
    # tiene.
    #
    # ⚠️ Solo de la línea de SALARIO (6000). Es la que nombra el puesto —
    # «SALARIES AND WAGES ROOM ATTENDANT»—; las demás repiten el concepto
    # («OVERTIME») o traen variantes que no son un puesto («13th Sal
    # Mandatory»), y ésa, por ser más larga, le ganaría al nombre de verdad.
    del_mayor: dict[str, str] = {}
    for f in filas:
        if f.cuenta_base != 6000:
            continue
        n = _sin_el_concepto(f.descripcion)
        if n and len(n) > len(del_mayor.get(f.posicion, "")):
            del_mayor[f.posicion] = n

    # ── Las otras versiones, al lado ─────────────────────────────────────
    #
    # Owner, 2026-09-10: *«hay una forma de poner el detalle a la par de Budget
    # y Forecast; estos fueron SUBIDOS, no se generaron por auxiliares»*. Tenía
    # razón: su planilla está por puesto en `PayrollConceptEntry`, no salió de
    # drivers. Se aparea por NOMBRE del puesto — ver `_llave_de_puesto`.
    comparar: dict[str, dict[tuple[str, str], float]] = {}
    por_cuenta: dict[str, dict[tuple[str, str], float]] = {}
    abre: dict[str, bool] = {}
    etiquetas: dict[str, str] = {}
    for sid in [x.strip() for x in scenarios.split(",") if x.strip()]:
        esc = await db.get(Scenario, sid)
        if esc is None:
            continue
        etiquetas[sid] = f"{esc.year} · {esc.type} {esc.version}".strip()
        comparar[sid] = await _planilla_por_puesto(db, sid, {mes})
        por_cuenta[sid] = await _planilla_por_cuenta_dep(db, sid, {mes})
        # ¿Esta version tiene puestos de verdad, o solo la posicion
        # sintetica del GL? Ver la nota de `_llave_detalle`.
        abre[sid] = bool(comparar[sid])

    def _llave_fila(f) -> tuple[str, str]:
        return (str(f.cuenta_base or ""),
                _llave_de_puesto(catalogo_pos.get(f.posicion)
                                 or del_mayor.get(f.posicion, "")))

    # ── Lo que la planilla tiene y NINGUNA posición cobra ─────────────────
    #
    # Owner, 2026-09-10: *«que pegue a un vistazo»*.
    #
    # El detalle por posición sale del mayor y suma US$227.497,60 en agosto; el
    # tab Payroll x Cuenta dice US$251.819,00. La diferencia son los
    # US$24.321,93 de la 6025 Cafetería, que **no existe en el archivo de
    # Integrity**: no es planilla posteada, es el reparto de cafetería que el
    # sistema carga a cada departamento. Nadie la cobra, así que no tiene
    # posición — y por eso el detalle no podía llegar al total.
    #
    # En vez de dejar dos números sin explicación, se agrega la línea que
    # falta, rotulada. Repartirla entre las posiciones habría hecho que el
    # total pegara inventando plata que nadie cobró: eso sí sería mentir.
    #
    # El faltante se mide contra la MISMA fuente que usa Payroll x Cuenta
    # —`PayrollConceptEntry` del espejo—, así que los dos tabs cierran en el
    # mismo número por construcción y no por coincidencia.
    cubierto: dict[tuple[str, str], Decimal] = {}
    for f in filas:
        k = (f.destino_finplan, str(f.cuenta_base or ""))
        cubierto[k] = cubierto.get(k, Decimal("0")) + f.mes_usd

    sin_posicion: list[dict] = []
    esp = (await db.execute(select(Scenario).where(
        Scenario.hotel_id == HOTEL_ID, Scenario.year == anio,
        Scenario.es_precierre.is_(True)))).scalars().first()
    if esp is not None:
        from app.api.consulta_api import CONCEPTOS
        rotulo = {c: r for _campo, c, r in CONCEPTOS}
        total_mes: dict[tuple[str, str], Decimal] = {}
        for e in (await db.execute(select(PayrollConceptEntry).where(
                PayrollConceptEntry.scenario_id == esp.id,
                PayrollConceptEntry.month == mes))).scalars().all():
            for campo, codigo, _r in CONCEPTOS:
                v = getattr(e, campo, None)
                if v:
                    k = ((e.dept_code or "").strip(), codigo)
                    total_mes[k] = total_mes.get(k, Decimal("0")) + Decimal(str(v))
        for (dep, cta), total in sorted(total_mes.items()):
            resto = total - cubierto.get((dep, cta), Decimal("0"))
            if abs(resto) < Decimal("0.005"):
                continue
            sin_posicion.append({
                "dept_code": dep,
                "dept_name": nombres.get(dep, dep),
                "depto_integrity": "",
                "cuenta": cta,
                "cuenta_nombre": rotulo_cuenta.get(cta, ""),
                "posicion": "",
                "posicion_nombre": "",
                "cuenta_completa": "",
                "fila": 0,
                "monto": round(float(resto), 2),
                "sin_posicion": True,
            })

    vistas = {_llave_fila(f) for f in filas}
    # Lo que una versión tiene y el mes NO: se dice, no se esconde. Un puesto
    # presupuestado que este mes no se pagó es justo lo que hay que ver.
    sin_pareja = []
    for sid, mapa in comparar.items():
        for (cta, llave), monto in sorted(mapa.items()):
            if (cta, llave) not in vistas and abs(monto) >= 0.005:
                sin_pareja.append({"scenario_id": sid, "version": etiquetas[sid],
                                   "cuenta": cta, "puesto": llave,
                                   "monto": round(monto, 2)})

    return {
        "anio": anio, "mes": mes, "precierre_id": pc.id,
        "subido": pc.creado_en.isoformat() if pc.creado_en else "",
        "hay_detalle": bool(filas),
        "motivo": "" if filas else "borrador_sin_detalle",
        # ⚠️ El total de cada versión sale del corte por CUENTA, no de sumar
        # los puestos que aparearon: si un nombre no coincide, el total del
        # presupuesto no puede cambiar por eso.
        "comparar": [{"scenario_id": sid, "version": etiquetas[sid],
                      "total": round(sum(por_cuenta[sid].values()), 2),
                      "abre_detalle": bool(abre.get(sid))}
                     for sid in comparar],
        # Lo que se sabe SIN aparear: por (departamento, cuenta) y por
        # departamento. Es lo que se muestra en los subtotales.
        "otros_por_cuenta": {
            f"{dep}|{cta}": {sid: round(m.get((dep, cta), 0.0), 2)
                             for sid, m in por_cuenta.items()}
            for dep, cta in {k for m in por_cuenta.values() for k in m}},
        "otros_por_depto": {
            dep: {sid: round(sum(v for (d, _c), v in m.items() if d == dep), 2)
                  for sid, m in por_cuenta.items()}
            for dep in {d for m in por_cuenta.values() for (d, _c) in m}},
        "sin_pareja": sin_pareja,
        "filas": [{
            "dept_code": f.destino_finplan,
            "dept_name": nombres.get(f.destino_finplan, f.destino_finplan),
            "depto_integrity": f.depto,
            "cuenta": str(f.cuenta_base or ""),
            "cuenta_nombre": rotulo_cuenta.get(str(f.cuenta_base or ""), ""),
            "posicion": f.posicion,
            # ⚠️ El NOMBRE de la posición, no la descripción del asiento.
            #
            # Owner, 2026-09-10: *«en algún lugar tenés el nombre de la
            # posición; que donde diga Name vaya la posición y no ese texto
            # repetitivo»*. Tenía razón: el mayor repite el concepto en cada
            # fila («SALARIES AND WAGES FRONT DESK AGENT», «OVERTIME FRONT DESK
            # AGENT»), y el concepto ya está en su propia columna.
            #
            # El orden importa: manda el CATÁLOGO —el mismo nombre para el
            # mismo puesto en todos los departamentos y meses—; si no lo tiene,
            # el que traiga el mayor; y si tampoco, se muestra el código solo.
            # Inventar un nombre sería peor que no tenerlo.
            "posicion_nombre": (catalogo_pos.get(f.posicion)
                                or del_mayor.get(f.posicion, "")),
            # La descripción cruda se conserva para el tooltip: es la prueba de
            # de dónde salió el número.
            "descripcion": f.descripcion,
            "cuenta_completa": f.cuenta,
            "fila": f.fila,
            "monto": round(float(f.mes_usd), 2),
            # Lo mismo en las otras versiones, apareado por cuenta + puesto.
            "otros": {sid: round(mapa.get(_llave_fila(f), 0.0), 2)
                      for sid, mapa in comparar.items()},
            "sin_posicion": False,
        } for f in filas] + [
            {**r, "otros": {sid: 0.0 for sid in comparar}} for r in sin_posicion],
        # El total incluye lo que ninguna posición cobra: así pega con Payroll
        # x Cuenta de un vistazo, que es lo que el owner pidió.
        "total": round(float(sum(f.mes_usd for f in filas))
                       + sum(r["monto"] for r in sin_posicion), 2),
        "total_con_posicion": round(float(sum(f.mes_usd for f in filas)), 2),
        "total_sin_posicion": round(sum(r["monto"] for r in sin_posicion), 2),
    }


#: Un cero en la comparacion de una sub-linea significa «esta version
#: presupuesto cero aca». Cuando la version **no abre el tercer nivel**, eso es
#: falso: no presupuesto cero, presupuesto al nivel de la cuenta y no mas abajo.
#:
#: ⚠️ Es la misma regla que ya aplica `detalle_celda_api`: *«La version que no
#: abrio NO va en cero: no va»*. Estas dos puertas la violaban.
#:
#: Medido el 2026-10-09 contra setiembre: **405 celdas de comparacion en cero**
#: —316 de planilla y 89 de gasto— y las 405 significaban «no hay tercer
#: nivel», no «es cero». Las causas, distintas por clase:
#:
#: * **Gasto.** Ningun escenario trae la serie 800-810 que usa Integrity: los
#:   Forecast 2026 y el ACTUAL traen el detalle VACIO y los Budget 2027 usan
#:   otra numeracion (005-011).
#: * **Planilla.** Los conceptos de 2026 cuelgan todos de la posicion sintetica
#:   `GL` «(Actual GL)», que no nombra a nadie. El Budget Final tiene 94
#:   posiciones y solo 11 con conceptos, las 11 sinteticas.
#:
#: Mientras el presupuesto no se construya al tercer nivel, la columna de la
#: sub-linea no puede comparar. Decirlo es lo unico honesto que se puede hacer
#: desde el codigo.


def _llave_detalle(v) -> str:
    """El código de detalle, normalizado. `800` de un lado y `800` del otro.

    A diferencia del puesto, acá SÍ se aparea por código: el checkbook de gasto
    usa las subcuentas 800-810 (CLAUDE.md §19.2) y el tercer nivel de Integrity
    usa la misma numeración. Es la misma llave en los dos sistemas, no dos que
    se parecen.
    """
    t = str(v or "").strip()
    return str(int(t)) if t.isdigit() else t


async def _gasto_por_detalle_del_checkbook(
        db: AsyncSession, scenario_id: str, mes: int) -> dict[tuple[str, str, str], float]:
    """{(depto, cuenta, detalle): monto} del checkbook de OPEX de una versión."""
    col = ["jan", "feb", "mar", "apr", "may", "jun",
           "jul", "aug", "sep", "oct", "nov", "dec"][mes - 1]
    out: dict[tuple[str, str, str], float] = {}
    for e in (await db.execute(select(OpexEntry).where(
            OpexEntry.scenario_id == scenario_id))).scalars().all():
        v = float(getattr(e, col, 0) or 0)
        if not v:
            continue
        k = ((e.dept_code or "").strip(), (e.account_code or "").strip(),
             _llave_detalle(e.detail_code))
        out[k] = out.get(k, 0.0) + v
    return out


@router.get("/precierre/gasto-por-detalle/{anio}/{mes}/")
async def gasto_por_detalle(
    anio: int,
    mes: int,
    scenarios: str = Query("", description="ids a comparar, separados por coma"),
    db: AsyncSession = Depends(get_db),
    _=Depends(get_current_user),
):
    """El gasto del mes abierto por DEPARTAMENTO · CUENTA · DETALLE.

    Owner, 2026-09-10: *«te vas al tercer nivel de gastos, `7310-0110-800`
    ROOMS / LAUNDRY AND DRY CLEANING […] por departamento y por detalle repetís
    la cuenta y me das un total por cuenta, pero hacés el split por detalle»* ·
    *«y un total de gasto por departamento»*.

    Es el gemelo de `planilla-por-posicion`: el mismo tercer segmento de la
    cuenta, que en las 6 es el puesto y en las 7 es el detalle del gasto.

    ## El renglón «(sin detalle)»

    ⚠️ **Cada cuenta cierra contra su propio total**, y cuando el detalle no
    llega —o se pasa— se agrega una línea con la diferencia en vez de dejar un
    subtotal que no cuadra. Sub-filas que no suman su total es el defecto más
    caro de un cuadro contable: se ve bien y no dice la verdad.

    ⚠️ **Hoy no hay ningún caso, y eso hay que decirlo.** Barridas las 1.020
    relaciones padre-hijo del archivo de agosto 2026 —todas las clases, todos
    los niveles— cuadran al centavo. Este renglón es una RED, no un hallazgo.

    Un primer barrido dijo que ocho no cuadraban, entre ellas `7105-0180` por
    $11.196,00. Estaba mal medido: sumaba la columna del mes en crudo, sin la
    regla de signo. En el mayor de Integrity un ingreso viene con el acumulado
    en negativo, y una DEVOLUCIÓN viene en positivo —`4000-0110-001` «Best
    Available Rate»—, así que sumar en crudo la contaba al revés y el padre
    parecía no cuadrar. Con `monto_mes`, que es la regla que usa el P&L, las
    ocho desaparecen.

    Queda escrito porque el error es fácil de repetir y cuesta caro: acusar de
    descuadre a un libro que está bien.
    """
    pc = (await db.execute(select(Precierre).where(
        Precierre.hotel_id == HOTEL_ID, Precierre.anio == anio,
        Precierre.mes == mes).order_by(
        Precierre.creado_en.desc()))).scalars().first()
    if pc is None:
        return {"anio": anio, "mes": mes, "precierre_id": None,
                "hay_detalle": False, "departamentos": [], "total": 0.0,
                "motivo": "sin_borrador"}

    detalle = (await db.execute(select(PrecierrePosicion).where(
        PrecierrePosicion.precierre_id == pc.id,
        PrecierrePosicion.cuenta_base >= 7000,
        PrecierrePosicion.cuenta_base < 8000).order_by(
        PrecierrePosicion.destino_finplan, PrecierrePosicion.cuenta_base,
        PrecierrePosicion.posicion))).scalars().all()

    # El total de cada cuenta sale del nivel `cuenta-departamento`, que es el
    # que suma el P&L. El detalle se compara CONTRA él, no al revés.
    totales_cuenta: dict[tuple[str, int], Decimal] = {}
    for f in (await db.execute(select(PrecierreFila).where(
            PrecierreFila.precierre_id == pc.id))).scalars().all():
        if f.cuenta_base and 7000 <= f.cuenta_base < 8000:
            k = (f.destino_finplan, f.cuenta_base)
            totales_cuenta[k] = totales_cuenta.get(k, Decimal("0")) + f.mes_usd

    nombres = {d.dept_code: d.dept_name for d in
               (await db.execute(select(DepartmentCatalog))).scalars().all()}

    # ── Las otras versiones, al lado ─────────────────────────────────────
    #
    # Owner, 2026-09-10: *«pongamos totales a la par, y la idea es tener algo
    # con qué comparar»*.
    #
    # Acá el apareo es EXACTO, no por nombre: el checkbook de gasto usa las
    # subcuentas 800-810 (CLAUDE.md §19.2) y el tercer nivel de Integrity usa
    # la misma numeración. Es la misma llave en los dos sistemas.
    comparar: dict[str, dict[tuple[str, str, str], float]] = {}
    abre: dict[str, bool] = {}
    etiquetas: dict[str, str] = {}
    for sid in [x.strip() for x in scenarios.split(",") if x.strip()]:
        esc = await db.get(Scenario, sid)
        if esc is None:
            continue
        etiquetas[sid] = f"{esc.year} · {esc.type} {esc.version}".strip()
        comparar[sid] = await _gasto_por_detalle_del_checkbook(db, sid, mes)
        # ¿Esta version abre el tercer nivel, o solo llega a la cuenta?
        abre[sid] = any(det for (_d, _c, det) in comparar[sid])

    deptos: dict[str, dict] = {}
    for f in detalle:
        dep = deptos.setdefault(f.destino_finplan, {
            "dept_code": f.destino_finplan,
            "dept_name": nombres.get(f.destino_finplan, f.destino_finplan),
            "cuentas": {}, "total": Decimal("0")})
        cta = dep["cuentas"].setdefault(f.cuenta_base, {
            "cuenta": str(f.cuenta_base), "filas": [], "detalle": Decimal("0")})
        llave = (f.destino_finplan, str(f.cuenta_base or ""),
                 _llave_detalle(f.posicion))
        cta["filas"].append({
            "detalle": f.posicion,
            "nombre": f.descripcion,
            "cuenta_completa": f.cuenta,
            "fila": f.fila,
            "monto": round(float(f.mes_usd), 2),
            "otros": {sid: round(m.get(llave, 0.0), 2)
                      for sid, m in comparar.items()},
        })
        cta["detalle"] += f.mes_usd

    # Las cuentas del P&L que NO tienen detalle: van igual, con una sola línea.
    # Esconderlas haría que el total por departamento no fuera el del P&L.
    for (dep_code, base), total in totales_cuenta.items():
        dep = deptos.setdefault(dep_code, {
            "dept_code": dep_code,
            "dept_name": nombres.get(dep_code, dep_code),
            "cuentas": {}, "total": Decimal("0")})
        dep["cuentas"].setdefault(base, {
            "cuenta": str(base), "filas": [], "detalle": Decimal("0")})

    # ── Y las cuentas que SOLO tiene el presupuesto ──────────────────────
    #
    # Owner, 2026-09-10: *«si no tiene detalle, al menos pongamos el total»*.
    #
    # Una cuenta presupuestada que este mes no se movió no aparecía en ningún
    # lado: ni su línea ni su plata. Eso hacía que la columna de Budget del
    # departamento fuera MENOR que el presupuesto de verdad — un número más
    # chico, sin nada que lo delatara, que es la peor forma de equivocarse.
    #
    # Ahora entran con el mes en cero y su total presupuestado al lado. Un
    # gasto presupuestado que no se ejecutó es justo lo que una revisión tiene
    # que ver.
    for mapa in comparar.values():
        for (dep_code, cta_code, _det) in mapa:
            if not dep_code or not cta_code.isdigit():
                continue
            dep = deptos.setdefault(dep_code, {
                "dept_code": dep_code,
                "dept_name": nombres.get(dep_code, dep_code),
                "cuentas": {}, "total": Decimal("0")})
            dep["cuentas"].setdefault(int(cta_code), {
                "cuenta": cta_code, "filas": [], "detalle": Decimal("0")})

    salida = []
    gran_total = Decimal("0")
    otros_gran: dict[str, float] = {}
    for dep_code in sorted(deptos):
        dep = deptos[dep_code]
        cuentas = []
        otros_dep: dict[str, float] = {}
        for base in sorted(dep["cuentas"]):
            cta = dep["cuentas"][base]
            total = totales_cuenta.get((dep_code, base), cta["detalle"])
            resto = total - cta["detalle"]
            filas = list(cta["filas"])
            if abs(resto) >= Decimal("0.005"):
                filas.append({"detalle": "", "nombre": "(sin detalle)",
                              "cuenta_completa": "", "fila": 0,
                              "monto": round(float(resto), 2),
                              "otros": {sid: 0.0 for sid in comparar}})
            # El total de la CUENTA en las otras versiones sale de sumar SU
            # cuenta entera, no las filas que aparearon: el checkbook puede
            # tener detalles que el mes no trajo, y esconderlos haría que la
            # columna no fuera el total del presupuesto.
            otros_cta = {sid: round(sum(
                v for (dc, ac, _d), v in m.items()
                if dc == dep_code and ac == cta["cuenta"]), 2)
                for sid, m in comparar.items()}
            cuentas.append({"cuenta": cta["cuenta"], "filas": filas,
                            "total": round(float(total), 2),
                            "otros": otros_cta})
            dep["total"] += total
            for sid, v in otros_cta.items():
                otros_dep[sid] = otros_dep.get(sid, 0.0) + v
        gran_total += dep["total"]
        for sid, v in otros_dep.items():
            otros_gran[sid] = otros_gran.get(sid, 0.0) + v
        salida.append({"dept_code": dep_code, "dept_name": dep["dept_name"],
                       "cuentas": cuentas,
                       "total": round(float(dep["total"]), 2),
                       "otros": {sid: round(v, 2) for sid, v in otros_dep.items()}})

    return {"anio": anio, "mes": mes, "precierre_id": pc.id,
            "hay_detalle": bool(detalle),
            "motivo": "" if detalle else "borrador_sin_detalle",
            "comparar": [{"scenario_id": sid, "version": etiquetas[sid],
                          "total": round(otros_gran.get(sid, 0.0), 2),
                          # Si no abre el tercer nivel, su columna de
                          # sub-linea no es cero: no existe. Ver la nota
                          # de `_llave_detalle`.
                          "abre_detalle": bool(abre.get(sid))}
                         for sid in comparar],
            "departamentos": salida, "total": round(float(gran_total), 2)}
