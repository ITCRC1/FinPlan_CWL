"use client";
/** La ficha: lo que no trae Integrity (puesto, antigüedad reconocida, salida) se corrige acá. */
import { useEffect, useState } from "react";
import { useTranslations } from "next-intl";
import { mensaje, MOTIVOS, rh, type Ficha } from "@/lib/rh";
import { boton, botonSuave, crc, entrada, fecha, mesDe, nota } from "./comun";

const CAMPOS = ["puesto", "departamento", "ingreso", "antiguedad_desde", "salida", "motivo_salida", "nota"] as const;
type Campo = (typeof CAMPOS)[number];
type Borrador = Record<Campo, string>;
const borradorDe = (x: Ficha) => Object.fromEntries(CAMPOS.map(c => [c, x[c] ?? ""])) as Borrador;

export function FichaPersona({ id, cerrar, alCambiar }: { id: string; cerrar: () => void; alCambiar: () => void }) {
  const t = useTranslations("rh");
  const [f, setF] = useState<Ficha | null>(null);
  const [e, setE] = useState<Borrador | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const poner = (x: Ficha) => { setF(x); setE(borradorDe(x)); };

  useEffect(() => {
    let vivo = true;
    rh.ficha(id).then(x => { if (vivo) poner(x); }).catch(x => { if (vivo) setMsg(mensaje(x)); });
    return () => { vivo = false; };
  }, [id]);
  useEffect(() => {
    const h = (k: KeyboardEvent) => { if (k.key === "Escape") cerrar(); };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [cerrar]);

  async function guardar() {
    if (!f || !e) return;
    const c = Object.fromEntries(CAMPOS.filter(k => (f[k] ?? "") !== e[k]).map(k => [k, e[k] || null]));
    if (!Object.keys(c).length) { cerrar(); return; }
    try { poner(await rh.cambiarFicha(id, c as Partial<Ficha>)); setMsg(t("guardado")); alCambiar(); }
    catch (x) { setMsg(mensaje(x)); }
  }
  async function corregir(anio: number, mes: number, actual: number | null) {
    const v = window.prompt(t("corregirMes", { m: mesDe(anio, mes) }), actual === null ? "" : String(actual));
    if (v === null) return;
    const n = v.trim() ? Number(v.replace(/[₡,\s]/g, "")) : null;
    if (n !== null && !(n >= 0)) { setMsg(t("montoInvalido")); return; }
    try { poner(await rh.corregirSalario(id, anio, mes, n)); setMsg(t("guardado")); alCambiar(); }
    catch (x) { setMsg(mensaje(x)); }
  }
  const campo = (k: Campo, tipo = "text") => (
    <label style={{ fontSize: 12 }}>{t(`ficha.${k}`)}
      <input type={tipo} className="fin-input" style={entrada} value={e?.[k] ?? ""}
        onChange={x => e && setE({ ...e, [k]: x.target.value })} />
    </label>);

  return (
    <div onClick={cerrar} style={{ position: "fixed", inset: 0, background: "rgba(0,0,0,0.35)", zIndex: 200, display: "flex", justifyContent: "flex-end" }}>
      <div role="dialog" aria-modal="true" aria-label={f?.nombre ?? ""} onClick={x => x.stopPropagation()}
        style={{ width: "min(520px, 100%)", height: "100%", overflowY: "auto", background: "var(--bg-base)", padding: 20, boxSizing: "border-box" }}>
        <div style={{ display: "flex", justifyContent: "space-between", gap: 12 }}>
          <div>
            <div style={{ fontSize: 17, fontWeight: 600 }}>{f?.nombre ?? t("cargando")}</div>
            {f && <div style={nota}>{t("codigo")} {f.codigo} · {f.cedula ?? "—"} · {f.activo ? t("activo") : t("salio", { f: fecha(f.salida) })}</div>}
          </div>
          <button style={{ ...botonSuave, alignSelf: "start" }} onClick={cerrar}>{t("cerrar")}</button>
        </div>
        {f && e && <>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10, marginTop: 14 }}>
            {campo("puesto")}{campo("departamento")}{campo("ingreso", "date")}{campo("antiguedad_desde", "date")}{campo("salida", "date")}
            <label style={{ fontSize: 12 }}>{t("ficha.motivo_salida")}
              <select className="fin-input" style={entrada} value={e.motivo_salida} onChange={x => setE({ ...e, motivo_salida: x.target.value })}>
                <option value="">—</option>
                {MOTIVOS.map(m => <option key={m} value={m}>{t(`motivo.${m}`)}</option>)}
              </select>
            </label>
            <div style={{ gridColumn: "1 / -1" }}>{campo("nota")}</div>
          </div>
          <p style={nota}>{t("antiguedadNota")}</p>
          <button style={boton} onClick={guardar}>{t("guardar")}</button> <span style={nota}>{msg}</span>
          <div style={{ ...nota, marginTop: 14 }}>
            {t("col.salario_base")} <b>{crc(f.salario_base)}</b> · {t("cuenta")} {f.cuenta_bancaria ?? "—"} · {t("nacimiento")} {fecha(f.nacimiento)}
            <br />{f.direccion}
          </div>
          <table className="fin-table" style={{ width: "100%", marginTop: 14 }}>
            <thead><tr>
              <th style={{ textAlign: "left" }}>{t("mes")}</th><th style={{ textAlign: "right" }}>{t("fuente.C")}</th>
              <th style={{ textAlign: "right" }}>{t("fuente.D")}</th><th />
            </tr></thead>
            <tbody>{[...f.salarios].reverse().map(s => (
              <tr key={`${s.anio}-${s.mes}`}>
                <td style={{ textAlign: "left" }}>{mesDe(s.anio, s.mes)}</td>
                <td style={{ textAlign: "right" }}>{crc(s.contractual)}</td>
                <td style={{ textAlign: "right", fontWeight: 600 }}>{crc(s.devengado)}</td>
                <td style={{ textAlign: "right" }}>
                  <button style={botonSuave} onClick={() => corregir(s.anio, s.mes, s.devengado)}>{t("corregir")}</button>
                </td>
              </tr>))}
            </tbody>
          </table>
        </>}
        {!f && msg && <p style={{ color: "var(--negative)" }}>{msg}</p>}
      </div>
    </div>
  );
}
