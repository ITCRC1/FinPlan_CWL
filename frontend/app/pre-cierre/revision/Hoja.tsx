"use client";
/**
 * Una hoja de la revisión del mes.
 *
 * Todas las hojas traen la misma forma —columnas, filas, nivel— y acá se
 * dibujan igual. El servidor decide qué cifra va en cada celda; esto sólo le da
 * formato. El Excel usa las mismas filas, así que los dos dicen lo mismo.
 *
 * Los detalles arrancan plegados: primero se ve qué cuenta se pasó y después se
 * abre para ver el proveedor y la factura. Al filtrar se abre solo lo que
 * coincide, con sus encabezados, para no perder de qué departamento es.
 */
import { useMemo, useState } from "react";
import type { RevisionCelda, RevisionFila, RevisionFormato, RevisionHoja } from "@/lib/api";
import { CeldaPase, type Pasar } from "./Pase";

const nf = (d: number) => new Intl.NumberFormat("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
const N0 = nf(0), N1 = nf(1), N2 = nf(2);
const signo = (v: number, f: Intl.NumberFormat) => (v < 0 ? `(${f.format(-v)})` : f.format(v));

function texto(v: RevisionCelda, f: RevisionFormato): string {
  if (v === null || v === undefined) return "";
  if (typeof v === "string") return v;
  if (f === "usd" || f === "var" || f === "fav") return Math.abs(v) < 0.005 ? "–" : signo(v, N2);
  if (f === "cero") return Math.abs(v) < 0.005 ? "0.00" : signo(v, N2);
  if (f === "usd2") return Math.abs(v) < 0.005 ? "–" : signo(v, N2);
  if (f === "pct" || f === "varp" || f === "favp") return Math.abs(v) < 0.0005 ? "–" : `${N1.format(v * 100)}%`;
  if (f === "pct2") return Math.abs(v) < 0.00005 ? "–" : `${N2.format(v * 100)}%`;
  if (f === "n1") return Math.abs(v) < 0.05 ? "–" : N1.format(v);
  if (f === "n") return Math.abs(v) < 0.5 ? "–" : N0.format(v);
  return Number.isInteger(v) ? String(v) : N2.format(v);
}

/** El color de un estado según cómo empieza. Mismas familias que el Excel. */
export function tonoDeEstado(e: string): string {
  const s = e.toUpperCase();
  if (/^(ALTA|SE PASÓ|NO LLEGÓ|VER|SIN PRESUPUESTO)/.test(s)) return "var(--negative)";
  if (/^(MEDIA|REVISAR|FALTA\?|CAMBIÓ|PROVISIÓN|SIN REGISTRO)/.test(s)) return "var(--warning)";
  if (/^OK/.test(s)) return "var(--positive)";
  return "var(--text-secondary)";
}

const esNumero = (f: RevisionFormato) => f !== "t" && f !== "est" && f !== "pase";
const FUERTE = new Set(["sec", "tot", "sub", "dep"]);
const sinTilde = (s: string) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

/**
 * Las tres columnas que se comparan van siempre pintadas (owner, 2026-12-17): el mes
 * que se revisa, el Forecast y el Budget. Ni amarillo ni rojo: ésos dicen que se pasó y que es negativo.
 * Los mismos tres colores están en el Excel (`revision_del_mes_xlsx.py`, `_VERSION`).
 */
const VERSION = { A: "#2453C4", F: "#9C6412", B: "#6B4FA0" } as const;
/** La celda del mes que se pasó y la de lo que no llegó. Los decide `revision_mes/desvios.py`; `_MARCA` en el Excel. */
const MARCA = {
  x: { fondo: "color-mix(in srgb, #F5C400 42%, transparent)", dice: "Se pasó de Forecast y Budget (o el ingreso quedó por debajo de los dos)" },
  f: { fondo: "color-mix(in srgb, #14B8A6 34%, transparent)", dice: "Se esperaba y casi no llegó: puede ser una factura pendiente" },
} as const;
const tinte = (v: keyof typeof VERSION, fuerte: boolean) =>
  `color-mix(in srgb, ${VERSION[v]} ${fuerte ? 24 : 11}%, transparent)`;

const boton: React.CSSProperties = {
  padding: "5px 10px", fontSize: 12, borderRadius: 5, cursor: "pointer",
  border: "1px solid var(--border-medium)", background: "var(--bg-surface)", color: "var(--text-primary)",
};

/** Cuántas filas se dibujan de una vez: abierta hasta el artículo, una hoja pasa de 15,000. */
const TANDA = 800;

export function Hoja({ hoja, pasar }: { hoja: RevisionHoja; pasar?: Pasar }) {
  const { filas, cols } = hoja;
  const colEstado = cols.findIndex(c => c.f === "est");
  // La hoja se vuelve a montar al cambiar de pestaña (`key`), así que el filtro
  // de una no se arrastra a la otra.
  const todoAbierto = hoja.clave === "resumen" || hoja.clave === "hallazgos";
  const [abiertas, setAbiertas] = useState<Set<number>>(new Set());
  /** Hasta qué nivel se ve. `abiertas` son las excepciones: la fila que se abrió o cerró a mano. */
  const [nivel, setNivel] = useState(todoAbierto ? 99 : 1);
  const [tope, setTope] = useState(TANDA);
  const [buscar, setBuscar] = useState("");
  const [estado, setEstado] = useState("");

  const estados = useMemo(() => {
    if (colEstado < 0) return [] as [string, number][];
    const c = new Map<string, number>();
    for (const f of filas) {
      const e = f.v[colEstado];
      if (f.t !== "sec" && typeof e === "string" && e) c.set(e, (c.get(e) ?? 0) + 1);
    }
    return Array.from(c);
  }, [filas, colEstado]);

  /** De qué encabezado cuelga cada fila, y cuáles tienen detalle para abrir. */
  const { padre, conDetalle } = useMemo(() => {
    // `h`: de cada fila que se abre, con qué botón de nivel aparecen sus hijas.
    const p: number[] = [], h = new Map<number, number>(), pila: number[] = [];
    filas.forEach((f, i) => {
      while (pila.length && filas[pila[pila.length - 1]].n >= f.n) pila.pop();
      const x = pila.length ? pila[pila.length - 1] : -1;
      p.push(x);
      if (x >= 0 && f.n > 1 && !h.has(x)) h.set(x, f.h ?? f.n);
      pila.push(i);
    });
    return { padre: p, conDetalle: h };
  }, [filas]);

  const niveles = useMemo(() => {
    const hondo = filas.reduce((m, f) => Math.max(m, f.n), 0);
    const nombres = hoja.niveles?.length ? hoja.niveles : ["Cerrar todo", "Abrir todo"];
    return hondo > 1 && !todoAbierto
      ? nombres.map((t, i) => ({ t, n: i === nombres.length - 1 ? 99 : i + 1 }))
      : [];
  }, [filas, hoja.niveles, todoAbierto]);
  /** ¿Se ven los hijos de la fila `i`? */
  const abierta = (i: number) => (conDetalle.get(i) ?? 99) <= nivel !== abiertas.has(i);

  const filtrando = buscar.trim() !== "" || estado !== "";
  const visibles = useMemo(() => {
    const fuera: number[] = [];
    if (filtrando) {
      const q = sinTilde(buscar.trim()), si = new Set<number>();
      filas.forEach((f, i) => {
        if (f.t === "sec" || f.t === "nota" || f.t === "aire") return;
        if (estado && f.v[colEstado] !== estado) return;
        if (q && !sinTilde(f.v.filter(x => typeof x === "string").join(" ")).includes(q)) return;
        for (let k = i; k >= 0 && !si.has(k); k = padre[k]) si.add(k);
      });
      filas.forEach((_, i) => { if (si.has(i)) fuera.push(i); });
      return fuera;
    }
    const ve: boolean[] = [];
    filas.forEach((f, i) => {
      const p = padre[i];
      // El primer nivel siempre se ve; de ahí para abajo, si se abrió.
      ve[i] = p < 0 || (ve[p] && (f.n <= 1 || (conDetalle.get(p) ?? 99) <= nivel !== abiertas.has(p)));
      if (ve[i]) fuera.push(i);
    });
    return fuera;
  }, [filas, padre, conDetalle, filtrando, buscar, estado, colEstado, nivel, abiertas]);

  const abrible = (i: number) => !filtrando && !todoAbierto && conDetalle.has(i);
  const alternar = (i: number) => setAbiertas(a => {
    const s = new Set(a);
    if (s.has(i)) s.delete(i); else s.add(i);
    return s;
  });

  const celda = (f: RevisionFila, i: number, j: number) => {
    const c = cols[j], v = f.v[j] ?? null, fmt = f.f?.[String(j)] ?? c.f;
    const numero = typeof v === "number";
    let color: string | undefined;
    if (f.t === "nota") color = "var(--text-secondary)";
    else if (numero && fmt === "cero") color = Math.abs(v) >= 0.5 ? "var(--negative)" : "var(--positive)";
    // Todo número negativo va en rojo. Si se pasó o no, lo dice el fondo de la celda.
    else if (numero && v < 0 && texto(v, fmt) !== "–") color = "var(--negative)";
    const marca = f.m?.[String(j)];
    const est = fmt === "est" && typeof v === "string" && v !== "" && f.t !== "sec";
    return (
      <td key={j} title={marca ? MARCA[marca].dice : undefined} style={{
        padding: "5px 8px", fontSize: 12, verticalAlign: "top", color,
        textAlign: numero || (f.t === "sec" && esNumero(c.f)) ? "right" : "left",
        whiteSpace: c.f === "t" && c.w >= 40 ? "normal" : "nowrap",
        fontFamily: numero ? "var(--font-mono, monospace)" : undefined,
        fontVariantNumeric: "tabular-nums",
        borderBottom: "1px solid var(--border-subtle)",
        minWidth: c.f === "t" && c.w >= 40 ? Math.min(c.w * 6, 420) : undefined,
        paddingLeft: j === 0 ? 8 + Math.min(f.n, 6) * 14 : 8,
        background: marca ? MARCA[marca].fondo : c.v ? tinte(c.v, f.t === "sec" || f.t === "tot") : undefined,
        ...(j === 0 ? { position: "sticky", left: 0, background: "inherit", zIndex: 1 } : {}),
      }}>
        {j === 0 && abrible(i) && (
          <button onClick={() => alternar(i)} aria-expanded={abierta(i)}
                  aria-label={abierta(i) ? "Cerrar el detalle" : "Abrir el detalle"}
                  style={{ border: 0, background: "none", cursor: "pointer", color: "var(--brand)",
                           padding: "0 6px 0 0", fontSize: 12, lineHeight: 1 }}>
            {abierta(i) ? "▾" : "▸"}
          </button>
        )}
        {c.f === "pase"
          ? (f.p && pasar ? <CeldaPase p={f.p} pasar={pasar} /> : null)
          : est ? <span style={{ color: tonoDeEstado(v as string), fontWeight: 600 }}>{v}</span> : texto(v, fmt)}
      </td>
    );
  };

  return (
    <div>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center", marginBottom: 10 }}>
        <div style={{ flex: "1 1 320px", fontSize: 12, color: "var(--text-secondary)" }}>{hoja.sub}</div>
        {estados.length > 1 && (
          <select value={estado} onChange={e => setEstado(e.target.value)} style={boton}
                  aria-label={`Filtrar por ${cols[colEstado].t.toLowerCase()}`}>
            <option value="">{cols[colEstado].t}: ver todo</option>
            {estados.map(([e, n]) => <option key={e} value={e}>{e} ({n})</option>)}
          </select>
        )}
        {filas.length > 12 && (
          <input value={buscar} onChange={e => setBuscar(e.target.value)} placeholder="Buscar cuenta, proveedor, factura…"
                 aria-label="Buscar en esta hoja" style={{ ...boton, cursor: "text", width: 240 }} />
        )}
        {niveles.length > 0 && (
          <div role="group" aria-label="Hasta qué nivel ver" style={{ display: "flex" }}>
            {niveles.map(({ t, n }, i) => (
              <button key={t} aria-pressed={nivel === n} disabled={filtrando}
                      onClick={() => { setNivel(n); setAbiertas(new Set()); setTope(TANDA); }}
                      style={{ ...boton, borderRadius: i === 0 ? "5px 0 0 5px" : i === niveles.length - 1 ? "0 5px 5px 0" : 0,
                               marginLeft: i ? -1 : 0, opacity: filtrando ? 0.5 : 1,
                               ...(nivel === n ? { background: "var(--brand)", border: "1px solid var(--brand)", color: "#fff" } : {}) }}>
                {t}
              </button>
            ))}
          </div>
        )}
      </div>
      {filas.length === 0 ? (
        <div style={{ padding: 20, fontSize: 13, color: "var(--text-secondary)" }}>{hoja.vacia || "Sin datos para este mes."}</div>
      ) : (
        <div style={{ overflow: "auto", maxHeight: "72vh", border: "1px solid var(--border-medium)", borderRadius: 6 }}>
          <table style={{ borderCollapse: "separate", borderSpacing: 0, width: "100%" }}>
            <thead>
              <tr>{cols.map((c, j) => (
                <th key={j} style={{
                  position: "sticky", top: 0, zIndex: j === 0 ? 3 : 2, left: j === 0 ? 0 : undefined,
                  background: c.v ? VERSION[c.v] : "var(--bg-elevated)", padding: "7px 8px", fontSize: 11, fontWeight: 600,
                  textAlign: esNumero(c.f) ? "right" : "left", color: c.v ? "#fff" : "var(--text-secondary)",
                  borderBottom: "1px solid var(--border-medium)", maxWidth: esNumero(c.f) ? 110 : undefined,
                }}>{c.t}</th>
              ))}</tr>
            </thead>
            <tbody>
              {visibles.slice(0, tope).map(i => {
                const f = filas[i];
                if (f.t === "aire") return <tr key={i}><td colSpan={cols.length} style={{ height: 10 }} /></tr>;
                return (
                  <tr key={i} style={{
                    background: f.t === "sec" || f.t === "tot" ? "var(--bg-elevated)" : "var(--bg-surface)",
                    fontWeight: FUERTE.has(f.t) ? 600 : 400,
                  }}>
                    {f.t === "nota"
                      ? <td colSpan={cols.length} style={{ padding: "6px 8px", fontSize: 12, color: "var(--text-secondary)",
                                                          borderBottom: "1px solid var(--border-subtle)" }}>{f.v[0]}</td>
                      : cols.map((_, j) => celda(f, i, j))}
                  </tr>
                );
              })}
              {visibles.length > tope && (
                <tr><td colSpan={cols.length} style={{ padding: 10 }}>
                  <button style={{ ...boton, position: "sticky", left: 10 }} onClick={() => setTope(x => x + TANDA)}>
                    Ver más ({N0.format(visibles.length - tope)} filas)
                  </button>
                </td></tr>
              )}
              {visibles.length === 0 && (
                <tr><td colSpan={cols.length} style={{ padding: 16, fontSize: 12, color: "var(--text-secondary)" }}>
                  Nada coincide con el filtro.
                </td></tr>
              )}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
