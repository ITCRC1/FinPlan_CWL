"use client";
import { usePlanningScenario, usePlanningScenarioConUrl, sharedScenarioOr } from "@/lib/planningScenario";
import { manejarPegado, numeroDeExcel, repartirPegado } from "@/lib/pegarGrilla";
import { calcular, esCuenta } from "@/lib/calcular";
import { elegir } from "@/lib/escenarioPreferido";
import { useTranslations } from "next-intl";
import AvisoMoneda from "@/components/AvisoMoneda";
import AvisoLineasObligatorias from "@/components/AvisoLineasObligatorias";
import RecalcButton from "@/components/RecalcButton";
import { useEffect, useState, useCallback, useRef, useMemo } from "react";
import {
  getScenarios, getOpexDepts, getOpexDeptCheckbook, updateOpexEntry,
  getTipoCambio,
  opexExcelUrl, importOpexExcel, addOpexLines,
  type Scenario, type OpexAccount, type OpexEntry, type OpexDeptCheckbook,
  sembrarCuentas,
} from "@/lib/api";
import { mergeDepts, deptName, cargarDepartamentos, type CwlDept } from "@/lib/cwl-depts";
import { money2 } from "@/lib/fmt";
import { HOTEL_ID } from "@/lib/hotel";
import { deptosDeLaUnidad, useUnidad } from "@/lib/unidad";
import IrA from "@/components/IrA";

const MONTHS_FALLBACK = ["Ene","Feb","Mar","Abr","May","Jun","Jul","Ago","Sep","Oct","Nov","Dic"];
/** Llaves de mes del backend, en el mismo orden que MONTHS. `as const` para
 *  que sirvan de indice con tipo en las filas repartidas. */
const MONTH_KEYS = ["jan","feb","mar","apr","may","jun",
                    "jul","aug","sep","oct","nov","dec"] as const;


function fmtUsd(v: string | number | undefined) {
  const n = typeof v === "string" ? parseFloat(v) : (v ?? 0);
  if (!n || isNaN(n)) return <span style={{ color: "var(--text-disabled)" }}>—</span>;
  const s = "$" + Math.abs(n).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return <>{n < 0 ? `(${s})` : s}</>;
}

function fmtUsdNum(v: string): number {
  return parseFloat(v) || 0;
}

