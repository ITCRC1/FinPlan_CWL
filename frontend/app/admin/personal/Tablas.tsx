"use client";
import { useMemo, useState } from "react";
import { useTranslations } from "next-intl";
import { mensaje, rh, type FilaSalarios, type Grupo, type Nuevo, type Parametros, type PersonaRh,
         type Saliente, type Tablero } from "@/lib/rh";
import { boton, botonSuave, crc, dias, entrada, fecha, mesDe, nota, Tabla, tarjeta, usd, type Col } from "./comun";

type P = { d: Tablero; abrir: (id: string) => void };

/** Para ordenar por antigüedad y no por el texto «1 año, 8 meses». */
const enDias = (p: PersonaRh) => p.anios * 365 + p.meses * 30 + p.dias;
const ambar: React.CSSProperties = { color: "var(--warning)" };

// ── Resumen: el actuarial de un cierre al otro, y qué datos faltan ───────────
const FILAS = ["personas", "vacaciones_dias", "vacaciones", "cesantia", "preaviso", "aguinaldo", "aguinaldo_anterior", "total"] as const;

export function Resumen({ d, alCambiar }: { d: Tablero; alCambiar: () => void }) {
  const t = useTranslations("rh");
  const [p, setP] = useState<Parametros>(d.parametros);
  const [tc, setTc] = useState(d.parametros.tc ? String(d.parametros.tc) : "");
  const [msg, setMsg] = useState<string | null>(null);
  const anio = Number(d.corte.slice(0, 4));
  const avisos = useMemo(() => {
    const m = new Map<string, string[]>();
    d.personas.forEach(x => x.avisos.forEach(a => m.set(a, [...(m.get(a) ?? []), x.nombre])));
    return [...m.entries()].sort((a, b) => b[1].length - a[1].length);
  }, [d.personas]);

  async function guardar() {
    try {
      await rh.parametros({ ...p, tc: tc.trim() ? Number(tc.replace(",", ".")) : null });
      setMsg(t("guardado"));
      alCambiar();
    } catch (e) { setMsg(mensaje(e)); }
  }
  const pagado = p.aguinaldos_pagados.includes(anio);

  return (
    <div style={{ display: "grid", gap: 16 }}>
      <div className="fin-scroll-x">
        <table className="fin-table" style={{ width: "auto", minWidth: 520 }}>
          <thead><tr>
            <th style={{ textAlign: "left" }}>{t("evolucion")}</th>
            {d.evolucion.map(e => <th key={e.fecha} style={{ textAlign: "right" }}>{fecha(e.fecha)}</th>)}
          </tr></thead>
          <tbody>{FILAS.map(k => (
            <tr key={k} style={k === "total" ? { fontWeight: 600, background: "var(--bg-elevated)" } : undefined}>
              <td style={{ textAlign: "left" }}>{t(`col.${k}`)}</td>
              {d.evolucion.map(e => (
                <td key={e.fecha} style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>
                  {k === "personas" || k === "vacaciones_dias" ? dias(e[k]) : crc(e[k])}
                </td>))}
            </tr>))}
          </tbody>
        </table>
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(340px, 1fr))", gap: 16, alignItems: "start" }}>
        <div style={tarjeta}>
          <b style={{ fontSize: 13 }}>{t("pendientes")}</b>
          {!avisos.length && <p style={nota}>{t("sinPendientes")}</p>}
          {avisos.map(([a, quienes]) => (
            <details key={a} style={{ marginTop: 8, fontSize: 13 }}>
              <summary style={{ cursor: "pointer" }}><b>{quienes.length}</b> · {t(`aviso.${a}`)}</summary>
              <div style={{ ...nota, marginTop: 4 }}>{t(`avisoDetalle.${a}`)}</div>
              <div style={{ ...nota, marginTop: 4 }}>{quienes.join(" · ")}</div>
            </details>))}
        </div>
        <div style={{ ...tarjeta, display: "grid", gap: 10, fontSize: 13 }}>
          <b>{t("parametros")}</b>
          <label>{t("metodo")}
            <select className="fin-input" value={p.metodo_cesantia} style={entrada}
              onChange={e => setP({ ...p, metodo_cesantia: e.target.value as Parametros["metodo_cesantia"] })}>
              <option value="ACUMULADO">{t("metodoDe.ACUMULADO")}</option>
              <option value="FILA_POR_ANIOS">{t("metodoDe.FILA_POR_ANIOS")}</option>
            </select>
          </label>
          <div style={nota}>{t("metodoNota", { este: crc(d.totales.cesantia), otro: crc(d.totales.cesantia_otro_metodo) })}</div>
          <label style={{ display: "flex", gap: 8, alignItems: "center" }}>
            <input type="checkbox" checked={pagado} onChange={() => setP({
              ...p, aguinaldos_pagados: pagado ? p.aguinaldos_pagados.filter(x => x !== anio) : [...p.aguinaldos_pagados, anio] })} />
            {t("aguinaldoPagado", { a: String(anio) })}
          </label>
          <label>{t("tc")}{" "}
            <input className="fin-input" value={tc} onChange={e => setTc(e.target.value)} placeholder="—" style={{ width: 90, padding: 5 }} />
          </label>
          <div><button style={boton} onClick={guardar}>{t("guardar")}</button> <span style={nota}>{msg}</span></div>
        </div>
      </div>
    </div>
  );
}

