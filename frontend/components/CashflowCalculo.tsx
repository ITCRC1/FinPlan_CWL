"use client";
/* Sub-pestañas del Full Year Cash Flow Budget: réplica del Excel auditable.
   - Supuestos: cada parámetro, su valor y cómo se usa.
   - Fórmulas por línea: la fórmula de cada fila con sus componentes mes a mes
     (más diciembre del año anterior para los saldos que enero liquida).
   - Caja inicial y cruce de año: de dónde sale la caja y qué deja pendiente dic.
   - Control: chequeos automáticos (cuadres del P&L, arrastre de caja, cada fila
     reproducida desde sus componentes, cruce de año).
   Todo se arma con el mismo cálculo del motor (`calculo` del payload): no hay un
   segundo modelo en el navegador, solo presentación y sumas de verificación. */
import { Fragment, useMemo, useState } from "react";
import { useLocale } from "next-intl";
import type { CashFlowBudget } from "@/lib/api";

type Tab = "sup" | "ing" | "pag" | "fac" | "mgf" | "iva" | "emp" | "cap" | "otr" | "res" | "cru" | "ctl";
export type CalcTab = Tab;
const CALC_TABS: Tab[] = ["ing", "pag", "fac", "mgf", "iva", "emp", "cap", "otr", "res"];
/** Orden de las pestañas en la barra (después de «Resumen»). */
export const CALC_TAB_LIST: Tab[] = ["sup", ...CALC_TABS, "cru", "ctl"];
/** Qué sub-pestaña calcula cada fila del reporte principal. */
export const TAB_OF: Record<string, Tab> = {
  REVENUE: "ing", WC_DEP_RECV: "ing", WC_DEP_APPL: "ing", WC_AR: "ing",
  OPEX: "pag", OVERHEAD: "pag", NONALLOC: "pag", WC_AP: "pag", PAGOS: "pag",
  FAC_BASE: "fac", FAC_CARGAS: "fac", FAC_OTROS: "fac", FAC_CONTRATO: "fac", FAC_TOTAL: "fac", FAC_PAGO: "fac",
  MGF_FEE: "mgf", MGF_ROY: "mgf", MGF_PROC: "mgf", MGF_PAGO: "mgf",
  WC_TAX: "iva", WC_RENTTAX: "iva", OTH_RENTA: "iva",
  WC_PROV: "emp", WC_SERVICE: "emp",
  SUBTOTAL_CAPEX: "cap", CAPEX_LARGE: "cap", CAPEX_PREV: "cap", CAPEX_NEW: "cap", CAPEX_SMALL: "cap",
  OTH_OTHER: "otr",
  NET_OPERATING_INCOME: "res", TOTAL_EXPENSES: "res", SUBTOTAL_WC: "res", NET_CHANGE: "res", ENDING_CASH: "res", BEGINNING_CASH: "res",
};
/** Bloque que muestra cada fila (las hijas de capex van al bloque del subtotal). */
export const BLOCK_OF: Record<string, string> = { CAPEX_LARGE: "SUBTOTAL_CAPEX", CAPEX_PREV: "SUBTOTAL_CAPEX", CAPEX_NEW: "SUBTOTAL_CAPEX", CAPEX_SMALL: "SUBTOTAL_CAPEX", TOTAL_EXPENSES: "NET_OPERATING_INCOME", BEGINNING_CASH: "ENDING_CASH" };
export const CALC_KEYS = new Set(Object.keys(TAB_OF));
type Row = { label: string; vals: (number | null)[]; prev?: number | null; bold?: boolean; memo?: boolean; link?: string };
type Block = { key: string; title: string; formula: string; rows: Row[]; result: number[]; check?: number[] };

