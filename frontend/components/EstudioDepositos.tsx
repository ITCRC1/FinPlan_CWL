"use client";
/* Cómo se calculan los depósitos del cash flow y el estudio Opera 2026 que
   respalda los criterios. El texto largo vive acá (por idioma) y no en el
   catálogo: es documentación, no rótulos de pantalla. Los números salen de
   `lib/estudioDepositos2026.ts`, generado desde el journal de Opera. */
import { useLocale } from "next-intl";
import { ESTUDIO_DEPOSITOS_2026 as E, ESTUDIO_TARJETA_2026 as TJ } from "@/lib/estudioDepositos2026";

const GOLD = "#c8a24a";
const pct = (v: number | null | undefined, d = 0) => (v == null ? "—" : `${(v * 100).toFixed(d)}%`);
const usd = (v: number | null | undefined) => (v == null ? "—" : v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }));

const TXT = {
  es: {
    dinamica: "La dinámica (cómo lo calcula FinPlan)",
    pasos: [
      ["Se reserva", "Se calcula el monto TOTAL de la reserva y cuánto debe pagar de depósito y cuándo."],
      ["Entra el depósito", "Es solo un movimiento de banco y pasivo: Banco (+) contra Deposit Ledger (+) por el monto total. No se factura, no se reconoce IVA ni 10% de servicio."],
      ["Llega el huésped / factura", "El depósito se aplica a la estadía (código 9910 en Opera): sale del Deposit Ledger por el mismo monto total. Con la factura nacen el ingreso (neto), el IVA 13% por pagar y el 10% de servicio por pagar."],
      ["Mes siguiente", "Se paga el IVA a Hacienda y el servicio a los empleados, igual que cualquier venta."],
    ],
    formula: "En el modelo, para cada mes de estadía S: depósito que entra en el mes S−k = revenue neto(S) × matriz[S][−k] × factor del depósito. Lo aplicado en S = revenue neto(S) × (suma de las columnas «antes») × factor. El factor (1.11) solo convierte el revenue neto de FinPlan al total de la reserva sobre el que se calcula el depósito; no separa impuestos. El IVA y el servicio siguen naciendo en el mes de estadía.",
    estudio: "El estudio (Opera Cloud, oct-2025 a dic-2026)",
    fuente: "Fuente: journal de Opera día por día. Depósito = pago en una reserva antes de su llegada; aplicado = 9910. El movimiento diario del Deposit Ledger calculado así cuadra con el Trial Balance de Opera al centavo en 38 de 39 días revisados; el saldo al 30-nov da 1,027,717 vs 1,025,211 del Trial Balance.",
    t1: "1. Qué pasó en 2026 por mes de estadía (% del revenue neto del mes)",
    h1: ["Mes", "Revenue neto", "Bruto/neto", "4m+ antes", "3m", "2m", "1m", "Mismo mes", "Cobrado antes del mes", "Pasó a CxC", "Aplicado 9910 ($)"],
    t2: "2. ¿Con cuánta anticipación entra? (reparto de lo cobrado antes del mes de llegada)",
    alta: "Temporada alta (llegadas nov-26 a ene-27)", baja: "Temporada baja (may–sep 2026)",
    t3: "3. Prueba: aplicados del modelo vs 9910 real de Opera (mismo revenue real)",
    h3: ["Mes", "Modelo", "Opera", "Diferencia"],
    t4: "4. Prueba: saldo del Deposit Ledger al 30-nov-2026 por mes de llegada",
    h4: ["Llegada", "Opera", "Modelo"],
    t5: "5. Tarjeta: cuánto se cobra con tarjeta y su retención",
    h5: ["Forma de pago", "Cobrado 2026", "%"],
    tarjeta: "Con tarjeta ≈ 45% de lo cobrado (no 70%). Criterio del owner: todo cobro con tarjeta —también los depósitos— retiene 5%, que se acredita el mes siguiente contra el IVA; nada contra Renta. Por eso: % cobro con tarjeta 45%, retención IVA 5%, retención Renta 0%.",
    conclu: "Conclusiones",
    puntos: [
      "Entre 40% y 55% del revenue de un mes entra como depósito antes de ese mes (diciembre ~70%). Más ~11% se deposita en el mismo mes antes del check-in.",
      "Temporada baja: casi todo entra el mes anterior. Temporada alta: el cobro empieza 3–4 meses antes. Por eso el saldo de depósitos sube de sep a nov y se consume de dic a abr.",
      "Aplicados: el modelo queda dentro de ±6% del 9910 real en 6 de los 11 meses y −2% en el acumulado ene–nov. Desvíos: marzo (mucho depósito del mismo mes), junio (un grupo) y octubre (hotel cerrado).",
      "Saldo al 30-nov: el modelo da ~937k vs 1,029k real. Lo que falta (~155k) son depósitos de bodas y grupos con más de 4 meses de anticipación (jul-2027, oct-2028), que la matriz de FinPlan no alcanza: los cuenta 4 meses antes.",
      "Reversos y devoluciones (~5% de lo recibido) son correcciones de pagos en reservas activas y ya quedan netos en la matriz; las cancelaciones con depósito son mínimas. Por eso la retención recomendada es 0.",
    ],
    limites: "Límites conocidos",
    lim: [
      "Ene–mar 2026 pueden estar bajos: Opera arrancó en oct-2025 y parte de esos depósitos se cobró antes.",
      "Octubre y septiembre 2026 casi sin operación: usan el promedio de temporada baja.",
      "La matriz llega a 4 meses antes; los depósitos con más anticipación quedan en «4m antes».",
      "Revisar con un año completo de Opera (dic-2027) y recalibrar.",
    ],
  },
  en: {
    dinamica: "The dynamic (how FinPlan calculates it)",
    pasos: [
      ["Booking", "The reservation TOTAL is calculated, together with how much must be paid as a deposit and when."],
      ["Deposit received", "Only a bank and liability movement: Bank (+) against Deposit Ledger (+) for the total amount. No invoice, no VAT or 10% service is recognized."],
      ["Guest arrives / invoice", "The deposit is applied to the stay (code 9910 in Opera): it leaves the Deposit Ledger for the same total. The invoice creates the (net) revenue, 13% VAT payable and 10% service payable."],
      ["Next month", "VAT is paid to the tax office and service to employees, like any sale."],
    ],
    formula: "In the model, for each stay month S: deposit received in month S−k = net revenue(S) × matrix[S][−k] × deposit factor. Applied in S = net revenue(S) × (sum of the «before» columns) × factor. The factor (1.11) only converts FinPlan's net revenue to the reservation total the deposit is based on; it does not split taxes. VAT and service still arise in the stay month.",
    estudio: "The study (Opera Cloud, Oct-2025 to Dec-2026)",
    fuente: "Source: Opera journal day by day. Deposit = payment on a reservation before arrival; applied = 9910. The daily Deposit Ledger movement computed this way matches Opera's Trial Balance to the cent on 38 of 39 days checked; the Nov-30 balance is 1,027,717 vs 1,025,211 in the Trial Balance.",
    t1: "1. What happened in 2026 by stay month (% of the month's net revenue)",
    h1: ["Month", "Net revenue", "Gross/net", "4m+ before", "3m", "2m", "1m", "Same month", "Collected before the month", "To A/R", "Applied 9910 ($)"],
    t2: "2. How far ahead does it come in? (split of what is collected before the arrival month)",
    alta: "High season (arrivals Nov-26 to Jan-27)", baja: "Low season (May–Sep 2026)",
    t3: "3. Test: model applied vs Opera 9910 (same actual revenue)",
    h3: ["Month", "Model", "Opera", "Difference"],
    t4: "4. Test: Deposit Ledger balance at Nov-30-2026 by arrival month",
    h4: ["Arrival", "Opera", "Model"],
    t5: "5. Cards: how much is collected by card and its withholding",
    h5: ["Payment method", "Collected 2026", "%"],
    tarjeta: "Cards ≈ 45% of collections (not 70%). Owner criterion: every card collection —deposits included— withholds 5%, credited the next month against VAT; nothing against income tax. Hence: card collection 45%, VAT withholding 5%, income-tax withholding 0%.",
    conclu: "Conclusions",
    puntos: [
      "40%–55% of a month's revenue comes in as a deposit before that month (December ~70%). Another ~11% is deposited in the arrival month before check-in.",
      "Low season: almost everything comes in the month before. High season: collection starts 3–4 months ahead, so the deposit balance builds Sep–Nov and is used Dec–Apr.",
      "Applied: the model is within ±6% of actual 9910 in 6 of 11 months and −2% for Jan–Nov. Gaps: March (many same-month deposits), June (one group), October (hotel closed).",
      "Nov-30 balance: model ~937k vs 1,029k actual. The gap (~155k) is wedding and group deposits more than 4 months out (Jul-2027, Oct-2028), beyond FinPlan's matrix: they are counted 4 months before.",
      "Reversals and refunds (~5% of receipts) are payment corrections on active reservations and are already net in the matrix; cancellations with a deposit are minimal. Hence the recommended retention is 0.",
    ],
    limites: "Known limits",
    lim: [
      "Jan–Mar 2026 may be understated: Opera went live in Oct-2025 and part of those deposits was collected earlier.",
      "October and September 2026 had almost no operation: they use the low-season average.",
      "The matrix reaches 4 months ahead; longer-lead deposits sit in «4m before».",
      "Review with a full year of Opera (Dec-2027) and recalibrate.",
    ],
  },
};