export function Actuarial({ d, abrir }: P) {
  const t = useTranslations("rh");
  const cols = useMemo<Col<PersonaRh>[]>(() => [
    { k: "nombre", titulo: t("col.nombre"), v: f => f.nombre },
    { k: "cedula", titulo: t("col.cedula"), v: f => f.cedula },
    { k: "puesto", titulo: t("col.puesto"), v: f => f.puesto },
    { k: "departamento", titulo: t("col.departamento"), v: f => f.departamento },
    { k: "ingreso", titulo: t("col.ingreso"), v: f => f.ingreso, pinta: f => fecha(f.ingreso) },
    { k: "antig", titulo: t("col.antiguedad"), v: enDias, num: true,
      pinta: f => (f.ingreso ? t("antiguedad", { a: f.anios, m: f.meses, d: f.dias }) : "—") },
    { k: "sd", titulo: t("col.salario_diario"), v: f => f.salario_diario, num: true },
    { k: "vd", titulo: t("col.vacaciones_dias"), v: f => f.vacaciones_dias, num: true, suma: true, fmt: dias },
    { k: "vac", titulo: t("col.vacaciones"), v: f => f.vacaciones, num: true, suma: true },
    { k: "cd", titulo: t("col.cesantia_dias"), v: f => f.cesantia_dias, num: true, fmt: dias },
    { k: "ces", titulo: t("col.cesantia"), v: f => f.cesantia, num: true, suma: true },
    { k: "pd", titulo: t("col.preaviso_dias"), v: f => f.preaviso_dias, num: true, fmt: dias },
    { k: "pre", titulo: t("col.preaviso"), v: f => f.preaviso, num: true, suma: true },
    { k: "agu", titulo: t("col.aguinaldo"), v: f => f.aguinaldo + f.aguinaldo_anterior, num: true, suma: true },
    { k: "total", titulo: t("col.total"), v: f => f.total, num: true, suma: true, pinta: f => <b>{crc(f.total)}</b> },
    { k: "avisos", titulo: t("col.avisos"), v: f => f.avisos.length,
      pinta: f => <span style={ambar} title={f.avisos.map(x => t(`aviso.${x}`)).join("\n")}>{f.avisos.map(x => t(`avisoCorto.${x}`)).join(", ")}</span> },
  ], [t]);
  return <>
    <p style={{ ...nota, marginTop: 0 }}>{t("actuarialNota", { f: fecha(d.corte) })}</p>
    <Tabla filas={d.personas} cols={cols} orden="-total" abrir={abrir} />
  </>;
}

