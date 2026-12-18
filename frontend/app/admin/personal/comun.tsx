"use client";
import { useMemo, useState } from "react";
import { useTranslations } from "next-intl";

const n0 = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const n2 = new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
export const crc = (x: number | null | undefined) => (x == null ? "—" : `${x < 0 ? "-" : ""}₡${n2.format(Math.abs(x))}`);
export const crc2 = (x: number) => `${x < 0 ? "-" : ""}₡${n2.format(Math.abs(x))}`;
export const usd = (x: number) => `${x < 0 ? "-" : ""}$${n2.format(Math.abs(x))}`;
export const dias = (x: number) => (Number.isInteger(x) ? String(x) : n2.format(x));
/** «2026-11-30» → «30/11/2026», sin pasar por Date: la zona horaria corría un día. */
export const fecha = (iso: string | null | undefined) => (iso ? iso.slice(0, 10).split("-").reverse().join("/") : "—");
export const mesDe = (anio: number, mes: number) => `${String(mes).padStart(2, "0")}/${anio}`;
export const hoy = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

export const boton: React.CSSProperties = {
  padding: "6px 14px", fontSize: 12, borderRadius: 5, border: "none", background: "var(--brand)", color: "#fff", cursor: "pointer",
};
export const botonSuave: React.CSSProperties = {
  padding: "4px 10px", fontSize: 12, borderRadius: 4, border: "1px solid var(--border-medium)",
  background: "var(--bg-surface)", color: "var(--text-secondary)", cursor: "pointer",
};
export const tarjeta: React.CSSProperties = {
  border: "1px solid var(--border-medium)", borderRadius: 6, padding: 14, background: "var(--bg-surface)",
};
export const nota: React.CSSProperties = { fontSize: 12, color: "var(--text-secondary)", lineHeight: 1.5 };
export const entrada: React.CSSProperties = {
  display: "block", width: "100%", marginTop: 4, padding: "7px 9px", fontSize: 13, textAlign: "left", boxSizing: "border-box",
};

export interface Col<F> {
  k: string; titulo: string; v: (f: F) => string | number | null | undefined;
  pinta?: (f: F) => React.ReactNode; num?: boolean; suma?: boolean; fmt?: (x: number) => string;
}

/** Tabla con buscador, orden por columna y total. El total es el de lo que se ve. */
export function Tabla<F extends { id?: string }>({ filas, cols, orden, abrir, buscar = true }: {
  filas: F[]; cols: Col<F>[]; orden?: string; abrir?: (id: string) => void; buscar?: boolean;
}) {
  const t = useTranslations("rh");
  const [q, setQ] = useState("");
  const [o, setO] = useState({ k: orden?.replace("-", "") ?? cols[0].k, baja: !!orden?.startsWith("-") });
  const vistas = useMemo(() => {
    const p = q.trim().toLowerCase();
    const xs = p
      ? filas.filter(f => cols.some(c => !c.num && String(c.v(f) ?? "").toLowerCase().includes(p)))
      : [...filas];
    const c = cols.find(x => x.k === o.k) ?? cols[0];
    return xs.sort((a, b) => {
      const x = c.v(a) ?? "", y = c.v(b) ?? "";
      const r = typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y), "es");
      return o.baja ? -r : r;
    });
  }, [filas, cols, q, o]);
  const celda = (c: Col<F>): React.CSSProperties => ({
    textAlign: c.num ? "right" : "left", whiteSpace: "nowrap", fontVariantNumeric: "tabular-nums",
    // La primera columna queda quieta: sin el nombre a la vista, la cifra no dice de quién es.
    ...(c === cols[0] ? { position: "sticky", left: 0 } : {}),
  });
  return (
    <div>
      {buscar && <div style={{ display: "flex", gap: 10, alignItems: "center", marginBottom: 8 }}>
        <input className="fin-input" placeholder={t("buscar")} aria-label={t("buscar")} value={q} onChange={e => setQ(e.target.value)}
          style={{ padding: "6px 10px", fontSize: 13, width: 280, textAlign: "left" }} />
        <span style={nota}>{t("nPersonas", { n: vistas.length })}</span>
      </div>}
      <div className="fin-sticky" style={{ maxHeight: "calc(100vh - 290px)", minHeight: 120, border: "1px solid var(--border-medium)", borderRadius: 6 }}>
        <table className="fin-table" style={{ width: "100%" }}>
          <thead><tr>
            {cols.map(c => (
              <th key={c.k} onClick={() => setO({ k: c.k, baja: o.k === c.k ? !o.baja : !!c.num })}
                style={{ ...celda(c), cursor: "pointer" }}>
                {c.titulo}{o.k === c.k ? (o.baja ? " ↓" : " ↑") : ""}
              </th>))}
          </tr></thead>
          <tbody>
            {vistas.map((f, i) => (
              <tr key={f.id ?? i} onClick={abrir && f.id ? () => abrir(f.id as string) : undefined}
                style={{ cursor: abrir ? "pointer" : undefined }}>
                {cols.map(c => {
                  const v = c.v(f);
                  return <td key={c.k} style={celda(c)}>
                    {c.pinta ? c.pinta(f) : typeof v === "number" ? (c.fmt ?? crc)(v) : v || "—"}
                  </td>;
                })}
              </tr>))}
            {!vistas.length && <tr><td colSpan={cols.length} style={{ textAlign: "left" }}>{t("nada")}</td></tr>}
          </tbody>
          {cols.some(c => c.suma) && (
            <tfoot style={{ position: "sticky", bottom: 0 }}><tr style={{ fontWeight: 600 }}>
              {cols.map((c, i) => <td key={c.k} style={{ ...celda(c), background: "var(--bg-elevated)" }}>
                {c.suma ? (c.fmt ?? crc)(vistas.reduce((s, f) => s + (Number(c.v(f)) || 0), 0)) : i === 0 ? t("total") : ""}
              </td>)}
            </tr></tfoot>)}
        </table>
      </div>
    </div>
  );
}
