"use client";
/**
 * Reportes de la Junta: los informes y análisis que acompañan la presentación.
 *
 * Owner, 2026-11-28, sobre la Presentación a la Junta: «abres un tab y pones un
 * tab de reportes… y cuelgas todo el análisis y los reportes que estamos
 * corriendo… todos».
 *
 * No es un repositorio nuevo: es la carpeta JUNTA de Mis libros. El archivo se
 * guarda y se baja TAL CUAL (Word, Excel, PDF), uno por nombre, y subir con el
 * mismo nombre lo reemplaza guardando solo la versión anterior. Lo que se cuelga
 * acá aparece también en Mis libros, y al revés.
 */
import { useEffect, useRef, useState } from "react";
import { useTranslations } from "next-intl";
import { getLibros, getStoredUser, libroUrl, quitarLibro, subirLibro, type Libro } from "@/lib/api";

const CARPETA = "JUNTA" as const;
const mb = (n: number) => (n >= 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);
const cuando = (iso: string | null) =>
  iso ? new Date(iso).toLocaleString("es-CR", { dateStyle: "medium", timeStyle: "short" }) : "—";
const icono = (nombre: string) => {
  const ext = nombre.split(".").pop()?.toLowerCase() ?? "";
  return ext === "pdf" ? "📕" : ext.startsWith("xls") ? "📊" : ext.startsWith("doc") ? "📄" : ext.startsWith("ppt") ? "📽" : "📎";
};

export function contarReportes(libros: Libro[] | null): number {
  return (libros ?? []).filter(l => l.carpeta === CARPETA).length;
}