export default function EstudioDepositos({ title }: { title: string }) {
  const L = useLocale().startsWith("en") ? TXT.en : TXT.es;
  const card: React.CSSProperties = { background: "var(--bg-elevated)", border: "1px solid var(--border-medium)", borderRadius: 12, padding: "14px 18px", marginTop: 18 };
  const h: React.CSSProperties = { fontSize: 11, fontWeight: 800, color: GOLD, textTransform: "uppercase", letterSpacing: 0.5, margin: "14px 0 6px" };
  const p: React.CSSProperties = { fontSize: 12, color: "var(--text-secondary)", lineHeight: 1.55, margin: "4px 0" };
  const th: React.CSSProperties = { textAlign: "right", fontSize: 10, fontWeight: 800, color: "var(--text-secondary)", padding: "4px 6px", borderBottom: "1px solid var(--border-subtle)", whiteSpace: "nowrap" };
  const td: React.CSSProperties = { textAlign: "right", fontSize: 11.5, padding: "3px 6px", borderTop: "1px solid var(--border-subtle)", whiteSpace: "nowrap" };
  const tbl = (head: string[], rows: (string | number)[][]) => (
    <div style={{ overflowX: "auto" }}>
      <table className="mono" style={{ borderCollapse: "collapse", width: "100%" }}>
        <thead><tr>{head.map((x, i) => <th key={i} style={{ ...th, textAlign: i ? "right" : "left" }}>{x}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i}>{r.map((x, j) => <td key={j} style={{ ...td, textAlign: j ? "right" : "left" }}>{x}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
  const totA = E.aplicados.reduce((a, r) => a + r.modelo, 0), totR = E.aplicados.reduce((a, r) => a + r.real, 0);
  const cR = E.corte30nov.reduce((a, r) => a + r.real, 0), cM = E.corte30nov.reduce((a, r) => a + r.modelo, 0);
  return (
    <details style={card}>
      <summary style={{ cursor: "pointer", fontSize: 13, fontWeight: 800, color: "var(--text-primary)" }}>{title}</summary>

      <div style={h}>{L.dinamica}</div>
      <ol style={{ margin: "4px 0 6px 18px", padding: 0 }}>
        {L.pasos.map(([t, d]) => <li key={t} style={{ ...p, margin: "3px 0" }}><b style={{ color: "var(--text-primary)" }}>{t}.</b> {d}</li>)}
      </ol>
      <p style={p}>{L.formula}</p>

      <div style={h}>{L.estudio}</div>
      <p style={p}>{L.fuente}</p>

      <div style={{ ...h, color: "var(--text-primary)" }}>{L.t1}</div>
      {tbl(L.h1, E.real2026.map(r => [r.mes, usd(r.rev), r.bruto.toFixed(3), pct(r.o4, 1), pct(r.o3, 1), pct(r.o2, 1), pct(r.o1, 1), pct(r.o0, 1), pct(r.pre, 1), pct(r.cxc, 1), usd(r.apl)]))}

      <div style={{ ...h, color: "var(--text-primary)" }}>{L.t2}</div>
      {tbl(["", "4m+", "3m", "2m", "1m"], [[L.alta, ...E.curvaAlta.map(v => pct(v))], [L.baja, ...E.curvaBaja.map(v => pct(v))]])}

      <div style={{ ...h, color: "var(--text-primary)" }}>{L.t3}</div>
      {tbl(L.h3, [...E.aplicados.map(r => [r.mes, usd(r.modelo), usd(r.real), r.real ? `${((r.modelo / r.real - 1) * 100).toFixed(0)}%` : "—"]),
        ["Σ", usd(totA), usd(totR), `${((totA / totR - 1) * 100).toFixed(0)}%`]])}

      <div style={{ ...h, color: "var(--text-primary)" }}>{L.t4}</div>
      {tbl(L.h4, [...E.corte30nov.map(r => [r.mes, usd(r.real), usd(r.modelo)]), ["Σ", usd(cR), usd(cM)]])}

      <div style={{ ...h, color: "var(--text-primary)" }}>{L.t5}</div>
      {tbl(L.h5, TJ.formas.map(r => [r.forma, usd(r.monto), pct(r.pct, 1)]))}
      <p style={p}>{L.tarjeta}</p>

      <div style={h}>{L.conclu}</div>
      <ul style={{ margin: "4px 0 6px 18px", padding: 0 }}>{L.puntos.map(x => <li key={x} style={p}>{x}</li>)}</ul>
      <div style={h}>{L.limites}</div>
      <ul style={{ margin: "4px 0 0 18px", padding: 0 }}>{L.lim.map(x => <li key={x} style={p}>{x}</li>)}</ul>
    </details>
  );
}
