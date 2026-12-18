"use client";
/**
 * El tablero de servicios compartidos: cuánto le paga Villas al Hotel, departamento
 * por departamento. Owner, 2026-12-15.
 *
 * Se recalcula en pantalla mientras se edita (el servidor manda el gasto y las noches
 * de cada mes) y no toca el P&L hasta Guardar. El cálculo que manda es el de
 * `backend/app/engine/reparto_villas.py`; éste tiene que decir lo mismo.
 */
import { Fragment, useCallback, useEffect, useState } from "react";
import { useTranslations } from "next-intl";

import {
  getScenarios, getVillasAllocation, saveVillasAllocation,
  type BaseReparto, type CuentaReparto, type FilaRepartoVillas, type Scenario, type TableroVillas,
} from "@/lib/api";
import { elegir } from "@/lib/escenarioPreferido";
import { HOTEL_ID } from "@/lib/hotel";
import { numeroDeExcel } from "@/lib/pegarGrilla";
import { sharedScenarioOr, usePlanningScenarioConUrl } from "@/lib/planningScenario";

const suma = (v: number[]) => v.reduce((a, b) => a + b, 0);
const usd = (n: number) => Math.abs(n) < 0.5 ? "—"
  : (n < 0 ? "-$" : "$") + Math.abs(n).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const pct = (n: number) => (n * 100).toFixed(1) + "%";

/** El gasto del mes que entra en el criterio: la línea menos las cuentas destildadas. */
function pote(f: FilaRepartoVillas): number[] {
  const fuera = f.cuentas.filter(c => !c.aplica);
  return f.bruto.map((b, i) => b - suma(fuera.map(c => c.meses[i])));
}

/** Comida, tours y transporte: el costo que le toca a Villas para ganar el margen que
 *  hizo el departamento ese mes. Todo el costo, producto incluido. */
function cargoPorMargen(f: FilaRepartoVillas, aMano = f.base === "PCT"): number[] {
  return f.margen!.villas.map((ing, i) => {
    const [ingTodo, utiTodo] = f.margen!.todo[i];
    return ing * (1 - (aMano ? f.pct : ingTodo ? utiTodo / ingTodo : 0));
  });
}

/** Lo que la fila le cobra a Villas, mes a mes. */
function cargo(f: FilaRepartoVillas, noches: TableroVillas["pct_noches"], base = f.base): number[] {
  if (f.margen) return cargoPorMargen(f);
  if (base === "MONTO") return f.bruto.map(() => f.monto_anual / 12);
  if (base === "PCT") return pote(f).map(b => b * f.pct);
  return pote(f).map((b, i) => b * noches[base as "OCC" | "AVAIL"][i]);
}

/** Un número que se escribe libre y se confirma al salir o con Enter. */
function Celda({ valor, onCambio, sufijo, prefijo, etiqueta }: {
  valor: string; onCambio: (n: number) => void; sufijo?: string; prefijo?: string; etiqueta: string;
}) {
  const [txt, setTxt] = useState(valor);
  useEffect(() => { setTxt(valor); }, [valor]);
  const confirmar = () => {
    if (txt === valor) return;
    const n = numeroDeExcel(txt.replace("%", ""));
    if (!txt.trim() || !Number.isFinite(n) || n < 0) { setTxt(valor); return; }
    onCambio(n);
  };
  return (
    <span style={{ whiteSpace: "nowrap" }}>
      {prefijo}
      <input value={txt} aria-label={etiqueta} inputMode="decimal"
        onChange={e => setTxt(e.target.value)} onFocus={e => e.target.select()} onBlur={confirmar}
        onKeyDown={e => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }}
        className="mono" style={{
          width: 76, textAlign: "right", padding: "4px 6px", fontSize: 13, borderRadius: 4,
          background: "var(--bg-input)", color: "var(--text-primary)", border: "1px solid var(--border)",
        }} />
      {sufijo}
    </span>
  );
}