export function Aguinaldo({ d, abrir }: P) {
  const t = useTranslations("rh");
  const anterior = d.totales.aguinaldo_anterior > 0;
  const cols = useMemo<Col<PersonaRh>[]>(() => {
    const xs: Col<PersonaRh>[] = [
      { k: "nombre", titulo: t("col.nombre"), v: f => f.nombre },
      { k: "departamento", titulo: t("col.departamento"), v: f => f.departamento },
      { k: "ingreso", titulo: t("col.ingreso"), v: f => f.ingreso, pinta: f => fecha(f.ingreso) },
      { k: "meses", titulo: t("col.meses"), v: f => f.detalle_aguinaldo.length, num: true, fmt: dias },
      { k: "acum", titulo: t("col.acumulado"), v: f => f.aguinaldo_acumulado, num: true, suma: true },
      { k: "agu", titulo: t("col.aguinaldo"), v: f => f.aguinaldo, num: true, suma: true, pinta: f => <b>{crc(f.aguinaldo)}</b> },
      { k: "est", titulo: t("col.sinReal"), num: true, fmt: x => (x ? String(x) : ""),
        v: f => [...f.detalle_aguinaldo, ...f.detalle_aguinaldo_anterior].filter(m => m.fuente !== "D").length },
    ];
    if (anterior) xs.splice(6, 0, { k: "ant", titulo: t("col.aguinaldo_anterior"), v: f => f.aguinaldo_anterior, num: true, suma: true });
    return xs;
  }, [t, anterior]);
  const pago = d.personas[0]?.aguinaldo_anio_pago ?? 0;
  return <>
    <p style={{ ...nota, marginTop: 0 }}>{t("aguinaldoNota", { a: String(pago), b: String(pago - 1) })}</p>
    <Tabla filas={d.personas} cols={cols} orden="-agu" abrir={abrir} />
  </>;
}

export function Vacaciones({ d, abrir }: P) {
  const t = useTranslations("rh");
  const cols = useMemo<Col<PersonaRh>[]>(() => [
    { k: "nombre", titulo: t("col.nombre"), v: f => f.nombre },
    { k: "departamento", titulo: t("col.departamento"), v: f => f.departamento },
    { k: "ingreso", titulo: t("col.ingreso"), v: f => f.ingreso, pinta: f => fecha(f.ingreso) },
    { k: "dias", titulo: t("col.vacaciones_dias"), v: f => f.vacaciones_dias, num: true, suma: true, fmt: dias,
      pinta: f => (f.vacaciones_al ? dias(f.vacaciones_dias) : <span style={ambar}>{t("sinSaldo")}</span>) },
    { k: "sd", titulo: t("col.salario_diario"), v: f => f.salario_diario, num: true },
    { k: "monto", titulo: t("col.vacaciones"), v: f => f.vacaciones, num: true, suma: true },
    { k: "al", titulo: t("col.saldoAl"), v: f => f.vacaciones_al, pinta: f => fecha(f.vacaciones_al) },
  ], [t]);
  return <>
    <p style={{ ...nota, marginTop: 0 }}>{t("vacacionesNota")}</p>
    <Tabla filas={d.personas} cols={cols} orden="-dias" abrir={abrir} />
  </>;
}

/** Headcount por departamento (con sus puestos) o por puesto (con sus departamentos). */
export function Grupos({ d, por }: { d: Tablero; por: "departamento" | "puesto" }) {
  const t = useTranslations("rh");
  const tc = d.parametros.tc;
  const todos = d.totales.personas;
  const cols = useMemo<Col<Grupo>[]>(() => {
    const det = (f: Grupo) => Object.entries(f.detalle).map(([k, n]) => `${k || t("sinAsignar")} (${n})`).join(" · ");
    const xs: Col<Grupo>[] = [
      { k: "grupo", titulo: t(`col.${por}`), v: f => f.grupo || t("sinAsignar") },
      { k: "personas", titulo: t("personas"), v: f => f.personas, num: true, suma: true, fmt: dias, pinta: f => <b>{f.personas}</b> },
      { k: "pct", titulo: "%", v: f => (f.personas / todos) * 100, num: true, fmt: x => `${x.toFixed(1)}%` },
      { k: "detalle", titulo: t(por === "departamento" ? "col.puestos" : "col.departamentos"), v: det,
        pinta: f => <span style={{ ...nota, whiteSpace: "normal" }}>{det(f)}</span> },
      { k: "base", titulo: t("col.salario_base"), v: f => f.salario_base, num: true, suma: true },
      { k: "total", titulo: t("col.total"), v: f => f.total, num: true, suma: true },
    ];
    if (tc) xs.push({ k: "usd", titulo: t("col.totalUsd"), v: f => f.total / tc, num: true, suma: true, fmt: usd });
    return xs;
  }, [t, por, tc, todos]);
  return <Tabla filas={por === "departamento" ? d.por_departamento : d.por_puesto} cols={cols} orden="-personas" buscar={false} />;
}

