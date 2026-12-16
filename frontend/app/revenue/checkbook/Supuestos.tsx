"use client";
// Owner, 2026-12-10: «¿dónde quedó el descuento por los que no pagan, el % de
// Retail… todo lo que había en el modelo antiguo?» · «sí, mete todo».
//
// Los supuestos que el MOTOR usa en una versión por drivers, a la vista y con el
// modelo anterior al lado. «Ver impacto» simula sin guardar; «Guardar» los deja
// en la versión (y en el historial) y el P&L cambia al apretar Recalcular.
import { useCallback, useEffect, useState } from "react";
import { useTranslations } from "next-intl";
import {
  getSupuestosIngreso, simularSupuestosIngreso, guardarSupuestosIngreso,
  type SupuestosIngreso, type SupuestosRespuesta, type SupuestosSimulacion,
} from "@/lib/api";
import PaxPanel from "../pax/Panel";
import SupuestosMensuales, { type Fila } from "./SupuestosMensuales";

const usd = (n: number) => (n < 0 ? "−$" : "$") + Math.abs(n).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export default function Supuestos({ scenarioId, bloqueado, onGuardado }: {
  scenarioId: string; bloqueado?: boolean; onGuardado?: () => void;
}) {
  const t = useTranslations("revCheckbook");
  const [datos, setDatos] = useState<SupuestosRespuesta | null>(null);
  const [form, setForm] = useState<SupuestosIngreso | null>(null);
  const [sim, setSim] = useState<SupuestosSimulacion | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);

  const cargar = useCallback(async () => {
    setError(null);
    try {
      const d = await getSupuestosIngreso(scenarioId);
      setDatos(d); setForm(d.supuestos); setSim(null);
    } catch (e: unknown) { setError(e instanceof Error ? e.message : String(e)); }
  }, [scenarioId]);
  useEffect(() => { cargar(); }, [cargar]);

  function poner<K extends keyof SupuestosIngreso>(k: K, v: SupuestosIngreso[K]) {
    setForm(f => (f ? { ...f, [k]: v } : f)); setSim(null); setMsg(null);
  }

  async function verImpacto() {
    if (!form) return;
    setOcupado(true); setError(null); setMsg(null);
    try { setSim(await simularSupuestosIngreso(scenarioId, form)); }
    catch (e: unknown) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setOcupado(false); }
  }

  async function guardar() {
    if (!form) return;
    setOcupado(true); setError(null); setMsg(null);
    try {
      const r = await guardarSupuestosIngreso(scenarioId, form);
      setSim(r); setMsg(t("supGuardado"));
      await cargar(); setSim(r);
      onGuardado?.();
    } catch (e: unknown) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setOcupado(false); }
  }

  if (!datos || !form) {
    return <div style={{ color: "var(--text-secondary)", padding: 12 }}>{error ?? "…"}</div>;
  }
  const ant = datos.modelo_anterior || {};
  const fila = (etiqueta: string, control: React.ReactNode, anterior: React.ReactNode, nota?: React.ReactNode) => (
    <tr>
      <td style={{ padding: "6px 8px", fontWeight: 500 }}>{etiqueta}</td>
      <td style={{ padding: "6px 8px" }}>{control}</td>
      <td className="mono" style={{ padding: "6px 8px", color: "var(--text-secondary)", textAlign: "right" }}>{anterior}</td>
      <td style={{ padding: "6px 8px", fontSize: 12, color: "var(--text-secondary)" }}>{nota}</td>
    </tr>
  );
  const num = (v: number | null, on: (x: number) => void, ph?: string) => (
    <input className="fin-input mono" type="number" step="0.01" min={0} max={99.99}
      value={v ?? ""} placeholder={ph} disabled={bloqueado}
      onChange={e => on(e.target.value === "" ? 0 : parseFloat(e.target.value))}
      style={{ width: 90, textAlign: "right", padding: "4px 6px" }} />
  );
  const modo = (linea: "retail" | "innoceana") => {
    const m = form[`${linea}_modo`];
    return (
      <span style={{ display: "inline-flex", gap: 8, alignItems: "center" }}>
        <select className="fin-input" value={m} disabled={bloqueado}
          onChange={e => poner(`${linea}_modo`, e.target.value as "manual" | "pct_rooms")}>
          <option value="manual">{t("supModoManual")}</option>
          <option value="pct_rooms">{t("supModoPct")}</option>
        </select>
        {m === "pct_rooms" && num(form[`${linea}_pct`], x => poner(`${linea}_pct`, x))}
        {m === "pct_rooms" && <span style={{ fontSize: 12 }}>%</span>}
      </span>
    );
  };
  const pct = (v: number | undefined) => (v === undefined || v === null ? "—" : `${v}%`);
  const paq = datos.anual_paquete || {};
  const notaTarifa = paq.food_rate == null && paq.tours_rate == null
    ? t("supMesSinPaquete") : t("supMesTarifaNota", { exp: paq.experiencia ?? "" });
  const filasMes: Fila[] = [
    { clave: "no_consume_pct", etiqueta: t("supNoConsume"), unidad: "%", anual: form.no_consume_pct },
    ...([["no_consume_food_pct", "Food"], ["no_consume_bev_pct", "Beverage"],
      ["no_consume_tours_pct", "Tours"], ["no_consume_transport_pct", t("supTransporte")]] as const)
      .map(([clave, linea]): Fila => ({
        clave, etiqueta: t("supNoConsumeLinea", { linea }), unidad: "%",
        anual: form.no_consume_pct, hereda: "no_consume_pct", nota: t("supNoConsumeLineaNota"),
      })),
    { clave: "sust_no_paga_pct", etiqueta: t("supSustNoPaga"), unidad: "%",
      anual: form.sust_no_paga_pct ?? datos.sust_no_paga_efectivo },
    { clave: "retail_pct", etiqueta: `${t("supRetail")} % Rooms`, unidad: "%", anual: form.retail_pct,
      apagada: form.retail_modo !== "pct_rooms", nota: form.retail_modo !== "pct_rooms" ? t("supMesManual") : undefined },
    { clave: "innoceana_pct", etiqueta: `${t("supInnoceana")} % Rooms`, unidad: "%", anual: form.innoceana_pct,
      apagada: form.innoceana_modo !== "pct_rooms", nota: form.innoceana_modo !== "pct_rooms" ? t("supMesManual") : undefined },
    { clave: "bev_pct", etiqueta: t("supMesBeverage"), unidad: "%", anual: datos.beverage_pct },
    { clave: "food_rate", etiqueta: t("supMesFood"), unidad: "$", anual: paq.food_rate ?? null,
      apagada: paq.food_rate == null, nota: notaTarifa },
    { clave: "tours_rate", etiqueta: t("supMesTours"), unidad: "$", anual: paq.tours_rate ?? null,
      apagada: paq.tours_rate == null },
    { clave: "tours_hotel_pct", etiqueta: t("supToursHotel"), unidad: "%", anual: 0, nota: t("supToursHotelNota") },
    { clave: "transport_rate", etiqueta: t("supMesTransport"), unidad: "$", anual: paq.transport_rate ?? null,
      apagada: paq.transport_rate == null },
    { clave: "sust_rate", etiqueta: t("supMesSust"), unidad: "$", anual: paq.sust_rate ?? null,
      apagada: paq.sust_rate == null },
  ];

  return (
    <div>
      <p style={{ fontSize: 13, color: "var(--text-secondary)", margin: "0 0 10px" }}>{t("supIntro")}</p>
      <table className="fin-table" style={{ maxWidth: 1000, marginBottom: 12 }}>
        <thead>
          <tr>
            <th style={{ textAlign: "left" }}>{t("supCol")}</th>
            <th style={{ textAlign: "left" }}>{t("supColValor")}</th>
            <th style={{ textAlign: "right" }}>{t("supColAnterior")}</th>
            <th style={{ textAlign: "left" }}>{t("supColNota")}</th>
          </tr>
        </thead>
        <tbody>
          {fila(t("supNoConsume"), <>{num(form.no_consume_pct, x => poner("no_consume_pct", x))} %</>,
            pct(ant.no_consume_pct), t("supNoConsumeNota"))}
          {fila(t("supSustNoPaga"),
            <>{num(form.sust_no_paga_pct, x => poner("sust_no_paga_pct", x), String(datos.sust_no_paga_semilla))} %</>,
            pct(ant.sust_non_pay),
            t("supSustNota", { efectivo: datos.sust_no_paga_efectivo, semilla: datos.sust_no_paga_semilla }))}
          {fila(t("supRetail"), modo("retail"), pct(ant.retail_pct), t("supRetailNota"))}
          {fila(t("supInnoceana"), modo("innoceana"), pct(ant.innoceana_pct), t("supRetailNota"))}
          {fila(t("supBeverage"),
            <span className="mono">{datos.beverage_pct === null ? "—" : `${datos.beverage_pct}%`}</span>,
            pct(ant.bev_ratio), t("supBeverageNota"))}
        </tbody>
      </table>

      <SupuestosMensuales filas={filasMes} mensual={form.mensual ?? {}} bloqueado={bloqueado}
        onCambio={m => poner("mensual", m)} />
      <p style={{ fontSize: 12, color: "var(--text-secondary)", margin: "-4px 0 12px" }}>{t("supMesCostos")}</p>

      <div style={{ display: "flex", gap: 10, alignItems: "center", marginBottom: 10 }}>
        <button onClick={verImpacto} disabled={ocupado}
          style={{ padding: "6px 14px", fontSize: 13, borderRadius: 6, cursor: "pointer",
                   border: "1px solid var(--border)", background: "var(--bg-surface)", color: "var(--text-primary)" }}>
          {t("supVerImpacto")}
        </button>
        <button onClick={guardar} disabled={ocupado || bloqueado}
          style={{ padding: "6px 14px", fontSize: 13, borderRadius: 6, cursor: "pointer",
                   border: "none", background: "#2962FF", color: "#fff" }}>
          {t("supGuardar")}
        </button>
        {msg && <span style={{ color: "var(--accent-green, #1A7F4B)", fontSize: 13 }}>{msg}</span>}
        {error && <span style={{ color: "var(--accent-red, #C0392B)", fontSize: 13 }}>{error}</span>}
      </div>

      {sim && (
        <table className="fin-table" style={{ maxWidth: 700, marginBottom: 18 }}>
          <thead>
            <tr>
              <th style={{ textAlign: "left" }}>{t("supLinea")}</th>
              <th style={{ textAlign: "right" }}>{t("supHoy")}</th>
              <th style={{ textAlign: "right" }}>{t("supConEstos")}</th>
              <th style={{ textAlign: "right" }}>{t("supDif")}</th>
            </tr>
          </thead>
          <tbody>
            {sim.lineas.length === 0 && (
              <tr><td colSpan={4} style={{ color: "var(--text-secondary)" }}>{t("supSinCambio")}</td></tr>
            )}
            {sim.lineas.map(l => (
              <tr key={l.linea}>
                <td>{l.linea}</td>
                <td className="mono" style={{ textAlign: "right" }}>{usd(l.antes)}</td>
                <td className="mono" style={{ textAlign: "right" }}>{usd(l.despues)}</td>
                <td className="mono" style={{ textAlign: "right",
                  color: l.diferencia < 0 ? "var(--negative)" : "var(--positive)" }}>{usd(l.diferencia)}</td>
              </tr>
            ))}
            <tr style={{ fontWeight: 700 }}>
              <td>{t("supTotal")}</td>
              <td className="mono" style={{ textAlign: "right" }}>{usd(sim.total_antes)}</td>
              <td className="mono" style={{ textAlign: "right" }}>{usd(sim.total_despues)}</td>
              <td className="mono" style={{ textAlign: "right",
                color: sim.diferencia < 0 ? "var(--negative)" : "var(--positive)" }}>{usd(sim.diferencia)}</td>
            </tr>
          </tbody>
        </table>
      )}

      <h3 style={{ fontSize: 15, fontWeight: 600, margin: "18px 0 8px" }}>{t("supPax")}</h3>
      <PaxPanel escenarioFijo={scenarioId} embebido />
    </div>
  );
}