/** Las cuentas de un departamento, por subdepartamento, cada una con su check. */
function Cuentas({ f, noches, onCambio }: {
  f: FilaRepartoVillas; noches: TableroVillas["pct_noches"]; onCambio: (c: CuentaReparto[]) => void;
}) {
  const t = useTranslations("allocVillas");
  const grupos = new Map<string, CuentaReparto[]>();
  f.cuentas.forEach(c => grupos.set(c.dept_code, [...(grupos.get(c.dept_code) ?? []), c]));
  const marcar = (claves: Set<string>, aplica: boolean) =>
    onCambio(f.cuentas.map(c => claves.has(c.clave) ? { ...c, aplica } : c));
  // Con monto fijo la cuenta no cambia lo que se cobra: no hay nada que mostrar por cuenta.
  const deCuenta = (c: CuentaReparto) => !c.aplica || !f.active || f.base === "MONTO" ? 0
    : suma(c.meses.map((x, i) => x * (f.base === "PCT" ? f.pct : noches[f.base as "OCC" | "AVAIL"][i])));
  const der: React.CSSProperties = { textAlign: "right" };
  return (<>
    {f.base === "MONTO" && (
      <tr><td /><td colSpan={6} style={{ textAlign: "left", fontSize: 12, color: "var(--text-secondary)" }}>{t("cuentasMonto")}</td></tr>
    )}
    {[...grupos].map(([dept, cs]) => {
      const si = cs.filter(c => c.aplica).length;
      return (
        <Fragment key={dept}>
          <tr style={{ fontWeight: 600 }}>
            <td />
            <td style={{ textAlign: "left", paddingLeft: 22 }}>
              <label style={{ cursor: "pointer" }}>
                <input type="checkbox" checked={si === cs.length}
                  ref={el => { if (el) el.indeterminate = si > 0 && si < cs.length; }}
                  onChange={() => marcar(new Set(cs.map(c => c.clave)), si < cs.length)}
                  style={{ marginRight: 8 }} />
                {dept} {cs[0].dept_name}
              </label>
            </td>
            <td className="mono" style={der}>{usd(suma(cs.flatMap(c => c.meses)))}</td>
            <td colSpan={2} style={{ textAlign: "left", paddingLeft: 20, color: "var(--text-secondary)", fontSize: 12 }}>
              {t("cuentasDe", { si, total: cs.length })}
            </td>
            <td className="mono" style={der}>{usd(suma(cs.map(deCuenta)))}</td>
            <td />
          </tr>
          {cs.map(c => (
            <tr key={c.clave} style={{ opacity: c.aplica ? 1 : 0.5 }}>
              <td />
              <td style={{ textAlign: "left", paddingLeft: 46 }}>
                <label style={{ cursor: "pointer" }}>
                  <input type="checkbox" checked={c.aplica} style={{ marginRight: 8 }}
                    onChange={e => marcar(new Set([c.clave]), e.target.checked)} />
                  <span className="mono">{c.account_code}</span> {c.account_name}
                </label>
              </td>
              <td className="mono" style={der}>{usd(suma(c.meses))}</td>
              <td colSpan={2} style={{ textAlign: "left", paddingLeft: 20, color: "var(--text-secondary)", fontSize: 12 }}>
                {c.aplica ? "" : t("noAplica")}
              </td>
              <td className="mono" style={der}>{usd(deCuenta(c))}</td>
              <td />
            </tr>
          ))}
        </Fragment>
      );
    })}
  </>);
}

