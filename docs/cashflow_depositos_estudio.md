# Cash Flow — depósitos de huéspedes: criterio y estudio Opera 2026

Fecha: 2026-12-12. Datos: journal de Opera Cloud (COWLCR), oct-2025 a dic-2026.
Pantalla: Cash Flow → Criterios del Cash Flow → «Cómo se calculan los depósitos y el estudio que lo respalda».
Datos en pantalla: `frontend/lib/estudioDepositos2026.ts`. Motor: `backend/app/engine/cashflow_budget.py` (`wc_schedule`).

## 1. Criterio del owner (cómo funciona el depósito)

1. Se reserva: se calcula el **monto total** de la reserva y cuánto y cuándo se paga de depósito.
2. Entra el depósito: **solo banco y pasivo** — Banco (+) contra Deposit Ledger (+) por el monto total.
   No se factura; **no se reconoce IVA ni 10% de servicio**. Aunque el monto los lleva implícitos, no se separan.
3. Llega el huésped y se factura: el depósito se aplica a la estadía (9910) y sale del Deposit Ledger por el mismo
   total. Con la factura nacen el ingreso neto, el **IVA 13% por pagar** y el **10% de servicio por pagar**.
4. Mes siguiente: se paga el IVA a Hacienda y el servicio a los empleados.
5. Tarjeta: **todo** cobro con tarjeta (también los depósitos) retiene **5%**, que se acredita **el mes siguiente
   contra el IVA**. Nada contra Renta.

Esto cierra el punto 23 de `AUDITORIA_CASHFLOW_DOS_METODOS.md`: el anticipo **no** se factura, así que el IVA se
reconoce en el mes de la estadía (como ya lo hacían los dos métodos).

## 2. Cómo lo calcula el modelo

Para cada mes de estadía S, con R(S) = revenue neto del P&L (TOTAL_REVENUES):

| Línea | Fórmula |
|---|---|
| Depósito que entra en S−k (k = 1..4) | R(S) × matriz[S][−k] × `dep_gross_factor` |
| Depósito del mismo mes (entra y se aplica en S) | R(S) × min(`dep_same_month`, matriz[S][0]) × `dep_gross_factor` |
| Aplicado en S (sale del Deposit Ledger) | R(S) × Σ matriz[S][−4..−1] × factor + depósito del mismo mes |
| Cobro en el mes de estadía | R(S) × matriz[S][0] |
| Cuentas por cobrar (+1) | R(S) × matriz[S][+1], se cobra el mes siguiente |
| IVA / servicio | nacen en S sobre el revenue; se pagan en S+1 (sin cambios) |

- `dep_gross_factor` **no separa impuestos**: solo convierte el revenue neto de FinPlan al total de la reserva
  sobre el que se calcula el depósito. Con 1.0 el modelo se comporta como antes (depósitos sobre el neto).
- El cash flow indirecto toma la variación de cada saldo (Deposit Ledger, IVA, servicio), así que el total del año
  no cambia; cambia **en qué mes** cae la plata. El directo usa los mismos movimientos (cuadran por construcción).
- La retención de tarjeta se calcula sobre lo cobrado en el mes, que ahora incluye los depósitos en bruto.

## 3. Estudio

**Fuente y control.** Depósito = pago en una reserva antes de su llegada (o el día de llegada antes del 9910);
aplicado = 9910. Con esa regla el movimiento diario del Deposit Ledger cuadra al centavo con el Trial Balance de
Opera en 38 de 39 días revisados; el saldo al 30-nov-2026 da 1,027,717 vs 1,025,211 del Trial Balance.

**Hallazgos.**
- Se cobra **antes del mes de llegada** entre 40% y 55% del revenue neto del mes (dic-2025: 70%). Otro ~11% se
  deposita en el mismo mes antes del check-in.
- Bruto/neto de 2026 (revenue con IVA y servicio / revenue neto): **1.11**.
- Anticipación (reparto de lo cobrado antes del mes): temporada baja 15% / 8% / 16% / **61%** (4m+/3m/2m/1m);
  temporada alta 26-27: 13% / 26% / 31% / 30% — el cobro empieza 3–4 meses antes.
