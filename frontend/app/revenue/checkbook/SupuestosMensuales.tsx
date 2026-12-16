"use client";
// Owner, 2026-12-11: «necesito poder cambiar los supuestos en forma mensual…
// no todos los meses se comportan igual» · «y que cuando se corra vaya a buscar
// su parámetro su respectivo mes».
//
// Una fila por supuesto, una columna por mes. La columna «Anual» es lo que vale
// un mes que se deja VACÍO: escribir solo los meses que se comportan distinto.
// Se pega desde Excel como cualquier grilla de la app (rótulos y fila de meses
// incluidos). Al recalcular, el motor toma el valor de cada mes.
import { useTranslations } from "next-intl";
import { manejarPegado, repartirPegado, numeroDeExcel } from "@/lib/pegarGrilla";
import type { SupuestoMensual } from "@/lib/api";

export type Fila = {
  clave: SupuestoMensual;
  etiqueta: string;
  unidad: "%" | "$";
  anual: number | null;          // lo que vale un mes vacío
  nota?: string;
  apagada?: boolean;             // no aplica hoy (p. ej. Retail en monto manual)
  hereda?: SupuestoMensual;      // un mes vacío usa el de esa fila, no el anual
};

export default function SupuestosMensuales({ filas, mensual, onCambio, bloqueado }: {
  filas: Fila[];
  mensual: Partial<Record<SupuestoMensual, (number | null)[]>>;
  onCambio: (m: Partial<Record<SupuestoMensual, (number | null)[]>>) => void;
  bloqueado?: boolean;
}) {
  const t = useTranslations("revCheckbook");
  const tm = useTranslations("months");
  const meses = tm.raw("short") as string[];

  const valor = (k: SupuestoMensual, i: number) => mensual[k]?.[i] ?? null;

  function poner(cambios: { k: SupuestoMensual; i: number; v: number | null }[]) {
    const nuevo = { ...mensual };
    for (const { k, i, v } of cambios) {
      const fila = [...(nuevo[k] ?? Array(12).fill(null))];
      fila[i] = v;
      if (fila.every(x => x === null)) delete nuevo[k];
      else nuevo[k] = fila;
    }
    onCambio(nuevo);
  }

  // «7%» llega de numeroDeExcel como 0,07: en esta grilla los % van enteros (7 = 7 %).
  const leer = (s: string, u: "%" | "$"): number | null => {
    if (s.trim() === "") return null;
    const n = numeroDeExcel(s);
    return u === "%" && /%\s*$/.test(s) ? n * 100 : n;
  };

  const pegar = (fi: number, ci: number) => (e: React.ClipboardEvent<HTMLInputElement>) =>
    manejarPegado(e, bloque => {
      const cambios: { k: SupuestoMensual; i: number; v: number | null }[] = [];
      repartirPegado(bloque, fi, ci, filas.length, 12, (f, c, v) => {
        cambios.push({ k: filas[f].clave, i: c, v: leer(v, filas[f].unidad) });
      });
      poner(cambios);
    });

  const fmt = (n: number | null, u: "%" | "$") =>
    n === null || n === undefined ? "—" : u === "%" ? `${+n.toFixed(2)}%` : `$${n.toFixed(2)}`;

  const algunMes = filas.some(f => (mensual[f.clave] ?? []).some(v => v !== null));

  return (
    <div style={{ marginBottom: 14 }}>
      <h3 style={{ fontSize: 15, fontWeight: 600, margin: "6px 0 4px" }}>{t("supMesTitulo")}</h3>
      <p style={{ fontSize: 12, color: "var(--text-secondary)", margin: "0 0 8px" }}>{t("supMesIntro")}</p>
      <div className="fin-scroll-x" style={{ overflowX: "auto" }}>
        <table className="fin-table" style={{ minWidth: 1100 }}>
          <thead>
            <tr>
              <th style={{ textAlign: "left", minWidth: 210 }}>{t("supCol")}</th>
              <th style={{ textAlign: "right" }}>{t("supMesAnual")}</th>
              {meses.map(m => <th key={m} style={{ textAlign: "right" }}>{m}</th>)}
              {algunMes && <th />}
            </tr>
          </thead>
          <tbody>
            {filas.map((f, fi) => {
              const propios = (mensual[f.clave] ?? []).some(v => v !== null);
              return (
                <tr key={f.clave} style={{ opacity: f.apagada ? 0.5 : 1 }}>
                  <td style={{ fontWeight: 500 }} title={f.nota}>
                    {f.etiqueta}
                    {f.nota && <div style={{ fontSize: 10, color: "var(--text-secondary)", fontWeight: 400 }}>{f.nota}</div>}
                  </td>
                  <td className="mono" style={{ textAlign: "right", color: "var(--text-secondary)" }}>
                    {fmt(f.anual, f.unidad)}
                  </td>
                  {meses.map((_, i) => {
                    const v = valor(f.clave, i);
                    const vacio = (f.hereda && valor(f.hereda, i)) ?? f.anual;
                    return (
                      <td key={i} style={{ padding: "2px 3px" }}>
                        {/* Se confirma al salir de la celda: un input controlado
                            numérico se come el «7.» mientras se escribe «7.5». */}
                        <input className="fin-input mono" inputMode="decimal"
                          key={`${f.clave}-${i}-${v ?? ""}`}
                          disabled={bloqueado || f.apagada}
                          defaultValue={v ?? ""}
                          placeholder={vacio === null ? "" : String(+vacio.toFixed(2))}
                          onBlur={e => {
                            const n = leer(e.target.value, f.unidad);
                            if (n !== v) poner([{ k: f.clave, i, v: n }]);
                          }}
                          onKeyDown={e => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }}
                          onPaste={pegar(fi, i)}
                          style={{ width: 62, textAlign: "right", padding: "3px 4px", fontSize: 12,
                                   fontWeight: v !== null ? 700 : 400,
                                   background: v !== null ? "rgba(41,98,255,0.10)" : undefined }} />
                      </td>
                    );
                  })}
                  {algunMes && (
                    <td>
                      {propios && !bloqueado && (
                        <button onClick={() => poner(meses.map((_, i) => ({ k: f.clave, i, v: null })))}
                          title={t("supMesLimpiar")}
                          style={{ border: "none", background: "none", cursor: "pointer",
                                   color: "var(--text-secondary)", fontSize: 12 }}>✕</button>
                      )}
                    </td>
                  )}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
