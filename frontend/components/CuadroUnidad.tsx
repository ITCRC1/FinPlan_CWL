"use client";
/**
 * El ingreso o el costo de ventas de UNA unidad, mes a mes. Solo lectura.
 *
 * Estos dos no se filtran por departamento como la planilla y el OPEX: la comida de
 * un huésped de Villas está en la línea de comida del hotel. El servidor la separa
 * por los huéspedes, y por eso acá no se escribe — se cambia la tarifa, la ocupación
 * o el % de costo, y esto lo sigue.
 */
import { useEffect, useState } from "react";
import { useTranslations } from "next-intl";

import { getUnidad, type DetalleUnidad } from "@/lib/api";
import type { Unidad } from "@/lib/unidad";

const usd = (n: number) => Math.abs(n) < 0.005 ? "—"
  : (n < 0 ? "-$" : "$") + Math.abs(n).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const num = (n: number) => Math.abs(n) < 0.005 ? "—" : n.toLocaleString("en-US", { maximumFractionDigits: 1 });
const pct = (n: number) => n ? (n * 100).toFixed(1) + "%" : "—";
const suma = (v: number[]) => v.reduce((a, b) => a + b, 0);

export default function CuadroUnidad(
  { scenarioId, unidad, cual }: { scenarioId: string; unidad: Unidad; cual: "ingreso" | "costos" },
) {
  const t = useTranslations("unidad");
  const tm = useTranslations("months");
  const tc = useTranslations("common");
  const MESES = tm.raw("short") as string[];
  const [d, setD] = useState<DetalleUnidad | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!scenarioId || !unidad) return;
    let vivo = true;
    setD(null); setError(null);
    getUnidad(scenarioId, unidad)
      .then(r => { if (vivo) setD(r); })
      .catch(e => { if (vivo) setError(e instanceof Error ? e.message : tc("error")); });
    return () => { vivo = false; };
  }, [scenarioId, unidad]); // eslint-disable-line react-hooks/exhaustive-deps

  if (error) return <p style={{ color: "var(--negative)", fontSize: 13, marginTop: 14 }}>{error}</p>;
  if (!d) return <p style={{ color: "var(--text-secondary)", fontSize: 13, marginTop: 14 }}>{tc("loading")}</p>;

  type Fila = { k: string; nombre: string; meses: number[]; total?: number; f: (n: number) => string; fuerte?: boolean };
  const filas: Fila[] = [];
  if (cual === "ingreso") {
    const c = (k: keyof DetalleUnidad["noches"][number]) => d.noches.map(n => n[k]);
    const disp = c("rooms_available"), occ = c("rooms_occupied"), hab = c("ingreso_habitaciones");
    const div = (a: number, b: number) => b ? a / b : 0;
    filas.push(
      { k: "disp", nombre: t("disponibles"), meses: disp, f: num },
      { k: "occ", nombre: t("ocupadas"), meses: occ, f: num },
      { k: "gue", nombre: t("huespedes"), meses: c("guests"), f: num },
      { k: "pct", nombre: t("ocupacion"), meses: occ.map((o, i) => div(o, disp[i])), total: div(suma(occ), suma(disp)), f: pct },
      { k: "adr", nombre: "ADR", meses: hab.map((h, i) => div(h, occ[i])), total: div(suma(hab), suma(occ)), f: usd },
      ...d.ingreso.map(l => ({ k: l.linea, nombre: t(`lineas.${l.linea}`), meses: l.meses, f: usd })),
    );
  } else {
    filas.push(...d.costos.map(x => ({
      k: `${x.dept_code}-${x.account_code}`,
      nombre: `${x.dept_code} ${x.dept_name} · ${x.account_code} ${x.account_name}`,
      meses: x.meses, f: usd,
    })));
  }
  const plata = cual === "ingreso" ? d.ingreso : d.costos;
  filas.push({
    k: "total", nombre: t(cual === "ingreso" ? "totalIngreso" : "totalCosto"), fuerte: true, f: usd,
    meses: MESES.map((_, i) => suma(plata.map(p => p.meses[i]))),
  });

  return (
    <div style={{ marginTop: 14 }}>
      <p style={{ fontSize: 12.5, color: "var(--text-secondary)", margin: "0 0 10px", maxWidth: 900, lineHeight: 1.6 }}>
        {t(cual === "ingreso" ? "ayudaIngreso" : "ayudaCostos")}
      </p>
      <div className="fin-sticky" style={{ overflowX: "auto" }}>
        <table className="fin-table" style={{ minWidth: 1200, fontSize: 12 }}>
          <thead>
            <tr>
              <th style={{ textAlign: "left", minWidth: 230 }}>{tc("line")}</th>
              {MESES.map(m => <th key={m} style={{ textAlign: "right" }}>{m}</th>)}
              <th style={{ textAlign: "right", color: "var(--brand)" }}>{tc("annual")}</th>
            </tr>
          </thead>
          <tbody>
            {filas.map(r => (
              <tr key={r.k} style={r.fuerte ? { fontWeight: 700, borderTop: "2px solid var(--border)" } : undefined}>
                <td style={{ textAlign: "left", whiteSpace: "nowrap" }}>{r.nombre}</td>
                {r.meses.map((v, i) => <td key={i} className="mono" style={{ textAlign: "right" }}>{r.f(v)}</td>)}
                <td className="mono" style={{ textAlign: "right", fontWeight: 700 }}>{r.f(r.total ?? suma(r.meses))}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
