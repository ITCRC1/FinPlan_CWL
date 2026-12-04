"""El ingreso del año con cada fuente, y el registro de quién lo movió.

Owner, 2026-12-03: el Budget 2027 Working bajó $208.052 en una tarde porque pasó
de leer drivers a leer el checkbook, y nadie supo quién ni cuánto antes de verlo
en el P&L. Estas dos piezas cierran eso:

- `ingreso_por_fuente`: el ingreso de los 12 meses, por línea, como lo leería el
  P&L con la fuente que se pida — sin tocar la versión. Es lo que la pantalla
  muestra ANTES de confirmar el cambio.
- `registrar`: deja una fila en `cambios_de_ingreso` con quién, cuándo y el total
  del año antes y después.
"""
from decimal import Decimal

from app.models.cambio_ingreso import CambioIngreso

CERO = Decimal("0")


class _ConFuente:
    """La versión, vista con otra fuente de ingreso. No se escribe nada: solo
    cambia lo que `load_revenue_results` lee de `revenue_source`."""

    def __init__(self, escenario, fuente: str):
        self._escenario = escenario
        self.revenue_source = fuente

    def __getattr__(self, nombre):
        return getattr(self._escenario, nombre)


async def ingreso_por_fuente(db, escenario, fuente: str) -> tuple[Decimal, dict[str, Decimal]]:
    """(total del año, total por línea) que leería el P&L con `fuente`."""
    from app.engine.recalculate import load_revenue_results, revenue_line_dict
    por_mes = await load_revenue_results(db, _ConFuente(escenario, fuente))
    lineas: dict[str, Decimal] = {}
    for resultado in por_mes.values():
        for linea, monto in revenue_line_dict(resultado).items():
            lineas[linea.upper()] = lineas.get(linea.upper(), CERO) + Decimal(str(monto or 0))
    return sum(lineas.values(), CERO), lineas


def detalle_por_linea(antes: dict[str, Decimal], despues: dict[str, Decimal], limite: int = 600) -> str:
    """«FOOD −75.263 · ACTIVITIES −68.095 …», las que cambian, de mayor a menor."""
    difs = sorted(((despues.get(k, CERO) - antes.get(k, CERO), k) for k in set(antes) | set(despues)),
                  key=lambda t: -abs(t[0]))
    texto = " · ".join(f"{k} {d:+,.0f}" for d, k in difs if abs(d) >= Decimal("1"))
    return texto[:limite]


def registrar(db, escenario, quien: str, accion: str, antes: str, despues: str,
              total_antes: Decimal, total_despues: Decimal, detalle: str = "") -> CambioIngreso:
    fila = CambioIngreso(
        scenario_id=escenario.id, hotel_id=getattr(escenario, "hotel_id", "") or "",
        quien=quien or "", accion=accion, antes=antes or "", despues=despues or "",
        total_antes=Decimal(str(total_antes)).quantize(Decimal("0.01")),
        total_despues=Decimal(str(total_despues)).quantize(Decimal("0.01")),
        detalle=(detalle or "")[:600],
    )
    db.add(fila)
    return fila