- Reversos y devoluciones ≈ 5% de lo recibido, pero son correcciones de pagos en reservas activas (ya netas en la
  matriz). Las canceladas solo depositaron 37k en el período (se devolvió 11k). → **retención recomendada 0**.
- Formas de pago 2026: transferencias 54%, BAC Compra Click 21%, tarjetas en datáfono/e-commerce 24%, efectivo 1%.
  Con Compra Click como tarjeta → **45% con tarjeta** (FinPlan traía 70%). (Compra Click = pago con tarjeta en línea, confirmado por el owner.)

**Pruebas del modelo** (matriz calibrada + factor 1.11 + 11% mismo mes, con el revenue real de 2026):
- Aplicados vs 9910 de Opera: dentro de ±6% en ene, feb, abr, jul, ago y nov; **−2% en el acumulado ene–nov**.
  Desvíos: marzo −23% (mucho depósito del mismo mes), junio +88% (un grupo), octubre (hotel cerrado).
- Saldo del Deposit Ledger al 30-nov-2026 por mes de llegada: modelo 937k vs Opera 1,029k. Dic: 493k vs 480k.
  La diferencia (~155k) son bodas y grupos con más de 4 meses de anticipación (jul-2027, oct-2028), que la matriz
  no alcanza (los cuenta 4 meses antes).

### Diciembre 20–31 (regla del owner, 2026-12-12)

Las estadías del 20 al 31 de diciembre se pagan al **100% dos meses antes** (octubre); quien reserva
dentro de esos dos meses paga el 100% al reservar. Opera 2026 lo confirma: de los depósitos de
llegadas 20–31 dic, 36% entró en setiembre, 39% en octubre, 11% en noviembre y 2% en diciembre.
Ese tramo pesa **54%** del ingreso neto de diciembre (dic-2025: 346k de 645k).

La fila de diciembre de la matriz se arma así: 54% × curva del 20–31 (12/36/39/11/2/0) + 46% ×
curva del 1–19 (anticipos ≤ago 18%, set 6%, oct 29%, nov 33%; lo no anticipado al mes 0 y +1 en la
proporción calibrada). Resultado: **10.3 / 20.7 / 27.2 / 13.0 / 10.4 / 18.4 %** (antes 9.5 / 18.0 /
21.7 / 21.0 / 10.0 / 19.8 %).

### Agencias a crédito: 8 días (criterio del owner, 2026-12-12)

Las agencias pagan **8 días después del check-out**. Solo las salidas de los últimos ~8 días del mes
se cobran el mes siguiente: en 2026 fue el **28%** de lo trasladado a crédito (3773: 432k de 1,550k),
casi exacto 8/30. Por eso la columna «+1m» de cada mes quedó en 28% de lo que traía y el 72% pasó a
«mismo mes». Ojo: en 2026 los cobros reales de CxC llegaron ~90% el mes siguiente (~30 días); el
modelo asume que las agencias cumplen el plazo. Si se atrasan, la caja de cada mes queda por debajo.

## 4. Criterios cargados por el botón «Cargar criterios del estudio Opera 2026»

| Criterio | Valor |
|---|---|
| Matriz de timing (12 × 6) | `ESTUDIO_DEPOSITOS_2026.matriz` (cada fila dice de dónde sale) |
| Factor del depósito | 1.11 |
| Depósitos del mismo mes | 11% |
| Retención anticipos | 0% |
| % cobro con tarjeta | 45% |
| Retención IVA tarjeta | 5% |
| Retención Renta tarjeta | 0% |

El botón solo llena la pantalla; se aplica al escenario al apretar «Guardar criterios».

## 5. Límites y recalibración

- Ene–mar 2026 pueden estar bajos: Opera arrancó en oct-2025 y parte de esos depósitos se cobró antes.
- Sep y oct 2026 casi sin operación → usan el promedio de temporada baja.
- La matriz llega a 4 meses antes.
- Recalibrar con un año completo de Opera (dic-2027). Scripts (fuera del repo): `C:\dev\tools\opera_reportes\`
  — `depositos_aplicaciones.py` (roll-forward y curva) y `deposit_ledger.py <corte>` (saldo por reserva a una fecha).