export function ReportesJunta({ onCambio }: { onCambio?: (n: number) => void }) {
  const t = useTranslations("junta");
  const [libros, setLibros] = useState<Libro[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [titulo, setTitulo] = useState("");
  const [nota, setNota] = useState("");
  const [subiendo, setSubiendo] = useState(false);
  const [esAdmin, setEsAdmin] = useState(false);
  const archivo = useRef<HTMLInputElement>(null);

  async function cargar() {
    try {
      const ls = await getLibros();
      setLibros(ls); setError(null);
      onCambio?.(contarReportes(ls));
    } catch (e) { setError(e instanceof Error ? e.message : "Error"); }
  }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { setEsAdmin(getStoredUser()?.role === "admin"); cargar(); }, []);

  async function subir(file: File) {
    const nombre = titulo.trim();
    if (!nombre) { setMsg(`✖ ${t("rep_sin_nombre")}`); return; }
    // El nombre es la llave en TODO el repositorio, no solo en esta carpeta.
    const existe = libros?.find(l => l.titulo.toLowerCase() === nombre.toLowerCase());
    if (existe && !confirm(t("rep_reemplazar", { titulo: existe.titulo, archivo: existe.nombre_archivo }))) return;
    setSubiendo(true); setMsg(null);
    try {
      const r = await subirLibro(nombre, file, nota, CARPETA);
      setMsg(t("rep_ok", { titulo: r.titulo }));
      setTitulo(""); setNota("");
      await cargar();
    } catch (e) {
      setMsg(`✖ ${e instanceof Error ? e.message : "Error"}`);
    } finally {
      setSubiendo(false);
      if (archivo.current) archivo.current.value = "";
    }
  }

  async function quitar(l: Libro) {
    if (!confirm(t("rep_quitar_confirmar", { titulo: l.titulo }))) return;
    try { await quitarLibro(l.id); await cargar(); }
    catch (e) { setMsg(`✖ ${e instanceof Error ? e.message : "Error"}`); }
  }

  const reportes = (libros ?? []).filter(l => l.carpeta === CARPETA)
    .sort((a, b) => a.titulo.localeCompare(b.titulo, "es"));
  // `position: static`: el estilo global deja los encabezados pegajosos con
  // top 44px; dentro del contenedor con scroll horizontal eso los bajaba 44px y
  // tapaban la primera fila.
  const th: React.CSSProperties = { position: "static", textAlign: "left", padding: "8px 10px", fontSize: 11, fontWeight: 700, textTransform: "uppercase",
    letterSpacing: 0.3, color: "var(--text-secondary)", borderBottom: "1px solid var(--border-medium)" };
  const td: React.CSSProperties = { padding: "9px 10px", fontSize: 12.5, borderBottom: "1px solid var(--border-subtle, var(--border-medium))", verticalAlign: "top" };
  const boton = (color: string): React.CSSProperties => ({
    display: "inline-block", padding: "4px 10px", fontSize: 12, fontWeight: 700, borderRadius: 5, cursor: "pointer",
    color: "#fff", background: color, border: "none", textDecoration: "none", whiteSpace: "nowrap" });

  return (
    <div>
      <p style={{ fontSize: 12.5, color: "var(--text-secondary)", margin: "0 0 14px" }}>
        {t("rep_intro")}{" "}
        <a href="/libros" style={{ color: "var(--brand)", fontWeight: 600 }}>{t("rep_mis_libros")} →</a>
      </p>
      {error && <div style={{ color: "var(--negative)", marginBottom: 10 }}>{error}</div>}
      {libros && !reportes.length && (
        <div style={{ color: "var(--text-secondary)", padding: "18px 0" }}>{t("rep_vacio")}</div>
      )}
      {!!reportes.length && (
        <div style={{ overflowX: "auto" }}>
          <table style={{ width: "100%", borderCollapse: "collapse" }}>
            <thead><tr>
              <th style={th}>{t("rep_col_titulo")}</th><th style={th}>{t("rep_col_archivo")}</th>
              <th style={{ ...th, textAlign: "right" }}>{t("rep_col_tamano")}</th><th style={th}>{t("rep_col_subido")}</th>
              <th style={th}>{t("rep_col_nota")}</th><th style={th} />
            </tr></thead>
            <tbody>
              {reportes.map(l => (
                <tr key={l.id}>
                  <td style={{ ...td, fontWeight: 700 }}>{icono(l.nombre_archivo)} {l.titulo}</td>
                  <td style={{ ...td, color: "var(--text-secondary)" }}>
                    {l.nombre_archivo}
                    {l.anterior && (
                      <div style={{ fontSize: 11 }}>
                        <a href={libroUrl(l.id, true)} style={{ color: "var(--text-secondary)" }}>↩ {t("rep_anterior")}: {l.anterior.nombre_archivo}</a>
                      </div>
                    )}
                  </td>
                  <td style={{ ...td, textAlign: "right", fontFamily: "var(--font-mono)" }}>{mb(l.tamano)}</td>
                  <td style={{ ...td, whiteSpace: "nowrap", color: "var(--text-secondary)" }}>{cuando(l.subido_el)}{l.subido_por ? ` · ${l.subido_por}` : ""}</td>
                  <td style={{ ...td, color: "var(--text-secondary)", maxWidth: 360 }}>{l.nota || "—"}</td>
                  <td style={{ ...td, whiteSpace: "nowrap", textAlign: "right" }}>
                    <a href={libroUrl(l.id)} style={boton("var(--brand)")}>⬇ {t("rep_bajar")}</a>
                    {esAdmin && (
                      <button onClick={() => quitar(l)} style={{ ...boton("transparent"), color: "var(--negative)", marginLeft: 6 }}>{t("rep_quitar")}</button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {esAdmin && (
        <div className="no-print" style={{ marginTop: 18, padding: 14, border: "1px dashed var(--border-medium)", borderRadius: 8 }}>
          <div style={{ fontSize: 13, fontWeight: 700, marginBottom: 8 }}>{t("rep_subir")}</div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
            <input value={titulo} onChange={e => setTitulo(e.target.value)} placeholder={t("rep_nombre")} className="fin-input" style={{ minWidth: 280 }} />
            <input value={nota} onChange={e => setNota(e.target.value)} placeholder={t("rep_nota_ph")} className="fin-input" style={{ minWidth: 260 }} />
            <input ref={archivo} type="file" style={{ display: "none" }} onChange={e => { const f = e.target.files?.[0]; if (f) subir(f); }} />
            <button disabled={subiendo} onClick={() => archivo.current?.click()} style={boton("var(--brand)")}>
              {subiendo ? t("rep_subiendo") : `⬆ ${t("rep_elegir")}`}
            </button>
          </div>
          {msg && <div style={{ marginTop: 8, fontSize: 12.5 }}>{msg}</div>}
        </div>
      )}
    </div>
  );
}
