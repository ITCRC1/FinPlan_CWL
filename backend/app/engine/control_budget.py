# -*- coding: utf-8 -*-
"""El control del Budget por departamento — la parte pura, sin base de datos.

Owner, 2026-12-11: *«quiero controlar gastos, headcount… mandar por anticipado
cuántos headcounts están para cada mes, cuántos deben salir, un mes antes…
cuánto gasto tiene… ver la ocupación, que les avise por anticipado cuánto
pueden gastar… siguen la ocupación… que les recuerde si se pasaron, según la
cuenta»*.

Tres números por cuenta y mes:

* **Presupuesto** — lo que dice el Budget, tal cual.
* **Permitido** — lo que el departamento puede gastar con la ocupación que de
  verdad hay. La parte FIJA de la cuenta queda en el monto del Budget; la parte
  VARIABLE sube o baja en la misma proporción que la ocupación contra la del
  Budget. El % variable de cada cuenta es el del Break-Even
  (`be_cost_classification`): la misma clasificación que ya usa la app, no una
  segunda lista.
* **Gastado** — el mayor real (el cierre, o el Pre-Cierre del mes en revisión).

⚠️ **La planilla (clase 6) NO se ajusta por ocupación.** El headcount ya está
planeado mes a mes con el FTE del Budget, y es justamente lo que el tablero les
avisa por anticipado (quién sale, quién entra). Ajustar además el monto por
ocupación les pediría recortar dos veces lo mismo.

⚠️ **El factor de ocupación tiene tope** (0 a 1.5). Un mes con el Budget casi
vacío y diez noches reales daría un factor de 10 y le «permitiría» gastar diez
veces el variable: no es un permiso, es una división por casi cero.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

UMBRAL_AMARILLO = 0.90
FACTOR_MIN, FACTOR_MAX = 0.0, 1.5
CLASES_DE_GASTO = ("5", "6", "7")
CLASE_PLANILLA = "6"
#: Lo que el gerente maneja con plata. Owner, 2026-12-11: «ellos deben preocuparse
#: solo por OPEX, y en la nómina solo deben ver el headcount». El costo de ventas
#: (5xxx) se mira por su indicador (food/beverage cost), no como plata a gastar.
CLASE_OPEX = "7"


#: El costo de ventas (5xxx) va aparte del OPEX. Owner, 2026-12-12: «Food cost y
#: Beverage cost es para F&B… en Cafetería hay que meter el costo de alimentos, en
#: Transporte y Tours hay que meter el costo, ya que ahí se compran tickets y se pagan
#: tours tercerizados». Cada unidad ve el suyo: medido en FinPlan, ninguna unidad sin
#: venta (Rooms, Admin, Mantenimiento) tiene costo de ventas, así que no les aparece.
CLASE_COSTO = "5"


def es_opex(ln) -> bool:
    return ln.clase == CLASE_OPEX


def es_costo(ln) -> bool:
    return ln.clase == CLASE_COSTO


def es_controlable(ln) -> bool:
    """Lo que el gerente maneja con plata: su OPEX y su costo de ventas (no la planilla)."""
    return ln.clase in (CLASE_OPEX, CLASE_COSTO)
MINIMO_SIN_PRESUPUESTO = 100.0


def factor_ocupacion(referencia: float | None, presupuesto: float | None) -> float:
    """Ocupación de referencia ÷ ocupación del Budget, con tope.

    Sin referencia o sin ocupación presupuestada no hay con qué ajustar: 1.0,
    o sea «lo del Budget».
    """
    if referencia is None or not presupuesto or presupuesto <= 0:
        return 1.0
    return max(FACTOR_MIN, min(FACTOR_MAX, float(referencia) / float(presupuesto)))


def permitido(presupuesto: float, pct_variable: float, factor: float) -> float:
    """Lo que se puede gastar: fijo + variable × factor."""
    pv = max(0.0, min(1.0, float(pct_variable or 0)))
    return presupuesto * (1 - pv) + presupuesto * pv * factor


def nivel(gastado: float, tope: float, umbral: float = UMBRAL_AMARILLO) -> str:
    """ok | amarillo (llegó al umbral) | rojo (se pasó, o gastó sin tener nada)."""
    if gastado <= 0.005:
        return "ok"
    if tope <= 0.005:
        # Sin presupuesto: avisar sólo si es plata. $43 de octubre con el hotel
        # cerrado no es una alerta, es ruido que enseña a ignorar las alertas.
        return "rojo" if gastado >= MINIMO_SIN_PRESUPUESTO else "ok"
    r = gastado / tope
    if r > 1.0 + 1e-9:
        return "rojo"
    if r >= umbral:
        return "amarillo"
    return "ok"


def ocupacion_de_referencia(mes: int, *, real: list, proyectada: list, otb: list,
                            meses_reales: set[int], presupuesto: list | None = None) -> tuple[float | None, str]:
    """La ocupación contra la que se ajusta el MES, y de dónde salió.

    Solo un mes con dato real mueve el permiso: si se llenó más, se puede gastar
    más; si se llenó menos, menos. Un mes que todavía no pasó queda en el Budget,
    ni más ni menos.

    LO PIDIÓ EL OWNER (2026-12-11): «¿por qué puede gastar más de lo que tiene en el
    mes, si no ha logrado la meta?». Antes, la proyección del pacing por encima del
    Budget subía el permiso de un mes futuro: se gastaba por adelantado una
    ocupación que todavía no existía. Y por debajo tampoco se recorta el mes entero:
    lo que está en libros a un mes de distancia todavía no tiene las reservas que
    faltan (abril 2027: 223 noches en libros contra 509 del Budget). La señal de que
    la ocupación viene floja es SEMANAL —el pace— y la pantalla de Operaciones la
    aplica semana a semana, solo a las semanas cercanas.
    """
    i = mes - 1
    if mes in meses_reales and real[i] is not None and real[i] > 0:
        return float(real[i]), "real"
    return None, "budget"


@dataclass
class Linea:
    """Una cuenta de un departamento (raíz), con sus doce meses."""
    dept: str
    cuenta: str
    nombre: str = ""
    pct_variable: float = 0.0
    presupuesto: list[float] = field(default_factory=lambda: [0.0] * 12)
    gastado: list[float] = field(default_factory=lambda: [0.0] * 12)
    permitido: list[float] = field(default_factory=lambda: [0.0] * 12)
    #: Lo que proyectaba el Forecast de cada mes (ver `forecast_del_mes`).
    forecast: list[float] = field(default_factory=lambda: [0.0] * 12)
    subdeptos: set[str] = field(default_factory=set)

    @property
    def clase(self) -> str:
        return (self.cuenta or "")[:1]


def calcular_permitidos(lineas: list[Linea], factores: list[float]) -> None:
    """Llena `permitido` de cada línea. La planilla queda en el Budget."""
    for ln in lineas:
        pv = 0.0 if ln.clase == CLASE_PLANILLA else ln.pct_variable
        ln.permitido = [permitido(ln.presupuesto[i], pv, factores[i]) for i in range(12)]


def origen_de_meses(cerrados: set[int], precierre_al_dia: set[int]) -> tuple[set[int], set[int]]:
    """(meses del Pre-Cierre, meses abiertos que salen del Forecast).

    Una sola regla para todos los meses, en este orden: ACTUAL final si el mes ya
    cerró; si no, su Pre-Cierre vivo; si tampoco hay, el Forecast. Owner,
    2026-12-15: «ocupo estandarizar los meses… en un momento es actual precierre y
    en otro momento es actual final». Antes solo valía el Pre-Cierre del mes MÁS
    ALTO, y noviembre —con su Pre-Cierre v2 subido y cuadrado— caía al Forecast
    porque ya había uno de diciembre.

    `precierre_al_dia`: los meses con un Pre-Cierre vivo cuyo espejo cuadra con lo
    subido. Uno que no cuadra (un archivo subido al mes equivocado, como el 12-dic)
    no cuenta: ese mes va al Forecast hasta que se corrija.
    """
    cerrado_hasta = max(cerrados) if cerrados else 0
    pc = {m for m in precierre_al_dia if m > cerrado_hasta and m not in cerrados}
    tope = max(pc) if pc else cerrado_hasta
    fc = set(range(cerrado_hasta + 1, tope)) - cerrados - pc
    return pc, fc


#: Subidos con menos de esto de diferencia son la misma pareja: los dos archivos del
#: mismo corte. Ahí queda el Pre-Cierre, que es lo que muestra Pre-Closing.
MISMA_PAREJA = timedelta(hours=1)


def meses_de_la_auditoria(cerrados: set[int], auditorias: dict[int, datetime],
                          precierres: dict[int, datetime]) -> set[int]:
    """Los meses abiertos cuyo gasto sale del mayor subido en Auditoría.

    Owner, 2026-12-29: «yo subo acá en esta vista en FinPlan porque tiene el full
    detalle». El 29-dic subió solo la Auditoría: el detalle por factura quedó al 28 y
    los totales seguían en el Pre-Cierre del 16. Ahora manda el archivo MÁS NUEVO del
    mes; si después sube un Pre-Cierre, vuelve a mandar ese. Un mes cerrado, nunca.
    """
    cerrado_hasta = max(cerrados) if cerrados else 0
    return {m for m, subida in auditorias.items()
            if m > cerrado_hasta and (m not in precierres
                                      or subida - precierres[m] > MISMA_PAREJA)}


def precierre_sirve(diferencia: float, sin_departamento: float) -> bool:
    """¿El espejo trae este Pre-Cierre, salvo lo que no tiene departamento en FinPlan?

    Owner, 2026-12-29: «actualicé el FinPlan CWL pero veo que no jaló nada». Una sola
    cuenta de un departamento que FinPlan no conoce (4110-0126, $126 de $1.155.475) no
    puede entrar al espejo, y por esos $126 diciembre entero salía en $0. Una diferencia
    explicada al dólar por esas cuentas no es un archivo del mes equivocado, que es lo
    que esta comprobación busca.
    """
    return abs(diferencia) <= 1.0 or (abs(sin_departamento) > 0.005
                                      and abs(diferencia + sin_departamento) <= 1.0)


def auditoria_de_respaldo(cerrados: set[int], auditorias: set[int], sirven: set[int]) -> set[int]:
    """Los meses abiertos con un Pre-Cierre que no sirve pero con el mayor en Auditoría:
    antes que dejarlos en $0, salen de ahí."""
    cerrado_hasta = max(cerrados) if cerrados else 0
    return {m for m in auditorias if m > cerrado_hasta and m not in sirven}


def reparto_que_falta(gasto_actual: list[dict], cerrados: set[int], con_mayor: set[int],
                      reparto: dict[str, set[str]]) -> dict[str, set[int]]:
    """{departamento de reparto: meses cerrados en los que el ACTUAL no trae su gasto}.

    Owner, 2026-12-29: noviembre cerrado salía en $0 en Cafetería, con $13.534 en la
    Auditoría. No es un error del cierre: el importador saca Cafetería y Lavandería
    porque en el P&L ese costo ya viaja repartido en los demás departamentos. Pero el
    encargado de la cocina de empleados sí tiene que ver lo que gastó. Es el mismo
    criterio del Consolidado (`_asignaciones_de_precierre`): solo donde falta entero, y
    solo si hay un mayor de donde leerlo.
    """
    falta: dict[str, set[int]] = {}
    for dept, clases in reparto.items():
        mias = [f for f in gasto_actual if f["dept_code"] == dept and f["clase"] in clases]
        meses = {m for m in cerrados & con_mayor
                 if not any(abs(float(f["meses"][m - 1] or 0)) > 0.005 for f in mias)}
        if meses:
            falta[dept] = meses
    return falta


def forecast_del_mes(escenarios: list, mes: int):
    """El Forecast contra el que se mide un mes: el que todavía lo PROYECTABA.

    Owner, 2026-12-15: en el Checkbook «solo quiero el mes… budget, forecast, gastado,
    variance versus forecast». Un Forecast con actuales hasta el mes M ya trae el real
    de M, así que medir contra él da variación cero: vale uno con corte anterior al mes.
    Entre esos, el vigente (★); si no, el de corte más reciente y el más nuevo. Es la
    misma regla que llena los meses abiertos en `_contexto`.
    """
    candidatos = [e for e in escenarios if (getattr(e, "actuals_through", 0) or 0) < mes]
    return max(candidatos, key=lambda e: (bool(getattr(e, "is_current_forecast", False)),
                                          getattr(e, "actuals_through", 0) or 0,
                                          getattr(e, "created_at", None) or 0), default=None)


def cambios_de_planilla(posiciones: list[dict], mes: int) -> dict:
    """Quién sale y quién entra en `mes` contra el mes anterior, por FTE del Budget.

    `posiciones`: dicts con `nombre`, `puesto`, `fte` (12). Enero no tiene mes
    anterior en el mismo presupuesto: devuelve listas vacías.
    """
    salen, entran = [], []
    if not 2 <= mes <= 12:
        return {"mes": mes, "salen": salen, "entran": entran}
    for p in posiciones:
        antes, ahora = float(p["fte"][mes - 2] or 0), float(p["fte"][mes - 1] or 0)
        if ahora < antes - 1e-9:
            salen.append({**_sin_fte(p), "fte_antes": antes, "fte_ahora": ahora})
        elif ahora > antes + 1e-9:
            entran.append({**_sin_fte(p), "fte_antes": antes, "fte_ahora": ahora})
    clave = lambda x: (x.get("puesto") or "", x.get("nombre") or "")
    return {"mes": mes, "salen": sorted(salen, key=clave), "entran": sorted(entran, key=clave)}


def _sin_fte(p: dict) -> dict:
    return {k: v for k, v in p.items() if k != "fte"}


def avisos_de_exceso(lineas: list[Linea], meses: list[int], umbral: float = UMBRAL_AMARILLO) -> list[dict]:
    """Una cuenta × mes que llegó al umbral o se pasó de lo permitido."""
    out = []
    for ln in lineas:
        for m in meses:
            g, p = ln.gastado[m - 1], ln.permitido[m - 1]
            nv = nivel(g, p, umbral)
            if nv == "ok":
                continue
            out.append({"tipo": "exceso", "mes": m, "dept": ln.dept, "cuenta": ln.cuenta,
                        "nombre": ln.nombre, "nivel": nv, "gastado": g, "permitido": p,
                        "presupuesto": ln.presupuesto[m - 1]})
    return out


def usd(n: float) -> str:
    s = f"${abs(n):,.0f}"
    return f"-{s}" if n < 0 else s


# ───────────────────────────── unidades de control ─────────────────────────────
#: Owner, 2026-12-11: *«rooms, cocina, restaurante, mantenimiento»* y *«cocina debe
#: ver food cost, restaurante beverage cost, cocina empleados costo de food,
#: housekeeping gastos generales, laundry sus gastos, mantenimiento sus schedules
#: de mantenimiento preventivo, IT sus gastos»*.
#:
#: Una UNIDAD es lo que un gerente controla: no siempre coincide con un
#: departamento contable. El costo de alimentos se registra en F&B (0120) pero
#: lo controla Cocina. Owner, 2026-12-11 (tarde): «organizar todo por departamentos
#: padres»: Housekeeping y Villas ya no son unidades aparte, van dentro de Rooms.
#:
#: Cada regla: (unidad, nombre, departamentos, cuenta desde, cuenta hasta).
#: Un departamento con `*` incluye sus hijos (0110* = toda Rooms). Gana la
#: PRIMERA regla que calza, así que van de lo más específico a lo general. Lo
#: que no calza con ninguna regla cae en su departamento raíz: nada se pierde.
# Las unidades de cada hotel, sus métricas y el mapa de SDG viven en su semilla:
# `app/seed_data/<HOTEL_ID>/control_budget.json` (ver `config_del_hotel`).
#
# ⚠️ En el mayor la planilla NO viene por sub-departamento: la de F&B cae toda
# en 0120 y la de Rooms en 0110 (medido el 2026-12-11 en el ACTUAL 2026 y el
# B27 Working). Por eso en CWL Cocina y Restaurante comparten la unidad de gasto
# —«es lo mismo a nivel de gastos»— y se separan en las MÉTRICAS (food cost %,
# beverage cost %) y en el headcount, que sí viene por posición.


@dataclass(frozen=True)
class Regla:
    unidad: str
    nombre: str
    depts: tuple
    desde: str
    hasta: str

    def calza(self, cadena: list[str], cuenta: str) -> bool:
        c = (cuenta or "")[:4]
        if not (self.desde <= c <= self.hasta):
            return False
        for d in self.depts:
            if d.endswith("*"):
                if d[:-1] in cadena:
                    return True
            elif d == cadena[0]:
                return True
        return False


def reglas_desde(filas) -> list[Regla]:
    return [Regla(str(u), str(n), tuple(d), str(a), str(b)) for u, n, d, a, b in filas]


def unidad_de(cadena: list[str], cuenta: str, reglas: list[Regla]) -> tuple[str, str | None]:
    """(código de la unidad, nombre o None). `cadena` = el depto y sus padres, del
    depto a la raíz. Sin regla que calce → la raíz, con el nombre del catálogo."""
    for r in reglas:
        if r.calza(cadena, cuenta):
            return r.unidad, r.nombre
    return cadena[-1], None


# ───────────────────────────── la gente real (SDG) contra el Budget ─────────────────────────────
#: Owner, 2026-12-11: *«con headcount por departamento puedes usar el app de SDG
#: para ver cuánta gente tiene y el app de FinPlan para ver qué tienen en
#: presupuesto»*. Cada persona activa de SDG se ubica primero por NOMBRE contra
#: las posiciones del Budget (es la persona presupuestada); si el nombre no
#: aparece, por su departamento de SDG (y el puesto, donde el departamento de
#: SDG no coincide con el contable: «Apoyo de propiedades» está en Actividades
#: en SDG y en Mantenimiento en el Budget).
_VACIOS = {"DE", "DEL", "LA", "LOS", "LAS", "Y", "N", "A"}


def _norm(s: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", (s or "").upper())
                   if unicodedata.category(c) != "Mn").strip()


def _fichas(s: str) -> set[str]:
    return set(_norm(s).replace("/", " ").split()) - _VACIOS


def ubicar_personas(personas: list[dict], posiciones: dict[str, list[dict]],
                    depto_de, mapa_depto: dict, mapa_puesto: dict) -> dict[str, list[dict]]:
    """unidad → personas reales de SDG, cada una marcada si está en el Budget.

    `posiciones`: unidad → posiciones del Budget (con `nombre`). `depto_de(dept)`
    convierte un depto contable en unidad. Una posición se usa una sola vez.
    """
    candidatas = []
    for u, ps in posiciones.items():
        for j, p in enumerate(ps):
            f = _fichas(p.get("nombre", ""))
            if f and _norm(p.get("nombre", "")) not in ("VACANTE", "TBD", "OUTSOURCING"):
                candidatas.append((u, j, f))
    pares = []
    for i, per in enumerate(personas):
        f = _fichas(f"{per.get('apellidos', '')} {per.get('nombre', '')}")
        for u, j, fp in candidatas:
            n = len(f & fp)
            if n >= 2 or (n == 1 and len(fp) == 1):
                pares.append((-n, i, u, j))
    asignada, usadas, sub = {}, set(), {}
    for _n, i, u, j in sorted(pares):
        if i not in asignada and (u, j) not in usadas:
            asignada[i] = u
            sub[i] = posiciones[u][j].get("subdepto")
            usadas.add((u, j))
    out: dict[str, list[dict]] = {}
    for i, per in enumerate(personas):
        u = asignada.get(i)
        en_budget = u is not None
        if u is None:
            d = mapa_puesto.get(_norm(per.get("puesto", ""))) or mapa_depto.get(_norm(per.get("departamento", "")))
            u = depto_de(d) if d else "SIN_DEPTO"
            sub[i] = d
        # `subdepto`: el depto contable de la persona (Housekeeping 0113 dentro de Rooms),
        # para agrupar el horario igual que el headcount.
        out.setdefault(u, []).append({**per, "en_budget": en_budget, "subdepto": sub.get(i) or u})
    for xs in out.values():
        xs.sort(key=lambda p: (p.get("fecha_ingreso") or "0000"), reverse=True)   # más nuevo primero
    return out


def exceso_por_mes(personas_reales: list[dict], posiciones: list[dict]) -> list[dict]:
    """Por mes: cuánta gente prevé el Budget (posiciones con FTE > 0), cuánta hay,
    y quiénes sobrarían — los de ingreso más reciente primero."""
    out = []
    for m in range(12):
        plazas = sum(1 for p in posiciones if (p["fte"][m] or 0) > 0)
        sobran = max(0, len(personas_reales) - plazas)
        out.append({"mes": m + 1, "plazas_budget": plazas, "personas": len(personas_reales),
                    "sobran": sobran,
                    "candidatos": [{k: p.get(k) for k in ("nombre", "apellidos", "puesto", "fecha_ingreso")}
                                   for p in personas_reales[:sobran]]})
    return out



def config_del_hotel(hotel_id: str) -> dict:
    """Las unidades, métricas y el mapa de SDG del hotel, de su semilla.

    Vive en `app/seed_data/<HOTEL_ID>/control_budget.json`, como el resto de lo
    que es propio de cada propiedad. Un hotel sin el archivo no tiene unidades
    especiales: todo cae en su departamento raíz y no hay métricas.
    """
    import json
    from pathlib import Path
    p = Path(__file__).resolve().parent.parent / "seed_data" / hotel_id / "control_budget.json"
    if not p.exists():
        return {"reglas": [], "metricas": [], "sdg_departamento": {}, "sdg_puesto": {}}
    j = json.loads(p.read_text(encoding="utf-8"))
    return {
        "reglas": reglas_desde(j.get("reglas") or []),
        "metricas": [(u, n, q, tuple(c), tuple(i)) for u, n, q, c, i in j.get("metricas") or []],
        "sdg_departamento": {_norm(k): v for k, v in (j.get("sdg_departamento") or {}).items()},
        "sdg_puesto": {_norm(k): v for k, v in (j.get("sdg_puesto") or {}).items()},
    }


# ───────────────────────────── horario (labour schedule) ─────────────────────────────
def horas_de_tramo(inicio: str, fin: str) -> float:
    """Horas de un tramo de turno escrito en SDG.

    Medido el 2026-12-12 en los 68 turnos de CWL: muchos están escritos en reloj de 12
    horas sin AM/PM («TURNO AM» 05:00–01:00 es de 5 a 1 de la tarde; «TURNO PM» 02:00–
    10:00 es de 2 a 10 de la noche) y otros en 24 horas («Nocturno hotel» 18:00–02:00).
    Regla: si el fin no pasa al inicio se le suman 12 horas, y otras 12 si todavía no;
    un tramo de más de 13 horas se lee en reloj de 12 («REF TK PM» 00:00–20:00 = 8 h).
    """
    def h(t: str) -> float:
        hh, mm = (str(t or "0:0").split(":") + ["0"])[:2]
        return int(hh) + int(mm) / 60
    d = h(fin) - h(inicio)
    if d <= 0:
        d += 12
    if d <= 0:
        d += 12
    if d > 13:
        d -= 12
    return round(d, 2)


def horas_de_turno(tramos: list) -> float:
    return round(sum(horas_de_tramo(a, b) for a, b in (tramos or []) if a and b), 2)
