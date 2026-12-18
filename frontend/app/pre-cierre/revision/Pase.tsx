"use client";
/**
 * Correr plata del mes revisado al Forecast, cuenta por cuenta.
 *
 * Owner, 2026-12-18: «un box donde yo pongo el monto que voy a pasar al mes
 * siguiente y decirle al sistema agregar al mes forecast tal, y que haga el pase
 * automático desde acá». Arriba se elige a qué Forecast y a qué mes; en cada
 * cuenta de la pestaña Actual vs Forecast se escribe el monto y se pasa.
 *
 * El monto va en el sentido del P&L: + es más gasto (o más ingreso) en ese mes
 * del Forecast. El servidor mueve el detalle y el resumen juntos, así que el
 * P&L del Forecast lo refleja al instante. Ver `revision_mes_api.pasar_al_forecast`.
 */
import { useEffect, useState } from "react";
import { destinosPase, type DestinosPase, type PaseHecho, type RevisionFila } from "@/lib/api";

const MESES = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto",
  "Setiembre", "Octubre", "Noviembre", "Diciembre"];
const N2 = new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const n2 = (v: number) => (v < 0 ? `(${N2.format(-v)})` : N2.format(v));

export type Cuenta = NonNullable<RevisionFila["p"]>;
export type Destino = { id: string; version: string; mes: number };
export type Pasar = (p: Cuenta, monto: number) => Promise<PaseHecho | null>;

const control: React.CSSProperties = {
  padding: "5px 8px", fontSize: 12, borderRadius: 5, border: "1px solid var(--border-medium)",
  background: "var(--bg-input)", color: "var(--text-primary)",
};

/** A qué Forecast y mes se pasa, y lo que ya se pasó en esta sesión. */
export function BarraPase({ anio, mes, destino, alElegir, pases }: {
  anio: number; mes: number; destino: Destino | null; alElegir: (d: Destino | null) => void; pases: PaseHecho[];
}) {
  const [op, setOp] = useState<DestinosPase | null>(null);
  const [err, setErr] = useState("");

  useEffect(() => {
    let vivo = true;
    destinosPase(anio, mes).then(r => {
      if (!vivo) return;
      setOp(r);
      // Por defecto el ★ Current y el mes que sigue, si todavía lo proyecta.
      const f = r.forecast.find(x => x.current) ?? r.forecast[0];
      const m = r.mes && f && f.desde_mes <= r.mes ? r.mes : f ? Math.max(f.desde_mes, mes + 1) : 0;
      alElegir(f && m && m <= 12 ? { id: f.id, version: f.version, mes: m } : null);
    }).catch(e => vivo && setErr(e instanceof Error ? e.message : String(e)));
    return () => { vivo = false; };
  }, [anio, mes, alElegir]);

  const elegido = op?.forecast.find(x => x.id === destino?.id);
  const total = pases.reduce((s, p) => s + p.gop_cambio, 0);
  return (
    <div style={{ border: "1px solid var(--border-medium)", borderRadius: 6, padding: "10px 12px", marginBottom: 10,
                  background: "var(--bg-elevated)", fontSize: 12 }}>
      <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
        <b>Pasar al Forecast</b>
        {err ? <span style={{ color: "var(--negative)" }}>{err}</span> : !op ? <span>Cargando…</span> : op.forecast.length === 0 ? (
          <span style={{ color: "var(--text-secondary)" }}>No hay ningún Forecast abierto que proyecte meses por delante.</span>
        ) : (
          <>
            <select aria-label="Forecast destino" style={control} value={destino?.id ?? ""}
                    onChange={e => {
                      const f = op.forecast.find(x => x.id === e.target.value);
                      if (f) alElegir({ id: f.id, version: f.version, mes: Math.max(f.desde_mes, destino?.mes ?? 0, mes + 1) });
                    }}>
              {op.forecast.map(f => <option key={f.id} value={f.id}>{f.version}{f.current ? " ★ Current" : ""}</option>)}
            </select>
            <select aria-label="Mes destino" style={control} value={destino?.mes ?? ""}
                    onChange={e => destino && alElegir({ ...destino, mes: Number(e.target.value) })}>
              {elegido && MESES.map((t, i) => i + 1).filter(m => m >= elegido.desde_mes).map(m =>
                <option key={m} value={m}>{MESES[m - 1]}</option>)}
            </select>
            <span style={{ color: "var(--text-secondary)" }}>
              Escribí el monto en la cuenta y apretá Pasar. + suma gasto (o ingreso) a ese mes; − lo resta.
              El gris del recuadro es lo que quedó sin usar.
            </span>
          </>
        )}
      </div>
      {pases.length > 0 && (
        <div style={{ marginTop: 8, display: "grid", gap: 2 }}>
          {pases.map((p, i) => (
            <div key={i} style={{ fontFamily: "var(--font-mono, monospace)", fontSize: 11 }}>
              {p.cuenta} ({p.depto}) → {p.forecast}, {MESES[p.mes - 1]}: {n2(p.monto)} · la cuenta queda en {n2(p.cuenta_despues)} · GOP {n2(p.gop_cambio)}
            </div>
          ))}
          <div style={{ fontSize: 11, color: "var(--text-secondary)" }}>
            Efecto de lo pasado en el GOP de ese mes: <b>{n2(total)}</b>. Para deshacer uno, pasá el mismo monto con el signo contrario.
          </div>
        </div>
      )}
    </div>
  );
}

