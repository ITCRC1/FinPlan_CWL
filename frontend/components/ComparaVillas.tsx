"use client";
/** Caja con y sin Villas, lado a lado. La usan los dos métodos del Cash Flow. */
import { CSSProperties } from "react";
import { useTranslations } from "next-intl";

const th: CSSProperties = { padding: "4px 12px", textAlign: "right", fontSize: 11.5, fontWeight: 600, color: "var(--text-secondary)" };
const num = (n: number, fuerte = false): CSSProperties => ({
  padding: "6px 12px", textAlign: "right", fontWeight: fuerte ? 700 : 500,
  color: n < 0 ? "var(--negative)" : "var(--text-primary)",
});
const usd = (n: number) => `${n < 0 ? "-" : ""}$${(Math.abs(n)).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

/** `con` y `sin`: la caja al cierre de cada mes. */
export default function ComparaVillas({ con, sin }: { con: number[]; sin: number[] }) {
  const t = useTranslations("unidad");
  const tm = useTranslations("months");
  const meses = tm.raw("short") as string[];
  const bajo = (v: number[]) => v.indexOf(Math.min(...v));
  const filas: [string, number, number, boolean][] = [
    [t("cierre"), 11, 11, false],
    [t("masBaja"), bajo(con), bajo(sin), true],
  ];
  return (
    <div style={{ display: "flex", justifyContent: "center", marginBottom: 14, fontSize: 12.5 }}>
      <table style={{ borderCollapse: "collapse" }}>
        <thead><tr>{["", t("conVillas"), t("sinVillas"), t("diferencia")].map((h, i) => <th key={i} style={th}>{h}</th>)}</tr></thead>
        <tbody>
          {filas.map(([que, a, b, mes]) => (
            <tr key={que} style={{ borderTop: "1px solid var(--border-subtle)" }}>
              <td style={{ padding: "6px 12px", fontWeight: 700, color: "var(--text-primary)" }}>{que}</td>
              <td className="mono" style={num(con[a])}>{usd(con[a])}{mes && ` · ${meses[a]}`}</td>
              <td className="mono" style={num(sin[b], true)}>{usd(sin[b])}{mes && ` · ${meses[b]}`}</td>
              <td className="mono" style={num(con[a] - sin[b])}>{usd(con[a] - sin[b])}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