// Inline editable cell
/** El monto en dolares como texto, para el tooltip de una linea en colones. */
function fmtUsdTxt(v: string | number) {
  const n = typeof v === "string" ? parseFloat(v) : v;
  if (!n || isNaN(n)) return "$0";
  return "$" + n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

/**
 * Celda de un mes. La abre y la cierra la línea (`activa`), no ella misma: así
 * Tab o Enter guardan y pasan al mes siguiente sin soltar el teclado
 * (owner 2026-12-20: «poder ajustar todos los meses y que guarde sin
 * sobresaltos de la pantalla»).
 */
function NumCell({ value, activa, onAbrir, onSave, onIr, onCerrar, onPegar }: {
  value: string;
  activa: boolean;
  onAbrir: () => void;
  onSave: (v: number) => void;
  /** Tras guardar: +1 al mes siguiente, −1 al anterior. */
  onIr: (paso: 1 | -1) => void;
  onCerrar: () => void;
  /** Un bloque pegado desde Excel, con esta celda como esquina. */
  onPegar?: (bloque: string[][]) => void;
}) {
  const [draft, setDraft] = useState(money2(value));
  // Cada vez que se abre, arranca con lo que hay guardado.
  useEffect(() => { if (activa) setDraft(money2(value)); }, [activa]);   // eslint-disable-line react-hooks/exhaustive-deps
  // Tab y Enter ya guardaron: el blur que viene detrás no debe guardar otra vez.
  const hecho = useRef(false);

  function guardarSiCambio() {
    const n = parseFloat(draft.replace(/[\s,$₡]/g, ""));
    if (!isNaN(n) && Math.abs(n - (parseFloat(value) || 0)) > 0.0049) onSave(n);
  }

  return (
    <td
      className="mono"
      style={{ textAlign: "right", cursor: "text", padding: "2px 6px", minWidth: 78 }}
      onClick={() => { if (!activa) { hecho.current = false; onAbrir(); } }}
    >
      {activa ? (
        <input
          autoFocus
          onFocus={e => e.target.select()}
          value={draft}
          onChange={e => setDraft(e.target.value)}
          onBlur={() => { if (!hecho.current) { guardarSiCambio(); onCerrar(); } hecho.current = false; }}
          onPaste={onPegar
            ? e => manejarPegado(e, b => { hecho.current = true; onCerrar(); onPegar(b); })
            : undefined}
          onKeyDown={e => {
            if (e.key === "Enter" || e.key === "Tab") {
              e.preventDefault();
              hecho.current = true;
              guardarSiCambio();
              onIr(e.shiftKey ? -1 : 1);
            } else if (e.key === "Escape") {
              hecho.current = true;
              onCerrar();
            }
          }}
          className="fin-input"
          style={{ width: 80, textAlign: "right" }}
        />
      ) : fmtUsd(value)}
    </td>
  );
}

/**
 * Ventana para editar una línea completa: los doce meses a la vista, o un total
 * del año repartido parejo. Un solo guardado para toda la línea.
 * (owner 2026-12-20: «posicionarme en un detalle y que me dé la opción de poner
 * el mes o que se haga dividido entre todos los meses… parecido a como se agrega
 * una posición en payroll».)
 */
function EditarLineaModal({ acct, line, meses, busy, onClose, onSave }: {
  acct: OpexAccount;
  line: OpexEntry;
  meses: string[];
  busy: boolean;
  onClose: () => void;
  onSave: (body: Record<string, number | string>) => void;
}) {
  const t = useTranslations("opexCheckbook");
  const tc = useTranslations("common");
  const crc = (line.currency ?? "USD") === "CRC";
  // El nombre del detalle también se edita acá (owner 2026-12-20: «debe dejarme
  // editar el nombre del detalle»).
  const [desc, setDesc] = useState(line.detail_desc ?? "");
  const actual = MONTH_KEYS.map(mk => parseFloat((crc ? line.crc_months?.[mk] : line.months[mk]) ?? "0") || 0);
  const [vals, setVals] = useState<string[]>(actual.map(v => money2(String(v))));
  const [total, setTotal] = useState("");
  // Acepta una cuenta escrita a mano («170*12»), no solo un número: ver lib/calcular.ts.
  // Sirve igual para el campo de reparto y para los doce meses.
  // La casilla vacía sigue valiendo 0, como con el Number() anterior: vaciar un mes
  // para dejarlo en cero es algo que ya se hacía, y calcular("") da NaN.
  const num = (s: string) => (String(s ?? "").trim() === "" ? 0 : calcular(s));
  const nums = vals.map(num);
  const malos = nums.map(v => !Number.isFinite(v));
  const suma = nums.reduce((a, b) => a + (Number.isFinite(b) ? b : 0), 0);
  const simbolo = crc ? "₡" : "$";

  /** Total del año entre doce, a dos decimales; diciembre se queda con los centavos que sobran. */
  function repartir() {
    const tot = num(total);
    if (!Number.isFinite(tot)) return;
    const cent = Math.round(tot * 100);
    const base = Math.trunc(cent / 12);
    setVals(MONTH_KEYS.map((_, i) => ((i === 11 ? cent - base * 11 : base) / 100).toFixed(2)));
  }

  function guardar() {
    // Solo los meses que cambiaron: lo que no se tocó no se escribe.
    const body: Record<string, number | string> = {};
    MONTH_KEYS.forEach((mk, i) => {
      if (Math.abs(nums[i] - actual[i]) > 0.0049) body[crc ? `crc_${mk}` : mk] = Math.round(nums[i] * 100) / 100;
    });
    if (desc.trim() !== (line.detail_desc ?? "").trim()) body.detail_desc = desc.trim();
    if (!Object.keys(body).length) { onClose(); return; }
    onSave(body);
  }

  const inp: React.CSSProperties = {
    background: "var(--bg-input)", color: "var(--text-primary)",
    border: "1px solid var(--border-medium)", borderRadius: 4,
    padding: "6px 8px", fontSize: 13, width: "100%",
  };
  const lbl: React.CSSProperties = { fontSize: 11, color: "var(--text-secondary)", marginBottom: 4, display: "block" };
  const puede = !malos.some(Boolean) && !busy;

  return (
    // Sin cerrar al hacer clic afuera: igual que la ventana de planilla, se cierra
    // con Cancelar o Guardar (al seleccionar un monto y soltar el mouse afuera se
    // perdía todo).
    <div style={{
      position: "fixed", inset: 0, background: "rgba(0,0,0,0.5)", zIndex: 50,
      display: "flex", alignItems: "center", justifyContent: "center",
    }}>
      <div style={{
        background: "var(--bg-surface)", border: "1px solid var(--border-medium)",
        borderRadius: 8, padding: 20, width: 680, maxWidth: "94vw", maxHeight: "92vh", overflowY: "auto",
      }}>
        <h3 style={{ margin: "0 0 4px", fontSize: 16, color: "var(--text-primary)" }}>
          {acct.account_code} — {acct.account_name}
        </h3>
        <p style={{ margin: "0 0 16px", fontSize: 12, color: "var(--text-secondary)" }}>
          {t("editLineOf", { det: line.detail_code ?? "", desc: line.detail_desc || "—", moneda: crc ? "CRC" : "USD" })}
        </p>

        <label style={lbl}>{t("editLineDesc")}</label>
        <input value={desc} onChange={e => setDesc(e.target.value)} maxLength={200}
          placeholder={t("editLineDescPh")} style={{ ...inp, marginBottom: 16 }} />

        <label style={lbl}>{t("editLineSpread")}</label>
        <div style={{ display: "flex", gap: 8, marginBottom: 16 }}>
          <input value={total} onChange={e => setTotal(e.target.value)} className="mono" inputMode="decimal"
            placeholder={`${simbolo}0.00`} style={{ ...inp, width: 180, textAlign: "right" }}
            onKeyDown={e => { if (e.key === "Enter") repartir(); }} />
          {esCuenta(total) && Number.isFinite(num(total)) && (
            <span className="mono" style={{ alignSelf: "center", fontSize: 12.5, color: "var(--text-secondary)" }}>
              = {simbolo}{num(total).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
            </span>
          )}
          <button onClick={repartir} disabled={!Number.isFinite(num(total)) || total.trim() === ""} style={{
            padding: "6px 14px", fontSize: 12.5, borderRadius: 5, cursor: "pointer",
            background: "var(--bg-elevated)", color: "var(--text-primary)",
            border: "1px solid var(--border-medium)" }}>{t("editLineSpreadBtn")}</button>
        </div>

        <label style={lbl}>{t("editLineMonths")}</label>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(6, 1fr)", gap: 8 }}>
          {MONTH_KEYS.map((mk, i) => (
            <div key={mk}>
              <div style={{ fontSize: 10.5, color: "var(--text-secondary)", marginBottom: 2 }}>{meses[i]}</div>
              <input value={vals[i]} className="mono" inputMode="decimal"
                onFocus={e => e.target.select()}
                onChange={e => setVals(prev => prev.map((v, k) => k === i ? e.target.value : v))}
                style={{ ...inp, textAlign: "right", fontSize: 12.5,
                  borderColor: malos[i] ? "var(--negative)" : "var(--border-medium)" }} />
              {esCuenta(vals[i]) && Number.isFinite(nums[i]) && (
                <div className="mono" style={{ fontSize: 10, color: "var(--text-secondary)", textAlign: "right", marginTop: 2 }}>
                  = {nums[i].toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                </div>
              )}
            </div>
          ))}
        </div>
        <div style={{ marginTop: 12, fontSize: 12.5, color: "var(--text-secondary)", textAlign: "right" }}>
          {t("editLineTotal")}{" "}
          <b className="mono" style={{ color: "var(--text-primary)" }}>
            {simbolo}{suma.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
          </b>
          {"  ·  "}{t("editLineBefore")}{" "}
          <span className="mono">
            {simbolo}{actual.reduce((a, b) => a + b, 0).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
          </span>
        </div>

        <div style={{ display: "flex", justifyContent: "flex-end", gap: 8, marginTop: 20 }}>
          <button onClick={onClose} disabled={busy} style={{
            padding: "7px 14px", fontSize: 13, borderRadius: 5, cursor: "pointer",
            background: "var(--bg-surface)", color: "var(--text-secondary)",
            border: "1px solid var(--border-medium)" }}>{tc("cancel")}</button>
          <button onClick={guardar} disabled={!puede}
            style={{
              padding: "7px 16px", fontSize: 13, borderRadius: 5, fontWeight: 600,
              cursor: puede ? "pointer" : "not-allowed",
              background: puede ? "var(--brand)" : "var(--bg-surface)",
              color: puede ? "#fff" : "var(--text-disabled)", border: "none" }}>
            {busy ? "…" : tc("save")}
          </button>
        </div>
      </div>
    </div>
  );
}

// Collapsible account group
function AccountGroup({
  acct,
  expanded,
  onToggle,
  onSaveEntry,
  onPegarBloque,
  onToggleMoneda,
  onAddLines,
  onEditarLinea,
  saving,
  addingLines,
}: {
  acct: OpexAccount;
  expanded: boolean;
  onToggle: () => void;
  onSaveEntry: (entry: OpexEntry, monthKey: string, value: number) => void;
  /** Un bloque de Excel pegado: `{línea: {mes: valor}}`, en una sola pasada.
   *  ⚠️ Agrupado por LÍNEA: guardar de a una celda es un PATCH y una recarga
   *  del departamento cada vez. */
  onPegarBloque: (porLinea: { entry: OpexEntry; meses: Record<string, number> }[]) => void;
  onToggleMoneda: (entry: OpexEntry) => void;
  onAddLines: (acct: OpexAccount) => void;
  /** Abre la ventana para editar la línea entera (doce meses o repartir). */
  onEditarLinea: (acct: OpexAccount, line: OpexEntry) => void;
  saving: string | null;
  addingLines: string | null;   // account_code currently being extended
}) {
  /**
   * Reparte un bloque de Excel desde la celda: a la derecha y hacia abajo,
   * **sin salirse de esta cuenta** —las líneas de otra están separadas por su
   * subtotal y seguir de largo escribiría donde nadie estaba mirando—.
   */
  function pegarDesde(li: number, mi: number, bloque: string[][]) {
    const porLinea = new Map<string, { entry: OpexEntry; meses: Record<string, number> }>();
    repartirPegado(bloque, li, mi, acct.lines.length, MONTH_KEYS.length,
      (f, c, valor) => {
        const linea = acct.lines[f];
        const crc = (linea.currency ?? "USD") === "CRC";
        const slot = porLinea.get(linea.id)
          ?? { entry: linea, meses: {} as Record<string, number> };
        slot.meses[`${crc ? "crc_" : ""}${MONTH_KEYS[c]}`] = numeroDeExcel(valor);
        porLinea.set(linea.id, slot);
      });
    if (porLinea.size) onPegarBloque([...porLinea.values()]);
  }

  const t = useTranslations("opexCheckbook");
  const isAdding = addingLines === acct.account_code;

  // La celda abierta: línea y mes. Tab/Enter guardan y pasan al mes siguiente;
  // después de diciembre sigue en enero de la línea de abajo, sin salirse de la cuenta.
  const [activa, setActiva] = useState<{ li: number; mi: number } | null>(null);
  function ir(li: number, mi: number, paso: 1 | -1) {
    let l = li, m = mi + paso;
    if (m > 11) { l += 1; m = 0; }
    if (m < 0) { l -= 1; m = 11; }
    setActiva(l >= 0 && l < acct.lines.length ? { li: l, mi: m } : null);
  }

  return (
    <>
      {/* Account header row */}
      <tr
        style={{
          background: "var(--bg-elevated)",
          borderTop: "1px solid var(--border-medium)",
        }}
      >
        <td colSpan={2} style={{
          color: "var(--text-primary)", fontWeight: 600, fontSize: 12,
          paddingLeft: 8, cursor: "pointer",
        }}
          onClick={onToggle}
        >
          <span style={{ marginRight: 6, color: "var(--text-secondary)", fontSize: 10 }}>
            {expanded ? "▾" : "▸"}
          </span>
          {acct.account_code} — {acct.account_name}
          <span style={{ marginLeft: 8, fontSize: 10, color: "var(--text-secondary)" }}>
            ({acct.lines.length} líneas)
          </span>
          <button
            onClick={e => { e.stopPropagation(); onAddLines(acct); }}
            disabled={isAdding}
            style={{
              marginLeft: 12, padding: "1px 8px", fontSize: 10, borderRadius: 3,
              background: isAdding ? "var(--bg-elevated)" : "var(--bg-input)",
              color: isAdding ? "var(--text-disabled)" : "var(--text-secondary)",
              border: "1px solid var(--border-subtle)", cursor: isAdding ? "default" : "pointer",
              verticalAlign: "middle",
            }}
          >
            {isAdding ? "…" : t("add10Lines")}
          </button>
        </td>
        {MONTH_KEYS.map(mk => (
          <td key={mk} className="mono" style={{
            textAlign: "right", fontSize: 12, fontWeight: 600,
            color: "var(--brand)", padding: "4px 6px",
          }}>
            {fmtUsd(acct.monthly_totals[mk])}
          </td>
        ))}
        <td className="mono" style={{
          textAlign: "right", fontWeight: 700, color: "var(--brand)", padding: "4px 8px",
        }}>
          {fmtUsd(acct.annual_total)}
        </td>
      </tr>

      {/* Detail lines */}
      {expanded && acct.lines.map((line, li) => (
        <tr key={line.id} style={{ opacity: saving === line.id ? 0.6 : 1 }}>
          <td style={{
            color: "var(--text-secondary)", fontSize: 10,
            paddingLeft: 24, minWidth: 50,
          }}>
            {line.detail_code}
          </td>
          <td style={{ color: "var(--text-secondary)", fontSize: 11, maxWidth: 220 }}>
            {line.detail_desc || "—"}
            <button
              onClick={() => onEditarLinea(acct, line)}
              title={t("editLineHint")}
              style={{
                marginLeft: 6, padding: "1px 5px", borderRadius: 3, cursor: "pointer",
                fontSize: 10, background: "transparent", color: "var(--text-secondary)",
                border: "1px solid var(--border-medium)",
              }}>
              ✎
            </button>
            <button
              onClick={() => onToggleMoneda(line)}
              title={(line.currency ?? "USD") === "CRC"
                ? t("lineCrcHint")
                : t("lineUsdHint")}
              style={{
                marginLeft: 6, padding: "1px 5px", borderRadius: 3, cursor: "pointer",
                fontSize: 9.5, fontWeight: 700, letterSpacing: 0.3,
                background: (line.currency ?? "USD") === "CRC"
                  ? "var(--bg-elevated)" : "transparent",
                color: (line.currency ?? "USD") === "CRC"
                  ? "var(--accent-gold, #856404)" : "var(--text-disabled)",
                border: "1px solid var(--border-medium)",
              }}>
              {(line.currency ?? "USD") === "CRC" ? "₡ CRC" : "$ USD"}
            </button>
          </td>
          {MONTH_KEYS.map((mk, mi) => (
            (line.currency ?? "USD") === "CRC" ? (
              <NumCell
                key={mk}
                value={line.crc_months?.[mk] ?? "0"}
                activa={activa?.li === li && activa?.mi === mi}
                onAbrir={() => setActiva({ li, mi })}
                onCerrar={() => setActiva(a => (a?.li === li && a?.mi === mi) ? null : a)}
                onIr={paso => ir(li, mi, paso)}
                onSave={v => onSaveEntry(line, `crc_${mk}`, v)}
                onPegar={b => pegarDesde(li, mi, b)}
              />
            ) : (
              <NumCell
                key={mk}
                value={line.months[mk] ?? "0"}
                activa={activa?.li === li && activa?.mi === mi}
                onAbrir={() => setActiva({ li, mi })}
                onCerrar={() => setActiva(a => (a?.li === li && a?.mi === mi) ? null : a)}
                onIr={paso => ir(li, mi, paso)}
                onSave={v => onSaveEntry(line, mk, v)}
                onPegar={b => pegarDesde(li, mi, b)}
              />
            )
          ))}
          <td className="mono" style={{
            textAlign: "right", fontSize: 11,
            color: parseFloat(line.annual_total) > 0 ? "var(--text-primary)" : "var(--text-disabled)",
          }}>
            {(line.currency ?? "USD") === "CRC" ? (
              <span title={`Equivale a ${fmtUsdTxt(line.annual_total)} con el tipo de cambio de cada mes`}>
                ₡{Number(line.crc_annual ?? 0).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
              </span>
            ) : fmtUsd(line.annual_total)}
          </td>
        </tr>
      ))}
    </>
  );
}

export default function OpexCheckbookPage() {
  const tc = useTranslations("common");
  const t = useTranslations("opexCheckbook");
  const tm = useTranslations("months");
  const MONTHS = (tm.raw("short") as string[]) ?? MONTHS_FALLBACK;
  const [scenarioId, setScenarioId] = usePlanningScenarioConUrl();
  const [scenarios, setScenarios]         = useState<Scenario[]>([]);
  const [depts, setDepts]                 = useState<CwlDept[]>([]);
  const [selectedDept, setSelected]       = useState<string | null>(null);
  // Hotel o Villas: solo los departamentos de esa unidad. `deptsVista` es lo que se
  // ve y se elige; `depts` sigue siendo la lista completa de la versión.
  const [unidad] = useUnidad();
  const deptsVista = useMemo(() => deptosDeLaUnidad(depts, unidad), [depts, unidad]);
  useEffect(() => {
    if (!depts.length) return;
    setSelected(prev => (prev && deptsVista.some(d => d.dept_code === prev))
      ? prev : (deptsVista[0]?.dept_code ?? null));
  }, [depts, deptsVista]);
  // TC del escenario: al pasar una linea a colones se siembran los colones con el
  // dolar actual x este TC, para no perder lo que ya estaba cargado.
  const [tcPromedio, setTcPromedio]       = useState(0);
  const [checkbook, setCheckbook]         = useState<OpexDeptCheckbook | null>(null);
  const [expanded, setExpanded]           = useState<Set<string>>(new Set());
  const [loading, setLoading]             = useState(true);
  const [deptLoading, setDeptLoading]     = useState(false);
  const [saving, setSaving]               = useState<string | null>(null);
  const [xlsxUploading, setXlsxUploading] = useState(false);
  const [xlsxMsg, setXlsxMsg]             = useState<string | null>(null);
  const [addingLines, setAddingLines]     = useState<string | null>(null);
  const [error, setError]                 = useState<string | null>(null);
  const fileInputRef                       = useRef<HTMLInputElement>(null);

  useEffect(() => {
    async function init() {
      try {
        const all = await getScenarios(HOTEL_ID);
        setScenarios(all);
        // La regla del owner, una sola: `elegir(all, "budget")` = Budget Working
        // 2027. Acá había un año QUEMADO A MANO y, si no aparecía, `all[0]` —
        // que con `/scenarios/` ordenado por año descendente es **Working
        // 2035**. Ver `lib/escenarioPreferido`.
        const sc = elegir(all, "budget") ?? all[0];
        if (!sc) { setError(`No hay escenarios para ${HOTEL_ID}.`); return; }
        setScenarioId(sharedScenarioOr(sc.id));
      } catch (e: unknown) {
        setError(e instanceof Error ? e.message : "Error");
      } finally {
        setLoading(false);
      }
    }
    init();
  }, []);

  // Recargar departamentos cuando cambia el escenario (sync con Master Data)
  useEffect(() => {
    if (!scenarioId) return;
    getTipoCambio(scenarioId).then(r => {
      const v = r.months.map(m => Number(m.tc_crc_usd ?? 0)).filter(x => x > 0);
      setTcPromedio(v.length ? v.reduce((a, b) => a + b, 0) / v.length : 0);
    }).catch(() => setTcPromedio(0));
    getOpexDepts(scenarioId).then(async dbDepts => {
      await cargarDepartamentos();   // nombres del catálogo, no de una lista a mano
      const d = mergeDepts(dbDepts.map(x => x.dept_code), "OPEX");
      setDepts(d);
      // Qué departamento se abre lo decide el efecto de `deptsVista`, que sabe de
      // qué unidad se trata.
    }).catch(() => { /* sin depts para este escenario */ });
  }, [scenarioId]);

  // El último departamento PEDIDO. Al cambiar rápido (o al entrar con una unidad
  // elegida) quedan dos pedidos en el aire y ganaba el que llegara último: la pantalla
  // decía «0115 Villas» con los renglones de Rooms.
  const pedido = useRef("");
  /**
   * `silencioso`: la recarga que sigue a un guardado. **No** esconde la tabla ni
   * vuelve a decidir qué cuentas van abiertas. Antes cada celda guardada ponía
   * «Cargando…» en lugar de la tabla: la página se encogía, el navegador volvía
   * arriba y las cuentas abiertas a mano se cerraban (owner 2026-12-20, 7670 de
   * Administración: «pongo enero y brinca… y va al principio de la pantalla»).
   */
  const loadDept = useCallback(async (deptCode: string, silencioso = false) => {
    if (!scenarioId) return;
    const este = `${scenarioId}/${deptCode}`;
    pedido.current = este;
    if (!silencioso) setDeptLoading(true);
    try {
      const cb = await getOpexDeptCheckbook(scenarioId, deptCode);
      if (pedido.current !== este) return;   // ya se pidió otro
      setCheckbook(cb);
      if (!silencioso) {
        // Al entrar al departamento: abiertas las cuentas que tienen monto.
        setExpanded(new Set(
          cb.accounts.filter(a => parseFloat(a.annual_total) > 0).map(a => a.account_code)
        ));
      }
    } finally {
      if (pedido.current === este && !silencioso) setDeptLoading(false);
    }
  }, [scenarioId]);

  const [sembrando, setSembrando] = useState(false);
  /** Abre en CERO las cuentas que el catálogo le da a este departamento.
   *  Sin esto no había forma de empezar a presupuestar uno desde la pantalla:
   *  el Club Madresal tenía planilla e ingreso y ninguna línea donde escribir. */
  async function sembrar() {
    if (!scenarioId || !selectedDept) return;
    setSembrando(true);
    try {
      const r = await sembrarCuentas(scenarioId, selectedDept, ["7"]);
      await loadDept(selectedDept);
      alert(r.creadas
        ? t("seedOpened", { n: r.creadas, dept: selectedDept })
        : t("seedNothing"));
    } catch (e) {
      alert(e instanceof Error ? e.message : tc("error"));
    } finally { setSembrando(false); }
  }

  useEffect(() => {
    if (selectedDept) loadDept(selectedDept);
  }, [selectedDept, loadDept]);

  async function handleSaveEntry(entry: OpexEntry, monthKey: string, value: number) {
    if (!scenarioId) return;
    setSaving(entry.id);
    try {
      await updateOpexEntry(scenarioId, entry.id, { [monthKey]: value });
      if (selectedDept) await loadDept(selectedDept, true);
    } finally {
      setSaving(null);
    }
  }

  /**
   * Un bloque de Excel pegado en el checkbook.
   *
   * ⚠️ **Un PATCH por LÍNEA y UNA sola recarga.** Celda por celda son doce
   * viajes y doce recargas por fila; el endpoint acepta varios meses juntos.
   */
  async function handlePegarBloque(
    porLinea: { entry: OpexEntry; meses: Record<string, number> }[],
  ) {
    if (!scenarioId || !porLinea.length) return;
    setSaving(porLinea[0].entry.id);
    try {
      for (const { entry, meses } of porLinea) {
        await updateOpexEntry(scenarioId, entry.id, meses);
      }
      if (selectedDept) await loadDept(selectedDept, true);
    } finally {
      setSaving(null);
    }
  }

  /** Cambia la moneda de una linea. Al pasarla a colones se siembran los colones
   *  con el dolar actual x el TC, para no perder lo que ya estaba cargado. */
  async function handleToggleMoneda(entry: OpexEntry) {
    if (!scenarioId) return;
    const aCRC = (entry.currency ?? "USD") !== "CRC";
    setSaving(entry.id);
    try {
      const body: Record<string, unknown> = { currency: aCRC ? "CRC" : "USD" };
      if (aCRC) {
        const tc = tcPromedio || 0;
        if (tc > 0) {
          MONTH_KEYS.forEach(mk => {
            body[`crc_${mk}`] = Math.round(parseFloat(entry.months[mk] ?? "0") * tc);
          });
        }
      }
      await updateOpexEntry(scenarioId, entry.id, body);
      if (selectedDept) await loadDept(selectedDept, true);
    } finally {
      setSaving(null);
    }
  }

  // La ventana de una línea entera.
  const [editando, setEditando] = useState<{ acct: OpexAccount; line: OpexEntry } | null>(null);
  const [guardandoLinea, setGuardandoLinea] = useState(false);
  async function guardarLinea(body: Record<string, number | string>) {
    if (!scenarioId || !editando) return;
    setGuardandoLinea(true);
    try {
      await updateOpexEntry(scenarioId, editando.line.id, body);
      if (selectedDept) await loadDept(selectedDept, true);
      setEditando(null);
    } catch (e) {
      alert(e instanceof Error ? e.message : tc("error"));
    } finally {
      setGuardandoLinea(false);
    }
  }


  async function handleAddLines(acct: OpexAccount) {
    if (!scenarioId || !selectedDept) return;
    setAddingLines(acct.account_code);
    try {
      await addOpexLines(scenarioId, selectedDept, acct.account_code, acct.account_name, 10);
      await loadDept(selectedDept, true);
    } finally {
      setAddingLines(null);
    }
  }

  async function handleXlsxUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file || !scenarioId) return;
    setXlsxUploading(true);
    setXlsxMsg(null);
    try {
      const result = await importOpexExcel(scenarioId, file);
      setXlsxMsg(`✓ Excel importado: ${result.imported} líneas en ${result.depts} depts`);
      const raw = await getOpexDepts(scenarioId);
      const d = mergeDepts(raw.map(x => x.dept_code), "OPEX");
      setDepts(d);
      if (selectedDept) await loadDept(selectedDept);
    } catch (ex: unknown) {
      setXlsxMsg(`${tc("error")}: ${ex instanceof Error ? ex.message : String(ex)}`);
    } finally {
      setXlsxUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  }

  function toggleAccount(acctCode: string) {
    setExpanded(prev => {
      const next = new Set(prev);
      if (next.has(acctCode)) next.delete(acctCode);
      else next.add(acctCode);
      return next;
    });
  }

  function expandAll() {
    if (!checkbook) return;
    setExpanded(new Set(checkbook.accounts.map(a => a.account_code)));
  }
  function collapseAll() { setExpanded(new Set()); }

  // Grand totals per month
  const monthTotals = MONTH_KEYS.map(mk =>
    fmtUsdNum(checkbook?.dept_monthly_totals[mk] ?? "0")
  );

  return (
    <div className="pag pag-ancha">
      <IrA esc={scenarioId} />
      <AvisoMoneda scenarioId={scenarioId} />
      <AvisoLineasObligatorias scenarioId={scenarioId} />
      {/* Header */}
      <div style={{ display: "flex", alignItems: "center", gap: 12, marginBottom: 16, flexWrap: "wrap" }}>
        <div>
          <h2 style={{ margin: 0, fontSize: 18, fontWeight: 600, color: "var(--text-primary)" }}>
            OPEX — Checkbook
          </h2>
          <p style={{ margin: 0, fontSize: 12, color: "var(--text-secondary)" }}>
            {t("subtitle")}
          </p>
        </div>

        {/* Scenario selector (sincronizado con Master Data del año) */}
        <select
          value={scenarioId ?? ""}
          onChange={e => setScenarioId(e.target.value)}
          title={tc("scenarioSynced")}
          style={{
            marginLeft: 24, background: "var(--bg-input)", color: "var(--text-primary)",
            border: "1px solid var(--border-medium)", borderRadius: 4,
            padding: "5px 10px", fontSize: 13, cursor: "pointer",
          }}
        >
          {scenarios.map(s => (
            <option key={s.id} value={s.id}>{s.type} {s.version} {s.year}{s.is_locked ? " 🔒" : ""}</option>
          ))}
        </select>

        {/* Dept selector */}
        <select
          value={selectedDept ?? ""}
          onChange={e => setSelected(e.target.value)}
          disabled={depts.length === 0}
          style={{
            marginLeft: 24,
            background: "var(--bg-input)", color: "var(--text-primary)",
            border: "1px solid var(--border-medium)", borderRadius: 4,
            padding: "5px 10px", fontSize: 13, cursor: "pointer",
          }}
        >
          {deptsVista.length === 0
            ? <option value="">{tc("noData")}</option>
            : deptsVista.map(d => (
                <option key={d.dept_code} value={d.dept_code}>
                  {d.dept_code} — {d.dept_name}
                </option>
              ))
          }
        </select>

        {/* Expand/collapse controls */}
        {checkbook && checkbook.accounts.length > 0 && (
          <div style={{ display: "flex", gap: 4 }}>
            <button onClick={expandAll} style={{
              padding: "4px 10px", fontSize: 11,
              background: "var(--bg-elevated)", color: "var(--text-secondary)",
              border: "1px solid var(--border-subtle)", borderRadius: 4, cursor: "pointer",
            }}>{tc("expandAll")}</button>
            <button onClick={collapseAll} style={{
              padding: "4px 10px", fontSize: 11,
              background: "var(--bg-elevated)", color: "var(--text-secondary)",
              border: "1px solid var(--border-subtle)", borderRadius: 4, cursor: "pointer",
            }}>{tc("collapseAll")}</button>
          </div>
        )}

        {/* Action buttons */}
        <div style={{ marginLeft: "auto", display: "flex", gap: 8, alignItems: "center" }}>
          <RecalcButton scenarioId={scenarioId} />
          {/* Download Excel */}
          {scenarioId && (
            <a
              href={opexExcelUrl(scenarioId)}
              download
              style={{
                padding: "5px 14px", fontSize: 12, borderRadius: 4, textDecoration: "none",
                background: "var(--bg-elevated)", color: "var(--text-secondary)",
                border: "1px solid var(--border-medium)", cursor: "pointer",
                display: "inline-block", lineHeight: "20px",
              }}
            >
              ⬇ Excel
            </a>
          )}

          {/* Abre las cuentas que el catálogo le da a este departamento, en
              cero. Sin esto no había forma de empezar a presupuestar un
              departamento desde la pantalla: el Club Madresal tenía planilla e
              ingreso y ninguna línea de gasto donde escribir. */}
          <button
            onClick={sembrar}
            disabled={sembrando || !scenarioId || !selectedDept}
            title={t("seedHint")}
            style={{
              padding: "5px 14px", fontSize: 12, borderRadius: 4,
              background: "var(--bg-elevated)",
              color: sembrando ? "var(--text-disabled)" : "var(--text-secondary)",
              border: "1px solid var(--border-subtle)",
              cursor: sembrando || !selectedDept ? "default" : "pointer",
            }}
          >
            {sembrando ? t("seedRunning") : t("seedBtn")}
          </button>

          {/* Upload Excel */}
          <input
            ref={fileInputRef}
            type="file"
            accept=".xlsx"
            style={{ display: "none" }}
            onChange={handleXlsxUpload}
          />
          <button
            onClick={() => fileInputRef.current?.click()}
            disabled={xlsxUploading || !scenarioId}
            style={{
              padding: "5px 14px", fontSize: 12, borderRadius: 4,
              background: xlsxUploading ? "var(--bg-elevated)" : "#1E3A5F",
              color: xlsxUploading ? "var(--text-secondary)" : "#90CAF9",
              border: "1px solid #2962FF", cursor: xlsxUploading ? "default" : "pointer",
            }}
          >
            {xlsxUploading ? t("uploading") : t("uploadExcel")}
          </button>

          {/* ⚠️ Acá estaba «Importar servidor», y se fue el 2026-11-03.
              Leía los checkbooks del disco del servidor: diecisiete archivos
              con el nombre escrito a mano —«OPEXC 2026 (CROW) BUDGET.xlsx»,
              «...(CAF)...»— que son los de CORCOVADO. Era el cargador del día
              uno, de cuando FinPlan corría en esa máquina y no existía «Subir
              Excel»; quedó marcado como legacy en el código y nadie lo sacó
              de la pantalla.

              En producción esa carpeta no existe, así que el botón solo podía
              hacer dos cosas: nada, o daño. Hizo daño — vació el Budget
              Working 2027 de Amarena, 166 líneas y $930.000,09, con un cartel
              verde que decía «Importado: 0 líneas».

              El endpoint sigue vivo y ya no borra sin tener con qué
              reemplazar (ver `opex_api.import_all_opex`), pero no hay ninguna
              razón para ofrecerlo: «Subir Excel» hace el mismo trabajo, por
              escenario y desde la máquina del usuario. */}
        </div>
      </div>

      {/* Status messages */}
      {xlsxMsg && (
        <div style={{
          marginBottom: 12, padding: "8px 14px", borderRadius: 4, fontSize: 12,
          background: xlsxMsg.startsWith("✓") ? "rgba(38,166,154,0.08)" : "rgba(239,83,80,0.08)",
          color: xlsxMsg.startsWith("✓") ? "var(--positive)" : "var(--negative)",
          border: `1px solid ${xlsxMsg.startsWith("✓") ? "var(--positive)" : "var(--negative)"}`,
        }}>
          {xlsxMsg}
        </div>
      )}

      {loading && <p style={{ color: "var(--text-secondary)" }}>{tc("loading")}</p>}
      {error && (
        <div style={{ color: "var(--negative)", background: "var(--bg-surface)", padding: "12px 16px", borderRadius: 4 }}>
          ⚠ {error}
        </div>
      )}
      {!loading && !error && deptLoading && (
        <p style={{ color: "var(--text-secondary)", fontSize: 12 }}>{tc("loadingDept")}</p>
      )}

      {/* Empty state */}
      {!loading && !error && !deptLoading && depts.length === 0 && (
        <div style={{
          color: "var(--text-secondary)", background: "var(--bg-surface)",
          padding: "24px", borderRadius: 4, textAlign: "center", fontSize: 13,
        }}>
          {t("emptyState")}
          <br />
          <span style={{ fontSize: 11, opacity: 0.7 }}>
            {t("emptyStateHint")}
          </span>
        </div>
      )}

      {editando && (
        <EditarLineaModal
          acct={editando.acct}
          line={editando.line}
          meses={MONTHS}
          busy={guardandoLinea}
          onClose={() => setEditando(null)}
          onSave={guardarLinea}
        />
      )}

      {/* Checkbook table */}
      {!loading && !error && !deptLoading && checkbook && checkbook.accounts.length > 0 && (
        <div className="fin-sticky" style={{ overflowX: "auto" }}>
          <table className="fin-table" style={{ minWidth: 1440, fontSize: 12 }}>
            <thead>
              <tr>
                <th style={{ textAlign: "left", width: 50 }}>#</th>
                <th style={{ textAlign: "left", width: 200 }}>{t("colDetail")}</th>
                {MONTHS.map(m => (
                  <th key={m} style={{ textAlign: "right", minWidth: 78 }}>{m}</th>
                ))}
                <th style={{ textAlign: "right", color: "var(--brand)", minWidth: 90 }}>{tc("annual")}</th>
              </tr>
            </thead>
            <tbody>
              {checkbook.accounts.map(acct => (
                <AccountGroup
                  key={acct.account_code}
                  acct={acct}
                  expanded={expanded.has(acct.account_code)}
                  onToggle={() => toggleAccount(acct.account_code)}
                  onSaveEntry={handleSaveEntry}
                  onPegarBloque={handlePegarBloque}
                  onToggleMoneda={handleToggleMoneda}
                  onAddLines={handleAddLines}
                  onEditarLinea={(a, l) => setEditando({ acct: a, line: l })}
                  saving={saving}
                  addingLines={addingLines}
                />
              ))}

              {/* Lo que le cayo por reparto (cafeteria 0220, lavanderia 0161):
                  no se edita aqui, pero el P&L lo suma. Sin esto el 0110
                  enseñaba $25,295.87 en la 7310 y el P&L tenia $40,881.68. */}
              {(checkbook.allocated?.length ?? 0) > 0 && (
                <>
                  <tr>
                    <td colSpan={15} style={{
                      paddingTop: 14, fontSize: 11, fontWeight: 700,
                      color: "var(--text-secondary)", letterSpacing: "0.04em",
                    }}>
                      {t("allocatedHeader")}
                    </td>
                  </tr>
                  {checkbook.allocated!.map(r => (
                    <tr key={`${r.account_code}-${r.target_dept}-${r.source_dept}`}
                        style={{ background: "rgba(41,98,255,0.05)" }}>
                      <td colSpan={2} style={{ color: "var(--text-secondary)" }}>
                        <b style={{ color: "var(--brand)" }}>{r.account_code}</b>{" "}
                        {r.account_name || "—"}
                        <span style={{ color: "var(--text-disabled)", fontSize: 10 }}>
                          {r.target_dept && r.target_dept !== selectedDept
                            ? ` · ${t("allocTo", { dept: `${r.target_dept} ${deptName(r.target_dept)}` })}`
                            : ""}
                          {" "}· {t("allocFrom", { dept: r.source_dept })}
                          {r.basis_type ? ` · ${t("allocBy", { base: r.basis_type.toLowerCase() })}` : ""}
                        </span>
                      </td>
                      {MONTH_KEYS.map(mk => (
                        <td key={mk} className="mono" style={{ textAlign: "right", color: "var(--text-secondary)" }}>
                          {fmtUsd(r[mk])}
                        </td>
                      ))}
                      <td className="mono" style={{ textAlign: "right", fontWeight: 600, color: "var(--brand)" }}>
                        {fmtUsd(r.total)}
                      </td>
                    </tr>
                  ))}
                </>
              )}

              {/* Dept total row */}
              <tr className="total" style={{ borderTop: "2px solid var(--border-medium)" }}>
                <td colSpan={2} style={{ fontWeight: 700, color: "var(--text-primary)" }}>
                  TOTAL OPEX — {selectedDept} {deptName(selectedDept ?? "")}
                  {(checkbook.allocated?.length ?? 0) > 0 && (
                    <span style={{ color: "var(--text-disabled)", fontSize: 10, fontWeight: 400 }}>
                      {" "}· {t("onlyCheckbook")}
                    </span>
                  )}
                </td>
                {monthTotals.map((v, i) => (
                  <td key={i} className="mono" style={{
                    textAlign: "right", fontWeight: 700,
                    color: v > 0 ? "var(--positive)" : "var(--text-disabled)",
                  }}>
                    {v > 0 ? <>${v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</> : "—"}
                  </td>
                ))}
                <td className="mono" style={{
                  textAlign: "right", fontWeight: 700, color: "var(--positive)",
                }}>
                  {fmtUsd(checkbook.dept_annual_total)}
                </td>
              </tr>

              {/* El numero contra el que hay que comparar el P&L. */}
              {(checkbook.allocated?.length ?? 0) > 0 && (
                <tr className="total" style={{ background: "rgba(41,98,255,0.10)" }}>
                  <td colSpan={2} style={{ fontWeight: 700, color: "var(--brand)" }}>
                    {t("totalIntoPl")}
                  </td>
                  {monthTotals.map((v, i) => {
                    const rep = checkbook.allocated!.reduce(
                      (s, r) => s + parseFloat(r[MONTH_KEYS[i]] || "0"), 0);
                    return (
                      <td key={i} className="mono"
                          style={{ textAlign: "right", fontWeight: 700, color: "var(--brand)" }}>
                        ${(v + rep).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                      </td>
                    );
                  })}
                  <td className="mono" style={{ textAlign: "right", fontWeight: 800, color: "var(--brand)" }}>
                    {fmtUsd(String(
                      parseFloat(checkbook.dept_annual_total || "0")
                      + parseFloat(checkbook.allocated_annual_total || "0")
                    ))}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