export function Nuevos({ d, abrir }: P) {
  const t = useTranslations("rh");
  const mes = d.corte.slice(0, 7);
  const [todos, setTodos] = useState(false);
  const delMes = d.nuevos.filter(n => n.ingreso.slice(0, 7) === mes);
  const cols = useMemo<Col<Nuevo>[]>(() => [
    { k: "ingreso", titulo: t("col.ingreso"), v: f => f.ingreso, pinta: f => fecha(f.ingreso) },
    { k: "nombre", titulo: t("col.nombre"), v: f => f.nombre },
    { k: "departamento", titulo: t("col.departamento"), v: f => f.departamento },
    { k: "puesto", titulo: t("col.puesto"), v: f => f.puesto },
    { k: "base", titulo: t("col.salario_base"), v: f => f.salario_base, num: true, suma: true },
    { k: "re", titulo: t("col.observacion"), v: f => (f.reingreso ? t("reingreso") : ""), pinta: f => (f.reingreso ? t("reingreso") : "") },
  ], [t]);
  const b = (on: boolean): React.CSSProperties => ({
    ...botonSuave, ...(on ? { borderColor: "var(--brand)", color: "var(--text-primary)", fontWeight: 600 } : {}) });
  return <>
    <div style={{ display: "flex", gap: 8, marginBottom: 10 }}>
      <button style={b(!todos)} onClick={() => setTodos(false)}>{t("delMes", { m: mes.split("-").reverse().join("/") })} ({delMes.length})</button>
      <button style={b(todos)} onClick={() => setTodos(true)}>{t("delAnio", { a: d.corte.slice(0, 4) })} ({d.nuevos.length})</button>
    </div>
    <Tabla filas={todos ? d.nuevos : delMes} cols={cols} orden="-ingreso" abrir={abrir} />
  </>;
}

export function Salientes({ d, abrir, calcular }: P & { calcular: (id: string) => void }) {
  const t = useTranslations("rh");
  const cols: Col<Saliente>[] = [
    { k: "salida", titulo: t("col.salida"), v: f => f.salida,
      pinta: f => <>{fecha(f.salida)}{!f.confirmada && <span style={{ ...ambar, fontSize: 11 }}> {t("porConfirmar")}</span>}</> },
    { k: "nombre", titulo: t("col.nombre"), v: f => f.nombre },
    { k: "departamento", titulo: t("col.departamento"), v: f => f.departamento },
    { k: "puesto", titulo: t("col.puesto"), v: f => f.puesto },
    { k: "ingreso", titulo: t("col.ingreso"), v: f => f.ingreso, pinta: f => fecha(f.ingreso) },
    { k: "motivo", titulo: t("col.motivo"), v: f => (f.motivo ? t(`motivo.${f.motivo}`) : null) },
    { k: "liq", titulo: t("col.liquidacion"), v: f => f.liquidacion?.total, num: true, suma: true,
      pinta: f => (f.liquidacion ? crc(f.liquidacion.total)
        : <button style={botonSuave} onClick={e => { e.stopPropagation(); calcular(f.id); }}>{t("calcular")}</button>) },
  ];
  return <>
    <p style={{ ...nota, marginTop: 0 }}>{t("salientesNota")}</p>
    <Tabla filas={d.salientes} cols={cols} orden="-salida" abrir={abrir} />
  </>;
}

export function Salarios({ d, abrir }: P) {
  const t = useTranslations("rh");
  const cols = useMemo<Col<FilaSalarios>[]>(() => [
    { k: "nombre", titulo: t("col.nombre"), v: f => f.nombre, pinta: f => <span style={{ opacity: f.activo ? 1 : 0.55 }}>{f.nombre}</span> },
    { k: "departamento", titulo: t("col.departamento"), v: f => f.departamento },
    ...d.salarios.meses.map(([a, m]): Col<FilaSalarios> => {
      const k = `${a}-${String(m).padStart(2, "0")}`;
      return {
        k, titulo: mesDe(a, m), v: f => f.valores[k]?.[0], num: true, suma: true,
        pinta: f => (f.valores[k] ? <span style={f.valores[k][1] === "C" ? ambar : undefined}>{crc(f.valores[k][0])}</span> : "—"),
      };
    }),
    { k: "suma", titulo: t("total"), v: f => Object.values(f.valores).reduce((s, x) => s + x[0], 0), num: true, suma: true },
  ], [t, d.salarios.meses]);
  return <>
    <p style={{ ...nota, marginTop: 0 }}>{t("salariosNota")}</p>
    <Tabla filas={d.salarios.filas} cols={cols} orden="nombre" abrir={abrir} />
  </>;
}
