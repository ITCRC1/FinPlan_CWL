"use client";
/**
 * Revisión del mes: se elige el mes, se suben los reportes y se corre.
 *
 * Owner, 2026-12-16: *«yo subo a Pre-Cierre y Audit los reportes, y se aprieta
 * botón y corre el reporte, para que viva en FinPlan»* · *«que pregunte qué
 * mes»* · *«presentarlo como una hoja resumen»* · *«debe ser todo bien
 * ordenado»*.
 *
 * El orden de la pantalla es el del trabajo: mes → reportes → correr → resumen,
 * hallazgos y detalle. Los reportes se suben acá mismo, por las rutas de
 * siempre: lo que se sube desde esta pantalla queda también en Pre-Cierre,
 * Auditoría del mayor, Pacing y Deposit Ledger. El Trial Balance y el reporte de
 * ajustes con usuario son sólo de acá.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  auditarMayor, bajarRevisionExcel, correrRevision, pacingUpload, pasarAlForecast, revisionEstado, revisionOpciones,
  subirAjustesOpera, subirDepositLedger, subirPrecierre, subirTrialBalance,
  type MonedaArchivo, type PaseHecho, type RevisionEstado, type RevisionMes, type RevisionReporte,
} from "@/lib/api";
import { Hoja } from "./Hoja";
import { BarraPase, type Destino, type Pasar } from "./Pase";

const MESES = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto",
  "Setiembre", "Octubre", "Noviembre", "Diciembre"];

type Subida = "mayor" | "precierre" | "pacing" | "saldos" | "ajustes";
const ACEPTA: Record<Subida, string> = {
  mayor: ".xlsx,.xlsm,.xls", precierre: ".xlsx,.xlsm,.xls", pacing: ".xml", saldos: ".pdf,.xml", ajustes: ".xml,.xlsx,.csv,.txt",
};
/** Qué es cada reporte, qué aporta y cómo se sube. */
const REPORTE: Record<string, { nombre: string; para: string; subir?: Subida }> = {
  mayor: { nombre: "Audit Report del mes", para: "proveedores, facturas, puestos y asientos", subir: "mayor" },
  precierre: { nombre: "Pre-Cierre del mes", para: "las cifras del P&L y el tipo de cambio", subir: "precierre" },
  precierre_anterior: { nombre: "Pre-Cierre del mes pasado", para: "la columna del mes pasado" },
  mayor_anteriores: { nombre: "Audit Report de los 3 meses anteriores", para: "saber qué facturas son rutinarias" },
  reservas: { nombre: "Reservations Entered On", para: "noches, segmento, grupos y cortesías", subir: "pacing" },
  history_rooms: { nombre: "History & Forecast, Rooms Only", para: "cruzar las noches y habitaciones con Opera", subir: "pacing" },
  history_total: { nombre: "History & Forecast, Total Revenue", para: "cruzar el ingreso total con Opera", subir: "pacing" },
  saldos: { nombre: "Trial Balance del último día de este mes y del anterior", para: "cerrar depósitos, huéspedes y cuentas por cobrar contra Opera. En PDF, y se puede sacar hoy con fecha de esos días", subir: "saldos" },
  ajustes: { nombre: "Ajustes de Opera con usuario", para: "saber quién hizo cada ajuste y reverso. En XML o Excel, del 1 al último día del mes, con fecha, código, monto y usuario", subir: "ajustes" },
};
const ESTADO: Record<RevisionReporte["estado"], { t: string; c: string }> = {
  ok: { t: "Listo", c: "var(--positive)" },
  parcial: { t: "Incompleto", c: "var(--warning)" },
  falta: { t: "Falta", c: "var(--negative)" },
};

