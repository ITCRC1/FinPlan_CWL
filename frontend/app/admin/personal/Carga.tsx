"use client";
/** Subir el mes: primero se ve qué va a cambiar, y recién después se aplica. */
import { useEffect, useRef, useState } from "react";
import { useTranslations } from "next-intl";
import { mensaje, rh, type Accion, type ResultadoCarga } from "@/lib/rh";
import { boton, botonSuave, crc, fecha, hoy, mesDe, nota, tarjeta } from "./comun";

const SERIES = ["contractual", "devengado"] as const;

export function Carga({ alCambiar }: { alCambiar: () => void }) {
  const t = useTranslations("rh");
  const [archivo, setArchivo] = useState<File | null>(null);
  const [corte, setCorte] = useState(hoy());
  const [serie, setSerie] = useState<string>(SERIES[0]);
  const [r, setR] = useState<ResultadoCarga | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [hist, setHist] = useState<Accion[]>([]);
  const ref = useRef<HTMLInputElement>(null);
  const leerHist = () => { rh.cargas().then(setHist).catch(() => setHist([])); };
  useEffect(leerHist, []);

  async function mandar(aplicar: boolean) {
    if (!archivo) return;
    setOcupado(true);
    setError(null);
    try {
      setR(await rh.cargar(archivo, corte, serie, aplicar));
      if (aplicar) {
        setArchivo(null);
        if (ref.current) ref.current.value = "";
        leerHist();
        alCambiar();
      }
    } catch (e) { setR(null); setError(mensaje(e)); }
    finally { setOcupado(false); }
  }
  // Cambiar el archivo, la fecha o la serie deja sin valor la revisión que se vio.
  const limpiar = () => { setR(null); setError(null); };

  return (
    <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(340px, 1fr))", gap: 16, alignItems: "start" }}>
      <div style={{ ...tarjeta, display: "grid", gap: 12, fontSize: 13 }}>
        <b>{t("carga.titulo")}</b>
        <div style={nota}>{t("carga.explica")}</div>
        <input ref={ref} type="file" accept=".xlsx" aria-label={t("carga.archivo")}
          onChange={e => { setArchivo(e.target.files?.[0] ?? null); limpiar(); }} />
        <label>{t("carga.corte")}{" "}
          <input type="date" className="fin-input" value={corte} onChange={e => { setCorte(e.target.value); limpiar(); }} style={{ padding: 5, width: 150 }} />
        </label>
        <fieldset style={{ border: "none", padding: 0, margin: 0, display: "grid", gap: 6 }}>
          <legend style={{ padding: 0, marginBottom: 4 }}>{t("carga.serie")}</legend>
          {SERIES.map(s => (
            <label key={s} style={{ display: "flex", gap: 8, alignItems: "start" }}>
              <input type="radio" name="serie" checked={serie === s} onChange={() => { setSerie(s); limpiar(); }} />
              <span>{t(`carga.serieDe.${s}`)}</span>
            </label>))}
        </fieldset>
        <div>
          <button style={{ ...boton, opacity: archivo && !ocupado ? 1 : 0.5 }} disabled={!archivo || ocupado} onClick={() => mandar(false)}>
            {ocupado ? t("cargando") : t("carga.revisar")}
          </button>
        </div>
        {error && <div style={{ color: "var(--negative)" }}>{error}</div>}
        {r && (
          <div style={{ borderTop: "1px solid var(--border-medium)", paddingTop: 12, display: "grid", gap: 8 }}>
            <b style={{ color: r.aplicado ? "var(--positive)" : undefined }}>{r.aplicado ? t("carga.listo") : t("carga.vaACambiar")}</b>
            <div>{t(`carga.tipo.${r.tipo}`)} · {t("nPersonas", { n: r.personas })} · {t("corte")} {fecha(r.corte)}</div>
            {r.lista_parcial && <div style={{ color: "var(--negative)" }}>⚠ {t("carga.parcial")}</div>}
            {r.lista_vieja && <div style={{ color: "var(--warning)" }}>⚠ {t("carga.vieja")}</div>}
            <Lista titulo={t("carga.nuevos")} xs={r.nuevos} />
            <Lista titulo={t("carga.reingresos")} xs={r.reingresos} />
            <Lista titulo={t("carga.salientes")} xs={r.salientes} />
            <Lista titulo={t("carga.sinDueno")} xs={r.sin_dueno} />
            <Lista titulo={t("carga.repetidos")} xs={r.repetidos} />
            <Lista titulo={t("carga.sinPuesto")} xs={r.sin_puesto} />
            {r.meses.length > 0 && (
              <div><b>{r.meses_nuevos}</b> {t("carga.mesesNuevos")}
                <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 6 }}>
                  {r.meses.map(m => (
                    <span key={mesDe(m.anio, m.mes)} style={{
                      fontSize: 11, padding: "3px 7px", borderRadius: 4,
                      border: `1px solid ${m.cuadra === false ? "var(--negative)" : "var(--border-medium)"}`,
                    }}>{mesDe(m.anio, m.mes)} {crc(m.total)}{m.cuadra ? " ✓" : m.cuadra === false ? ` ✖ ${t("carga.noCuadra")}` : ""}</span>))}
                </div>
              </div>)}
            {r.salarios_cambiados_total > 0 && (
              <details open>
                <summary style={{ cursor: "pointer", color: "var(--warning)" }}><b>{r.salarios_cambiados_total}</b> {t("carga.cambiados")}</summary>
                {r.salarios_cambiados.slice(0, 40).map((c, i) => (
                  <div key={i} style={nota}>{c.nombre} {mesDe(c.anio, c.mes)}: {crc(c.antes)} → {crc(c.ahora)}</div>))}
              </details>)}
            {!r.aplicado && (
              <div style={{ display: "flex", gap: 8 }}>
                <button style={boton} disabled={ocupado} onClick={() => mandar(true)}>{t("carga.aplicar")}</button>
                <button style={botonSuave} onClick={limpiar}>{t("carga.cancelar")}</button>
              </div>)}
          </div>)}
      </div>
      <div style={tarjeta}>
        <b style={{ fontSize: 13 }}>{t("carga.historial")}</b>
        {!hist.length && <p style={nota}>{t("nada")}</p>}
        {hist.map((h, i) => (
          <div key={i} style={{ ...nota, padding: "5px 0", borderBottom: "1px solid var(--border-subtle)" }}>
            {h.cuando ? new Date(h.cuando).toLocaleString("es-CR", { dateStyle: "short", timeStyle: "short" }) : ""} · <b>{t(`accion.${h.accion}`)}</b>
            {typeof h.detalle?.archivo === "string" ? ` · ${h.detalle.archivo}` : ""}
            {typeof h.detalle?.corte === "string" ? ` · ${fecha(h.detalle.corte)}` : ""} · {h.usuario}
          </div>))}
      </div>
    </div>
  );
}

function Lista({ titulo, xs }: { titulo: string; xs: string[] }) {
  if (!xs.length) return null;
  return (
    <details open={xs.length <= 12}>
      <summary style={{ cursor: "pointer" }}><b>{xs.length}</b> {titulo}</summary>
      <div style={nota}>{xs.join(" · ")}</div>
    </details>);
}
