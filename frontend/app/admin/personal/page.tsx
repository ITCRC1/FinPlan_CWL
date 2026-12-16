"use client";
/**
 * Personal y liquidaciones — CONFIDENCIAL.
 *
 * Owner, 2026-12-16: «necesito un tab para poder calcular rápido las terminaciones
 * de los empleados… en administración para que esté protegido y no lo vea nadie…
 * total aguinaldo a la fecha, total vacaciones a la fecha, empleados nuevos,
 * empleados salientes, y el actuarial siempre al día a un cierre de mes», más el
 * headcount por departamento y por puesto.
 *
 * Quien no tiene el permiso ve «No encontrado»: el backend contesta 404 en todas
 * las rutas. Todo se calcula allá (`app/engine/liquidacion.py`); acá no hay ni una
 * fórmula, para que el Excel, la pantalla y la liquidación digan siempre lo mismo.
 */
import { useCallback, useEffect, useState } from "react";
import { useTranslations } from "next-intl";
import { mensaje, rh, type Tablero } from "@/lib/rh";
import { Terminaciones } from "./Terminaciones";
import { PorDepartamento, seleccionVacia, type Seleccion } from "./PorDepartamento";
import { Actuarial, Aguinaldo, Grupos, Nuevos, Resumen, Salarios, Salientes, Vacaciones } from "./Tablas";
import { Carga } from "./Carga";
import { FichaPersona } from "./FichaPersona";
import { boton, crc, fecha, usd } from "./comun";

const TABS = ["terminacion", "grupo", "resumen", "actuarial", "aguinaldo", "vacaciones", "deptos", "puestos",
  "nuevos", "salientes", "salarios", "carga"] as const;
type Tab = (typeof TABS)[number];

const caja: React.CSSProperties = {
  border: "1px solid var(--border-medium)", borderRadius: 6, padding: "10px 12px", background: "var(--bg-surface)",
};
const rot: React.CSSProperties = { fontSize: 11, color: "var(--text-secondary)" };
const num: React.CSSProperties = { fontSize: 19, fontWeight: 600, fontVariantNumeric: "tabular-nums", margin: "2px 0" };

