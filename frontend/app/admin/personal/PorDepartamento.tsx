"use client";
/**
 * Terminar por departamento.
 *
 * Owner, 2026-12-16: «quiero terminar 20 personas, así por departamentos, y doy la
 * cantidad por departamento y el sistema escoge los más nuevos. O podría buscar y
 * escoger de ese departamento».
 *
 * El orden (del más nuevo al más antiguo) y la plata vienen del servidor. Acá solo
 * se lleva la cuenta de a quién se marcó. A quien se desmarca a mano no se lo vuelve
 * a proponer al subir la cantidad: subirla es pedir al siguiente.
 */
import { useEffect, useMemo, useState } from "react";
import { useTranslations } from "next-intl";
import { mensaje, MOTIVOS, rh, type Candidato, type GrupoGuardado, type PedidoGrupo, type Tablero } from "@/lib/rh";
import { boton, botonSuave, crc, entrada, fecha, hoy, nota, tarjeta, usd } from "./comun";

/** Vive en la página para que cambiar de pestaña no borre lo marcado. */
export interface Seleccion { salida: string; motivo: string; trabajado: boolean; pagado: boolean | null; meta: string; si: string[]; no: string[] }
export const seleccionVacia = (): Seleccion =>
  ({ salida: hoy(), motivo: MOTIVOS[0], trabajado: false, pagado: null, meta: "", si: [], no: [] });

/** Deja `n` marcados en un departamento. `gente` viene del más nuevo al más antiguo. */
export function ponerCantidad(gente: Candidato[], si: string[], no: string[], n: number): string[] {
  const aqui = new Set(gente.map(g => g.id));
  const marcados = gente.filter(g => si.includes(g.id)).map(g => g.id);
  const libres = gente.filter(g => g.desde && !si.includes(g.id) && !no.includes(g.id)).map(g => g.id);
  const quedan = n <= marcados.length ? marcados.slice(0, n) : [...marcados, ...libres.slice(0, n - marcados.length)];
  return [...si.filter(id => !aqui.has(id)), ...quedan];
}

const der: React.CSSProperties = { textAlign: "right", fontVariantNumeric: "tabular-nums", whiteSpace: "nowrap" };
const izq: React.CSSProperties = { textAlign: "left" };
const paso: React.CSSProperties = { ...botonSuave, padding: "2px 8px" };
const suma = (xs: Candidato[], k: "total" | "salario_base") => xs.reduce((s, x) => s + x[k], 0);

