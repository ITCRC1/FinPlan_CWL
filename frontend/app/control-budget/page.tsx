"use client";
// Control del Budget por departamento — la configuración (solo admin).
//
// Owner, 2026-12-11: los gerentes llevan el ritmo al Budget desde la app de
// Operaciones (pestaña 10), que le pide los números a FinPlan. Acá se decide
// contra qué Budget se controla cada año, quién responde por cada unidad
// (encargado) o cuenta (vigilante), y se miran o mandan los avisos.
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";

type Resp = { email: string; nombre: string; dept_code: string; account_code: string; rol: string };
type Config = {
  config: Record<string, string>;
  presupuestos: { id: string; anio: number; version: string }[];
  usuarios: { id: string; nombre: string; email: string; rol: string }[];
  departamentos: [string, string][];
  responsables: Resp[];
  correo: { configurado: boolean; motivo: string; remitente: string };
};
type Correo = { para: string; asunto: string; cuerpo: string; avisos: number; enviado: boolean; motivo: string };
type Avisos = {
  avisos_nuevos: number; ya_enviados: number; correo_configurado: boolean; motivo_correo: string;
  sin_responsable: string[]; correos: Correo[];
};

const caja: React.CSSProperties = { border: "1px solid var(--border-medium)", borderRadius: 8, padding: 16, marginBottom: 18, background: "var(--bg-surface)" };
const btn: React.CSSProperties = { padding: "6px 12px", borderRadius: 6, cursor: "pointer", border: "1px solid var(--border-medium)", background: "var(--bg-elevated)", color: "var(--text-primary)", fontSize: 12, fontWeight: 600 };

