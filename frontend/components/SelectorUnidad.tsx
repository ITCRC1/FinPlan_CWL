"use client";
/**
 * Hotel · Villas · Consolidado, arriba del contenido.
 *
 * Sale SOLO en las pantallas que obedecen. Un selector que se puede mover y no
 * cambia nada enseña a no creerle; por eso la lista está acá escrita y no es «en
 * todas». En las demás, si hay una unidad elegida, se avisa que esa pantalla muestra
 * el consolidado: es la confusión que más cara sale.
 */
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useTranslations } from "next-intl";

import { useUnidad, type Unidad } from "@/lib/unidad";

const OBEDECEN = [
  "/pl/full", "/opex/checkbook", "/payroll/checkbook", "/costs/checkbook",
  "/revenue/checkbook", "/revenue/inventory", "/revenue/availability",
  "/revenue/room-nights", "/revenue/rack-rates", "/revenue/occupancy",
  "/revenue/pax", "/revenue/net-rate",
];

/** Pantallas donde hablar de unidades no viene al caso. */
const CALLADAS = ["/login", "/invitacion", "/scenarios", "/admin", "/board", "/notes", "/libros",
                  "/allocations/villas"];

export default function SelectorUnidad() {
  const t = useTranslations("unidad");
  const pathname = usePathname();
  const [unidad, setUnidad] = useUnidad();

  if (!OBEDECEN.includes(pathname)) {
    if (!unidad || pathname === "/" || CALLADAS.some(p => pathname.startsWith(p))) return null;
    return (
      <div className="no-print" style={{
        margin: "0 0 12px", padding: "7px 12px", borderRadius: 6, fontSize: 12,
        background: "rgba(200,162,74,0.12)", border: "1px solid #c8a24a", color: "var(--text-secondary)",
      }}>
        {t("soloConsolidado", { unidad: t(unidad) })}
      </div>
    );
  }

  const opciones: [Unidad, string][] = [
    ["", t("consolidado")], ["hotel", t("hotel")], ["villas", t("villas")],
  ];
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap", margin: "0 0 12px" }}>
      <span style={{ fontSize: 11, fontWeight: 700, letterSpacing: 0.5, textTransform: "uppercase",
                     color: "var(--text-secondary)" }}>
        {t("titulo")}
      </span>
      <div role="radiogroup" aria-label={t("titulo")} style={{
        display: "inline-flex", border: "1px solid var(--border)", borderRadius: 6, overflow: "hidden",
      }}>
        {opciones.map(([v, etiqueta]) => (
          <button key={v || "todo"} role="radio" aria-checked={unidad === v} onClick={() => setUnidad(v)}
            style={{
              padding: "6px 16px", fontSize: 13, border: "none", cursor: "pointer",
              fontWeight: unidad === v ? 700 : 500,
              background: unidad === v ? "var(--brand)" : "transparent",
              color: unidad === v ? "#fff" : "var(--text-secondary)",
            }}>
            {etiqueta}
          </button>
        ))}
      </div>
      {unidad && (
        <span style={{ fontSize: 12, color: "var(--text-secondary)", flex: 1, minWidth: 260 }}>
          {t(unidad === "villas" ? "notaVillas" : "notaHotel")}{" "}
          <Link href="/allocations/villas" className="no-print" style={{ color: "var(--brand)", whiteSpace: "nowrap" }}>
            {t("verTablero")} ›
          </Link>
        </span>
      )}
    </div>
  );
}
