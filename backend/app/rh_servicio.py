"""Carga y lectura del personal. Todo lo que muestra la pantalla sale de acá.

La carga tiene dos pasos con el MISMO código: `cargar()` hace los cambios en la
sesión y devuelve qué cambió; quien llama decide si confirma (aplicar) o deshace
(vista previa). Así la vista previa no puede decir una cosa y la carga hacer otra.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engine.liquidacion import METODOS, Persona, calcular, fin_de_mes, r2
from app.hotel_actual import HOTEL_ID
from app.importers.rh_importer import Leido, clave_cedula
from app.models.rh import RhEmpleado, RhFoto, RhParametros, RhSalario

PARAMETROS = {"metodo_cesantia": METODOS[0], "aguinaldos_pagados": [], "tc": None}
#: Si la lista nueva trae menos de esta parte de los activos, casi seguro es parcial.
MINIMO_DE_LISTA = Decimal("0.7")


async def parametros(db: AsyncSession) -> dict:
    p = await db.get(RhParametros, HOTEL_ID)
    return {**PARAMETROS, **((p.valores if p else None) or {})}


async def empleados(db: AsyncSession) -> list[RhEmpleado]:
    return list((await db.execute(select(RhEmpleado).where(
        RhEmpleado.hotel_id == HOTEL_ID).order_by(RhEmpleado.nombre))).scalars())


async def cargar(db: AsyncSession, leido: Leido, corte: date, serie: str) -> dict:
    """Aplica el archivo en la sesión, SIN commit. `serie`: contractual | devengado."""
    gente = await empleados(db)
    por_codigo = {e.codigo: e for e in gente}
    por_cedula = {clave_cedula(e.cedula): e for e in gente if e.cedula}
    fotos = {f.empleado_id: f for f in (await db.execute(
        select(RhFoto).where(RhFoto.fecha == corte))).scalars()}
    sal = {(s.empleado_id, s.anio, s.mes): s
           for s in (await db.execute(select(RhSalario))).scalars()}
    manda_lista = leido.tipo in ("LISTA", "BASE")
    activos_antes = [e for e in gente if e.activo]
    hay_lista_mas_nueva = False
    if manda_lista and activos_antes:
        # Subir en febrero la lista de noviembre no puede «despedir» a nadie.
        ultima = (await db.execute(select(RhFoto.fecha).where(RhFoto.en_lista.is_(True))
                                    .order_by(RhFoto.fecha.desc()).limit(1))).scalar()
        hay_lista_mas_nueva = bool(ultima and ultima > corte)

    nuevos, reingresos, sin_dueno, cambios_salario = [], [], [], []
    meses_nuevos = 0
    vistos: set[str] = set()
    for f in leido.filas:
        e = por_codigo.get(f["codigo"]) if f["codigo"] else None
        if e is None and f["cedula"]:
            e = por_cedula.get(clave_cedula(f["cedula"]))
        if e is None:
            if leido.tipo == "COMPLEMENTO" or not f["codigo"]:
                sin_dueno.append(f["nombre"] or f["codigo"] or f["cedula"])
                continue
            e = RhEmpleado(hotel_id=HOTEL_ID, codigo=f["codigo"],
                           nombre=f["nombre"] or f["codigo"], salario_base=Decimal(0),
                           activo=True, salida_confirmada=False)
            if leido.tipo == "SALARIOS" and activos_antes:
                # Cobró pero no está en la lista de activos: ya se fue, o es alguien
                # nuevo y la lista de este mes —que lo activa— todavía no se sube.
                e.activo, e.salida = False, corte
            db.add(e)
            await db.flush()
            por_codigo[e.codigo] = e
            nuevos.append(e)
        elif manda_lista and f["ingreso"] and not e.activo and not hay_lista_mas_nueva \
                and not (e.salida_confirmada and e.salida and e.salida >= corte):
            # (Una salida ya firmada para más adelante no se borra porque la persona
            # siga en la lista de este mes: todavía está trabajando.)
            e.activo, e.salida, e.salida_confirmada, e.motivo_salida = True, None, False, None
            (reingresos if e.ingreso else nuevos).append(e)
        vistos.add(e.id)

        # Un archivo trae «apellidos nombre» y el otro «nombre apellidos»: manda la lista.
        if manda_lista and f["nombre"]:
            e.nombre = f["nombre"]
        completar = leido.tipo == "COMPLEMENTO" or hay_lista_mas_nueva
        for campo in ("cedula", "departamento", "puesto", "sexo", "nacimiento", "ingreso",
                      "cuenta_bancaria", "direccion", "salario_base"):
            v = f[campo]
            if v is None or (completar and getattr(e, campo)):
                continue
            # El departamento del reporte de salarios a veces es otro: manda la lista.
            if leido.tipo == "SALARIOS" and campo == "departamento" and e.departamento:
                continue
            setattr(e, campo, v)

        # Sin fecha de ingreso en la base unida = no está en la lista de activos.
        if leido.tipo == "BASE" and not f["ingreso"] and not e.ingreso and e.activo \
                and not e.salida_confirmada:
            e.activo, e.salida = False, corte

        if leido.tipo != "COMPLEMENTO":
            foto = fotos.get(e.id)
            if foto is None:
                foto = fotos[e.id] = RhFoto(empleado_id=e.id, fecha=corte)
                db.add(foto)
            foto.en_lista = bool(foto.en_lista or (manda_lista and f["ingreso"]))
            foto.departamento = e.departamento or foto.departamento
            foto.puesto = e.puesto or foto.puesto
            if f["salario_base"] is not None:
                foto.salario_base = f["salario_base"]
            if f["vacaciones"] is not None:
                foto.vacaciones_dias = f["vacaciones"]

        for (a, m), v in f["meses"].items():
            s = sal.get((e.id, a, m))
            if s is None:
                s = sal[(e.id, a, m)] = RhSalario(empleado_id=e.id, anio=a, mes=m)
                db.add(s)
            antes = getattr(s, serie)
            if antes is None:
                meses_nuevos += 1
            elif r2(antes) != r2(v):
                cambios_salario.append({"nombre": e.nombre, "anio": a, "mes": m,
                                        "antes": float(antes), "ahora": float(v)})
            setattr(s, serie, r2(v))

    salientes = []
    if manda_lista and not hay_lista_mas_nueva:
        for e in activos_antes:
            if e.id not in vistos:
                e.activo, e.salida = False, e.salida or corte
                salientes.append(e.nombre)
    await db.flush()
    sumas: dict = defaultdict(Decimal)
    for f in leido.filas:
        for am, v in f["meses"].items():
            sumas[am] += v
    return {
        "tipo": leido.tipo, "corte": corte.isoformat(), "serie": serie if leido.meses else None,
        "personas": len(leido.filas), "nuevos": sorted(e.nombre for e in nuevos),
        "reingresos": sorted(e.nombre for e in reingresos),
        "salientes": sorted(salientes), "sin_dueno": sin_dueno, "repetidos": leido.repetidos,
        "meses": [{"anio": a, "mes": m, "total": float(r2(sumas[(a, m)])),
                   "cuadra": (None if (a, m) not in leido.total_meses else
                              abs(leido.total_meses[(a, m)] - sumas[(a, m)]) < 1)}
                  for a, m in leido.meses],
        "meses_nuevos": meses_nuevos, "salarios_cambiados": cambios_salario[:200],
        "salarios_cambiados_total": len(cambios_salario),
        "sin_puesto": sorted(e.nombre for e in por_codigo.values() if e.activo and not e.puesto),
        "lista_parcial": bool(manda_lista and activos_antes and not hay_lista_mas_nueva
                              and len(vistos & {e.id for e in activos_antes})
                              < MINIMO_DE_LISTA * len(activos_antes)),
        "lista_vieja": hay_lista_mas_nueva,
    }


class Datos:
    """Todo el personal en memoria (son ~110 personas) para calcular cualquier corte."""

    @classmethod
    async def de(cls, db: AsyncSession) -> "Datos":
        d = cls()
        d.gente = await empleados(db)
        d.parametros = await parametros(db)
        d.salarios = defaultdict(dict)
        d.crudos = defaultdict(list)
        for s in (await db.execute(select(RhSalario).order_by(
                RhSalario.anio, RhSalario.mes))).scalars():
            d.crudos[s.empleado_id].append(s)
            if s.devengado is not None:
                d.salarios[s.empleado_id][(s.anio, s.mes)] = (s.devengado, "D")
            elif s.contractual is not None:
                d.salarios[s.empleado_id][(s.anio, s.mes)] = (s.contractual, "C")
        d.fotos = defaultdict(list)
        for f in (await db.execute(select(RhFoto).order_by(RhFoto.fecha))).scalars():
            d.fotos[f.empleado_id].append(f)
        return d

    def fechas_de_listas(self) -> list[date]:
        return sorted({f.fecha for fs in self.fotos.values() for f in fs if f.en_lista})

    def ultimo_mes(self) -> tuple[int, int] | None:
        return max((am for s in self.salarios.values() for am in s), default=None)

    def foto(self, e: RhEmpleado, corte: date, con_vacaciones: bool = False) -> RhFoto | None:
        """La del corte o la última anterior; si no hay, la primera posterior."""
        fs = [f for f in self.fotos.get(e.id, [])
              if not con_vacaciones or f.vacaciones_dias is not None]
        antes = [f for f in fs if f.fecha <= corte]
        return antes[-1] if antes else (fs[0] if fs else None)

    def estaba(self, e: RhEmpleado, corte: date) -> bool:
        if e.ingreso and e.ingreso > corte:
            return False
        return e.salida is None or e.salida > corte

    def persona(self, e: RhEmpleado) -> Persona:
        return Persona(ingreso=e.ingreso, salario_base=Decimal(e.salario_base or 0),
                       salarios=self.salarios.get(e.id, {}), antiguedad_desde=e.antiguedad_desde)

    def calculo(self, e: RhEmpleado, corte: date, **kw) -> dict:
        fv = self.foto(e, corte, con_vacaciones=True)
        kw.setdefault("vacaciones_dias", fv.vacaciones_dias if fv else Decimal(0))
        kw.setdefault("metodo", self.parametros["metodo_cesantia"])
        kw.setdefault("aguinaldos_pagados", tuple(self.parametros["aguinaldos_pagados"]))
        c = calcular(self.persona(e), corte, **kw)
        c["vacaciones_al"] = fv.fecha if fv else None
        if fv is None:
            c["avisos"].append("SIN_VACACIONES")
        return c

    def fila(self, e: RhEmpleado, corte: date) -> dict:
        f = self.foto(e, corte)
        c = self.calculo(e, corte)
        puesto = (f.puesto if f and f.fecha <= corte else None) or e.puesto
        if not puesto:
            c["avisos"].append("SIN_PUESTO")
        return {"id": e.id, "codigo": e.codigo, "nombre": e.nombre, "cedula": e.cedula,
                "departamento": (f.departamento if f and f.fecha <= corte else None) or e.departamento,
                "puesto": puesto, "ingreso": e.ingreso, "antiguedad_desde": e.antiguedad_desde,
                "salario_base": e.salario_base, **c}

    def al_corte(self, corte: date) -> list[dict]:
        return [self.fila(e, corte) for e in self.gente if self.estaba(e, corte)]


SUMABLES = ("vacaciones_dias", "vacaciones", "cesantia", "preaviso", "aguinaldo",
            "aguinaldo_anterior", "total", "cesantia_otro_metodo", "salario_base")


def totales(filas: list[dict]) -> dict:
    return {k: sum((Decimal(f[k] or 0) for f in filas), Decimal(0)) for k in SUMABLES} | {
        "personas": len(filas)}


def agrupar(filas: list[dict], por: str) -> list[dict]:
    g = defaultdict(list)
    for f in filas:
        g[f[por] or ""].append(f)
    return sorted(({"grupo": k, **totales(v),
                    "detalle": dict(sorted(_cuenta(v, "puesto" if por == "departamento"
                                                   else "departamento").items(),
                                           key=lambda x: (-x[1], x[0])))}
                   for k, v in g.items()), key=lambda x: (-x["personas"], x["grupo"]))


def _cuenta(filas, campo) -> dict[str, int]:
    c: dict[str, int] = defaultdict(int)
    for f in filas:
        c[f[campo] or ""] += 1
    return c


def cortes_disponibles(d: Datos) -> list[dict]:
    """Cierres de mes desde la primera lista cargada, y la fecha de la última lista."""
    listas, um = d.fechas_de_listas(), d.ultimo_mes()
    if not listas or not um:
        return []
    # El primer cierre que se puede reconstruir completo es el mes anterior a la
    # primera lista: antes de eso faltan los que ya se habían ido.
    p = listas[0]
    ini = (p.year, p.month) if p == fin_de_mes(p.year, p.month) else (
        (p.year - 1, 12) if p.month == 1 else (p.year, p.month - 1))
    ini = min(ini, um)
    out, (a, m) = [], ini
    while (a, m) <= um:
        out.append({"fecha": fin_de_mes(a, m), "cierre": True})
        a, m = (a + 1, 1) if m == 12 else (a, m + 1)
    if listas[-1] > out[-1]["fecha"]:
        out.append({"fecha": listas[-1], "cierre": False})
    return out
