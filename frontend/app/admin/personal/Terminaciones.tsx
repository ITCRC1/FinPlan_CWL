"use client";
/** La calculadora: se elige la persona, la fecha y el motivo, y sale la liquidación. */
import { useEffect, useMemo, useState } from "react";
import { useTranslations } from "next-intl";
import { mensaje, MOTIVOS, rh, type MesPagado, type PedidoTerminacion, type Tablero, type Terminacion } from "@/lib/rh";
import { boton, botonSuave, crc2, dias, entrada, fecha, hoy, mesDe, nota, tarjeta, usd } from "./comun";

const numero = (s: string) => { const x = Number(s.replace(/[^\d.\-]/g, "")); return Number.isFinite(x) ? x : 0; };
const der: React.CSSProperties = { textAlign: "right", fontVariantNumeric: "tabular-nums" };

export function Terminaciones({ d, elegida, alElegir, alCambiar, abrir }: {
  d: Tablero; elegida: string; alElegir: (id: string) => void; alCambiar: () => void; abrir: (id: string) => void;
}) {
  const t = useTranslations("rh");
  const gente = useMemo(() => {
    const m = new Map<string, { id: string; nombre: string; departamento: string | null; fuera?: string }>();
    d.personas.forEach(p => m.set(p.id, p));
    d.nuevos.forEach(p => { if (p.activo && !m.has(p.id)) m.set(p.id, p); });
    d.salientes.forEach(p => m.set(p.id, { ...p, fuera: p.salida }));
    return [...m.values()].sort((a, b) => a.nombre.localeCompare(b.nombre, "es"));
  }, [d]);
  const [q, setQ] = useState("");
  const [salida, setSalida] = useState(hoy());
  const [motivo, setMotivo] = useState<string>(MOTIVOS[0]);
  const [trabajado, setTrabajado] = useState(false);
  const [vac, setVac] = useState("");
  // null = lo que digan los parámetros; la casilla solo manda si se toca.
  const [pagado, setPagado] = useState<boolean | null>(null);
  const [otros, setOtros] = useState("");
  const [otrosDet, setOtrosDet] = useState("");
  const [r, setR] = useState<Terminacion | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  // Al cambiar de persona, lo escrito para la anterior no puede quedar pegado.
  useEffect(() => {
    setVac(""); setOtros(""); setOtrosDet(""); setTrabajado(false); setPagado(null); setMsg(null); setR(null);
    const s = d.salientes.find(x => x.id === elegida);
    setSalida(s ? s.salida : hoy());
    setMotivo(s?.motivo ?? MOTIVOS[0]);
  }, [elegida]); // eslint-disable-line react-hooks/exhaustive-deps

  const pedido = useMemo<PedidoTerminacion | null>(() => (elegida && salida ? {
    empleado_id: elegida, fecha_salida: salida, motivo,
    preaviso_trabajado: trabajado && motivo === "DESPIDO_CON_RESPONSABILIDAD",
    vacaciones_dias: vac.trim() ? numero(vac) : null, aguinaldo_anterior_pagado: pagado,
    otros: numero(otros), otros_detalle: otrosDet,
  } : null), [elegida, salida, motivo, trabajado, vac, pagado, otros, otrosDet]);

  useEffect(() => {
    if (!pedido) { setR(null); return; }
    let vivo = true;
    const h = setTimeout(() => {
      rh.calcular(pedido)
        .then(x => { if (vivo) { setR(x); setError(null); } })
        .catch(e => { if (vivo) { setR(null); setError(mensaje(e)); } });
    }, 250);
    return () => { vivo = false; clearTimeout(h); };
  }, [pedido]);

  const p = q.trim().toLowerCase();
  const lista = p ? gente.filter(g => `${g.nombre} ${g.departamento ?? ""}`.toLowerCase().includes(p)) : gente;
  const anioSalida = Number(salida.slice(0, 4));

  async function guardar() {
    if (!pedido || !r || !window.confirm(t("guardarConfirma", { n: r.empleado.nombre, f: fecha(salida) }))) return;
    try { await rh.guardar(pedido); setMsg(t("guardado")); alCambiar(); }
    catch (e) { setMsg(mensaje(e)); }
  }

  return (
    <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(330px, 1fr))", gap: 16, alignItems: "start" }}>
      <div className="no-imprimir" style={{ ...tarjeta, display: "grid", gap: 11, fontSize: 13 }}>
        <div>
          <label>{t("persona")}
            <input className="fin-input" style={entrada} value={q} placeholder={t("buscar")} onChange={e => setQ(e.target.value)} />
          </label>
          <select size={8} className="fin-input" value={elegida} onChange={e => alElegir(e.target.value)}
            style={{ ...entrada, height: 168 }} aria-label={t("persona")}>
            {/* Sin esta, el navegador marca a la primera persona y tocarla no hace nada. */}
            <option value="" hidden />
            {lista.map(g => (
              <option key={g.id} value={g.id}>{g.nombre}{g.fuera ? ` — ${t("salio", { f: fecha(g.fuera) })}` : ""}</option>))}
          </select>
        </div>
        <label>{t("col.salida")}
          <input type="date" className="fin-input" style={entrada} value={salida} onChange={e => setSalida(e.target.value)} />
        </label>
        <label>{t("col.motivo")}
          <select className="fin-input" style={entrada} value={motivo} onChange={e => setMotivo(e.target.value)}>
            {MOTIVOS.map(m => <option key={m} value={m}>{t(`motivo.${m}`)}</option>)}
          </select>
        </label>
        <div style={nota}>{t(`motivoNota.${motivo}`)}</div>
        {motivo === "DESPIDO_CON_RESPONSABILIDAD" && (
          <label style={{ display: "flex", gap: 8 }}>
            <input type="checkbox" checked={trabajado} onChange={e => setTrabajado(e.target.checked)} />{t("preavisoTrabajado")}
          </label>)}
        {salida.slice(5, 7) === "12" && (
          <label style={{ display: "flex", gap: 8 }}>
            <input type="checkbox" checked={pagado ?? d.parametros.aguinaldos_pagados.includes(anioSalida)}
              onChange={e => setPagado(e.target.checked)} />{t("aguinaldoPagado", { a: String(anioSalida) })}
          </label>)}
        <label>{t("vacDias")}
          <input className="fin-input" style={entrada} value={vac} onChange={e => setVac(e.target.value)} inputMode="decimal"
            placeholder={r ? t("vacSaldo", { n: dias(r.vacaciones_dias), f: fecha(r.vacaciones_al) }) : ""} />
        </label>
        <div style={{ display: "grid", gridTemplateColumns: "130px 1fr", gap: 8 }}>
          <label>{t("otros")}
            <input className="fin-input" style={entrada} value={otros} onChange={e => setOtros(e.target.value)} inputMode="decimal" placeholder="0" />
          </label>
          <label>{t("otrosDetalle")}
            <input className="fin-input" style={entrada} value={otrosDet} onChange={e => setOtrosDet(e.target.value)} />
          </label>
        </div>
      </div>

      <div style={{ ...tarjeta, minHeight: 240 }}>
        {error && <p style={{ color: "var(--negative)", fontSize: 13 }}>{error}</p>}
        {!r && !error && <p style={nota}>{elegida ? t("cargando") : t("elegiPersona")}</p>}
        {r && <>
          <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
            <div>
              <div style={{ fontSize: 16, fontWeight: 600 }}>{r.empleado.nombre}</div>
              <div style={nota}>{[r.empleado.cedula, r.empleado.puesto, r.empleado.departamento].filter(Boolean).join(" · ")}</div>
              <div style={nota}>
                {t("col.ingreso")} {fecha(r.empleado.antiguedad_desde ?? r.empleado.ingreso)} · {t("col.salida")} {fecha(r.fecha_salida)} · {t("antiguedad", { a: r.anios, m: r.meses, d: r.dias })}
              </div>
              <div style={nota}>{t(`motivo.${r.motivo}`)}{r.empleado.cuenta_bancaria ? ` · ${t("cuenta")} ${r.empleado.cuenta_bancaria}` : ""}</div>
            </div>
            <button className="no-imprimir" style={{ ...botonSuave, alignSelf: "start" }} onClick={() => abrir(r.empleado.id)}>{t("verFicha")}</button>
          </div>
          <table className="fin-table" style={{ width: "100%", marginTop: 12 }}>
            <thead><tr>
              <th style={{ textAlign: "left" }}>{t("concepto")}</th><th style={der}>{t("dias")}</th>
              <th style={der}>{t("base")}</th><th style={der}>{t("monto")}</th>
            </tr></thead>
            <tbody>
              <Linea n={t("col.preaviso")} d={r.preaviso_dias} b={r.salario_diario} m={r.preaviso} />
              <Linea n={t("col.cesantia")} d={r.cesantia_dias} b={r.salario_diario} m={r.cesantia} />
              <Linea n={t("col.vacaciones")} d={r.vacaciones_dias} b={r.salario_diario} m={r.vacaciones} />
              {r.aguinaldo_anterior > 0 && (
                <Linea n={t("aguinaldoDe", { a: String(Number(r.fecha_salida.slice(0, 4)) - 1), b: r.fecha_salida.slice(0, 4) })} m={r.aguinaldo_anterior} />)}
              <Linea n={t("aguinaldoDe", { a: String(r.aguinaldo_anio_pago - 1), b: String(r.aguinaldo_anio_pago) })} m={r.aguinaldo} />
              {r.otros !== 0 && <Linea n={r.otros_detalle || t("otros")} m={r.otros} />}
              <tr style={{ fontWeight: 700, background: "var(--bg-elevated)" }}>
                <td style={{ textAlign: "left" }} colSpan={3}>{t("totalPagar")}</td>
                <td style={der}>{crc2(r.total)}{r.tc ? <div style={nota}>{usd(r.total / r.tc)}</div> : null}</td>
              </tr>
            </tbody>
          </table>
          {r.cesantia > 0 && r.cesantia_otro_metodo !== r.cesantia && (
            <p style={nota}>{t("otroMetodo", { d: dias(r.cesantia_dias_otro_metodo), m: crc2(r.cesantia_otro_metodo), dif: crc2(r.cesantia_otro_metodo - r.cesantia) })}</p>)}
          {r.avisos.filter(a => a !== "SIN_PUESTO").map(a => (
            <p key={a} style={{ ...nota, color: "var(--warning)", margin: "6px 0" }}>⚠ {t(`avisoDetalle.${a}`)}</p>))}
          <details className="no-imprimir" style={{ marginTop: 10, fontSize: 13 }}>
            <summary style={{ cursor: "pointer" }}>{t("comoSale")}</summary>
            <p style={nota}>{t("promedioExplica", { p: crc2(r.promedio), d: crc2(r.salario_diario) })}</p>
            <Meses xs={r.detalle_promedio} />
            <p style={nota}>{t("aguinaldoExplica")}</p>
            {r.detalle_aguinaldo_anterior.length > 0 && <Meses xs={r.detalle_aguinaldo_anterior} />}
            <Meses xs={r.detalle_aguinaldo} />
          </details>
          <div className="no-imprimir" style={{ display: "flex", gap: 8, marginTop: 14, alignItems: "center" }}>
            <button style={boton} onClick={guardar}>{t("guardarTerminacion")}</button>
            <button style={botonSuave} onClick={() => window.print()}>{t("imprimir")}</button>
            <span style={nota}>{msg}</span>
          </div>
        </>}
      </div>
    </div>
  );
}

function Linea({ n, d, b, m }: { n: string; d?: number; b?: number; m: number }) {
  return (
    <tr style={m === 0 ? { color: "var(--text-disabled)" } : undefined}>
      <td style={{ textAlign: "left" }}>{n}</td>
      <td style={der}>{d === undefined ? "" : dias(d)}</td>
      <td style={der}>{b === undefined ? "" : crc2(b)}</td>
      <td style={der}>{crc2(m)}</td>
    </tr>);
}

function Meses({ xs }: { xs: MesPagado[] }) {
  const t = useTranslations("rh");
  return (
    <div style={{ display: "flex", flexWrap: "wrap", gap: 6, margin: "6px 0 10px" }}>
      {xs.map(x => (
        <span key={`${x.anio}-${x.mes}`} title={t(`fuente.${x.fuente}`)} style={{
          fontSize: 11, padding: "3px 7px", borderRadius: 4, border: "1px solid var(--border-medium)",
          color: x.fuente === "D" ? "var(--text-primary)" : "var(--warning)",
        }}>{mesDe(x.anio, x.mes)} {crc2(x.monto)}</span>))}
    </div>);
}