/** El recuadro de una cuenta. */
export function CeldaPase({ p, pasar }: { p: Cuenta; pasar: Pasar }) {
  const [v, setV] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; t: string } | null>(null);
  const limpio = v.trim().replace(/[$,\s]/g, "").replace(/^\((.*)\)$/, "-$1");
  const n = Number(limpio);
  const valido = limpio !== "" && Number.isFinite(n) && n !== 0;

  const ir = async () => {
    if (!valido || ocupado) return;
    setOcupado(true); setMsg(null);
    try {
      const r = await pasar(p, n);
      if (r) { setMsg({ ok: true, t: `Pasado: ${n2(n)} a ${r.forecast}, ${MESES[r.mes - 1]}` }); setV(""); }
    } catch (e) {
      setMsg({ ok: false, t: e instanceof Error ? e.message : String(e) });
    } finally {
      setOcupado(false);
    }
  };

  return (
    <span style={{ display: "inline-flex", gap: 4, alignItems: "center", fontWeight: 400 }}>
      <input value={v} onChange={e => setV(e.target.value)} onKeyDown={e => { if (e.key === "Enter") ir(); }}
             placeholder={Math.abs(p.sug) >= 0.005 ? n2(p.sug) : "monto"} inputMode="decimal"
             aria-label={`Monto de ${p.c} ${p.nom} para pasar al Forecast`}
             style={{ ...control, width: 92, textAlign: "right", fontFamily: "var(--font-mono, monospace)" }} />
      {Math.abs(p.sug) >= 0.005 && !v && (
        <button onClick={() => setV(String(p.sug))} title="Usar lo que quedó sin usar" aria-label="Usar el sugerido"
                style={{ ...control, padding: "4px 6px", cursor: "pointer" }}>=</button>
      )}
      <button onClick={ir} disabled={!valido || ocupado}
              style={{ ...control, cursor: valido ? "pointer" : "default", opacity: valido ? 1 : 0.5,
                       background: valido ? "var(--brand)" : control.background, color: valido ? "#fff" : control.color,
                       border: valido ? "1px solid var(--brand)" : control.border }}>
        {ocupado ? "…" : "Pasar"}
      </button>
      {msg && <span title={msg.t} style={{ color: msg.ok ? "var(--positive)" : "var(--negative)", fontSize: 11, maxWidth: 220,
                                           whiteSpace: "normal" }}>{msg.ok ? "✓" : msg.t}</span>}
    </span>
  );
}