export function PorDepartamento({ d, s, poner, alCambiar, abrir }: {
  d: Tablero; s: Seleccion; poner: (s: Seleccion) => void; alCambiar: () => void; abrir: (id: string) => void;
}) {
  const t = useTranslations("rh");
  const [gente, setGente] = useState<Candidato[] | null>(null);
  const [depto, setDepto] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [corto, setCorto] = useState<string | null>(null);
  const [hecho, setHecho] = useState<GrupoGuardado | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [vez, setVez] = useState(0);
  const tc = d.parametros.tc;

  const base = useMemo<PedidoGrupo>(() => ({
    fecha_salida: s.salida, motivo: s.motivo,
    preaviso_trabajado: s.trabajado && s.motivo === "DESPIDO_CON_RESPONSABILIDAD",
    aguinaldo_anterior_pagado: s.salida.slice(5, 7) === "12" ? s.pagado : null, ids: [],
  }), [s.salida, s.motivo, s.trabajado, s.pagado]);

  useEffect(() => {
    if (!base.fecha_salida) return;
    let vivo = true;
    rh.grupo(base)
      .then(x => { if (vivo) { setGente(x); setError(null); } })
      .catch(e => { if (vivo) { setGente(null); setError(mensaje(e)); } });
    return () => { vivo = false; };
  }, [base, vez, d]);

  const deptos = useMemo(() => {
    const m = new Map<string, Candidato[]>();
    (gente ?? []).forEach(g => m.set(g.departamento ?? "", [...(m.get(g.departamento ?? "") ?? []), g]));
    return [...m.entries()].sort((a, b) => a[0].localeCompare(b[0], "es"));
  }, [gente]);
  const marcados = useMemo(() => new Set(s.si), [s.si]);
  const elegidos = (gente ?? []).filter(g => marcados.has(g.id));
  const meta = Number(s.meta) || 0;

  function cantidad(nombre: string, xs: Candidato[], pedido: number) {
    const n = Math.max(0, Math.min(xs.length, Math.floor(pedido) || 0));
    const si = ponerCantidad(xs, s.si, s.no, n);
    const quedo = xs.filter(x => si.includes(x.id)).length;
    setCorto(quedo < pedido ? t("grupo.noAlcanza", { n: quedo, p: pedido, d: nombre || t("sinAsignar") }) : null);
    setHecho(null);
    poner({ ...s, si });
  }
  function tocar(id: string) {
    setHecho(null);
    setCorto(null);
    poner(marcados.has(id)
      ? { ...s, si: s.si.filter(x => x !== id), no: [...s.no, id] }
      : { ...s, si: [...s.si, id], no: s.no.filter(x => x !== id) });
  }
  async function correr(f: () => Promise<void>) {
    setOcupado(true);
    setError(null);
    try { await f(); } catch (e) { setError(mensaje(e)); } finally { setOcupado(false); }
  }
  const pedido = () => ({ ...base, ids: elegidos.map(x => x.id) });
  const guardar = () => {
    if (!window.confirm(t("grupo.confirma", { n: elegidos.length, f: fecha(s.salida), m: crc(suma(elegidos, "total")) }))) return;
    correr(async () => { setHecho(await rh.grupoGuardar(pedido())); poner({ ...s, si: [], no: [], meta: "" }); alCambiar(); });
  };
  const deshacer = () => correr(async () => {
    if (!hecho) return;
    await rh.grupoDeshacer(hecho.ids);
    setHecho(null);
    alCambiar();
  });

  const p = q.trim().toLowerCase();
  const abierto = depto !== null && deptos.some(([k]) => k === depto);
  // Con algo escrito se busca en el departamento abierto, o en todo el hotel si no hay ninguno.
  const vistos = (gente ?? []).filter(g =>
    (abierto ? (g.departamento ?? "") === depto : p ? true : marcados.has(g.id))
    && (!p || `${g.nombre} ${g.puesto ?? ""} ${g.departamento ?? ""}`.toLowerCase().includes(p)));
  // Las escogidas se leen por departamento; dentro de cada uno siguen del más nuevo al más antiguo.
  if (!abierto) vistos.sort((a, b) => (a.departamento ?? "").localeCompare(b.departamento ?? "", "es"));

  return (
    <div style={{ display: "grid", gap: 14 }}>
      <div style={{ ...tarjeta, display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))", gap: 12, fontSize: 13, alignItems: "end" }}>
        <label>{t("grupo.meta")}
          <input className="fin-input" style={entrada} inputMode="numeric" value={s.meta} placeholder="20"
            onChange={e => poner({ ...s, meta: e.target.value.replace(/\D/g, "") })} />
        </label>
        <label>{t("col.salida")}
          <input type="date" className="fin-input" style={entrada} value={s.salida} onChange={e => poner({ ...s, salida: e.target.value })} />
        </label>
        <label>{t("col.motivo")}
          <select className="fin-input" style={entrada} value={s.motivo} onChange={e => poner({ ...s, motivo: e.target.value })}>
            {MOTIVOS.map(m => <option key={m} value={m}>{t(`motivo.${m}`)}</option>)}
          </select>
        </label>
        <div style={{ display: "grid", gap: 6 }}>
          {s.motivo === "DESPIDO_CON_RESPONSABILIDAD" && (
            <label style={{ display: "flex", gap: 8 }}>
              <input type="checkbox" checked={s.trabajado} onChange={e => poner({ ...s, trabajado: e.target.checked })} />{t("grupo.preaviso")}
            </label>)}
          {s.salida.slice(5, 7) === "12" && (
            <label style={{ display: "flex", gap: 8 }}>
              <input type="checkbox" checked={s.pagado ?? d.parametros.aguinaldos_pagados.includes(Number(s.salida.slice(0, 4)))}
                onChange={e => poner({ ...s, pagado: e.target.checked })} />{t("aguinaldoPagado", { a: s.salida.slice(0, 4) })}
            </label>)}
        </div>
      </div>

      <div style={{ ...tarjeta, display: "flex", flexWrap: "wrap", gap: 22, alignItems: "center" }}>
        <Dato r={t("grupo.escogidas")} v={meta ? `${elegidos.length} / ${meta}` : String(elegidos.length)}
          n={!meta ? "" : elegidos.length < meta ? t("grupo.faltan", { n: meta - elegidos.length })
            : elegidos.length > meta ? t("grupo.sobran", { n: elegidos.length - meta }) : t("grupo.completo")} />
        <Dato r={t("totalPagar")} v={crc(suma(elegidos, "total"))} n={tc ? usd(suma(elegidos, "total") / tc) : ""} />
        <Dato r={t("grupo.salarioMes")} v={crc(suma(elegidos, "salario_base"))} n={t("grupo.sinCargas")} />
        <div style={{ flex: 1 }} />
        <button style={botonSuave} disabled={ocupado || (!s.si.length && !s.no.length)} onClick={() => { setCorto(null); poner({ ...s, si: [], no: [] }); }}>{t("grupo.limpiar")}</button>
        <button style={botonSuave} disabled={ocupado || !elegidos.length} onClick={() => correr(() => rh.grupoExcel(pedido()))}>{t("excel")}</button>
        <button style={{ ...boton, opacity: elegidos.length && !ocupado ? 1 : 0.5 }} disabled={ocupado || !elegidos.length} onClick={guardar}>
          {t("grupo.guardar", { n: elegidos.length })}
        </button>
      </div>
      {error && <div style={{ color: "var(--negative)", fontSize: 13 }}>
        {error} <button style={botonSuave} onClick={() => setVez(vez + 1)}>{t("grupo.actualizar")}</button></div>}
      {corto && <div style={{ color: "var(--warning)", fontSize: 13 }}>⚠ {corto}</div>}
      {hecho && <div style={{ color: "var(--positive)", fontSize: 13 }}>
        {t("grupo.listo", { n: hecho.personas, m: crc(hecho.total) })}{" "}
        <button style={botonSuave} disabled={ocupado} onClick={deshacer}>{t("grupo.deshacer")}</button></div>}
      <div style={nota}>{t("grupo.explica")} <b>{t("grupo.fuero")}</b></div>

      {!gente && !error && <div style={nota}>{t("cargando")}</div>}
      {gente && <div style={{ display: "flex", flexWrap: "wrap", gap: 16, alignItems: "flex-start" }}>
        <div className="fin-scroll-x" style={{ flex: "1 1 400px", minWidth: 0 }}>
          <table className="fin-table">
            <thead><tr>
              <th style={izq}>{t("col.departamento")}</th><th style={der}>{t("grupo.activos")}</th>
              <th style={{ textAlign: "center" }}>{t("grupo.terminar")}</th><th style={der}>{t("totalPagar")}</th>
            </tr></thead>
            <tbody>{deptos.map(([k, xs]) => {
              const m = xs.filter(x => marcados.has(x.id));
              const nombre = k || t("sinAsignar");
              return (
                <tr key={k}>
                  <td style={izq}>
                    <button onClick={() => { setDepto(depto === k ? null : k); setQ(""); }} aria-expanded={depto === k} style={{
                      background: "none", border: "none", padding: 0, cursor: "pointer", fontSize: 12, textAlign: "left",
                      color: depto === k ? "var(--brand)" : "var(--text-primary)", fontWeight: depto === k ? 600 : 400,
                    }}>{nombre} ›</button>
                  </td>
                  <td style={der}>{xs.length}</td>
                  <td style={{ textAlign: "center", whiteSpace: "nowrap" }}>
                    <button style={paso} disabled={!m.length} aria-label={t("grupo.menos", { d: nombre })} onClick={() => cantidad(k, xs, m.length - 1)}>−</button>{" "}
                    <input className="fin-input" inputMode="numeric" aria-label={t("grupo.cuantas", { d: nombre })} value={m.length || ""} placeholder="0"
                      onFocus={e => e.target.select()} onChange={e => cantidad(k, xs, Number(e.target.value.replace(/\D/g, "")))}
                      style={{ width: 44, padding: "3px 4px", textAlign: "center" }} />{" "}
                    <button style={paso} disabled={m.length >= xs.length} aria-label={t("grupo.mas", { d: nombre })} onClick={() => cantidad(k, xs, m.length + 1)}>+</button>
                  </td>
                  <td style={der}>{m.length ? crc(suma(m, "total")) : "—"}</td>
                </tr>);
            })}</tbody>
            <tfoot><tr style={{ fontWeight: 600 }}>
              <td style={izq}>{t("total")}</td><td style={der}>{gente.length}</td>
              <td style={{ textAlign: "center" }}>{elegidos.length}</td><td style={der}>{crc(suma(elegidos, "total"))}</td>
            </tr></tfoot>
          </table>
        </div>

        <div style={{ flex: "1.2 1 460px", minWidth: 0 }}>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 10, alignItems: "center", marginBottom: 8 }}>
            <b style={{ fontSize: 13 }}>{abierto ? depto || t("sinAsignar") : p ? t("grupo.todoElHotel") : t("grupo.lasEscogidas")}</b>
            {abierto && <button style={botonSuave} onClick={() => setDepto(null)}>{t("grupo.verEscogidas")}</button>}
            <input className="fin-input" value={q} onChange={e => setQ(e.target.value)} placeholder={t("buscar")} aria-label={t("buscar")}
              style={{ flex: 1, minWidth: 180, padding: "6px 10px", fontSize: 13, textAlign: "left" }} />
          </div>
          <div className="fin-sticky" style={{ maxHeight: "calc(100vh - 220px)" }}>
            <table className="fin-table">
              <thead><tr>
                <th style={izq}>{t("col.nombre")}</th>
                <th style={der}>{t("col.ingreso")}</th><th style={der}>{t("col.antiguedad")}</th><th style={der}>{t("totalPagar")}</th>
              </tr></thead>
              <tbody>
                {vistos.map(g => (
                  <tr key={g.id} style={marcados.has(g.id) ? { fontWeight: 600 } : undefined}>
                    <td style={izq}>
                      <label style={{ display: "inline-flex", gap: 8, alignItems: "center", cursor: "pointer", color: "var(--text-primary)" }}>
                        <input type="checkbox" checked={marcados.has(g.id)} onChange={() => tocar(g.id)} />{g.nombre}
                      </label>
                      <div style={{ ...nota, fontSize: 11, fontWeight: 400, paddingLeft: 22 }}>
                        {[abierto ? null : g.departamento ?? t("sinAsignar"), g.puesto ?? t("avisoCorto.SIN_PUESTO")].filter(Boolean).join(" · ")}
                      </div>
                    </td>
                    <td style={der}>{fecha(g.desde)}</td>
                    <td style={der}>{g.desde ? t("antiguedad", { a: g.anios, m: g.meses, d: g.dias }) : "—"}</td>
                    <td style={der}>
                      <button title={t("verFicha")} onClick={() => abrir(g.id)} style={{ background: "none", border: "none", padding: 0, cursor: "pointer", color: "inherit", font: "inherit" }}>{crc(g.total)}</button>
                    </td>
                  </tr>))}
                {!vistos.length && <tr><td colSpan={4} style={izq}>{p || abierto ? t("nada") : t("grupo.vacio")}</td></tr>}
              </tbody>
            </table>
          </div>
        </div>
      </div>}
    </div>
  );
}

function Dato({ r, v, n }: { r: string; v: string; n: string }) {
  return (
    <div>
      <div style={{ fontSize: 11, color: "var(--text-secondary)" }}>{r}</div>
      <div style={{ fontSize: 19, fontWeight: 600, fontVariantNumeric: "tabular-nums" }}>{v}</div>
      <div style={{ fontSize: 11, color: "var(--text-secondary)", minHeight: 14 }}>{n}</div>
    </div>);
}