export default function AllocationVillasPage() {
  const t = useTranslations("allocVillas");
  const tc = useTranslations("common");
  const tm = useTranslations("months");
  const MESES = tm.raw("short") as string[];
  const [scenarioId, setScenarioId] = usePlanningScenarioConUrl();
  const [escenarios, setEscenarios] = useState<Scenario[]>([]);
  const [d, setD] = useState<TableroVillas | null>(null);
  const [filas, setFilas] = useState<FilaRepartoVillas[]>([]);
  const [abiertas, setAbiertas] = useState<string[]>([]);
  const [sucio, setSucio] = useState(false);
  const [guardando, setGuardando] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getScenarios(HOTEL_ID).then(all => {
      const planes = all.filter(s => s.type !== "ACTUAL");
      setEscenarios(planes);
      const b = elegir(planes, "budget") ?? planes[0];
      if (b) setScenarioId(sharedScenarioOr(b.id));
    }).catch(e => setError(e instanceof Error ? e.message : tc("error")));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!scenarioId) return;
    let vivo = true;
    setD(null); setFilas([]); setError(null); setMsg(null); setSucio(false);
    getVillasAllocation(scenarioId)
      .then(r => { if (vivo) { setD(r); setFilas(r.filas); } })
      .catch(e => { if (vivo) setError(e instanceof Error ? e.message : tc("error")); });
    return () => { vivo = false; };
  }, [scenarioId]); // eslint-disable-line react-hooks/exhaustive-deps

  const cambiar = (concepto: string, x: Partial<FilaRepartoVillas>) => {
    setFilas(fs => fs.map(f => f.concepto === concepto ? { ...f, ...x } : f));
    setSucio(true); setMsg(null);
  };

  const guardar = useCallback(async () => {
    setGuardando(true); setError(null);
    try {
      const r = await saveVillasAllocation(scenarioId, filas);
      setD(r); setFilas(r.filas); setSucio(false); setMsg(t("guardado"));
    } catch (e) {
      setError(e instanceof Error ? e.message : tc("error"));
    } finally { setGuardando(false); }
  }, [scenarioId, filas]); // eslint-disable-line react-hooks/exhaustive-deps

  const noches = d?.pct_noches;
  const activas = noches ? filas.filter(f => f.active).map(f => ({ f, meses: cargo(f, noches) })) : [];
  const ingresoOperados = suma(filas.flatMap(f => f.margen?.villas ?? []));
  const operados = suma(activas.filter(a => a.f.margen).map(a => suma(a.meses)));
  const servicios = suma(activas.filter(a => !a.f.bajo_gop && !a.f.margen).map(a => suma(a.meses)));
  const total = suma(activas.map(a => suma(a.meses)));
  const der: React.CSSProperties = { textAlign: "right" };

  return (
    <div style={{ padding: "0 28px 40px" }}>
      <div style={{ display: "flex", alignItems: "center", gap: 16, flexWrap: "wrap", marginBottom: 6 }}>
        <h1 style={{ fontSize: 22, fontWeight: 700 }}>{t("titulo")}</h1>
        <select value={scenarioId} onChange={e => setScenarioId(e.target.value)} aria-label={t("version")}
          style={{ padding: "6px 10px", fontSize: 13, borderRadius: 5, background: "var(--bg-input)",
                   color: "var(--text-primary)", border: "1px solid var(--border)" }}>
          {escenarios.map(s => <option key={s.id} value={s.id}>{s.type} {s.version} {s.year}</option>)}
        </select>
        <button onClick={guardar} disabled={!d || guardando || !sucio}
          style={{
            marginLeft: "auto", padding: "8px 20px", fontSize: 13, fontWeight: 700, borderRadius: 5, border: "none",
            background: !d || !sucio ? "var(--bg-elevated)" : "var(--brand)",
            color: !d || !sucio ? "var(--text-disabled)" : "#fff",
            cursor: !d || !sucio ? "default" : "pointer",
          }}>
          {guardando ? t("guardando") : t("guardar")}
        </button>
      </div>
      <p style={{ fontSize: 13, color: "var(--text-secondary)", maxWidth: 900, lineHeight: 1.6, margin: "0 0 14px" }}>
        {t("ayuda")}
      </p>

      {error && <p role="alert" style={{ color: "var(--negative)", fontSize: 13 }}>{error}</p>}
      {msg && <p role="status" style={{ color: "var(--positive)", fontSize: 13 }}>{msg}</p>}
      {!d && !error && <p style={{ color: "var(--text-secondary)", fontSize: 13 }}>{tc("loading")}</p>}

      {d && noches && (<>
        {(sucio || !activas.length) && (
          <p style={{ padding: "8px 12px", borderRadius: 6, fontSize: 13, margin: "0 0 14px",
                      background: "rgba(200,162,74,0.12)", border: "1px solid #c8a24a" }}>
            {t(sucio ? "sinGuardar" : "nada")}
          </p>
        )}

        <h2 style={{ fontSize: 15, fontWeight: 700, margin: "0 0 4px" }}>{t("operados")}</h2>
        <p style={{ fontSize: 12.5, color: "var(--text-secondary)", maxWidth: 900, lineHeight: 1.6, margin: "0 0 8px" }}>{t("operadosNota")}</p>
        <div className="fin-scroll-x">
          <table className="fin-table" style={{ minWidth: 980, fontSize: 13 }}>
            <thead><tr>
              <th style={{ textAlign: "center", width: 60 }}>{t("aplica")}</th>
              <th style={{ textAlign: "left" }}>{t("departamento")}</th>
              <th style={der}>{t("ingresoVillas")}</th>
              <th style={der}>{t("margenDepto")}</th>
              <th style={der}>{t("costoVillas")}</th>
              <th style={der}>{t("utilidadVillas")}</th>
            </tr></thead>
            <tbody>
              {filas.filter(f => f.margen).map(f => {
                const ing = suma(f.margen!.villas);
                const monto = suma(cargoPorMargen(f)), nombre = t(`conceptos.${f.concepto}`);
                // El margen efectivo del año: cada mes pesa por lo que Villas vendió ese mes.
                const auto = ing ? 1 - suma(cargoPorMargen(f, false)) / ing : 0;
                return (
                  <tr key={f.concepto}>
                    <td style={{ textAlign: "center" }}>
                      <input type="checkbox" checked={f.active} aria-label={`${t("aplica")}: ${nombre}`}
                        onChange={e => cambiar(f.concepto, { active: e.target.checked })} />
                    </td>
                    <td style={{ textAlign: "left" }}>{nombre}</td>
                    <td className="mono" style={der}>{usd(ing)}</td>
                    <td className="mono" style={der}>
                      <Celda etiqueta={`${t("margenDepto")}: ${nombre}`} sufijo=" %"
                        valor={((f.base === "PCT" ? f.pct : auto) * 100).toFixed(1)}
                        onCambio={n => cambiar(f.concepto, { base: "PCT", pct: Math.min(n, 100) / 100 })} />
                      {f.base === "PCT" && (
                        <div>
                          <button onClick={() => cambiar(f.concepto, { base: "MARGEN" })}
                            style={{ background: "none", border: "none", padding: 0, fontSize: 11, cursor: "pointer",
                                     color: "var(--brand)", textDecoration: "underline" }}>
                            {t("volverMargen", { pct: pct(auto) })}
                          </button>
                        </div>
                      )}
                    </td>
                    <td className="mono" style={{ ...der, fontWeight: 700 }}>{f.active ? usd(monto) : "—"}</td>
                    <td className="mono" style={der}>{usd(ing - (f.active ? monto : 0))}</td>
                  </tr>
                );
              })}
              <tr style={{ fontWeight: 700, borderTop: "2px solid var(--border)" }}>
                <td /><td style={{ textAlign: "left" }}>{t("total")}</td>
                <td className="mono" style={der}>{usd(ingresoOperados)}</td><td />
                <td className="mono" style={der}>{usd(operados)}</td>
                <td className="mono" style={der}>{usd(ingresoOperados - operados)}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <h2 style={{ fontSize: 15, fontWeight: 700, margin: "26px 0 8px" }}>{t("compartidos")}</h2>
        <div className="fin-scroll-x">
          <table className="fin-table" style={{ minWidth: 980, fontSize: 13 }}>
            <thead><tr>
              <th style={{ textAlign: "center", width: 60 }}>{t("aplica")}</th>
              <th style={{ textAlign: "left" }}>{t("departamento")}</th>
              <th style={der}>{t("gasto")}</th>
              <th style={{ textAlign: "left", paddingLeft: 20 }}>{t("base")}</th>
              <th style={der}>{t("pctVillas")}</th>
              <th style={der}>{t("aVillas")}</th>
              <th style={der}>{t("quedaHotel")}</th>
            </tr></thead>
            <tbody>
              {filas.filter(f => !f.margen).map(f => {
                const bruto = suma(f.bruto), aplica = suma(pote(f)), monto = suma(cargo(f, noches));
                const fuera = f.cuentas.filter(c => !c.aplica).length;
                const abierta = abiertas.includes(f.concepto);
                const nombre = t(`conceptos.${f.concepto}`);
                // A la de referencia se vuelve con un clic: la propuesta, por noches.
                const ref = f.base_propuesta === "MONTO" ? null
                  : aplica ? suma(cargo(f, noches, f.base_propuesta)) / aplica : 0;
                return (
                  <Fragment key={f.concepto}>
                  <tr>
                    <td style={{ textAlign: "center" }}>
                      <input type="checkbox" checked={f.active} aria-label={`${t("aplica")}: ${nombre}`}
                        onChange={e => cambiar(f.concepto, { active: e.target.checked })} />
                    </td>
                    <td style={{ textAlign: "left" }}>
                      {f.cuentas.length ? (
                        <button aria-expanded={abierta}
                          onClick={() => setAbiertas(a => abierta ? a.filter(x => x !== f.concepto) : [...a, f.concepto])}
                          style={{ background: "none", border: "none", padding: 0, font: "inherit", color: "inherit", cursor: "pointer" }}>
                          <span aria-hidden style={{ display: "inline-block", width: 16, color: "var(--brand)" }}>{abierta ? "▾" : "▸"}</span>
                          {nombre}
                          <span style={{ color: fuera ? "var(--brand)" : "var(--text-secondary)", fontSize: 11 }}>
                            {" "}· {t("cuentasDe", { si: f.cuentas.length - fuera, total: f.cuentas.length })}
                          </span>
                        </button>
                      ) : <span style={{ paddingLeft: 16 }}>{nombre}</span>}
                      {f.bajo_gop && <span style={{ color: "var(--text-secondary)", fontSize: 11 }}> · {t("bajoGop")}</span>}
                      {!f.tiene_pote && <div style={{ color: "var(--text-secondary)", fontSize: 11 }}>{t("directoNota")}</div>}
                    </td>
                    <td className="mono" style={der}>
                      {f.tiene_pote ? usd(bruto) : "—"}
                      {fuera > 0 && <div style={{ color: "var(--brand)", fontSize: 11 }}>{t("aplicaDe", { monto: usd(aplica) })}</div>}
                    </td>
                    <td style={{ textAlign: "left", paddingLeft: 20 }}>
                      {f.tiene_pote ? (
                        <select value={f.base} aria-label={`${t("base")}: ${nombre}`}
                          onChange={e => {
                            const base = e.target.value as BaseReparto;
                            // Al pasar a «% a mano» arranca en el que se estaba viendo.
                            cambiar(f.concepto, base === "PCT" && aplica
                              ? { base, pct: Math.round(monto / aplica * 1000) / 1000 } : { base });
                          }}
                          style={{ padding: "4px 8px", fontSize: 13, borderRadius: 4, background: "var(--bg-input)",
                                   color: "var(--text-primary)", border: "1px solid var(--border)" }}>
                          {(["OCC", "AVAIL", "PCT", "MONTO"] as BaseReparto[]).map(b =>
                            <option key={b} value={b}>{t(`bases.${b}`)}</option>)}
                        </select>
                      ) : t("bases.MONTO")}
                    </td>
                    <td className="mono" style={der}>
                      {!f.tiene_pote ? "—" : f.base === "MONTO" ? (aplica ? pct(monto / aplica) : "—") : (
                        <Celda etiqueta={`${t("pctVillas")}: ${nombre}`} sufijo=" %"
                          valor={((f.base === "PCT" ? f.pct : aplica ? monto / aplica : 0) * 100).toFixed(1)}
                          onCambio={n => cambiar(f.concepto, { base: "PCT", pct: Math.min(n, 100) / 100 })} />
                      )}
                      {f.base === "PCT" && ref !== null && (
                        <div>
                          <button onClick={() => cambiar(f.concepto, { base: f.base_propuesta })}
                            style={{ background: "none", border: "none", padding: 0, fontSize: 11, cursor: "pointer",
                                     color: "var(--brand)", textDecoration: "underline" }}>
                            {t("volver", { pct: pct(ref) })}
                          </button>
                        </div>
                      )}
                    </td>
                    <td className="mono" style={{ ...der, fontWeight: 700 }}>
                      {f.base === "MONTO" ? (
                        <Celda etiqueta={`${t("aVillas")}: ${nombre}`} prefijo="$ "
                          valor={String(f.monto_anual)} onCambio={n => cambiar(f.concepto, { monto_anual: n })} />
                      ) : f.active ? usd(monto) : "—"}
                    </td>
                    <td className="mono" style={der}>{f.tiene_pote ? usd(bruto - (f.active ? monto : 0)) : "—"}</td>
                  </tr>
                  {abierta && <Cuentas f={f} noches={noches} onCambio={cuentas => cambiar(f.concepto, { cuentas })} />}
                  </Fragment>
                );
              })}
              <tr style={{ fontWeight: 700, borderTop: "2px solid var(--border)" }}>
                <td /><td style={{ textAlign: "left" }}>{t("total")}</td>
                <td /><td /><td /><td className="mono" style={der}>{usd(total - operados)}</td><td />
              </tr>
            </tbody>
          </table>
        </div>

        <h2 style={{ fontSize: 15, fontWeight: 700, margin: "26px 0 8px" }}>{t("efecto")}</h2>
        <div className="fin-scroll-x">
        <table className="fin-table" style={{ maxWidth: 760, fontSize: 13 }}>
          <thead><tr><th style={der} /><th style={der}>{t("hotel")}</th><th style={der}>{t("villas")}</th><th style={der}>{t("consolidado")}</th></tr></thead>
          <tbody>
            {([["gopAntes", d.gop_villas_antes, d.gop_consolidado], ["lineaOperados", -operados, 0],
               ["lineaTotal", -servicios, 0],
               ["gopDespues", d.gop_villas_antes - operados - servicios, d.gop_consolidado],
              ] as [string, number, number][]).map(([k, v, c]) => {
              return (
                <tr key={k} style={k === "gopDespues" ? { fontWeight: 700, borderTop: "2px solid var(--border)" } : undefined}>
                  <td style={{ textAlign: "left" }}>{t(k)}</td>
                  <td className="mono" style={der}>{usd(c - v)}</td>
                  <td className="mono" style={der}>{usd(v)}</td>
                  <td className="mono" style={der}>{usd(c)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        </div>
        <p style={{ fontSize: 12.5, color: "var(--text-secondary)", maxWidth: 760, lineHeight: 1.6, margin: "8px 0 0" }}>
          {t("notaGop")}{total - operados - servicios > 0.5 ? ` ${t("notaSeguro", { monto: usd(total - operados - servicios) })}` : ""}
        </p>

        <h2 style={{ fontSize: 15, fontWeight: 700, margin: "26px 0 8px" }}>{t("porMes")}</h2>
        <div className="fin-scroll-x">
          <table className="fin-table" style={{ minWidth: 1100, fontSize: 12 }}>
            <thead><tr>
              <th style={{ textAlign: "left", minWidth: 190 }}>{t("departamento")}</th>
              {MESES.map(m => <th key={m} style={der}>{m}</th>)}
              <th style={der}>{tc("annual")}</th>
            </tr></thead>
            <tbody>
              {(["OCC", "AVAIL"] as const).map(b => (
                <tr key={b} style={{ color: "var(--text-secondary)" }}>
                  <td style={{ textAlign: "left" }}>{t(`pctMes.${b}`)}</td>
                  {noches[b].map((x, i) => <td key={i} className="mono" style={der}>{x ? pct(x) : "—"}</td>)}<td />
                </tr>
              ))}
              {filas.filter(f => f.margen).map(f => (
                <tr key={`m-${f.concepto}`} style={{ color: "var(--text-secondary)" }}>
                  <td style={{ textAlign: "left" }}>{t("margenDe", { depto: t(`conceptos.${f.concepto}`) })}</td>
                  {f.margen!.todo.map(([ing, uti], i) =>
                    <td key={i} className="mono" style={der}>{ing ? pct(f.base === "PCT" ? f.pct : uti / ing) : "—"}</td>)}<td />
                </tr>
              ))}
              {activas.map(({ f, meses }) => (
                <tr key={f.concepto}>
                  <td style={{ textAlign: "left" }}>{t(`conceptos.${f.concepto}`)}</td>
                  {meses.map((x, i) => <td key={i} className="mono" style={der}>{usd(x)}</td>)}
                  <td className="mono" style={{ ...der, fontWeight: 700 }}>{usd(suma(meses))}</td>
                </tr>
              ))}
              <tr style={{ fontWeight: 700, borderTop: "2px solid var(--border)" }}>
                <td style={{ textAlign: "left" }}>{t("total")}</td>
                {MESES.map((_, i) => <td key={i} className="mono" style={der}>{usd(suma(activas.map(a => a.meses[i])))}</td>)}
                <td className="mono" style={der}>{usd(total)}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </>)}
    </div>
  );
}