export default function ControlBudgetConfigPage() {
  const anioDefault = new Date().getMonth() === 11 ? new Date().getFullYear() + 1 : new Date().getFullYear();
  const [cfg, setCfg] = useState<Config | null>(null);
  const [anio, setAnio] = useState(anioDefault);
  const [resp, setResp] = useState<Resp[]>([]);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [avisos, setAvisos] = useState<Avisos | null>(null);
  const [trabajando, setTrabajando] = useState(false);

  const cargar = useCallback(async () => {
    try {
      const c = await api.get<Config>("/control-budget-config/");
      setCfg(c); setResp(c.responsables);
    } catch (e) { setErr(e instanceof Error ? e.message : "Error"); }
  }, []);
  useEffect(() => { cargar(); }, [cargar]);

  const guardarConfig = async (cambios: Record<string, unknown>) => {
    setErr(""); setMsg("");
    try { const c = await api.put<Config>("/control-budget-config/", cambios); setCfg(c); setMsg("Guardado."); }
    catch (e) { setErr(e instanceof Error ? e.message : "Error"); }
  };
  const guardarResp = async () => {
    setErr(""); setMsg("");
    try {
      const c = await api.put<Config>("/control-budget-config/responsables/", resp.filter((r) => r.email && r.dept_code));
      setCfg(c); setResp(c.responsables); setMsg("Responsables guardados.");
    } catch (e) { setErr(e instanceof Error ? e.message : "Error"); }
  };
  const correrAvisos = async (enviar: boolean) => {
    if (enviar && !confirm("¿Mandar ahora los avisos por correo a los responsables?")) return;
    setErr(""); setTrabajando(true);
    try { setAvisos(await api.post<Avisos>(`/control-budget/${anio}/avisos/?enviar=${enviar}`, {})); }
    catch (e) { setErr(e instanceof Error ? e.message : "Error"); }
    finally { setTrabajando(false); }
  };

  if (!cfg) return <div style={{ padding: 28 }}>{err || "Cargando…"}</div>;
  const elegido = cfg.config[`presupuesto_${anio}`] || "";
  const budgetsAnio = cfg.presupuestos.filter((p) => p.anio === anio);
  const nombreDept = Object.fromEntries(cfg.departamentos);
  const set = (i: number, k: keyof Resp, v: string) => setResp(resp.map((r, j) => (j === i ? { ...r, [k]: v } : r)));

  return (
    <div className="pag" style={{ padding: "24px 28px 64px", maxWidth: 1100 }}>
      <h1 style={{ fontSize: 22, fontWeight: 700 }}>Control del Budget por departamento</h1>
      <p style={{ fontSize: 12, color: "var(--text-secondary)", marginBottom: 18 }}>
        Los gerentes lo ven en la app de Operaciones, pestaña 10. Acá se elige el Budget, se nombra quién responde por cada
        unidad o cuenta, y se revisan los avisos. Los avisos salen solos cada vez que se sube el Pre-Cierre (viernes).
      </p>
      {err && <div style={{ color: "var(--negative, #C0392B)", fontSize: 13, marginBottom: 10 }}>{err}</div>}
      {msg && <div style={{ color: "var(--positive, #1E8449)", fontSize: 13, marginBottom: 10 }}>{msg}</div>}

      <div style={caja}>
        <h2 style={{ fontSize: 15, fontWeight: 700, marginBottom: 10 }}>1 · Contra qué Budget se controla</h2>
        <div style={{ display: "flex", gap: 12, alignItems: "flex-end", flexWrap: "wrap", fontSize: 12 }}>
          <label>Año<br />
            <select className="fin-input" value={anio} onChange={(e) => setAnio(Number(e.target.value))}>
              {[anioDefault - 1, anioDefault, anioDefault + 1].map((a) => <option key={a}>{a}</option>)}
            </select></label>
          <label>Budget<br />
            <select className="fin-input" value={elegido} onChange={(e) => guardarConfig({ anio, presupuesto_id: e.target.value })}>
              <option value="">(el más reciente del año)</option>
              {budgetsAnio.map((b) => <option key={b.id} value={b.id}>Budget {b.anio} · {b.version}</option>)}
            </select></label>
          <label>Amarillo desde (% de lo permitido)<br />
            <input className="fin-input" type="number" min={50} max={100} style={{ width: 90 }}
              defaultValue={Math.round(Number(cfg.config.umbral_amarillo || 0.9) * 100)}
              onBlur={(e) => guardarConfig({ umbral_amarillo: Number(e.target.value) / 100 })} /></label>
          <label>Copia de todos los avisos a<br />
            <input className="fin-input" style={{ width: 280 }} placeholder="correo1, correo2"
              defaultValue={cfg.config.copia_a || ""} onBlur={(e) => guardarConfig({ copia_a: e.target.value })} /></label>
          <label style={{ display: "flex", gap: 6, alignItems: "center" }}>
            <input type="checkbox" checked={(cfg.config.avisos_automaticos ?? "1") === "1"}
              onChange={(e) => guardarConfig({ avisos_automaticos: e.target.checked })} />
            Mandar avisos al subir el Pre-Cierre</label>
        </div>
      </div>

      <div style={caja}>
        <h2 style={{ fontSize: 15, fontWeight: 700, marginBottom: 4 }}>2 · Responsables</h2>
        <p style={{ fontSize: 12, color: "var(--text-secondary)", marginBottom: 10 }}>
          Encargado = responde por la unidad entera y recibe todo. Vigilante = responde por una cuenta (ej. 7065) de esa unidad y recibe
          sus alertas y el plan del mes. Por correo: no necesitan usuario en FinPlan.
        </p>
        <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 12 }}>
          <thead><tr style={{ color: "var(--text-secondary)", textAlign: "left" }}>
            <th>Unidad</th><th>Rol</th><th>Cuenta (vigilante)</th><th>Nombre</th><th>Correo</th><th /></tr></thead>
          <tbody>
            {resp.map((r, i) => (
              <tr key={i}>
                <td><select className="fin-input" value={r.dept_code} onChange={(e) => set(i, "dept_code", e.target.value)}>
                  <option value="">—</option>
                  {cfg.departamentos.map(([c, n]) => <option key={c} value={c}>{c} · {n}</option>)}
                </select></td>
                <td><select className="fin-input" value={r.rol} onChange={(e) => set(i, "rol", e.target.value)}>
                  <option value="encargado">Encargado</option><option value="vigilante">Vigilante</option></select></td>
                <td><input className="fin-input" style={{ width: 90 }} disabled={r.rol !== "vigilante"} value={r.account_code}
                  onChange={(e) => set(i, "account_code", e.target.value)} placeholder="7065" /></td>
                <td><input className="fin-input" value={r.nombre} onChange={(e) => set(i, "nombre", e.target.value)} /></td>
                <td><input className="fin-input" style={{ width: 240 }} value={r.email} list="usuarios-finplan"
                  onChange={(e) => set(i, "email", e.target.value)} /></td>
                <td><button style={btn} onClick={() => setResp(resp.filter((_, j) => j !== i))}>Quitar</button></td>
              </tr>
            ))}
          </tbody>
        </table>
        <datalist id="usuarios-finplan">{cfg.usuarios.map((u) => <option key={u.id} value={u.email}>{u.nombre}</option>)}</datalist>
        <div style={{ display: "flex", gap: 8, marginTop: 10 }}>
          <button style={btn} onClick={() => setResp([...resp, { email: "", nombre: "", dept_code: "", account_code: "", rol: "encargado" }])}>+ Agregar</button>
          <button style={{ ...btn, background: "var(--brand, #2962FF)", color: "#fff", border: "none" }} onClick={guardarResp}>Guardar responsables</button>
        </div>
        {resp.length > 0 && (
          <p style={{ fontSize: 11, color: "var(--text-secondary)", marginTop: 8 }}>
            Sin encargado: {cfg.departamentos.filter(([c]) => !resp.some((r) => r.dept_code === c && r.rol === "encargado")).map(([c, n]) => n).join(", ") || "ninguna"}.
          </p>
        )}
      </div>

      <div style={caja}>
        <h2 style={{ fontSize: 15, fontWeight: 700, marginBottom: 4 }}>3 · Avisos {anio}</h2>
        <p style={{ fontSize: 12, color: cfg.correo.configurado ? "var(--text-secondary)" : "var(--accent-amber, #856404)", marginBottom: 10 }}>
          {cfg.correo.configurado ? `Correo listo (sale de ${cfg.correo.remitente}).` : `El correo no está configurado: ${cfg.correo.motivo}. Los avisos se pueden ver pero no salen.`}
          {" "}Cada aviso se manda una sola vez.
        </p>
        <div style={{ display: "flex", gap: 8, marginBottom: 10 }}>
          <button style={btn} disabled={trabajando} onClick={() => correrAvisos(false)}>{trabajando ? "Calculando…" : "Ver los avisos que tocan hoy"}</button>
          <button style={btn} disabled={trabajando || !cfg.correo.configurado} onClick={() => correrAvisos(true)}>Mandarlos ahora</button>
        </div>
        {avisos && (
          <div style={{ fontSize: 12 }}>
            <p>{avisos.avisos_nuevos} avisos nuevos · {avisos.ya_enviados} ya enviados antes.
              {avisos.sin_responsable.length > 0 && ` Sin responsable (no salen a nadie): ${avisos.sin_responsable.join(", ")}.`}</p>
            {avisos.correos.map((c) => (
              <details key={c.para} style={{ marginTop: 6 }}>
                <summary style={{ cursor: "pointer" }}>
                  {c.para} — {c.asunto} {c.enviado ? "✓ enviado" : `(${c.motivo})`}
                </summary>
                <pre style={{ whiteSpace: "pre-wrap", fontSize: 11, background: "var(--bg-elevated)", padding: 10, borderRadius: 6 }}>{c.cuerpo}</pre>
              </details>
            ))}
          </div>
        )}
      </div>
      <p style={{ fontSize: 11, color: "var(--text-secondary)" }}>
        Unidades: {cfg.departamentos.map(([c, n]) => `${c} ${n}`).join(" · ")}. {nombreDept["0120"] ? "Cocina y Restaurante comparten el gasto de A&B y se miden por food cost % y beverage cost %." : ""}
      </p>
    </div>
  );
}