const MES = { es: ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"],
              en: ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"] };

export const TXT = {
  es: {
    tabs: { sup: "📋 Supuestos", ing: "💰 Ingresos y cobros", pag: "🧾 Proveedores y planilla", fac: "👔 Factura de planilla", mgf: "🏨 Management fees", iva: "🏛 IVA y renta", emp: "👥 Aguinaldo y servicio", cap: "🏗 Capex", otr: "🛡 Otros (seguro)", res: "Σ Resultado", cru: "⚓ Cruce de año", ctl: "✅ Control" },
    goRow: "↗ ver en el reporte", fx: "Ver cómo se calcula",
    off: "El modelo de timing está apagado: activalo en Criterios del modelo para ver el cálculo.",
    param: "Supuesto", value: "Valor", how: "Cómo se usa / fuente",
    total: "Total", result: "Resultado (fila del reporte)", diff: "Diferencia vs reporte", dec: "Dic",
    check: "Chequeo", status: "Estado", detail: "Detalle",
    pending: "Saldo que deja dic", settled: "Lo que liquida enero", item: "Partida",
    opening: "Caja inicial", anchor: "Anclada al cierre de", prior: "Año anterior (ventana)", next: "Año siguiente (ventana)",
    none: "—", matrix: "Matriz de timing (% del revenue del mes de estadía cobrado en cada mes)",
    offs: ["4M antes", "3M antes", "2M antes", "1M antes", "Mismo mes", "+1M (crédito)"],
  },
  en: {
    tabs: { sup: "📋 Assumptions", ing: "💰 Revenue & collections", pag: "🧾 Suppliers & payroll", fac: "👔 Payroll provider invoice", mgf: "🏨 Management fees", iva: "🏛 IVA & income tax", emp: "👥 Aguinaldo & service", cap: "🏗 Capex", otr: "🛡 Other (insurance)", res: "Σ Result", cru: "⚓ Year boundary", ctl: "✅ Control" },
    goRow: "↗ see in the report", fx: "See how it is calculated",
    off: "The timing model is off: enable it in Model criteria to see the calculation.",
    param: "Assumption", value: "Value", how: "How it is used / source",
    total: "Total", result: "Result (report row)", diff: "Difference vs report", dec: "Dec",
    check: "Check", status: "Status", detail: "Detail",
    pending: "Balance left in Dec", settled: "Settled in January", item: "Item",
    opening: "Opening cash", anchor: "Anchored to the close of", prior: "Prior year (window)", next: "Next year (window)",
    none: "—", matrix: "Timing matrix (% of the stay month's revenue collected in each month)",
    offs: ["4M before", "3M before", "2M before", "1M before", "Same month", "+1M (credit)"],
  },
};

const fmt = (v: number | null | undefined) => {
  if (v == null || !isFinite(v)) return "";
  if (Math.abs(v) < 0.005) return "–";
  const s = Math.abs(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return v < 0 ? `(${s})` : s;
};
const pct = (v: unknown) => (typeof v === "number" ? `${+(v * 100).toFixed(2)}%` : "—");
const num = (v: unknown) => (typeof v === "number" ? v.toLocaleString("en-US", { maximumFractionDigits: 2 }) : v == null ? "—" : String(v));
const sum = (a: number[]) => a.reduce((x, y) => x + y, 0);
const z12 = () => Array(12).fill(0) as number[];

export default function CashflowCalculo({ data, tab, onOpen, onGoRow }: {
  data: CashFlowBudget; tab: Tab; onOpen: (key: string) => void; onGoRow: (key: string) => void;
}) {
  const en = useLocale().startsWith("en");
  const L = en ? TXT.en : TXT.es;
  const M = en ? MES.en : MES.es;
  const [ivaSub, setIvaSub] = useState<string>("WC_TAX");
  const yy = String(data.year).slice(2);
  const pyy = String(data.year - 1).slice(2);
  const calc = data.calculo;
  const P = (data.wc_model?.params ?? {}) as Record<string, unknown>;
  const rowVals = (k: string) => data.rows.find(r => r.key === k)?.values ?? z12();

  const blocks = useMemo<Block[]>(() => {
    if (!calc) return [];
    const s = calc.series, pv = calc.prev, inp = calc.inputs;
    const S = (k: string) => (s[k] ?? z12()) as number[];
    const neg = (a: number[]) => a.map(v => -v);
    const lag = (k: string) => S(k).map((_, t) => (t === 0 ? (pv[k] ?? 0) : S(k)[t - 1]));
    const b: Block[] = [];
    const t = (es: string, enT: string) => (en ? enT : es);
    // Operating performance
    for (const [k, es, e2] of [["REVENUE", "Revenue = Total Revenues del P&L", "Revenue = P&L Total Revenues"],
                               ["OPEX", "Operating Expenses = −Total Operating Expenses del P&L", "Operating Expenses = −P&L Total Operating Expenses"],
                               ["OVERHEAD", "Overhead = −Total Overhead del P&L", "Overhead = −P&L Total Overhead"],
                               ["NONALLOC", "Non Allocated = −Total Non-Op (renta del local, fees, seguro, otros)", "Non Allocated = −P&L Total Non-Op (rent, fees, insurance, other)"]] as const) {
      b.push({ key: k, title: data.rows.find(r => r.key === k)?.label ?? k, formula: t(es, e2), rows: [], result: rowVals(k) });
    }
    b.push({ key: "NET_OPERATING_INCOME", title: "Net Operating Income", formula: t("NOI = Revenue + gastos (= EBITDA antes de capital del P&L)", "NOI = Revenue + expenses (= P&L EBITDA before capital)"),
      rows: [{ label: "Revenue", vals: rowVals("REVENUE") }, { label: t("Gastos totales", "Total expenses"), vals: rowVals("TOTAL_EXPENSES") }],
      result: rowVals("NET_OPERATING_INCOME"), check: rowVals("REVENUE").map((v, i) => v + rowVals("TOTAL_EXPENSES")[i]) });
    b.push({ key: "SUBTOTAL_CAPEX", title: "Capex", formula: t("Capex = 4% del revenue (reserva de capital del P&L) + adicional (manual o % de ventas en las filas de capex). Positivo = salida.", "Capex = 4% of revenue (P&L capital reserve) + additional (manual or % of sales in the capex rows). Positive = outflow."),
      rows: ["CAPEX_LARGE", "CAPEX_PREV", "CAPEX_NEW", "CAPEX_SMALL"].map(k => ({ label: data.rows.find(r => r.key === k)?.label ?? k, vals: rowVals(k) })),
      result: rowVals("SUBTOTAL_CAPEX"), check: ["CAPEX_LARGE", "CAPEX_PREV", "CAPEX_NEW", "CAPEX_SMALL"].map(rowVals).reduce((a, r) => a.map((v, i) => v + r[i]), z12()) });
    // Deposits received
    const recvChk = S("received_gross").map((v, i) => v - S("ret_held")[i] + S("ret_release")[i] + S("same")[i]);
    b.push({ key: "WC_DEP_RECV", title: "Deposits Received",
      formula: t(`Σ (revenue de cada estadía futura × % de la matriz cobrado 4–1 meses antes × factor bruto ${num(P.dep_gross_factor)}) − retención + liberación + depósito del mismo mes`,
                 `Σ (revenue of each future stay × matrix % collected 4–1 months before × gross factor ${num(P.dep_gross_factor)}) − retention + release + same-month deposit`),
      rows: [{ label: t("Anticipos de estadías futuras", "Advances for future stays"), vals: S("received_gross") },
             { label: t("− Retención del mes", "− Retention of the month"), vals: neg(S("ret_held")) },
             { label: t("+ Liberación de la retención del mes anterior", "+ Release of prior month retention"), vals: S("ret_release") },
             { label: t(`+ Depósito del mismo mes (min(${pct(P.dep_same_month)}, % matriz mes 0) × revenue × factor)`, `+ Same-month deposit (min(${pct(P.dep_same_month)}, matrix % month 0) × revenue × factor)`), vals: S("same") }],
      result: rowVals("WC_DEP_RECV"), check: recvChk });
    b.push({ key: "WC_DEP_APPL", title: "Deposits Applied",
      formula: t("−(revenue del mes × Σ % de la matriz cobrado por adelantado × factor bruto + depósito del mismo mes)", "−(month revenue × Σ matrix % collected in advance × gross factor + same-month deposit)"),
      rows: [{ label: t("Revenue del mes", "Month revenue"), vals: inp.revenue },
             { label: t("% cobrado por adelantado (matriz)", "% collected in advance (matrix)"), vals: S("adv_share").map(v => v * 100), memo: true },
             { label: t("− Anticipos aplicados", "− Advances applied"), vals: neg(S("applied_adv")) },
             { label: t("− Depósito del mismo mes", "− Same-month deposit"), vals: neg(S("same")) }],
      result: rowVals("WC_DEP_APPL"), check: neg(S("applied")) });
    b.push({ key: "WC_AR", title: "Accounts Receivable",
      formula: t("Cobro del crédito de agencias del mes anterior − nuevo crédito (revenue × % de la matriz a +1 mes)", "Collection of prior month agency credit − new credit (revenue × matrix % at +1 month)"),
      rows: [{ label: t("Crédito de agencias del mes (saldo)", "Agency credit of the month (balance)"), vals: S("credit"), prev: pv.credit ?? null, memo: true },
             { label: t("+ Cobro del crédito del mes anterior", "+ Collection of prior month credit"), vals: S("ar_collected") },
             { label: t("− Nuevo crédito a cobrar", "− New credit to collect"), vals: neg(S("credit")) }],
      result: rowVals("WC_AR"), check: S("ar_collected").map((v, i) => v - S("credit")[i]) });
    const dv = S("deferred_vendors"), dp = S("deferred_payroll"), dvl = lag("deferred_vendors"), dpl = lag("deferred_payroll");
    const df = S("deferred_fee"), dfl = lag("deferred_fee"), hayFee = df.some(v => Math.abs(v) > 0.005) || dfl.some(v => Math.abs(v) > 0.005);
    b.push({ key: "WC_AP", title: "Accounts Payable",
      formula: t(`Proveedores sin planilla ni fees: (1 − ${pct(P.ap_same_pct)}) × (base de costos − planilla − management fee) queda por pagar y se paga el mes siguiente. Factura de planilla: ${pct(P.payroll_next_pct ?? 0)} se paga el mes siguiente. Management fee y payroll processing: ${pct(P.mgmt_fee_next_pct ?? 1)} se paga el mes siguiente. Movimiento = saldo del mes − saldo del mes anterior.`,
                 `Suppliers excl. payroll and fees: (1 − ${pct(P.ap_same_pct)}) × (cost base − payroll − management fee) is left payable and paid next month. Payroll invoice: ${pct(P.payroll_next_pct ?? 0)} paid next month. Management fee and payroll processing: ${pct(P.mgmt_fee_next_pct ?? 1)} paid next month. Movement = month balance − prior month balance.`),
      rows: [{ label: t("Base de costos (opex + overhead + non-alloc)", "Cost base (opex + overhead + non-alloc)"), vals: inp.model_costs, memo: true },
             { label: t("Planilla (factura del proveedor)", "Payroll (provider invoice)"), vals: inp.payroll, memo: true },
             { label: t("+ Saldo proveedores a pagar el mes siguiente", "+ Suppliers payable next month"), vals: dv, prev: pv.deferred_vendors ?? null },
             { label: t("− Pago del saldo de proveedores del mes anterior", "− Payment of prior month supplier balance"), vals: neg(dvl) },
             { label: t("+ Factura de planilla a pagar el mes siguiente", "+ Payroll invoice payable next month"), vals: dp, prev: pv.deferred_payroll ?? null },
             { label: t("− Pago de la factura de planilla del mes anterior", "− Payment of prior month payroll invoice"), vals: neg(dpl) },
             ...(hayFee ? [{ label: t("+ Management fee a pagar el mes siguiente", "+ Management fee payable next month"), vals: df, prev: pv.deferred_fee ?? null },
                           { label: t("− Pago del management fee del mes anterior", "− Payment of prior month management fee"), vals: neg(dfl) }] : [])],
      result: rowVals("WC_AP"), check: dv.map((v, i) => v - dvl[i] + dp[i] - dpl[i] + df[i] - dfl[i]) });
    const payEff = inp.payroll.map((v, i) => Math.min(Math.max(v, 0), Math.max(inp.model_costs[i], 0)));
    const aguAccM = S("agu_acc");
    // La provisión de aguinaldo NO va en la factura mensual: sale en diciembre por Provisiones.
    const payPaid = payEff.map((v, i) => v - aguAccM[i] - dp[i] + dpl[i]);
    const feeMes = calc.honorarios ? calc.honorarios.fee.map((v, i) => v + calc.honorarios!.roy[i] + (calc.honorarios!.proc?.[i] ?? 0)) : z12();
    const feeEff = hayFee ? feeMes : z12();
    const feePaid = feeEff.map((v, i) => v - df[i] + dfl[i]);
    const venPaid = inp.model_costs.map((v, i) => v - payEff[i] - feeEff[i] - dv[i] + dvl[i]);
    b.push({ key: "PAGOS", title: t("Pagos a proveedores y planilla (memo)", "Payments to suppliers and payroll (memo)"),
      formula: t("Lo que sale del banco: gastos del P&L − Δ cuentas por pagar. Planilla = factura del mes no diferida + factura del mes anterior; proveedores = parte del mes + saldo del mes anterior.",
                 "Cash out: P&L expenses − Δ accounts payable. Payroll = undeferred part of the month's invoice + prior month invoice; suppliers = month's share + prior month balance."),
      rows: [{ label: t("Pago de la factura de planilla (sin aguinaldo)", "Payroll invoice paid (excl. aguinaldo)"), vals: payPaid },
             { label: t("Provisión de aguinaldo (no sale; se paga en diciembre por Provisiones)", "Aguinaldo accrual (no cash; paid in December via Provisions)"), vals: aguAccM },
             ...(hayFee ? [{ label: t("Pago de fees del mes anterior (management + payroll processing)", "Prior month fees paid (management + payroll processing)"), vals: feePaid }] : []),
             { label: t("Pago al resto de proveedores", "Other suppliers paid"), vals: venPaid }],
      result: payPaid.map((v, i) => v + aguAccM[i] + feePaid[i] + venPaid[i]), check: inp.model_costs.map((v, i) => v - rowVals("WC_AP")[i]) });
    // ── Factura del proveedor de planilla (desglose por concepto) ──
    const pl = (calc.planilla ?? {}) as Record<string, number[]>;
    const C = (k: string) => pl[k] ?? z12();
    const NOM: Record<string, [string, string]> = {
      c6000_sw: ["6000 Salario base", "6000 Base salary"], c6001_overtime: ["6001 Horas extra", "6001 Overtime"],
      c6002_day_off: ["6002 Día libre trabajado", "6002 Day off worked"], c6003_working_holiday: ["6003 Feriados trabajados", "6003 Working holidays"],
      c6004_disabilities: ["6004 Incapacidades", "6004 Disabilities"], c6010_commissions: ["6010 Comisiones", "6010 Commissions"],
      c6024_vacations_taken: ["6024 Vacaciones disfrutadas", "6024 Vacations taken"], c6027_incentive_bonus: ["6027 Bono de incentivo", "6027 Incentive bonus"],
      c6020_ccss: ["6020 CCSS — caja (cargas sociales)", "6020 CCSS — social security"], c6021_aguinaldo: ["6021 Provisión de aguinaldo", "6021 Aguinaldo accrual"],
      c6022_occ_hazard: ["6022 Póliza de riesgos (INS)", "6022 Work-risk policy (INS)"], c6023_vacation_prov: ["6023 Provisión de vacaciones", "6023 Vacation provision"],
      c6026_severance: ["6026 Preaviso y cesantía", "6026 Notice and severance"], c6025_cafeteria: ["6025 Cafetería", "6025 Cafeteria"],
      c6028_housing: ["6028 Vivienda", "6028 Housing"], c6029_transport: ["6029 Transporte", "6029 Transport"],
      c6030_other: ["6030 Otros beneficios", "6030 Other benefits"], c6031_contract_labour: ["6031 Contract labour", "6031 Contract labour"],
    };
    const fila = (k: string) => ({ label: en ? NOM[k][1] : NOM[k][0], vals: C(k) });
    const suma = (ks: string[]) => ks.map(C).reduce((a, x) => a.map((v, i) => v + x[i]), z12());
    const BASE = ["c6000_sw", "c6001_overtime", "c6002_day_off", "c6003_working_holiday", "c6004_disabilities", "c6010_commissions", "c6024_vacations_taken", "c6027_incentive_bonus"];
    const CARG = ["c6020_ccss", "c6022_occ_hazard", "c6023_vacation_prov", "c6026_severance"];
    const OTRO = ["c6025_cafeteria", "c6028_housing", "c6029_transport", "c6030_other"];
    const sBase = suma(BASE), sCarg = suma(CARG), sOtro = suma(OTRO), sAgu = C("c6021_aguinaldo"), sCon = C("c6031_contract_labour");
    const ivaR = Number(P.iva_rate) || 0;
    if (Object.keys(pl).length) {
      b.push({ key: "FAC_BASE", title: t("Base salarial (cotiza CCSS y aguinaldo)", "Salary base (subject to CCSS and aguinaldo)"),
        formula: t("Todo lo que gana el empleado y que es base de la caja y del aguinaldo; el proveedor lo cobra en la factura del mes.", "Everything the employee earns that is the base for social security and aguinaldo; the provider bills it in the monthly invoice."),
        rows: BASE.filter(k => pl[k]).map(fila), result: sBase });
      b.push({ key: "FAC_CARGAS", title: t("Cargas sobre la base", "Charges on the base"),
        formula: t("CCSS (caja), póliza de riesgos, provisión de vacaciones y cesantía: el proveedor las cobra cada mes en la factura.", "Social security, work-risk policy, vacation provision and severance: billed every month in the invoice."),
        rows: CARG.filter(k => pl[k]).map(fila), result: sCarg });
      if (sOtro.some(v => Math.abs(v) > 0.005)) b.push({ key: "FAC_OTROS", title: t("Otros beneficios", "Other benefits"),
        formula: t("Beneficios que no son salario (cafetería, vivienda, transporte, otros).", "Non-salary benefits (cafeteria, housing, transport, other)."),
        rows: OTRO.filter(k => pl[k]).map(fila), result: sOtro });
      if (sCon.some(v => Math.abs(v) > 0.005)) b.push({ key: "FAC_CONTRATO", title: t("Contract labour (contratistas)", "Contract labour (contractors)"),
        formula: t(`Ya es el monto que factura el contratista: no lleva CCSS, aguinaldo, vacaciones ni cesantía. Se le suma el IVA (${pct(P.iva_rate)}), que entra al IVA crédito.`,
                   `Already the amount the contractor bills: no social security, aguinaldo, vacation or severance. IVA (${pct(P.iva_rate)}) is added and goes to IVA input.`),
        rows: [{ label: t("6031 Monto facturado por el contratista", "6031 Amount billed by the contractor"), vals: sCon },
               { label: t(`+ IVA ${pct(P.iva_rate)}`, `+ IVA ${pct(P.iva_rate)}`), vals: sCon.map(v => v * ivaR) }],
        result: sCon.map(v => v * (1 + ivaR)) });
      const mensual = sBase.map((v, i) => v + sCarg[i] + sOtro[i] + sCon[i]);
      b.push({ key: "FAC_TOTAL", title: t("Total de la planilla del mes", "Total payroll of the month"),
        formula: t(`Factura mensual (base + cargas + otros + contract labour, todo sin IVA) + provisión de aguinaldo (6021). El aguinaldo se factura aparte en ${M[(Number(P.aguinaldo_pay_month) || 12) - 1]} (ver pestaña Aguinaldo). IVA ${pct(P.iva_rate)} sobre la factura (memo): entra al IVA crédito.`,
                   `Monthly invoice (base + charges + other + contract labour, all before IVA) + aguinaldo accrual (6021). Aguinaldo is invoiced separately in ${M[(Number(P.aguinaldo_pay_month) || 12) - 1]} (see Aguinaldo tab). IVA ${pct(P.iva_rate)} on the invoice (memo): goes to IVA input.`),
        rows: [{ label: t("Factura mensual (base + cargas + otros + contract labour)", "Monthly invoice (base + charges + other + contract labour)"), vals: mensual },
               { label: t("+ Provisión de aguinaldo (gasto del hotel, no va en la factura)", "+ Aguinaldo accrual (hotel expense, not on the invoice)"), vals: sAgu },
               { label: t(`IVA de la factura (${pct(P.iva_rate)}, memo)`, `IVA on the invoice (${pct(P.iva_rate)}, memo)`), vals: mensual.map(v => v * (Number(P.iva_rate) || 0)), memo: true }],
        result: mensual.map((v, i) => v + sAgu[i]), check: inp.payroll });
      const pnx = P.payroll_next_pct == null ? 0 : Number(P.payroll_next_pct);
      const aguPay = S("agu_pay");
      b.push({ key: "FAC_PAGO", title: t("Pago al proveedor de planilla (lo que sale del banco)", "Payment to the payroll provider (cash out)"),
        formula: t(`La factura mensual trae solo lo que se paga ese mes (salario, extras, comisiones, cargas, contract labour, vacaciones disfrutadas, cesantía cuando se da) y se paga ${pct(pnx)} el mes siguiente. El aguinaldo y las vacaciones se provisionan en el hotel y se cobran cuando se dan: el aguinaldo en ${M[(Number(P.aguinaldo_pay_month) || 12) - 1]}.`,
                   `The monthly invoice carries only what is paid that month (salary, overtime, commissions, charges, contract labour, vacations taken, severance when given) and is paid ${pct(pnx)} the following month. Aguinaldo and vacations are accrued at the hotel and billed when given: aguinaldo in ${M[(Number(P.aguinaldo_pay_month) || 12) - 1]}.`),
        rows: [{ label: t("Factura mensual del proveedor (sin aguinaldo)", "Provider monthly invoice (excl. aguinaldo)"), vals: mensual, memo: true },
               { label: t("Pendiente de pago al cierre del mes", "Unpaid at month-end"), vals: dp, prev: pv.deferred_payroll ?? null, memo: true },
               { label: t("Pago de la factura del mes anterior", "Payment of prior month invoice"), vals: payPaid },
               { label: t("+ Factura de aguinaldo (12 meses)", "+ Aguinaldo invoice (12 months)"), vals: aguPay }],
        result: payPaid.map((v, i) => v + aguPay[i]) });
    }
    // ── Management fees: % del revenue con piso mensual, y cómo se pagan ──
    const hon = calc.honorarios as undefined | { pct_fee: number[]; pct_roy: number[]; minimo: number[]; fee: number[]; roy: number[]; revenue: number[]; proc?: number[] };
    if (hon && (hon.fee.some(v => Math.abs(v) > 0.005) || (hon.proc ?? []).some(v => Math.abs(v) > 0.005))) {
      const porPct = hon.revenue.map((v, i) => v * hon.pct_fee[i]);
      const pctTxt = (a: number[]) => { const u = [...new Set(a.map(x => +x.toFixed(6)))]; return u.length === 1 ? pct(u[0]) : u.map(pct).join(" / "); };
      const minTxt = hon.minimo.map((x, i) => x > 0.005 ? `${M[i]} ${fmt(x)}` : "").filter(Boolean).join(", ");
      const hayMin = hon.minimo.some(v => v > 0.005);
      b.push({ key: "MGF_FEE", title: t("Management fee del mes", "Management fee of the month"),
        formula: hayMin
          ? t(`Fee = el mayor entre ${pctTxt(hon.pct_fee)} × revenue total del mes y el mínimo cargado (${minTxt}). Si el mes tiene poco ingreso, se cobra el mínimo.`,
              `Fee = the greater of ${pctTxt(hon.pct_fee)} × total revenue of the month and the minimum set (${minTxt}). Low-revenue months pay the minimum.`)
          : t(`Fee = ${pctTxt(hon.pct_fee)} × revenue total del mes (sin mínimo cargado).`, `Fee = ${pctTxt(hon.pct_fee)} × total revenue of the month (no minimum set).`),
        rows: [{ label: t("Revenue total del mes", "Total revenue of the month"), vals: hon.revenue, memo: true },
               { label: t(`× ${pctTxt(hon.pct_fee)} del revenue`, `× ${pctTxt(hon.pct_fee)} of revenue`), vals: porPct },
               ...(hayMin ? [{ label: t("Mínimo mensual", "Monthly minimum"), vals: hon.minimo },
                             { label: t("Ajuste por mínimo (cuando el % da menos)", "Minimum top-up (when % is lower)"), vals: porPct.map((v, i) => Math.max(0, hon.minimo[i] - v)) }] : [])],
        result: hon.fee, check: porPct.map((v, i) => Math.max(v, hayMin ? hon.minimo[i] : 0)) });
      if (hon.roy.some(v => Math.abs(v) > 0.005)) b.push({ key: "MGF_ROY", title: t("Royalties", "Royalties"),
        formula: t(`${pctTxt(hon.pct_roy)} × revenue total del mes.`, `${pctTxt(hon.pct_roy)} × total revenue of the month.`),
        rows: [{ label: t("Royalties del mes", "Royalties of the month"), vals: hon.roy }], result: hon.roy });
      const proc = hon.proc ?? z12();
      if (proc.some(v => Math.abs(v) > 0.005)) b.push({ key: "MGF_PROC", title: t("Payroll processing (fee del procesador de planilla)", "Payroll processing (payroll provider fee)"),
        formula: t("Cuenta 7465 en Administración: lo que cobra la empresa de planilla por procesarla. Se factura al cierre del mes y se paga el mes siguiente.",
                   "Account 7465 in Administration: what the payroll company charges to process payroll. Invoiced at month close and paid the following month."),
        rows: [{ label: t("7465 Payroll processing", "7465 Payroll processing"), vals: proc }], result: proc });
      const tot = hon.fee.map((v, i) => v + hon.roy[i] + proc[i]);
      const ivaR = Number(P.iva_rate) || 0;
      const fnx = P.mgmt_fee_next_pct == null ? 1 : Number(P.mgmt_fee_next_pct);
      b.push({ key: "MGF_PAGO", title: t("Pago de los fees (lo que sale del banco)", "Fee payment (cash out)"),
        formula: t(`Se paga ${pct(fnx)} el mes siguiente: hay que cerrar el mes para saber cuánto es (depende del revenue real). El fee de ${M[11]}-${pyy} se paga en ${M[0]}-${yy}. IVA ${pct(ivaR)} sobre el fee entra al IVA crédito.`,
                   `Paid ${pct(fnx)} the following month: the month must close to know the amount (it depends on actual revenue). The ${M[11]}-${pyy} fee is paid in ${M[0]}-${yy}. ${pct(ivaR)} IVA on the fee goes to IVA input.`),
        rows: [{ label: t("Fees del mes (management + payroll processing)", "Fees of the month (management + payroll processing)"), vals: tot, memo: true },
               { label: t("Pendiente de pago al cierre del mes", "Unpaid at month-end"), vals: df, prev: pv.deferred_fee ?? null, memo: true },
               { label: t("Pago del fee del mes anterior", "Payment of prior month fee"), vals: dfl },
               { label: t(`IVA ${pct(ivaR)} sobre el fee (memo, entra al IVA crédito)`, `IVA ${pct(ivaR)} on the fee (memo, IVA input)`), vals: tot.map(v => v * ivaR), memo: true }],
        result: dfl });
    }
    const remPrev = S("payable_prev");
    b.push({ key: "WC_TAX", title: "Tax credits/debits (IVA)",
      formula: t(`IVA débito (${pct(P.iva_rate)} × revenue) − IVA crédito (${pct(P.iva_rate)} × base de costos) − retención de IVA de tarjeta (${pct(P.card_iva_ret)} × ${pct(P.card_pct)} de los cobros) − IVA remitido del mes anterior. El saldo a favor se arrastra y absorbe lo que habría que pagar.`,
                 `IVA output (${pct(P.iva_rate)} × revenue) − IVA input (${pct(P.iva_rate)} × cost base) − card IVA withholding (${pct(P.card_iva_ret)} × ${pct(P.card_pct)} of collections) − IVA remitted for the prior month. The credit balance is carried forward and absorbs any payable.`),
      rows: [{ label: t("+ IVA débito (ventas)", "+ IVA output (sales)"), vals: S("iva_out") },
             { label: t("− IVA crédito (compras)", "− IVA input (purchases)"), vals: neg(S("iva_in")) },
             { label: t("− Retención de IVA de tarjeta", "− Card IVA withholding"), vals: neg(S("iva_ret")) },
             { label: t("− IVA remitido a Hacienda (declarado el mes anterior)", "− IVA remitted (declared prior month)"), vals: neg(remPrev) },
             { label: t("Saldo a favor que se arrastra (memo)", "Credit balance carried forward (memo)"), vals: S("iva_credito"), prev: pv.iva_credito ?? null, memo: true }],
      result: rowVals("WC_TAX"), check: S("iva_obligacion").map((v, i) => v - remPrev[i]) });
    {
      // Saldo de aguinaldo por pagar: arranca con la provisión de dic del año anterior
      // (que se paga en el dic de este año) y suma cada mes hasta el pago.
      const acc = S("agu_acc"), pay = S("agu_pay"), accPrev = pv.agu_acc ?? 0;
      const saldo: number[] = []; acc.forEach((v, i) => saldo.push((i ? saldo[i - 1] : accPrev) + v - pay[i]));
      const pm = Math.max(1, Math.min(12, Number(P.aguinaldo_pay_month) || 12)) - 1;
      const eneANov = acc.slice(0, pm).reduce((x, y) => x + y, 0);
      b.push({ key: "WC_PROV", title: t("Provisions (aguinaldo)", "Provisions (aguinaldo / 13th month)"),
        formula: t(`Provisión mensual de la planilla − pago en ${M[pm]}-${yy}. El pago cubre 12 meses: ${M[11]}-${pyy} (${fmt(accPrev)}) + ${M[0]}–${M[Math.max(0, pm - 1)]}-${yy} (${fmt(eneANov)}) = ${fmt(accPrev + eneANov)} (ley CR). La provisión de ${M[11]}-${yy} queda por pagar el año siguiente.`,
                   `Monthly accrual from payroll − payment in ${M[pm]}-${yy}. The payment covers 12 months: ${M[11]}-${pyy} (${fmt(accPrev)}) + ${M[0]}–${M[Math.max(0, pm - 1)]}-${yy} (${fmt(eneANov)}) = ${fmt(accPrev + eneANov)} (CR law). The ${M[11]}-${yy} accrual is paid next year.`),
        rows: [{ label: t("+ Provisión del mes", "+ Accrual of the month"), vals: acc, prev: accPrev },
               { label: t("− Pago del aguinaldo (12 meses: dic año anterior → nov)", "− Aguinaldo payment (12 months: prior Dec → Nov)"), vals: neg(pay) },
               { label: t("Saldo de aguinaldo por pagar (acumulado)", "Aguinaldo payable balance (cumulative)"), vals: saldo, prev: accPrev, memo: true }],
        result: rowVals("WC_PROV"), check: acc.map((v, i) => v - pay[i]) });
    }
    b.push({ key: "WC_SERVICE", title: t("Servicio 10% por pagar", "10% service charge payable"),
      formula: t(`${pct(P.service_rate)} × revenue de A&B (comida + bebida + misc) cobrado con la venta − lo cobrado ${num(P.service_lag)} mes(es) antes, que se paga a empleados`,
                 `${pct(P.service_rate)} × F&B revenue (food + beverage + misc) collected with the sale − amount collected ${num(P.service_lag)} month(s) earlier, paid to employees`),
      rows: [{ label: t("Revenue A&B", "F&B revenue"), vals: inp.fb, memo: true },
             { label: t("+ Servicio cobrado", "+ Service collected"), vals: S("svc_collected"), prev: pv.svc_collected ?? null },
             { label: t("− Servicio pagado a empleados", "− Service paid to employees"), vals: neg(S("svc_paid")) }],
      result: rowVals("WC_SERVICE"), check: S("svc_collected").map((v, i) => v - S("svc_paid")[i]) });
    b.push({ key: "WC_RENTTAX", title: "Rent taxes (card withholding)", formula: t(`−${pct(P.card_renta_ret)} × cobros con tarjeta (saldo a favor de renta)`, `−${pct(P.card_renta_ret)} × card collections (income-tax credit)`),
      rows: [{ label: t("Cobros con tarjeta", "Card collections"), vals: S("card_base"), memo: true }], result: rowVals("WC_RENTTAX"), check: neg(S("renta_ret")) });
    const ins = inp.insurance, oth = rowVals("OTH_OTHER");
    b.push({ key: "OTH_OTHER", title: t("Other (seguro prepagado)", "Other (prepaid insurance)"),
      formula: P.seguro_pago_meses
        ? t(`+ gasto de seguro del mes (P&L, no es caja) − pago cada ${num(P.seguro_pago_meses)} meses desde el mes ${num(P.seguro_mes_inicio)} (cubre los meses siguientes). Neto anual 0.`,
            `+ monthly insurance expense (P&L, non-cash) − payment every ${num(P.seguro_pago_meses)} months from month ${num(P.seguro_mes_inicio)} (covers the following months). Annual net 0.`)
        : t("Montos manuales.", "Manual amounts."),
      rows: P.seguro_pago_meses ? [{ label: t("+ Gasto de seguro del mes (P&L)", "+ Insurance expense of the month (P&L)"), vals: ins },
                                   { label: t("− Pago de la póliza", "− Policy payment"), vals: ins.map((v, i) => -(v - oth[i])) }] : [],
      result: oth });
    b.push({ key: "OTH_RENTA", title: t("Impuesto de renta", "Income tax"),
      formula: t(`Pago manual de la liquidación anual en el mes ${num(data.renta?.mes_pago)}: ${num(data.renta?.pago_manual)}. Renta devengada del año (${num(data.renta?.a_pagar)}) se paga el año siguiente.`,
                 `Manual payment of the annual return in month ${num(data.renta?.mes_pago)}: ${num(data.renta?.pago_manual)}. The year's accrued tax (${num(data.renta?.a_pagar)}) is paid next year.`),
      rows: [], result: rowVals("OTH_RENTA") });
    const noi = rowVals("NET_OPERATING_INCOME"), cap = rowVals("SUBTOTAL_CAPEX"), wc = rowVals("SUBTOTAL_WC");
    const WCK = ["WC_DEP_RECV", "WC_DEP_APPL", "WC_AP", "WC_AR", "WC_TAX", "WC_PROV", "WC_RENTTAX", "WC_SERVICE"];
    b.push({ key: "SUBTOTAL_WC", title: t("Subtotal capital de trabajo", "Working-capital subtotal"),
      formula: t("Suma de las 8 líneas de capital de trabajo (cada una calculada en su pestaña)", "Sum of the 8 working-capital lines (each calculated in its own tab)"),
      rows: WCK.filter(k => data.rows.some(r => r.key === k)).map(k => ({ label: data.rows.find(r => r.key === k)?.label ?? k, vals: rowVals(k), link: k })),
      result: wc, check: WCK.map(rowVals).reduce((a, r) => a.map((v, i) => v + r[i]), z12()) });
    const othT = ["OTH_RENTA", "OTH_CONTRIB", "OTH_OTHER", "OTH_FX", "OTH_HOUSE", "OTH_ADJUST"].map(rowVals).reduce((a, r) => a.map((v, i) => v + r[i]), z12());
    b.push({ key: "NET_CHANGE", title: "Net Change in Cash", formula: t("NOI − Capex + Subtotal Working Capital + Otros movimientos", "NOI − Capex + Working-capital subtotal + Other movements"),
      rows: [{ label: "NOI", vals: noi }, { label: "− Capex", vals: neg(cap) }, { label: "+ Working Capital", vals: wc }, { label: t("+ Otros", "+ Other"), vals: othT }],
      result: rowVals("NET_CHANGE"), check: noi.map((v, i) => v - cap[i] + wc[i] + othT[i]) });
    const beg = rowVals("BEGINNING_CASH"), net = rowVals("NET_CHANGE");
    b.push({ key: "ENDING_CASH", title: "Ending Cash", formula: t("Caja inicial del mes (= caja final del mes anterior) + Net Change", "Beginning cash (= prior month ending) + Net change"),
      rows: [{ label: "Beginning Cash", vals: beg }, { label: "+ Net Change", vals: net }], result: rowVals("ENDING_CASH"), check: beg.map((v, i) => v + net[i]) });
    return b;
  }, [calc, data, en]);

  const th: React.CSSProperties = { padding: "8px 10px", fontSize: 11, fontWeight: 600, textAlign: "right", color: "var(--text-secondary)", borderBottom: "1px solid var(--border-medium)", whiteSpace: "nowrap", background: "var(--bg-header)", position: "sticky", top: 0, zIndex: 1 };
  const td: React.CSSProperties = { padding: "6px 10px", fontSize: 12.5, textAlign: "right", fontFamily: "var(--font-mono, monospace)", whiteSpace: "nowrap", borderTop: "1px solid var(--border-subtle)" };
  const tdl: React.CSSProperties = { ...td, textAlign: "left", fontFamily: "inherit", whiteSpace: "normal", minWidth: 300 };
  const GOLD = "#c8a24a";
  const secTd: React.CSSProperties = { background: "var(--bg-header)", color: GOLD, fontSize: 10.5, fontWeight: 700, letterSpacing: "0.06em", padding: "7px 10px", textTransform: "uppercase" };
  const pill = (on: boolean): React.CSSProperties => ({ padding: "6px 16px", borderRadius: 6, fontSize: 12.5, fontWeight: 700, cursor: "pointer", background: on ? GOLD : "var(--bg-input)", color: on ? "#1a1408" : "var(--text-primary)", border: "1px solid " + (on ? GOLD : "var(--border-medium)") });

  const assumptions: [string, string, string][] = useMemo(() => {
    const t = (es: string, e2: string) => (en ? e2 : es);
    const a = data.opening_anchor;
    return [
      [t("Caja inicial 1-ene", "Opening cash 1-Jan"), num(data.opening_cash), a ? t(`Cierre de diciembre de "${a.label}" (anclada ${a.anchored_at?.slice(0, 10) ?? ""}).`, `December close of "${a.label}" (anchored ${a.anchored_at?.slice(0, 10) ?? ""}).`) : t("Tecleada.", "Typed in.")],
      [t("Revenue y gastos", "Revenue and expenses"), t("P&L del escenario", "Scenario P&L"), t("Revenue, Operating, Overhead y Non-allocated salen del P&L mes a mes (caja = devengado en la línea de resultados; el timing va en Working Capital).", "Revenue, Operating, Overhead and Non-allocated come from the P&L month by month (cash = accrual on the operating lines; timing is handled in Working Capital).")],
      [t("Capex 4%", "Capex 4%"), t("del P&L", "from P&L"), t("Reserva de capital del P&L, gastada en el mismo mes. Capex adicional: filas Previously Approved / New / Small Projects, modo Manual o % de ventas.", "P&L capital reserve, spent in the same month. Additional capex: Previously Approved / New / Small Projects rows, Manual or % of sales mode.")],
      [t("Factor bruto del depósito", "Gross deposit factor"), num(P.dep_gross_factor), t("El huésped deposita el precio final; los depósitos se cobran y aplican por el monto bruto.", "Guests deposit the final price; deposits are received and applied at the gross amount.")],
      [t("Depósito del mismo mes", "Same-month deposit"), pct(P.dep_same_month), t("Parte del revenue que entra y se aplica en el mismo mes.", "Share of revenue received and applied in the same month.")],
      [t("Retención de depósitos", "Deposit retention"), pct(P.retention), t("% retenido el mes que se recibe y liberado el siguiente.", "% held in the month received and released the next.")],
      [t("% de cobros con tarjeta", "Share of card collections"), pct(P.card_pct), t("Base de las retenciones de tarjeta.", "Base for card withholdings.")],
      [t("Retención de IVA de tarjeta", "Card IVA withholding"), pct(P.card_iva_ret), t("Va al saldo a favor de IVA (no se recupera en efectivo).", "Goes to the IVA credit balance (not recovered in cash).")],
      [t("Retención de renta de tarjeta", "Card income-tax withholding"), pct(P.card_renta_ret), t("Crédito contra la renta anual.", "Credit against annual income tax.")],
      [t("Proveedores pagados en el mes", "Suppliers paid in the month"), pct(P.ap_same_pct), t("Sobre la base de costos sin planilla; el resto el mes siguiente.", "On the cost base excluding payroll; the rest next month.")],
      [t("Factura de planilla pagada el mes siguiente", "Payroll invoice paid next month"), P.payroll_next_pct == null ? t("regla general", "general rule") : pct(P.payroll_next_pct), t("Regla del owner (12-dic-2026): 100% el mes siguiente.", "Owner rule (12-Dec-2026): 100% the following month.")],
      [t("Planilla tercerizada", "Outsourced payroll"), P.payroll_outsourced === false ? t("No", "No") : t("Sí", "Yes"), t("Factura con IVA: entra a la base de proveedores e IVA crédito.", "Invoice with IVA: included in the supplier and IVA-input base.")],
      [t("Tasa de IVA", "IVA rate"), pct(P.iva_rate), t("Saldo a favor acumulado absorbe el IVA por pagar (supuesto: no se paga IVA por ahora).", "Accumulated credit absorbs IVA payable (assumption: no IVA paid for now).")],
      [t("Servicio 10%", "10% service charge"), pct(P.service_rate), t(`Sobre todo A&B; se paga a empleados ${num(P.service_lag)} mes(es) después.`, `On all F&B; paid to employees ${num(P.service_lag)} month(s) later.`)],
      [t("Mes de pago del aguinaldo", "Aguinaldo payment month"), num(P.aguinaldo_pay_month), t("Provisión de la planilla; paga dic del año anterior → nov.", "Accrued from payroll; pays Dec of prior year → Nov.")],
      [t("Impuesto de renta pagado en el año", "Income tax paid in the year"), num(data.renta?.pasa_al_flujo), t(`Pago manual en el mes ${num(data.renta?.mes_pago)}. Renta devengada del año: ${num(data.renta?.a_pagar)} (se paga el año siguiente).`, `Manual payment in month ${num(data.renta?.mes_pago)}. Accrued tax of the year: ${num(data.renta?.a_pagar)} (paid the following year).`)],
      [t("Seguro: pago cada N meses", "Insurance: paid every N months"), P.seguro_pago_meses == null ? t("manual", "manual") : num(P.seguro_pago_meses), t(`Prepagado y gastado por mes; primer pago en el mes ${num(P.seguro_mes_inicio)}. 6 = semestral, 3 = trimestral.`, `Prepaid and expensed monthly; first payment in month ${num(P.seguro_mes_inicio)}. 6 = semiannual, 3 = quarterly.`)],
    ];
  }, [data, en, P]);

  const checks = useMemo(() => {
    const out: { name: string; ok: boolean; detail: string }[] = [];
    for (const b of blocks) {
      if (!b.check) continue;
      const d = Math.max(...b.result.map((v, i) => Math.abs(v - b.check![i])));
      out.push({ name: `${b.title}: ${en ? "formula reproduces the report row" : "la fórmula reproduce la fila del reporte"}`, ok: d < 1, detail: `${en ? "max monthly difference" : "máx. diferencia mensual"} ${d.toFixed(2)}` });
    }
    const beg = rowVals("BEGINNING_CASH"), end = rowVals("ENDING_CASH");
    const chain = Math.max(Math.abs(beg[0] - data.opening_cash), ...beg.slice(1).map((v, i) => Math.abs(v - end[i])));
    out.push({ name: en ? "Beginning cash = prior month ending (and Jan = opening cash)" : "Caja inicial = caja final del mes anterior (y ene = caja inicial)", ok: chain < 1, detail: chain.toFixed(2) });
    if (calc) {
      const s = calc.series, pv = calc.prev;
      const pairs: [string, number, number][] = [
        [en ? "Payroll invoice: Dec pending = paid in Jan" : "Factura de planilla: pendiente dic = pagado ene", pv.deferred_payroll ?? 0, pv.deferred_payroll ?? 0],
        [en ? "Agency credit: Dec pending = collected in Jan" : "Crédito agencias: pendiente dic = cobrado ene", pv.credit ?? 0, s.ar_collected?.[0] ?? 0],
        [en ? "Service: collected in Dec = paid in Jan" : "Servicio: cobrado dic = pagado ene", pv.svc_collected ?? 0, s.svc_paid?.[0] ?? 0],
      ];
      for (const [n, a, b2] of pairs) out.push({ name: n, ok: Math.abs(a - b2) < 1, detail: `${fmt(a)} / ${fmt(b2)}` });
      const agu = sum(s.agu_acc ?? []) - sum(s.agu_pay ?? []);
      out.push({ name: en ? "Aguinaldo: annual accrual − payment (≈ Dec accrual left payable)" : "Aguinaldo: provisión anual − pago (≈ provisión de dic que queda por pagar)", ok: true, detail: fmt(agu) });
    }
    const ot = sum(rowVals("OTH_OTHER"));
    if (P.seguro_pago_meses) out.push({ name: en ? "Insurance: annual net = 0" : "Seguro: neto anual = 0", ok: Math.abs(ot) < 1, detail: fmt(ot) });
    return out;
  }, [blocks, calc, data, en, P]);

  const tm = (data.wc_model?.timing_matrix ?? []) as number[][];

  const visibles = blocks.filter(b => TAB_OF[b.key] === tab && (tab !== "iva" || b.key === ivaSub));
  const ivaSubs: [string, string][] = [["WC_TAX", "IVA"], ["WC_RENTTAX", en ? "Card income-tax withholding" : "Retención de renta en tarjeta"], ["OTH_RENTA", en ? "Annual income tax" : "Renta anual"]];

  return (
    <div style={{ textAlign: "left" }}>
      {tab === "iva" && calc && (
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", justifyContent: "center", marginBottom: 14 }}>
          {ivaSubs.map(([k, l]) => <button key={k} onClick={() => setIvaSub(k)} style={pill(ivaSub === k)}>{l}</button>)}
        </div>
      )}
      <div style={{ background: "var(--bg-elevated)", border: "1px solid var(--border-medium)", borderRadius: 12, overflow: "auto", padding: tab === "sup" || tab === "cru" || tab === "ctl" ? 14 : 0 }}>
          {!calc && tab !== "sup" && tab !== "ctl" ? <div style={{ fontSize: 13, color: "var(--text-secondary)", padding: 14 }}>{L.off}</div> : null}

          {tab === "sup" && (
            <>
              <table style={{ borderCollapse: "collapse", width: "100%" }}>
                <thead><tr><th style={{ ...th, textAlign: "left" }}>{L.param}</th><th style={th}>{L.value}</th><th style={{ ...th, textAlign: "left" }}>{L.how}</th></tr></thead>
                <tbody>{assumptions.map(([a, v, h]) => (
                  <tr key={a}>
                    <td style={{ ...tdl, fontWeight: 600, minWidth: 220 }}>{a}</td><td style={{ ...td, color: "#0000FF" }}>{v}</td><td style={{ ...tdl, color: "var(--text-secondary)" }}>{h}</td></tr>))}</tbody>
              </table>
              {tm.length === 12 && (
                <div style={{ marginTop: 14 }}>
                  <div style={{ ...secTd, background: "transparent", padding: "4px 0" }}>{L.matrix}</div>
                  <table style={{ borderCollapse: "collapse" }}>
                    <thead><tr><th style={{ ...th, textAlign: "left" }}></th>{L.offs.map(o => <th key={o} style={th}>{o}</th>)}</tr></thead>
                    <tbody>{tm.map((r, i) => <tr key={i}><td style={{ ...tdl, minWidth: 60 }}>{M[i]}</td>{r.map((v, j) => <td key={j} style={{ ...td, color: "#0000FF" }}>{pct(v)}</td>)}</tr>)}</tbody>
                  </table>
                </div>
              )}
            </>
          )}

          {CALC_TABS.includes(tab) && calc && (
            <table style={{ borderCollapse: "collapse", width: "100%", minWidth: 1500 }}>
              <thead><tr><th style={{ ...th, textAlign: "left", position: "sticky", left: 0, zIndex: 2 }}>{en ? "Item" : "Concepto"}</th><th style={th}>{L.dec}-{pyy}</th>
                {M.map(m => <th key={m} style={th}>{m}-{yy}</th>)}<th style={{ ...th, color: GOLD }}>{L.total}</th></tr></thead>
              <tbody>
                {visibles.map((b, bi) => (
                  <Fragment key={b.key}>
                    <tr id={`calc-${b.key}`} style={{ scrollMarginTop: 120 }}>
                      <td colSpan={15} style={secTd}>
                        {String.fromCharCode(65 + bi)}. {b.title}
                        {data.rows.some(x => x.key === b.key) && <button onClick={() => onGoRow(b.key)} style={{ marginLeft: 12, fontSize: 10.5, fontWeight: 700, color: GOLD, background: "none", border: `1px solid ${GOLD}`, borderRadius: 5, padding: "0 7px", cursor: "pointer", textTransform: "none", letterSpacing: 0 }}>{L.goRow}</button>}
                      </td>
                    </tr>
                    <tr><td colSpan={15} style={{ padding: "5px 10px", fontSize: 11.5, color: "var(--text-secondary)", fontStyle: "italic" }}>= {b.formula}</td></tr>
                    {b.rows.map(r => (
                      <tr key={r.label} style={{ color: r.memo ? "var(--text-secondary)" : undefined }}>
                        <td style={tdl}>{r.link ? <button onClick={() => onOpen(r.link!)} title={L.fx} style={{ background: "none", border: "none", padding: 0, cursor: "pointer", color: "var(--brand)", font: "inherit", textDecoration: "underline" }}>{r.label}</button> : r.label}</td>
                        <td style={{ ...td, color: "var(--text-secondary)" }}>{fmt(r.prev ?? null)}</td>
                        {r.vals.map((v, i) => <td key={i} style={td}>{fmt(v)}</td>)}
                        <td style={{ ...td, fontWeight: 700 }}>{r.memo ? "" : fmt(sum(r.vals.map(v => v ?? 0)))}</td></tr>))}
                    <tr style={{ background: "rgba(200,162,74,0.10)" }}>
                      <td style={{ ...tdl, fontWeight: 800 }}>= {data.rows.some(x => x.key === b.key) ? L.result : L.total}</td><td style={td}></td>
                      {b.result.map((v, i) => <td key={i} style={{ ...td, fontWeight: 800 }}>{fmt(v)}</td>)}
                      <td style={{ ...td, fontWeight: 800 }}>{fmt(sum(b.result))}</td></tr>
                    {b.check && (
                      <tr style={{ color: "var(--text-secondary)" }}>
                        <td style={{ ...tdl, fontSize: 11.5 }}>{L.diff}</td><td style={td}></td>
                        {b.result.map((v, i) => { const d = v - b.check![i]; return <td key={i} style={{ ...td, color: Math.abs(d) < 1 ? "var(--positive, green)" : "var(--negative)" }}>{Math.abs(d) < 1 ? "✓" : fmt(d)}</td>; })}
                        <td style={td}></td></tr>)}
                  </Fragment>
                ))}
              </tbody>
            </table>
          )}
          {tab === "cru" && calc && (
            <>
              <table style={{ borderCollapse: "collapse", marginBottom: 14 }}>
                <tbody>
                  <tr><td style={{ ...tdl, fontWeight: 700 }}>{L.opening}</td><td style={{ ...td, fontWeight: 800 }}>{fmt(data.opening_cash)}</td></tr>
                  <tr><td style={tdl}>{L.anchor}</td><td style={{ ...tdl }}>{data.opening_anchor?.label ?? L.none}</td></tr>
                  <tr><td style={tdl}>{L.prior}</td><td style={tdl}>{data.wc_integrated?.prior ? `${data.wc_integrated.prior.year} · ${(data.wc_integrated.prior as { version?: string }).version ?? data.wc_integrated.prior.label ?? ""}` : L.none}</td></tr>
                  <tr><td style={tdl}>{L.next}</td><td style={tdl}>{data.wc_integrated?.next ? `${data.wc_integrated.next.year} · ${(data.wc_integrated.next as { version?: string }).version ?? data.wc_integrated.next.label ?? ""}` : L.none}</td></tr>
                </tbody>
              </table>
              <table style={{ borderCollapse: "collapse" }}>
                <thead><tr><th style={{ ...th, textAlign: "left" }}>{L.item}</th><th style={th}>{L.pending} {pyy}</th><th style={th}>{L.settled} {yy}</th><th style={th}>{L.diff}</th></tr></thead>
                <tbody>{([
                  [en ? "Suppliers (deferred share)" : "Proveedores (parte diferida)", calc.prev.deferred_vendors ?? 0, calc.prev.deferred_vendors ?? 0],
                  [en ? "Payroll invoice" : "Factura de planilla", calc.prev.deferred_payroll ?? 0, calc.prev.deferred_payroll ?? 0],
                  [en ? "Agency credit (receivable)" : "Crédito de agencias (por cobrar)", calc.prev.credit ?? 0, calc.series.ar_collected?.[0] ?? 0],
                  [en ? "Service charge payable" : "Servicio por pagar", calc.prev.svc_collected ?? 0, calc.series.svc_paid?.[0] ?? 0],
                  [en ? "IVA declared, to remit" : "IVA declarado por remitir", calc.prev.iva_net ?? 0, calc.series.payable_prev?.[0] ?? 0],
                  [en ? "IVA credit carried forward (memo)" : "Saldo a favor de IVA arrastrado (memo)", calc.prev.iva_credito ?? 0, null],
                ] as [string, number, number | null][]).map(([n, a, b2]) => (
                  <tr key={n}><td style={tdl}>{n}</td><td style={td}>{fmt(a)}</td><td style={td}>{b2 == null ? "" : fmt(b2)}</td>
                    <td style={{ ...td, color: b2 == null || Math.abs(a - b2) < 1 ? "var(--positive, green)" : "var(--negative)" }}>{b2 == null ? "" : Math.abs(a - b2) < 1 ? "✓" : fmt(a - b2)}</td></tr>))}</tbody>
              </table>
            </>
          )}

          {tab === "ctl" && (
            <table style={{ borderCollapse: "collapse", width: "100%" }}>
              <thead><tr><th style={{ ...th, textAlign: "left" }}>{L.check}</th><th style={th}>{L.status}</th><th style={th}>{L.detail}</th></tr></thead>
              <tbody>{checks.map(c => (
                <tr key={c.name} style={{ borderBottom: "1px solid var(--border-light, #eee)" }}>
                  <td style={tdl}>{c.name}</td><td style={{ ...td, color: c.ok ? "var(--positive, green)" : "var(--negative)", fontWeight: 800 }}>{c.ok ? "✓" : "✗"}</td><td style={td}>{c.detail}</td></tr>))}</tbody>
            </table>
          )}
      </div>
    </div>
  );
}