export default function PersonalPage() {
  const t = useTranslations("rh");
  const [d, setD] = useState<Tablero | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [corte, setCorte] = useState<string | undefined>();
  const [tab, setTab] = useState<Tab>("terminacion");
  const [abierta, setAbierta] = useState<string | null>(null);
  const [elegida, setElegida] = useState("");
  const [seleccion, setSeleccion] = useState<Seleccion>(seleccionVacia);
  const [bajando, setBajando] = useState(false);

  const cargar = useCallback(async () => {
    try { setD(await rh.tablero(corte)); setError(null); }
    catch (e) { setError(mensaje(e)); }
  }, [corte]);
  useEffect(() => { cargar(); }, [cargar]);
  useEffect(() => { if (d?.vacio) setTab("carga"); }, [d?.vacio]);

  async function bajar() {
    if (!d) return;
    setBajando(true);
    try { await rh.excel(d.corte); } catch (e) { setError(mensaje(e)); } finally { setBajando(false); }
  }

  if (error) return <div style={{ padding: 24, color: "var(--text-secondary)" }}>{error}</div>;
  if (!d) return <div style={{ padding: 24, color: "var(--text-secondary)" }}>{t("cargando")}</div>;

  const tc = d.parametros.tc;
  const tarjetas: [string, number][] = d.vacio ? [] : [
    ["total", d.totales.total], ["cesantia", d.totales.cesantia], ["preaviso", d.totales.preaviso],
    ["aguinaldo", d.totales.aguinaldo + d.totales.aguinaldo_anterior], ["vacaciones", d.totales.vacaciones],
  ];

  return (
    <div style={{ padding: "16px 20px 48px" }}>
      <div className="no-imprimir" style={{ display: "flex", flexWrap: "wrap", gap: 12, alignItems: "center", marginBottom: 12 }}>
        <h1 style={{ fontSize: 20, fontWeight: 600, margin: 0 }}>{t("titulo")}</h1>
        <span style={{ fontSize: 11, padding: "2px 8px", borderRadius: 5, border: "1px solid var(--negative)", color: "var(--negative)" }}>
          {t("confidencial")}
        </span>
        <div style={{ flex: 1 }} />
        {!d.vacio && <>
          <label style={{ fontSize: 12, color: "var(--text-secondary)" }}>{t("corte")}{" "}
            <select className="fin-input" value={d.corte} onChange={e => setCorte(e.target.value)}
              style={{ padding: "4px 8px", fontSize: 13, width: "auto", textAlign: "left" }}>
              {[...d.cortes].reverse().map(c => (
                <option key={c.fecha} value={c.fecha}>
                  {c.cierre ? t("cierreDe", { f: fecha(c.fecha) }) : t("ultimaLista", { f: fecha(c.fecha) })}
                </option>))}
            </select>
          </label>
          <button disabled={bajando} onClick={bajar} style={boton}>{t("excel")}</button>
        </>}
      </div>

      {!d.vacio && (
        <div className="no-imprimir" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(155px, 1fr))", gap: 10, marginBottom: 14 }}>
          <div style={caja}>
            <div style={rot}>{t("personas")}</div><div style={num}>{d.totales.personas}</div>
            <div style={rot}>{t("al", { f: fecha(d.corte) })}</div>
          </div>
          {tarjetas.map(([k, v]) => (
            <div key={k} style={k === "total" ? { ...caja, borderColor: "var(--brand)" } : caja}>
              <div style={rot}>{t(`col.${k}`)}</div><div style={num}>{crc(v)}</div>
              <div style={rot}>{tc ? usd(v / tc) : " "}</div>
            </div>))}
        </div>)}

      <div className="no-imprimir" role="tablist" style={{ display: "flex", flexWrap: "wrap", gap: 2, borderBottom: "1px solid var(--border-medium)", marginBottom: 14 }}>
        {TABS.filter(x => !d.vacio || x === "carga").map(x => (
          <button key={x} role="tab" aria-selected={tab === x} onClick={() => setTab(x)} style={{
            padding: "8px 12px", fontSize: 13, background: "none", border: "none", cursor: "pointer",
            color: tab === x ? "var(--text-primary)" : "var(--text-secondary)", fontWeight: tab === x ? 600 : 400,
            borderBottom: `2px solid ${tab === x ? "var(--brand)" : "transparent"}`,
          }}>{t(`tab.${x}`)}</button>))}
      </div>

      {!d.vacio && <>
        {tab === "terminacion" && <Terminaciones d={d} elegida={elegida} alElegir={setElegida} alCambiar={cargar} abrir={setAbierta} />}
        {tab === "grupo" && <PorDepartamento d={d} s={seleccion} poner={setSeleccion} alCambiar={cargar} abrir={setAbierta} />}
        {tab === "resumen" && <Resumen d={d} alCambiar={cargar} />}
        {tab === "actuarial" && <Actuarial d={d} abrir={setAbierta} />}
        {tab === "aguinaldo" && <Aguinaldo d={d} abrir={setAbierta} />}
        {tab === "vacaciones" && <Vacaciones d={d} abrir={setAbierta} />}
        {tab === "deptos" && <Grupos d={d} por="departamento" />}
        {tab === "puestos" && <Grupos d={d} por="puesto" />}
        {tab === "nuevos" && <Nuevos d={d} abrir={setAbierta} />}
        {tab === "salientes" && <Salientes d={d} abrir={setAbierta} calcular={id => { setElegida(id); setTab("terminacion"); }} />}
        {tab === "salarios" && <Salarios d={d} abrir={setAbierta} />}
      </>}
      {tab === "carga" && <Carga alCambiar={cargar} />}
      {abierta && <FichaPersona id={abierta} cerrar={() => setAbierta(null)} alCambiar={cargar} />}
      <style>{"@media print { .no-imprimir, nav, header { display: none !important; } }"}</style>
    </div>
  );
}