const card: React.CSSProperties = {
  background: "var(--bg-surface)", border: "1px solid var(--border-medium)", borderRadius: 8, padding: 16,
};
const control: React.CSSProperties = {
  padding: "6px 10px", fontSize: 13, borderRadius: 5, border: "1px solid var(--border-medium)",
  background: "var(--bg-input)", color: "var(--text-primary)",
};
const rotulo: React.CSSProperties = { display: "grid", gap: 4, fontSize: 12, color: "var(--text-secondary)" };
const usd = (v: number) =>
  `${v < 0 ? "-" : ""}$${Math.abs(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

/** El `detail` del servidor, sin el «API 409: {json}» alrededor. */
function mensaje(e: unknown): string {
  const d = (e as { detail?: unknown })?.detail;
  if (typeof d === "string") return d;
  // `fetch` tira TypeError cuando no llegó a hablar con el servidor.
  if (e instanceof TypeError) return "No hubo conexión con el servidor. Intentá de nuevo.";
  return e instanceof Error ? e.message : String(e);
}

function Pestanas<T extends string>({ valor, opciones, alElegir, chica }: {
  valor: T; opciones: { k: T; t: string }[]; alElegir: (k: T) => void; chica?: boolean;
}) {
  return (
    <div role="tablist" style={{ display: "flex", gap: chica ? 4 : 2, flexWrap: "wrap",
      borderBottom: chica ? undefined : "1px solid var(--border-medium)" }}>
      {opciones.map(o => {
        const activa = o.k === valor;
        return (
          <button key={o.k} role="tab" aria-selected={activa} onClick={() => alElegir(o.k)} style={chica ? {
            ...control, fontSize: 12, padding: "4px 10px", cursor: "pointer",
            borderColor: activa ? "var(--brand)" : "var(--border-medium)",
            color: activa ? "var(--brand)" : "var(--text-primary)", fontWeight: activa ? 600 : 400,
          } : {
            padding: "8px 14px", fontSize: 13, cursor: "pointer", background: "none", border: 0,
            borderBottom: `2px solid ${activa ? "var(--brand)" : "transparent"}`,
            color: activa ? "var(--text-primary)" : "var(--text-secondary)", fontWeight: activa ? 600 : 400,
          }}>{o.t}</button>
        );
      })}
    </div>
  );
}

export default function RevisionDelMes() {
  const hoy = new Date();
  const [anio, setAnio] = useState(hoy.getFullYear());
  const [mes, setMes] = useState(0);              // 0 = todavía no eligió
  const [conDatos, setConDatos] = useState<Set<string>>(new Set());
  const [estado, setEstado] = useState<RevisionEstado | null>(null);
  const [budget, setBudget] = useState("");
  const [forecast, setForecast] = useState("");
  const [umbralUsd, setUmbralUsd] = useState("500");
  const [umbralPct, setUmbralPct] = useState("10");
  const [tc, setTc] = useState("");
  const [moneda, setMoneda] = useState<MonedaArchivo | "">("");   // la del archivo del Pre-Cierre
  const [ocupado, setOcupado] = useState("");
  const [err, setErr] = useState("");
  const [aviso, setAviso] = useState("");
  const [data, setData] = useState<RevisionMes | null>(null);
  const [grupo, setGrupo] = useState("");
  const [clave, setClave] = useState("");
  const [destino, setDestino] = useState<Destino | null>(null);
  const [pases, setPases] = useState<PaseHecho[]>([]);
  const pasar: Pasar = useCallback(async (p, monto) => {
    if (!destino) throw new Error("Elegí arriba a qué Forecast y mes pasar.");
    const fmt = monto.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    if (!window.confirm(`¿Pasar ${fmt} de ${p.c} ${p.nom} (${p.d}) a ${destino.version}, ${MESES[destino.mes - 1]}?`)) return null;
    try {
      const r = await pasarAlForecast({ scenario_id: destino.id, mes: destino.mes, depto: p.d, cuenta: p.c, monto, nombre: p.nom });
      setPases(x => [r, ...x]);
      return r;
    } catch (e) {
      throw new Error(mensaje(e));
    }
  }, [destino]);

  const cargarOpciones = useCallback(async () => {
    const o = await revisionOpciones();
    setConDatos(new Set(o.meses.map(m => `${m.anio}-${m.mes}`)));
  }, []);
  useEffect(() => { cargarOpciones().catch(e => setErr(mensaje(e))); }, [cargarOpciones]);

  const cargarEstado = useCallback(async (a: number, m: number) => {
    const e = await revisionEstado(a, m);
    setEstado(e);
    // La versión elegida se respeta si sigue existiendo; si no, la de siempre.
    const elegir = (lista: RevisionEstado["budget"]) => (previo: string) =>
      lista.some(v => v.id === previo) ? previo : lista.find(v => v.por_defecto)?.id ?? "";
    setBudget(elegir(e.budget));
    setForecast(elegir(e.forecast));
  }, []);

  const elegirMes = (a: number, m: number) => {
    setAnio(a); setMes(m); setData(null); setEstado(null); setErr(""); setAviso("");
    if (m) cargarEstado(a, m).catch(e => setErr(mensaje(e)));
  };

  const filtros = () => ({
    budget: budget || undefined, forecast: forecast || undefined,
    umbral_usd: Number(umbralUsd) || 0, umbral_pct: (Number(umbralPct) || 0) / 100,
  });

  const correr = async () => {
    setOcupado("correr"); setErr("");
    try {
      const r = await correrRevision(anio, mes, filtros());
      setData(r); setGrupo(g => (r.hojas.some(h => h.grupo === g) ? g : r.hojas[0].grupo));
      setClave(c => (r.hojas.some(h => h.clave === c) ? c : r.hojas[0].clave));
    } catch (e) { setErr(mensaje(e)); }
    finally { setOcupado(""); }
  };

  const excel = async () => {
    setOcupado("excel"); setErr("");
    try { await bajarRevisionExcel(anio, mes, filtros()); }
    catch (e) { setErr(mensaje(e)); }
    finally { setOcupado(""); }
  };

  const subir = async (que: string, files: FileList | null) => {
    const lista = Array.from(files ?? []);
    if (!lista.length) return;
    setOcupado(que); setErr(""); setAviso("");
    try {
      if (que === "mayor") {
        for (const f of lista) {
          const r = await auditarMayor(f) as unknown as { guardado?: { guardado: boolean; anio?: number; mes?: number; movimientos?: number } };
          const g = r.guardado;
          // El mes sale del ARCHIVO, no del selector. Si no coincide se dice: se
          // guardó bien, pero no en el mes que se está mirando.
          if (g && !g.guardado) setErr(`${f.name}: no se reconoció de qué mes es y no se guardó.`);
          else if (g?.mes) setAviso(`${f.name} quedó guardado como ${MESES[g.mes - 1]} ${g.anio}` +
            (g.mes !== mes || g.anio !== anio ? `, no como ${MESES[mes - 1]} ${anio}.` : "."));
        }
      } else if (que === "precierre") {
        if (!moneda) return;
        const r = await subirPrecierre(lista[0], { tc, mes, anio, moneda });
        setAviso(`Pre-Cierre guardado: ${r.filas.toLocaleString("en-US")} filas.` +
          (r.espejo && !r.espejo.escrito ? " No se pudo escribir el espejo: revisalo en Pre-Cierre." : ""));
      } else if (que === "pacing") {
        const r = await pacingUpload(lista);
        setAviso(`Guardado: ${r.archivos.map(a => a.nombre).join(", ")}.`);
      } else if (que === "ajustes") {
        const r = await subirAjustesOpera(lista[0], anio, mes);
        setAviso(`Ajustes guardados: ${r.filas} líneas de ${r.usuarios} usuarios.` +
          (r.fuera_del_mes ? ` Se dejaron fuera ${r.fuera_del_mes} de otro mes.` : ""));
      } else {
        const dichos: string[] = [];
        for (const f of lista) {
          dichos.push(/\.xml$/i.test(f.name)
            ? `Deposit Ledger con corte ${(await subirDepositLedger(f)).as_of}`
            : `Trial Balance del ${(await subirTrialBalance(f)).fecha}`);
          // Adentro del ciclo: si el segundo falla, se sigue viendo que el primero entró.
          setAviso(`Guardado: ${dichos.join(", ")}.`);
        }
      }
      setData(null);
      await Promise.all([cargarEstado(anio, mes), cargarOpciones()]);
    } catch (e) { setErr(mensaje(e)); }
    finally { setOcupado(""); }
  };

  const grupos = useMemo(() => Array.from(new Set((data?.hojas ?? []).map(h => h.grupo))), [data]);
  const hojas = (data?.hojas ?? []).filter(h => h.grupo === grupo);
  const hoja = hojas.find(h => h.clave === clave) ?? hojas[0];
  const irA = (k: string) => {
    const h = data?.hojas.find(x => x.clave === k);
    if (h) { setGrupo(h.grupo); setClave(h.clave); }
  };
  const anios = Array.from(new Set([hoy.getFullYear() - 1, hoy.getFullYear(), hoy.getFullYear() + 1,
    ...Array.from(conDatos).map(k => Number(k.split("-")[0]))])).sort();

  const botonSubir = (que: Subida) => {
    const bloqueado = ocupado !== "" || (que === "precierre" && !(Number(tc) > 0 && moneda));
    return (
      <label style={{ ...control, fontSize: 12, padding: "4px 10px", whiteSpace: "nowrap",
        cursor: bloqueado ? "not-allowed" : "pointer", opacity: bloqueado ? 0.55 : 1 }}>
        {ocupado === que ? "Subiendo…" : "Subir"}
        <input type="file" disabled={bloqueado} multiple={que === "pacing" || que === "mayor" || que === "saldos"}
               accept={ACEPTA[que]}
               style={{ position: "absolute", width: 1, height: 1, opacity: 0 }}
               onChange={e => { const f = e.target.files; void subir(que, f).finally(() => { e.target.value = ""; }); }} />
      </label>
    );
  };

  return (
    <div style={{ display: "grid", gap: 16, gridTemplateColumns: "minmax(0, 1fr)" }}>
      <div style={card}>
        <h1 style={{ fontWeight: 600, fontSize: 17, margin: 0 }}>Revisión del mes</h1>
        <p style={{ fontSize: 12, color: "var(--text-secondary)", margin: "4px 0 14px" }}>
          Compara el mes contra el mes pasado, el Budget y el Forecast, cuenta por cuenta, y lista lo que hay que revisar.
          No cambia ninguna cifra de FinPlan.
        </p>
        <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 8 }}>¿Qué mes querés revisar?</div>
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
          <select value={anio} aria-label="Año" style={control} disabled={ocupado !== ""}
                  onChange={e => elegirMes(Number(e.target.value), mes)}>
            {anios.map(a => <option key={a} value={a}>{a}</option>)}
          </select>
          {MESES.map((m, i) => {
            const activo = mes === i + 1, hay = conDatos.has(`${anio}-${i + 1}`);
            return (
              <button key={m} aria-pressed={activo} disabled={ocupado !== ""} onClick={() => elegirMes(anio, i + 1)}
                      title={hay ? "Tiene reportes subidos" : "Sin reportes subidos"}
                      style={{ ...control, cursor: "pointer", fontWeight: activo ? 600 : 400,
                               background: activo ? "var(--brand)" : "var(--bg-input)",
                               color: activo ? "#fff" : hay ? "var(--text-primary)" : "var(--text-disabled)",
                               borderColor: activo ? "var(--brand)" : "var(--border-medium)" }}>{m}</button>
            );
          })}
        </div>
      </div>

      {err && <div role="alert" style={{ ...card, padding: "10px 14px", fontSize: 13, color: "var(--negative)", borderColor: "var(--negative)" }}>{err}</div>}
      {aviso && <div role="status" style={{ ...card, padding: "10px 14px", fontSize: 13 }}>{aviso}</div>}

      {estado && (
        <div style={card}>
          <div style={{ fontWeight: 600, fontSize: 14, marginBottom: 8 }}>Reportes de {MESES[mes - 1].toLowerCase()} {anio}</div>
          <div className="fin-scroll-x">
            <table style={{ borderCollapse: "collapse", width: "100%", fontSize: 12 }}>
              <tbody>
                {estado.reportes.map(r => {
                  const q = REPORTE[r.clave], e = ESTADO[r.estado];
                  return (
                    <tr key={r.clave} style={{ borderTop: "1px solid var(--border-subtle)" }}>
                      <td style={{ padding: "7px 8px", color: e.c, fontWeight: 600, width: 90 }}>{e.t}</td>
                      <td style={{ padding: "7px 8px" }}>
                        <span style={{ fontWeight: 500 }}>{q?.nombre ?? r.clave}</span>
                        {r.obligatorio && <span style={{ color: "var(--text-secondary)" }}> (necesario)</span>}
                        <div style={{ color: "var(--text-secondary)" }}>Sirve para {q?.para}</div>
                      </td>
                      <td style={{ padding: "7px 8px", color: "var(--text-secondary)" }}>
                        {r.detalle}
                        {r.archivo && <div style={{ wordBreak: "break-word" }}>{r.archivo}
                          {r.subido_en && ` · ${new Date(r.subido_en).toLocaleDateString("es-CR")}`}</div>}
                      </td>
                      <td style={{ padding: "7px 8px", textAlign: "right", whiteSpace: "nowrap" }}>
                        {q?.subir === "precierre" && (
                          <select value={moneda} onChange={x => setMoneda(x.target.value as MonedaArchivo | "")}
                                  aria-label="Moneda del archivo del Pre-Cierre"
                                  style={{ ...control, fontSize: 12, padding: "4px 8px", marginRight: 6 }}>
                            <option value="" disabled>Moneda del archivo</option>
                            <option value="CRC">Colones</option>
                            <option value="USD">Dólares (USD)</option>
                          </select>
                        )}
                        {q?.subir === "precierre" && (
                          <input value={tc} onChange={x => setTc(x.target.value.replace(",", "."))} inputMode="decimal"
                                 placeholder="TC del mes" aria-label="Tipo de cambio del mes para el Pre-Cierre"
                                 style={{ ...control, fontSize: 12, padding: "4px 8px", width: 96, marginRight: 6 }} />
                        )}
                        {q?.subir && botonSubir(q.subir)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div style={{ display: "flex", gap: 14, flexWrap: "wrap", alignItems: "flex-end", marginTop: 14 }}>
            {([["Budget", budget, setBudget, estado.budget], ["Forecast", forecast, setForecast, estado.forecast]] as const)
              .map(([t, v, set, lista]) => (
                <label key={t} style={rotulo}>{t}
                  <select value={v} onChange={e => set(e.target.value)} style={{ ...control, minWidth: 190 }} disabled={!lista.length}>
                    {!lista.length && <option value="">No hay</option>}
                    {lista.map(x => <option key={x.id} value={x.id}>{x.version}{x.current ? " ★" : ""}</option>)}
                  </select>
                </label>
              ))}
            <label style={rotulo}>Avisar desde (USD)
              <input value={umbralUsd} onChange={e => setUmbralUsd(e.target.value)} inputMode="numeric" style={{ ...control, width: 100 }} />
            </label>
            <label style={rotulo}>y desde un exceso de (%)
              <input value={umbralPct} onChange={e => setUmbralPct(e.target.value)} inputMode="decimal" style={{ ...control, width: 100 }} />
            </label>
            <button onClick={correr} disabled={!estado.puede_correr || ocupado !== ""}
                    style={{ padding: "8px 20px", fontSize: 14, fontWeight: 600, borderRadius: 6, border: 0, color: "#fff",
                             background: "var(--brand)", cursor: estado.puede_correr ? "pointer" : "not-allowed",
                             opacity: !estado.puede_correr || ocupado !== "" ? 0.55 : 1 }}>
              {ocupado === "correr" ? "Corriendo…" : "Correr reporte"}
            </button>
            {!estado.puede_correr && (
              <span style={{ fontSize: 12, color: "var(--text-secondary)" }}>Subí el Audit Report del mes para poder correrlo.</span>
            )}
          </div>
        </div>
      )}

      {data && hoja && (
        <>
          <div style={{ display: "grid", gap: 10, gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))" }}>
            {data.tarjetas.map(t => {
              const ver = (v: number | null) => v === null ? "–" : t.f === "pct" ? `${(v * 100).toFixed(1)}%` : usd(v);
              const dif = (t.a ?? 0) - (t.b ?? 0), malo = t.gasto ? dif > 0 : dif < 0;
              const nula = t.a === null || t.b === null || Math.abs(dif) < (t.f === "pct" ? 0.0005 : 1);
              return (
                <div key={t.t} style={{ ...card, padding: "12px 14px" }}>
                  <div style={{ fontSize: 12, color: "var(--text-secondary)" }}>{t.t}</div>
                  <div style={{ fontSize: 20, fontWeight: 600, fontFamily: "var(--font-mono, monospace)" }}>{ver(t.a)}</div>
                  <div style={{ fontSize: 12, color: nula ? "var(--text-secondary)" : malo ? "var(--negative)" : "var(--positive)" }}>
                    {t.a === null ? "Sin dato del mes" : t.b === null ? "Sin Budget" : `${dif >= 0 ? "+" : ""}${t.f === "pct" ? `${(dif * 100).toFixed(1)} puntos` : usd(dif)} contra Budget`}
                  </div>
                  <div style={{ fontSize: 12, color: "var(--text-secondary)" }}>Budget {ver(t.b)}</div>
                  <div style={{ fontSize: 12, color: "var(--text-secondary)" }}>Forecast {ver(t.fc)}</div>
                </div>
              );
            })}
            {[{ k: "hallazgos", t: "Hallazgos", v: data.hallazgos.total, s: `${data.hallazgos.alta} de prioridad alta`, malo: data.hallazgos.alta > 0 },
              { k: "controles", t: "Controles", v: data.controles.total - data.controles.ver, s: data.controles.ver ? `${data.controles.ver} por explicar` : "Todo calza", malo: data.controles.ver > 0 }]
              .map(x => (
                <button key={x.k} onClick={() => irA(x.k)} style={{ ...card, padding: "12px 14px", textAlign: "left", cursor: "pointer", color: "var(--text-primary)" }}>
                  <div style={{ fontSize: 12, color: "var(--text-secondary)" }}>{x.t}</div>
                  <div style={{ fontSize: 20, fontWeight: 600, fontFamily: "var(--font-mono, monospace)" }}>
                    {x.v}{x.k === "controles" && <span style={{ fontSize: 13, color: "var(--text-secondary)" }}> de {data.controles.total} calzan</span>}
                  </div>
                  <div style={{ fontSize: 12, color: x.malo ? "var(--negative)" : "var(--positive)" }}>{x.s}</div>
                </button>
              ))}
          </div>

          {data.avisos.length > 0 && (
            <div style={{ ...card, padding: "10px 14px", fontSize: 12 }}>
              <b>Antes de leer las cifras</b>
              <ul style={{ margin: "4px 0 0", paddingLeft: 18, listStyle: "disc" }}>{data.avisos.map(a => <li key={a}>{a}</li>)}</ul>
            </div>
          )}

          <div style={card}>
            <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap", alignItems: "center", marginBottom: 10 }}>
              <Pestanas valor={grupo} opciones={grupos.map(g => ({ k: g, t: g }))}
                        alElegir={g => { setGrupo(g); setClave(data.hojas.find(h => h.grupo === g)?.clave ?? ""); }} />
              <button onClick={excel} disabled={ocupado !== ""}
                      style={{ padding: "7px 14px", fontSize: 12, borderRadius: 6, border: 0, color: "#fff",
                               background: "var(--accent-excel)", cursor: "pointer", opacity: ocupado ? 0.55 : 1 }}>
                {ocupado === "excel" ? "Generando…" : "Bajar Excel"}
              </button>
            </div>
            <div style={{ marginBottom: 12 }}>
              <Pestanas chica valor={hoja.clave} opciones={hojas.map(h => ({ k: h.clave, t: h.titulo }))} alElegir={setClave} />
            </div>
            {hoja.clave === "pl-vs-forecast" && (
              <BarraPase anio={data.anio} mes={data.mes} destino={destino} alElegir={setDestino} pases={pases} />
            )}
            <Hoja key={`${data.anio}-${data.mes}-${hoja.clave}`} hoja={hoja}
                  pasar={hoja.clave === "pl-vs-forecast" ? pasar : undefined} />
          </div>
        </>
      )}
    </div>
  );
}
