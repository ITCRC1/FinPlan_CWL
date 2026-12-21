"use client";
import { usePlanningScenario, usePlanningScenarioConUrl, sharedScenarioOr } from "@/lib/planningScenario";
// ⚠️ El parser COMPARTIDO: `numeroDeExcel` mira la POSICIÓN de la coma para
// saber si es decimal o separador de miles. El que vivía acá la borraba
// siempre, así que un número en formato español entraba multiplicado.
import { manejarPegado, repartirPegado, numeroDeExcel } from "@/lib/pegarGrilla";
import { elegir } from "@/lib/escenarioPreferido";
import { SET_VILLAS, SET_RESIDENCIAS } from "@/lib/roomSet";
import { hacerTarifaNeta } from "@/lib/tarifaNeta";
import AvisoLineasObligatorias from "@/components/AvisoLineasObligatorias";
import OccupancyPanel from "../occupancy/Panel";
import RackRatesPanel from "../rack-rates/Panel";
import ChannelsPanel from "../channels/Panel";
import NetRatePanel from "../net-rate/Panel";
import PaxPanel from "../pax/Panel";
import PackagesPanel from "../packages/Panel";
import SpaBudgetPanel from "../spa/Panel";
import Supuestos from "./Supuestos";
import { useTranslations } from "next-intl";
import { money2 } from "@/lib/fmt";
import { Fragment, useEffect, useRef, useState, useCallback } from "react";
import { HOTEL_ID } from "@/lib/hotel";
import { useUnidad } from "@/lib/unidad";
import CuadroUnidad from "@/components/CuadroUnidad";
import { bajarCuadros, type Cuadro, type ColumnaCuadro, type FilaCuadro } from "@/lib/exportCuadro";
import {
  getScenarios, getRevenueCheckbook, saveRevenueCheckbook, setRevenueSource,
  getRevenueSourceImpact, getRevenueChanges, type CambioIngreso,
  getRoomTypes, getOccupancyPct, getRackRates, getChannelsConfig,
  getDriverRatesSeed, getPackageDriverRates, getPaxGrid, getNetRates,
  getScenarioDriverRates, saveScenarioDriverRates,
  type Scenario, type RevenueCheckbookRow, type RevenueSource, type RoomType,
  type PackageDriverRates, type PerillaDriver,
  type RevenueBulkRow, type MonthKey,
} from "@/lib/api";
import { recalcularYContar } from "@/lib/recalcular";
import IrA from "@/components/IrA";

const MONTHS_FALLBACK = ["Ene","Feb","Mar","Abr","May","Jun","Jul","Ago","Sep","Oct","Nov","Dic"];
const MONTH_KEYS: MonthKey[] = ["jan","feb","mar","apr","may","jun","jul","aug","sep","oct","nov","dec"];

function daysInMonth(year: number, month1: number): number {
  return new Date(year, month1, 0).getDate();
}

/** La clave sintetica de la familia Rooms: no es un departamento. */
const STANDARD = "STANDARD";

/** Lo que se puede medir de un conjunto de categorias. */
interface Medible {
  available: number[]; occupied: number[]; roomRev: number[];
  /** Pax-noche de CADA mes = suma por villa (noches ocupadas x su pax del mes).
   *
   *  (!) Antes esto era UN numero (`pax_per_night` del escenario) y se
   *  multiplicaba por las noches. El motor nunca hizo eso: suma
   *  `rooms_occupied x rc.pax_per_room` villa por villa y mes por mes. Mientras
   *  el pax fue 1,80 en todas las tarjetas las dos cuentas daban igual y la
   *  diferencia no existia. El dia que el owner puso 1,85 solo en enero,
   *  febrero y marzo --el pax cambia por temporada-- la pantalla siguio
   *  calculando con 1,80 los doce meses y el ingreso del P&L dejo de coincidir
   *  con el "Total Pax" que ella misma mostraba. */
  paxNights: number[];
}

/** Un SET medido aparte: Standard, Villas, Residencias.
 *
 *  Owner, 2026-10-27: *"necesito ver esto rooms estandar y villas separado..
 *  estadisticas separadas e ingreso separado"* y *"la ocupacion tambien que
 *  este separado"*.
 *
 *  (!) Es una APERTURA, no una suma: las filas del set parten la misma plata y
 *  las mismas noches de la fila de arriba. Por eso van indentadas y en gris --
 *  sumarlas con el total daria el doble. El P&L sigue viendo UNA linea de
 *  Rooms, porque 0115 y 0116 cuelgan de 0110. */
interface SetRooms extends Medible { key: string; nombre: string; }

interface RoomStats extends Medible {
  netFactor: number[];     // factor neto de canales por mes
  /** Vacio cuando hay un solo set: repetir la fila entera no abre nada. */
  sets: SetRooms[];
}

// Tarifas del paquete Classic (rack, se les aplica el net factor de canales).
// Food = Full Board / pax / noche · Tours = San Pedrillo + Caño / pax / estadía ·
// Transport = traslado / pax / estadía.
//
// YA NO ESTÁN ESCRITAS ACÁ. Eran nueve números fijos dentro de esta pantalla y
// son el producto de Corcovado —traslado Sierpe/Drake, San Pedrillo, Isla del
// Caño—: viajaban en el bundle, así que una propiedad nueva abría este checkbook
// con las tarifas de otro hotel y a un clic de guardarlas. Ahora vienen de
// `backend/app/seed_data/<HOTEL_ID>/driver_rates.json`.
//
// Sin semilla el botón queda apagado: llenar doce meses con ceros se ve igual
// que llenarlos bien, y eso es peor que no llenar nada.
const SIN_TARIFAS = {
  food: 0, tours: 0, transport: 0, nightsPerStay: 1, bevRatio: 0,
  retailPct: 0, innoceanaPct: 0, sustRate: 0, sustNonPay: 0,
  // El «% que no consume»: la perilla de holgura del presupuesto.
  //
  // Owner, 2026-11-09, mirando el «% que no paga» de Sustainability: *«este
  // solo aplica a sustainability… sería hacer una para todos los demás»*. Pidió
  // UN recuadro global, no uno por línea.
  //
  // Aplica a las cuatro líneas que se venden POR CONSUMO —Food, Beverage,
  // Tours y Transporte—, que son las que el huésped lleva incluidas y no
  // siempre usa. Rooms no lleva (la noche se cobra igual) y Sustainability
  // tiene la suya, que es otra cosa: un descuento de cobro, no un consumo.
  //
  // Es la palanca honesta para bajar el presupuesto: no toca un precio ni una
  // ocupación —supuestos que después se le exigen a Ventas— sino que dice lo
  // que de verdad dice: que no todo el mundo consume lo que lleva incluido.
  noConsumePct: 0,
};
type DriverRatesUI = typeof SIN_TARIFAS;

/** UI ↔ backend. Los recuadros son camelCase y la columna guarda snake_case. */
const PERILLA_API: Record<keyof DriverRatesUI, PerillaDriver> = {
  food: "food", tours: "tours", transport: "transport",
  nightsPerStay: "nights_per_stay", bevRatio: "bev_ratio",
  retailPct: "retail_pct", innoceanaPct: "innoceana_pct",
  sustRate: "sust_rate", sustNonPay: "sust_non_pay",
  noConsumePct: "no_consume_pct",
};

function aPerillasApi(r: DriverRatesUI): Partial<Record<PerillaDriver, number>> {
  return Object.fromEntries(
    (Object.keys(PERILLA_API) as (keyof DriverRatesUI)[])
      .map(k => [PERILLA_API[k], r[k]]),
  );
}

const num = numeroDeExcel;
function fmtUsd(v: string | number): string {
  const n = typeof v === "string" ? num(v) : v;
  if (!n) return "—";
  const s = "$" + Math.abs(n).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return n < 0 ? `(${s})` : s;
}
function rowTotal(r: RevenueCheckbookRow): number {
  return MONTH_KEYS.reduce((s, mk) => s + num(r[mk]), 0);
}
function totalDe(filas: RevenueCheckbookRow[]): number {
  return filas.reduce((s, r) => s + rowTotal(r), 0);
}
/** $6,764,610 — para los avisos, sin centavos. */
function usd(n: number): string {
  return "$" + (n).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}
/** +$11,431 / −$208,052 */
function usdSigno(n: number): string {
  return (n < 0 ? "−" : "+") + usd(Math.abs(n));
}

const btnStyle = (enabled: boolean): React.CSSProperties => ({
  padding: "7px 16px", fontSize: 13, borderRadius: 5, fontWeight: 600,
  cursor: enabled ? "pointer" : "not-allowed", border: "none",
  background: enabled ? "var(--brand)" : "var(--bg-surface)",
  color: enabled ? "#fff" : "var(--text-disabled)",
});

export default function RevenueCheckbookPage() {
  const tc = useTranslations("common");
  const tm = useTranslations("months");
  const MONTHS = (tm.raw("short") as string[]) ?? MONTHS_FALLBACK;
  const t = useTranslations("revCheckbook");
  const [scenarios, setScenarios] = useState<Scenario[]>([]);
  const [scenarioId, setScenarioId] = usePlanningScenarioConUrl();
  const [rows, setRows] = useState<RevenueCheckbookRow[]>([]);
  const [stats, setStats] = useState<RoomStats | null>(null);
  const [source, setSource] = useState<RevenueSource>("drivers");
  const [pestana, setPestana] = useState<string>("checkbook");
  const [unidad] = useUnidad();
  const PESTANAS: [string, string][] = [
    ["checkbook", t("tabCheckbook")], ["supuestos", t("tabSupuestos")],
    ["ocupacion", t("tabOcupacion")], ["rack", t("tabRack")],
    ["canales", t("tabCanales")], ["neta", t("tabNeta")], ["pax", t("tabPax")],
    ["paquete", t("tabPaquete")], ["spa", t("tabSpa")],
  ];
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [recalc, setRecalc] = useState(false);
  const [dirty, setDirty] = useState(false);
  // El total del año del checkbook como está GUARDADO, para avisar cuánto
  // mueve un guardado cuando la versión lee el checkbook (owner, 2026-12-03).
  const [totalGuardado, setTotalGuardado] = useState(0);
  const [cambios, setCambios] = useState<CambioIngreso[]>([]);
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [rates, setRates] = useState<DriverRatesUI>(SIN_TARIFAS);
  // De dónde salieron las tarifas de arriba, para poder decirlo en pantalla.
  // Sin esto, un recuadro en cero se ve igual venga del paquete o de la nada.
  const [pkgRates, setPkgRates] = useState<PackageDriverRates | null>(null);
  // ¿Las perillas de esta pantalla vienen de algo que alguien guardó, o son
  // todavía el default? Lo dice la pantalla: un recuadro no distingue solo.
  const [ratesGuardadas, setRatesGuardadas] = useState(false);
  const [ratesSave, setRatesSave] = useState<"" | "va" | "ok" | "mal">("");
  // El efecto de carga termina poniendo esto en true. Sin el candado, el
  // `setRates` de la carga se vería igual que un tecleo del usuario y
  // guardaría la semilla como si fuera una decisión suya: a partir de ahí el
  // escenario quedaría congelado contra cualquier cambio del paquete.
  const cargado = useRef(false);
  const pendiente = useRef<{ t: ReturnType<typeof setTimeout>; enviar: () => void } | null>(null);

  // Un recuadro que olvida lo que uno escribió es peor que no tenerlo: invita a
  // poner un supuesto, lo usa una vez y después lo pierde sin avisar. Debounce
  // de 800 ms, la convención del CLAUDE.md §26.9 (auto-save, sin botón).
  const agendarGuardado = useCallback((next: DriverRatesUI, sid: string) => {
    if (pendiente.current) clearTimeout(pendiente.current.t);
    const enviar = () => {
      pendiente.current = null;
      setRatesSave("va");
      saveScenarioDriverRates(sid, aPerillasApi(next))
        .then(() => { setRatesGuardadas(true); setRatesSave("ok"); })
        .catch(() => setRatesSave("mal"));
    };
    pendiente.current = { t: setTimeout(enviar, 800), enviar };
  }, []);

  // Si la pantalla se va con un tecleo a medio camino, se manda igual. Perder
  // el último número escrito por cerrar la pestaña es exactamente el defecto
  // que esto vino a arreglar.
  useEffect(() => () => {
    const pend = pendiente.current;
    if (pend) { clearTimeout(pend.t); pend.enviar(); }
  }, []);

  function tocarPerilla(key: keyof DriverRatesUI, valor: number) {
    const next = { ...rates, [key]: valor };
    setRates(next);
    if (cargado.current && scenarioId && !sel?.is_locked)
      agendarGuardado(next, scenarioId);
  }

  // Las tarifas del botón, en UN solo efecto y con un orden que importa:
  //
  //   1. **La semilla del hotel** (`seed_data/<HOTEL>/driver_rates.json`) — el
  //      piso. Es FIJA por propiedad. Sin ella el botón queda apagado: llenar
  //      doce meses con ceros se ve igual que llenarlos bien, y eso es peor.
  //   2. **El paquete DEL ESCENARIO** pisa la semilla en las cinco que sabe
  //      (Food, Tours, Transporte, Sustainability y las noches). Owner,
  //      2026-10-22: *«llena esto en forma automática de la vista anterior»*.
  //      En el Budget Working 2027 la semilla decía Tours 342 y la pantalla 0,
  //      porque alguien lo había editado a mano y la semilla no tiene dónde
  //      guardar eso.
  //   3. **Lo guardado en ESTE escenario** pisa a las dos. Es lo que el usuario
  //      escribió con la mano, y la mano manda sobre cualquier default.
  //
  // ⚠️ Los tres iban en efectos sueltos y eso era una carrera: el que
  // contestaba último ganaba. Van en uno solo, en secuencia, y `rates` se fija
  // UNA vez al final.
  useEffect(() => {
    if (!scenarioId) return;
    let vivo = true;
    (async () => {
      const r: DriverRatesUI = { ...SIN_TARIFAS };

      // 1 · semilla del hotel
      try {
        const sem = await getDriverRatesSeed();
        const st = sem.tarifas ?? {};
        if (sem.seeded) {
          r.food = st.food ?? 0; r.tours = st.tours ?? 0;
          r.transport = st.transport ?? 0;
          r.nightsPerStay = st.nights_per_stay ?? 1;
          r.bevRatio = st.bev_ratio ?? 0; r.retailPct = st.retail_pct ?? 0;
          r.innoceanaPct = st.innoceana_pct ?? 0;
          r.sustRate = st.sust_rate ?? 0; r.sustNonPay = st.sust_non_pay ?? 0;
        }
      } catch { /* sin semilla: el botón queda apagado y la pantalla lo dice */ }

      // 2 · el paquete del escenario, solo en lo que el paquete sabe. Bebidas,
      // Retail, Innoceana y los dos porcentajes no son inclusiones: no tienen
      // de dónde salir acá y pisarlos con cero sería peor que no tocarlos.
      try {
        const pk = await getPackageDriverRates(scenarioId);
        if (!vivo) return;
        setPkgRates(pk);
        if (pk.disponible) {
          const pt = pk.tarifas;
          r.food = pt.food ?? r.food;
          r.tours = pt.tours ?? r.tours;
          r.transport = pt.transport ?? r.transport;
          r.sustRate = pt.sust_rate ?? r.sustRate;
          r.nightsPerStay = pt.nights_per_stay || r.nightsPerStay;
        }
      } catch { if (vivo) setPkgRates(null); }

      // 3 · lo que se guardó a mano en este escenario
      let guardadas = false;
      try {
        const g = await getScenarioDriverRates(scenarioId);
        if (!vivo) return;
        guardadas = g.guardadas;
        const gt = g.tarifas ?? {};
        (Object.keys(PERILLA_API) as (keyof DriverRatesUI)[]).forEach(k => {
          const v = gt[PERILLA_API[k]];
          if (typeof v === "number") r[k] = v;
        });
      } catch { /* sin guardar: quedan el paquete y la semilla */ }

      if (!vivo) return;
      setRatesGuardadas(guardadas);
      setRates(r);
      cargado.current = true;
    })();
    return () => { vivo = false; cargado.current = false; };
  }, [scenarioId]);

  useEffect(() => {
    (async () => {
      try {
        const all = await getScenarios(HOTEL_ID);
        setScenarios(all);
        // La regla del owner, una sola: `elegir(all, "budget")` = Budget Working
        // 2027. Acá había un año QUEMADO A MANO y, si no aparecía, `all[0]` —
        // que con `/scenarios/` ordenado por año descendente es **Working
        // 2035**. Ver `lib/escenarioPreferido`.
        const budget = elegir(all, "budget") ?? all[0];
        if (!budget) { setError(tc("noScenarios", { hotel: HOTEL_ID })); return; }
        setScenarioId(sharedScenarioOr(budget.id));
      } catch (e: unknown) {
        setError(e instanceof Error ? e.message : t("errorLoadingScenarios"));
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  const load = useCallback(async (sid: string) => {
    setLoading(true); setMsg(null);
    try {
      const [cb, rt, occ, rack, ch] = await Promise.all([
        getRevenueCheckbook(sid), getRoomTypes(HOTEL_ID, sid),
        getOccupancyPct(sid), getRackRates(sid), getChannelsConfig(sid),
      ]);
      // El pax por villa × mes, que es lo que multiplica el motor. Si no viene,
      // se cae al del escenario — pero se cae a un número que al menos existe,
      // no a un 1,8 escrito acá.
      const paxGrid = await getPaxGrid(sid).catch(() => null);
      // La NETA guardada. Se pide aparte y tolerando el fallo a proposito: si
      // el endpoint cae, la pantalla sigue viva con la formula de siempre en
      // vez de quedarse en blanco.
      const netRates = await getNetRates(sid).catch(() => null);
      setRows(cb.lines.map(l => ({ ...l, ...Object.fromEntries(MONTH_KEYS.map(mk => [mk, money2(l[mk])])) })));
      setSource(cb.source);
      setTotalGuardado(totalDe(cb.lines));
      getRevenueChanges(sid).then(setCambios).catch(() => setCambios([]));

      // KPIs de Rooms desde los drivers (mismo calculo que Total Revenue)
      const year = occ.year;
      const closed = new Set(rt.closed_months);
      const unitsById = Object.fromEntries(rt.room_types.map(r => [r.id, r.units]));
      const nf = ch.net_factor.map(v => parseFloat(v) || 0);
      const rackById = Object.fromEntries(rack.rooms.map(r => [r.room_type_id, MONTH_KEYS.map(mk => parseFloat(r[mk]) || 0)]));

      // La tarifa que DE VERDAD usa el motor. Ver `lib/tarifaNeta`: con la
      // formula `rack x factor` las villas valian $0 aca y $1.700 la noche en
      // el P&L, y "Fill from drivers" escribia Room Revenue sin ellas.
      const tarifaNeta = hacerTarifaNeta(netRates, rackById, nf);

      const paxFallback = parseFloat(rt.pax_per_night) || 1.8;
      const paxById: Record<string, number[]> = Object.fromEntries(
        (paxGrid?.filas ?? []).map(f => [f.room_type_id,
          f.meses.map(c => parseFloat(c.pax) || paxFallback)]));

      /** Mide un conjunto de categorias. `ids = null` es el hotel entero.
       *
       *  Una sola cuenta para las cinco metricas y para los tres sets: si cada
       *  bloque se calculara por su lado, la suma de los sets podria dejar de
       *  dar el total sin que nada lo avise. */
      const medir = (ids: Set<string> | null): Medible => {
        const mia = (id: string) => ids === null || ids.has(id);
        const noches = (mi: number) => occ.rooms.map(r => {
          if (closed.has(mi + 1) || !mia(r.room_type_id)) return { id: r.room_type_id, n: 0 };
          const u = unitsById[r.room_type_id] ?? 0;
          return { id: r.room_type_id, n: (parseFloat(r[MONTH_KEYS[mi]]) || 0) * u * daysInMonth(year, mi + 1) };
        });
        return {
          available: MONTHS.map((_m, mi) => rt.room_types.reduce((acc, r) =>
            acc + (closed.has(mi + 1) || !mia(r.id) ? 0 : r.units * daysInMonth(year, mi + 1)), 0)),
          occupied: MONTHS.map((_m, mi) => noches(mi).reduce((acc, x) => acc + x.n, 0)),
          roomRev: MONTHS.map((_m, mi) => noches(mi).reduce((acc, x) => acc + x.n * tarifaNeta(x.id, mi), 0)),
          paxNights: MONTHS.map((_m, mi) => noches(mi).reduce((acc, x) =>
            acc + x.n * (paxById[x.id]?.[mi] ?? paxFallback), 0)),
        };
      };

      // Los SET. Una categoria sin `dept_code` se queda en Standard, que es la
      // familia Rooms: lo que NO fue asignado a un set no desaparece de la
      // vista, se ve donde se nota que falta asignarlo.
      const NOMBRE_SET: Record<string, string> = {
        [SET_VILLAS]: "Villas", [SET_RESIDENCIAS]: "Residencias",
      };
      const ORDEN = [STANDARD, SET_VILLAS, SET_RESIDENCIAS];
      const porSet = new Map<string, RoomType[]>();
      for (const r of rt.room_types) {
        const dc = (r.dept_code || "").trim();
        const k = dc === SET_VILLAS || dc === SET_RESIDENCIAS ? dc : STANDARD;
        porSet.set(k, [...(porSet.get(k) ?? []), r]);
      }
      const sets: SetRooms[] = [...porSet.entries()]
        // Un set sin unidades solo agregaria una fila de ceros.
        .filter(([, tipos]) => tipos.reduce((acc, t) => acc + (t.units || 0), 0) > 0)
        .sort((a, b) => ORDEN.indexOf(a[0]) - ORDEN.indexOf(b[0]))
        .map(([k, tipos]) => ({
          key: k,
          nombre: k === STANDARD ? "Standard" : (NOMBRE_SET[k] ?? k),
          ...medir(new Set(tipos.map(t => t.id))),
        }));

      setStats({ ...medir(null), netFactor: nf, sets: sets.length > 1 ? sets : [] });
      setDirty(false);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : tc("error"));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { if (scenarioId) load(scenarioId); }, [scenarioId, load]);

  // Owner, 2026-12-10: escribió en líneas que la versión calcula con drivers,
  // se guardó como «espejo» y se perdió. En modo drivers solo se escriben las
  // líneas manuales; las demás se ven, con su dueño, pero no se editan.
  function bloqueada(r: RevenueCheckbookRow): boolean {
    return source === "drivers" && !!r.dueno && r.dueno !== "manual" && r.dueno !== "checkbook";
  }

  function setCell(rowIdx: number, mk: MonthKey, value: string) {
    if (rows[rowIdx] && bloqueada(rows[rowIdx])) return;
    setRows(prev => prev.map((r, i) => i === rowIdx ? { ...r, [mk]: value } : r));
    setDirty(true);
  }

  // Excel-style paste: distribute a tab/newline block starting at (rowIdx, monthIdx).
  /** Pegar un bloque de Excel.
   *
   * Usa el enganche COMUN (`manejarPegado` + `repartirPegado`) y no una copia
   * local. Owner, 2026-10-22: pegar ya funcionaba, pero solo si uno
   * seleccionaba el rectangulo EXACTO de numeros. Nadie copia asi: se arrastra
   * sobre la tabla de Excel y viene la columna de nombres y la fila de meses.
   * Eso entraba como dato y los valores quedaban corridos una columna — con un
   * resultado que se ve plausible y nada que avise. El recorte de rotulos vive
   * en `manejarPegado`, asi que esta pantalla lo hereda.
   */
  function handlePaste(rowIdx: number, monthIdx: number, e: React.ClipboardEvent) {
    manejarPegado(e, bloque => {
      setRows(prev => {
        const next = prev.map(r => ({ ...r }));
        repartirPegado(bloque, rowIdx, monthIdx, next.length, MONTH_KEYS.length,
          (f, c, valor) => { if (!bloqueada(next[f])) next[f][MONTH_KEYS[c]] = money2(valor); });
        return next;
      });
      setDirty(true);
    });
  }

  async function handleSave(): Promise<boolean> {
    if (!scenarioId) return false;
    // ⚠️ Owner, 2026-12-03: el checkbook se guardó con el colchón del 7 % y el
    // ingreso del año bajó $208.052 sin que nadie lo viera venir. Si la versión
    // LEE el checkbook, guardar mueve el P&L: se dice cuánto antes de hacerlo.
    const totalNuevo = totalDe(rows);
    const dif = totalNuevo - totalGuardado;
    if (source === "checkbook" && Math.abs(dif) >= 1 &&
        !window.confirm(t("confirmSave", { antes: usd(totalGuardado), despues: usd(totalNuevo), dif: usdSigno(dif) }))) {
      return false;
    }
    setSaving(true); setMsg(null); setError(null);
    try {
      const payload: RevenueBulkRow[] = rows.map(r => ({
        line: r.line,
        ...(Object.fromEntries(MONTH_KEYS.map(mk => [mk, num(r[mk])])) as Record<MonthKey, number>),
      }));
      const res = await saveRevenueCheckbook(scenarioId, payload);
      setDirty(false);
      setTotalGuardado(totalNuevo);
      getRevenueChanges(scenarioId).then(setCambios).catch(() => {});
      setMsg(t("savedN", { n: res.saved }));
      return true;
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : t("errorSaving"));
      return false;
    } finally {
      setSaving(false);
    }
  }

  // Owner, 2026-12-03: con un clic la versión pasó de drivers a checkbook y el
  // ingreso del año bajó $208.052. Ahora, antes de cambiar, se pregunta cuánto
  // mueve, línea por línea; y el botón se pone solo DESPUÉS de que el servidor
  // aceptó (si no es admin y mueve plata, el servidor lo rechaza).
  async function toggleSource(next: RevenueSource) {
    if (!scenarioId || next === source) return;
    setMsg(null); setError(null);
    try {
      const imp = await getRevenueSourceImpact(scenarioId, next);
      const lineas = imp.por_linea
        .slice().sort((a, b) => Math.abs(b.diferencia) - Math.abs(a.diferencia)).slice(0, 8)
        .map(l => `  ${l.linea}: ${usdSigno(l.diferencia)}`).join("\n");
      const texto = t("confirmSource", {
        destino: next === "drivers" ? t("optDrivers") : t("optCheckbook"),
        antes: usd(imp.total_actual), despues: usd(imp.total_nuevo), dif: usdSigno(imp.diferencia),
      }) + (lineas ? "\n\n" + lineas : "");
      if (!window.confirm(texto)) return;
      await setRevenueSource(scenarioId, next);
      setSource(next);
      getRevenueChanges(scenarioId).then(setCambios).catch(() => {});
      setMsg(next === "checkbook" ? t("sourceCheckbookMsg") : t("sourceDriversMsg"));
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : tc("error"));
    }
  }

  async function handleRecalc() {
    if (!scenarioId) return;
    setRecalc(true); setMsg(null);
    try {
      if (dirty && !(await handleSave())) return;
      const aviso = await recalcularYContar(scenarioId, t("plRecalculated"));
      // Volver a leer el checkbook: el recálculo reescribe las líneas que
      // calculan los drivers. Sin esto, después de cambiar un parámetro en
      // una pestaña se seguían viendo los montos de antes.
      await load(scenarioId);
      setMsg(aviso);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : t("errorRecalc"));
    } finally {
      setRecalc(false);
    }
  }

  // ¿Hay con qué llenar? No importa si vino de la semilla o lo digitó el
  // usuario: lo que no puede pasar es llenar doce meses de ceros, que en
  // pantalla se ve idéntico a haberlos llenado bien.
  const hayTarifas = rates.food > 0 || rates.tours > 0 || rates.transport > 0
    || rates.sustRate > 0 || rates.retailPct > 0 || rates.innoceanaPct > 0;

  // Llena Room/Food/Tours/Transport desde los drivers (ocupación → pax-noche).
  // Food = per pax/noche → cantidad = pax-noche. Tours/Transport = per pax/estadía
  // → cantidad = estadías = pax-noche / noches por estadía. Tarifa × net factor del mes.
  function fillFromDrivers() {
    if (!stats || sel?.is_locked) return;
    if (!hayTarifas) {
      setError(t("noRatesToFill"));
      return;
    }
    const { occupied, roomRev, netFactor, paxNights } = stats;
    const np = rates.nightsPerStay || 1;
    // El «% que no consume», la perilla de holgura. Owner, 2026-11-09: *«este
    // solo aplica a sustainability… sería hacer una para todos los demás»*.
    //
    // Se aplica a la CANTIDAD, no a la tarifa: el precio del paquete no cambia:
    // lo que cambia es cuánta gente de verdad usa lo que lleva incluido. Por
    // eso entra una sola vez acá y no en cada recuadro.
    //
    // Las cuatro que lo llevan son las que se venden por consumo. Food lo toma
    // directo y **Beverage lo hereda**, porque sale de Food (`bevRatio %`): un
    // huésped que no se sentó a comer tampoco pidió la bebida de esa comida.
    // Rooms no lleva —la noche se cobra ocupada o no— y Sustainability tiene su
    // propio «% que no paga», que es un descuento de cobro, no un consumo.
    const consume = 1 - (rates.noConsumePct || 0) / 100;
    const food = paxNights.map((pn, i) => pn * rates.food * (netFactor[i] || 0) * consume);
    const vals: Record<string, number[]> = {
      ROOMS: roomRev.slice(),
      FOOD: food,
      ACTIVITIES: paxNights.map((pn, i) => (pn / np) * rates.tours * (netFactor[i] || 0) * consume),
      TRANSPORT: paxNights.map((pn, i) => (pn / np) * rates.transport * (netFactor[i] || 0) * consume),
      BEVERAGE: food.map(f => f * rates.bevRatio / 100),
      RETAIL: roomRev.map(r => r * rates.retailPct / 100),
      INNOCEANA: roomRev.map(r => r * rates.innoceanaPct / 100),
      // Sustainability: **por PAX-noche**, sin net factor, menos el % que no paga.
      //
      // ⚠️ Dos reglas distintas que se confundían en una sola línea:
      //
      //  · **No comisiona.** Owner, 2026-10-22: *«no paga comisión, se cobra en
      //    el hotel»*. Lo paga el huésped en recepción y la agencia no toca esa
      //    plata, así que el net factor NO le aplica. Esto ya estaba bien.
      //  · **Se cobra al 90 %.** Owner, mismo día: *«algunas personas no pagan
      //    entonces le hago un descuento»*. Ese es el recuadro «% que no paga»,
      //    y es un supuesto de cobro, no un precio: por eso vive acá y no en la
      //    tarifa del paquete.
      //
      // Lo que estaba MAL era la cantidad: el paquete lo define «per pax/night»
      // y acá se multiplicaba por noches de HABITACIÓN. Con 1,8 pax por noche
      // eso era 1,8 veces menos. El motor del P&L siempre lo calculó por
      // pax-noche, así que las dos pantallas decían cosas distintas sobre el
      // mismo escenario y ninguna lo avisaba.
      SUSTAINABILITY: paxNights.map(pn =>
        pn * rates.sustRate * (1 - rates.sustNonPay / 100)),
    };
    setRows(prev => prev.map(r => {
      const v = vals[r.line];
      if (!v) return r;
      const upd = { ...r };
      MONTH_KEYS.forEach((mk, i) => { upd[mk] = money2(v[i]); });
      return upd;
    }));
    setDirty(true);
    setMsg(t("filledFromDrivers"));
  }

  const monthTotals = MONTH_KEYS.map(mk => rows.reduce((s, r) => s + num(r[mk]), 0));
  const grandTotal = monthTotals.reduce((s, v) => s + v, 0);
  const sel = scenarios.find(s => s.id === scenarioId);

  // Baja lo que está en pantalla: los KPIs de Rooms y el checkbook completo,
  // con lo que el usuario tenga digitado (no lo último guardado).
  async function bajarExcel() {
    const escenario = sel ? `${sel.type} ${sel.version} ${sel.year}` : "";
    const colsMes = (fmt: ColumnaCuadro["formato"], ultima: string): ColumnaCuadro[] => [
      ...MONTHS.map(m => ({ label: m, ancho: 12, formato: fmt })),
      { label: ultima, ancho: 15, formato: fmt },
    ];
    const cuadros: Cuadro[] = [];

    if (stats) {
      const sum = (a: number[]) => a.reduce((x, v) => x + v, 0);
      // Las mismas cinco metricas de la pantalla, con su apertura por set: el
      // Excel baja LO QUE SE ESTA VIENDO, y eso incluye el corte por set.
      const METRICAS: { label: string; formato?: ColumnaCuadro["formato"]; val: (b: Medible) => (number | null)[] }[] = [
        { label: "Total Rooms Available", val: b => [...b.available, sum(b.available)] },
        { label: "Total Rooms Occupied", val: b => [...b.occupied, sum(b.occupied)] },
        { label: "Total Pax", val: b => [...b.paxNights, sum(b.paxNights)] },
        {
          label: "Occupancy %", formato: "pct",
          // Fraccion, no 12.5: el % en Excel se guarda como 0.125.
          val: b => [...b.occupied.map((v, i) => b.available[i] ? v / b.available[i] : null),
            sum(b.available) ? sum(b.occupied) / sum(b.available) : null],
        },
        {
          label: "ADR", formato: "usd2",
          val: b => [...b.roomRev.map((v, i) => b.occupied[i] ? v / b.occupied[i] : null),
            sum(b.occupied) ? sum(b.roomRev) / sum(b.occupied) : null],
        },
      ];
      // Un bloque por set, igual que la pantalla: encabezado de seccion y
      // debajo sus cinco metricas. Antes iban interleaveadas con sangria, que
      // es justo lo que el owner no queria leer.
      const filasKpi: FilaCuadro[] = [];
      const bloque = (titulo: string | null, b: Medible) => {
        // 13 nulos = los 12 meses + Full Year. Una fila de seccion corta deja
        // el Excel desalineado de ahi para abajo (convencion de total-revenue).
        if (titulo) filasKpi.push({ label: titulo, es_seccion: true, valores: Array(13).fill(null) });
        for (const met of METRICAS)
          filasKpi.push({ label: met.label, formato: met.formato, valores: met.val(b) });
      };
      if (stats.sets.length > 0) {
        bloque("Rooms \u00b7 Total", stats);
        for (const sr of stats.sets) bloque(sr.nombre, sr);
      } else {
        bloque(null, stats);
      }
      cuadros.push({
        titulo: t("xlsRoomsTitle"),
        subtitulo: escenario || undefined,
        hoja: "Rooms KPIs",
        columnas: [{ label: "Rooms", ancho: 30, formato: "texto" }, ...colsMes("num", "Full Year")],
        filas: filasKpi,
      });
    }

    // Celda vacía en pantalla = celda vacía en el Excel. Un cero digitado sí es cero.
    const celda = (v: string) => (v ?? "").toString().trim() === "" ? null : num(v);
    const filas: FilaCuadro[] = rows.map(r => ({
      label: r.account ? `${r.account} · ${r.label}` : r.label,
      valores: [...MONTH_KEYS.map(mk => celda(r[mk])), rowTotal(r)],
    }));
    filas.push({ label: "TOTAL REVENUE", es_total: true, valores: [...monthTotals, grandTotal] });

    cuadros.push({
      titulo: t("xlsCheckbookTitle"),
      subtitulo: [escenario, `${t("plSource")} ${source === "checkbook" ? "Checkbook" : "Drivers"}`]
        .filter(Boolean).join(" · "),
      hoja: "Revenue Checkbook",
      columnas: [{ label: tc("line"), ancho: 34, formato: "texto" }, ...colsMes("usd2", tc("total"))],
      filas,
    });

    try {
      await bajarCuadros("Revenue_Checkbook", cuadros);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : t("excelFailed"));
    }
  }

  return (
    <div className="pag pag-ancha" style={{ padding: 24 }}>
      <IrA esc={scenarioId} />
      <div style={{ display: "flex", alignItems: "baseline", gap: 16, flexWrap: "wrap" }}>
        <h1 style={{ fontSize: 20, fontWeight: 700, color: "var(--text-primary)" }}>
          {t("title")}
        </h1>
        <select
          value={scenarioId}
          onChange={e => setScenarioId(e.target.value)}
          className="fin-input"
          style={{ minWidth: 220 }}
        >
          {scenarios.map(s => (
            <option key={s.id} value={s.id}>
              {s.type} {s.version} {s.year}{s.is_locked ? " 🔒" : ""}
            </option>
          ))}
        </select>
      </div>

      <AvisoLineasObligatorias scenarioId={scenarioId} />

      {/* Owner, 2026-12-10: «¿por qué no haces subtabs acá mismo para cambiarlo
          acá mismo?». Los parámetros que calculan el ingreso de una versión por
          drivers, como pestañas de esta misma pantalla y con ESTA versión. */}
      {source === "drivers" && (
        <div style={{ display: "flex", gap: 2, flexWrap: "wrap", borderBottom: "1px solid var(--border)",
                      margin: "14px 0 12px" }}>
          {PESTANAS.map(([clave, etiqueta]) => (
            <button key={clave} onClick={() => setPestana(clave)}
              style={{ padding: "7px 14px", fontSize: 13, border: "none", cursor: "pointer",
                       background: "transparent", marginBottom: -1,
                       borderBottom: pestana === clave ? "2px solid #2962FF" : "2px solid transparent",
                       color: pestana === clave ? "var(--text-primary)" : "var(--text-secondary)",
                       fontWeight: pestana === clave ? 600 : 400 }}>
              {etiqueta}
            </button>
          ))}
        </div>
      )}

      {source === "drivers" && pestana !== "checkbook" && scenarioId && (
        <div>
          <div style={{ display: "flex", alignItems: "center", gap: 12, marginBottom: 12,
                        fontSize: 12, color: "var(--text-secondary)" }}>
            <span>{t("pestanaNota")}</span>
            <div style={{ flex: 1 }} />
            <button onClick={handleRecalc} disabled={recalc || sel?.is_locked}
              style={btnStyle(!recalc && !sel?.is_locked)}>
              {recalc ? tc("recalc.running") : t("recalcPl")}
            </button>
          </div>
          {msg && <div style={{ color: "var(--accent-green, #1A7F4B)", fontSize: 13, marginBottom: 8 }}>{msg}</div>}
          {/* Los supuestos son de toda la propiedad: con Hotel o Villas elegido, avisar que el selector no filtra acá. */}
          {unidad && (
            <div role="note" style={{ border: "1px solid #F59E0B", background: "rgba(245,158,11,0.10)", borderRadius: 4,
                                      padding: "8px 12px", fontSize: 13, marginBottom: 12, color: "var(--text-primary)" }}>
              ⚠ {t("pestanaTodaPropiedad")}
            </div>
          )}
          {pestana === "supuestos" && <Supuestos scenarioId={scenarioId} bloqueado={sel?.is_locked} />}
          {pestana === "ocupacion" && <OccupancyPanel escenarioFijo={scenarioId} embebido />}
          {pestana === "rack" && <RackRatesPanel escenarioFijo={scenarioId} embebido />}
          {pestana === "canales" && <ChannelsPanel escenarioFijo={scenarioId} embebido />}
          {pestana === "neta" && <NetRatePanel escenarioFijo={scenarioId} embebido />}
          {pestana === "pax" && <PaxPanel escenarioFijo={scenarioId} embebido />}
          {pestana === "paquete" && <PackagesPanel escenarioFijo={scenarioId} embebido />}
          {pestana === "spa" && <SpaBudgetPanel escenarioFijo={scenarioId} embebido />}
        </div>
      )}

      {/* El checkbook queda montado (y con lo que se esté escribiendo) aunque se
          mire otra pestaña. */}
      {unidad && scenarioId && pestana === "checkbook" && (
        <CuadroUnidad scenarioId={scenarioId} unidad={unidad} cual="ingreso" />
      )}
      <div style={{ display: unidad || (source === "drivers" && pestana !== "checkbook") ? "none" : undefined }}>

      {/* Owner, 2026-12-10: «acá hay que quitar botones que no aplican». En una
          versión por drivers el texto de cómo escribir el checkbook, el
          interruptor de fuente, las perillas y «Llenar desde drivers» son de la
          CALCULADORA del modo checkbook: no mueven el P&L y confundían (la
          perilla decía Beverage 32 % con el P&L en 34 %). Solo se muestran en
          modo checkbook; en drivers se dice dónde se cambia cada supuesto. */}
      {source === "checkbook" && (
        <p style={{ color: "var(--text-secondary)", fontSize: 13, marginTop: 6 }}>
          {t.rich("intro", { b: (c: React.ReactNode) => <b>{c}</b> })}
        </p>
      )}

      {/* Source toggle */}
      <div style={{ display: "flex", alignItems: "center", gap: 12, margin: "14px 0" }}>
        <span style={{ fontSize: 13, color: "var(--text-secondary)" }}>{t("plSource")}</span>
        {source === "drivers" ? (
          <span style={{ padding: "6px 14px", fontSize: 13, borderRadius: 6, background: "#2962FF", color: "#fff" }}>
            {t("optDrivers")}
          </span>
        ) : (
        <div style={{ display: "inline-flex", border: "1px solid var(--border)", borderRadius: 6, overflow: "hidden" }}>
          {(["drivers", "checkbook"] as RevenueSource[]).map(opt => (
            <button
              key={opt}
              onClick={() => toggleSource(opt)}
              disabled={sel?.is_locked}
              style={{
                padding: "6px 14px", fontSize: 13, border: "none", cursor: "pointer",
                background: source === opt ? "#2962FF" : "transparent",
                color: source === opt ? "#fff" : "var(--text-secondary)",
              }}
            >
              {opt === "drivers" ? t("optDrivers") : t("optCheckbook")}
            </button>
          ))}
        </div>
        )}
        <div style={{ flex: 1 }} />
        <button onClick={handleSave} disabled={saving || !dirty || sel?.is_locked}
          style={btnStyle(!saving && dirty && !sel?.is_locked)}>
          {saving ? tc("saving") : dirty ? tc("save") : t("saved")}
        </button>
        <button onClick={handleRecalc} disabled={recalc || sel?.is_locked}
          style={btnStyle(!recalc && !sel?.is_locked)}>
          {recalc ? tc("recalc.running") : t("recalcPl")}
        </button>
        <button onClick={bajarExcel} title={t("excelHint")}
          style={{ ...btnStyle(true), background: "transparent", color: "var(--positive)", border: "1px solid var(--positive)" }}>
          ⬇ Excel
        </button>
      </div>

      {source === "drivers" && (
        <div style={{ padding: "10px 14px", marginBottom: 12, borderRadius: 8, fontSize: 13,
                      border: "1px solid var(--border)", background: "var(--bg-surface)",
                      color: "var(--text-secondary)", display: "flex", gap: 14, flexWrap: "wrap", alignItems: "center" }}>
          <span>{t("dondeSeCambia")}</span>
        </div>
      )}

      {/* Llenar desde drivers — solo la calculadora del modo checkbook */}
      {source === "checkbook" && (
      <div style={{
        display: "flex", alignItems: "flex-end", gap: 14, flexWrap: "wrap",
        padding: "12px 14px", marginBottom: 12, borderRadius: 8,
        border: "1px solid var(--border)", background: "var(--bg-surface)",
      }}>
        {([
          ["food", t("drvFood")],
          ["tours", t("drvTours")],
          ["transport", t("drvTransport")],
          ["nightsPerStay", t("drvNightsPerStay")],
          ["bevRatio", t("drvBevRatio")],
          ["retailPct", t("drvRetailPct")],
          ["innoceanaPct", t("drvInnoceanaPct")],
          ["sustRate", t("drvSustRate")],
          ["sustNonPay", t("drvSustNonPay")],
          ["noConsumePct", t("drvNoConsumePct")],
        ] as [keyof typeof rates, string][]).map(([key, label]) => (
          <label key={key} style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: 12, color: "var(--text-secondary)" }}>
            {label}
            <input
              className="fin-input mono"
              type="number"
              value={rates[key]}
              disabled={sel?.is_locked}
              onChange={e => tocarPerilla(key, parseFloat(e.target.value) || 0)}
              style={{ width: 110, textAlign: "right", padding: "4px 6px" }}
            />
          </label>
        ))}
        <button onClick={fillFromDrivers} disabled={!stats || !hayTarifas || sel?.is_locked}
          style={btnStyle(!!stats && hayTarifas && !sel?.is_locked)}>
          {t("fillFromDrivers")}
        </button>
        <span style={{ fontSize: 11, color: "var(--text-disabled)", maxWidth: 320 }}>
          {t("fillHint")}
        </span>

        {/* Que se guardó, y de dónde salió lo que se está viendo.
          *
          * Sin esto los recuadros mienten por omisión en los dos sentidos: un
          * valor tecleado se ve igual que uno que ya se perdió, y un default
          * del paquete se ve igual que una decisión que alguien tomó. */}
        <span style={{ fontSize: 11, display: "flex", alignItems: "center", gap: 6,
                       color: ratesSave === "mal" ? "var(--negative)" : "var(--text-disabled)" }}>
          {ratesSave === "va" && <>● {tc("saving")}</>}
          {ratesSave === "ok" && <span style={{ color: "var(--positive)" }}>✓ {t("ratesSaved")}</span>}
          {ratesSave === "mal" && <>⚠ {t("ratesSaveFailed")}</>}
          {ratesSave === "" && ratesGuardadas && <>✓ {t("ratesFromScenario")}</>}
          {ratesSave === "" && !ratesGuardadas && <>{t("ratesFromDefaults")}</>}
        </span>

        {/* De dónde salieron las tarifas, y el neto que producen.
          *
          * Las dos mitades importan. El origen, porque un recuadro en cero se ve
          * idéntico venga del paquete o de la nada. Y el neto, porque el recuadro
          * guarda el RACK —la fórmula multiplica por el factor del mes— y el
          * precio que se cobra es el otro: sin esto hay que hacer la cuenta de
          * cabeza para saber si la tarifa es la correcta.
          *
          * ⚠️ `sin_casa` es la red de seguridad del reconocimiento por nombre:
          * una inclusión renombrada deja su recuadro vacío, y si eso no se dijera
          * el checkbook se llenaría con menos ingreso sin que nada chillara. */}
        {pkgRates?.disponible && (
          <div style={{ flexBasis: "100%", fontSize: 11, lineHeight: 1.6,
                        color: "var(--text-secondary)", marginTop: 2 }}>
            <span>
              {t("pkgOrigen", { experiencia: pkgRates.experiencia ?? "", noches: pkgRates.nights })}
            </span>
            {pkgRates.detalle.map(d => (
              <span key={d.caja} style={{ marginLeft: 10 }}>
                <b>{d.caja}</b> {fmtUsd(d.rack)} → <span className="mono"
                  style={{ color: "var(--brand)" }}>{fmtUsd(d.neto)}</span>
              </span>
            ))}
            {pkgRates.sin_casa.length > 0 && (
              <div style={{ color: "var(--accent-red, #C0392B)", marginTop: 3 }}>
                ⚠ {t("pkgSinCasa", { lista: pkgRates.sin_casa.join(", ") })}
              </div>
            )}
            {pkgRates.unidad_rara.length > 0 && (
              <div style={{ color: "var(--accent-red, #C0392B)", marginTop: 3 }}>
                ⚠ {pkgRates.unidad_rara.map(u =>
                  t("pkgUnidadRara", { inclusion: u.inclusion, unidad: u.unidad, esperada: u.esperada })
                ).join(" · ")}
              </div>
            )}
          </div>
        )}
      </div>
      )}

      {msg && <div style={{ color: "var(--accent-green, #1A7F4B)", fontSize: 13, marginBottom: 8 }}>{msg}</div>}
      {error && <div style={{ color: "var(--accent-red, #C0392B)", fontSize: 13, marginBottom: 8 }}>{error}</div>}
      {source === "drivers" && (
        <div style={{ fontSize: 12, color: "var(--text-disabled)", marginBottom: 8 }}>
          {t.rich("driversNote", { b: (c: React.ReactNode) => <b>{c}</b> })}
        </div>
      )}

      {loading ? (
        <div style={{ color: "var(--text-secondary)", padding: 24 }}>{tc("loading")}</div>
      ) : (
        <>
        {stats && (() => {
          const sum = (a: number[]) => a.reduce((x, v) => x + v, 0);
          const numCell = (n: number) => Math.round(n).toLocaleString("en-US");
          const pctCell = (ocu: number, av: number) => av ? (ocu / av * 100).toFixed(1) + "%" : "\u2014";
          const adrCell = (rev: number, ocu: number) => ocu ? "$" + (rev / ocu).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : "\u2014";
          const td: React.CSSProperties = { textAlign: "right" };
          const yr: React.CSSProperties = { textAlign: "right", borderLeft: "1px solid var(--border)", fontWeight: 600 };
          // Las cinco metricas, cada una sabiendo medirse sobre CUALQUIER
          // bloque: el hotel entero o un set. Asi la tabla del total y la del
          // set no pueden calcularse distinto.
          const METRICAS: {
            label: string;
            mes: (b: Medible, i: number) => string;
            anio: (b: Medible) => string;
            marca?: boolean;
          }[] = [
            { label: "Total Rooms Available", mes: (b, i) => numCell(b.available[i]), anio: b => numCell(sum(b.available)) },
            { label: "Total Rooms Occupied", mes: (b, i) => numCell(b.occupied[i]), anio: b => numCell(sum(b.occupied)) },
            { label: "Total Pax", mes: (b, i) => numCell(b.paxNights[i]), anio: b => numCell(sum(b.paxNights)) },
            { label: "Occupancy %", marca: true, mes: (b, i) => pctCell(b.occupied[i], b.available[i]), anio: b => pctCell(sum(b.occupied), sum(b.available)) },
            { label: "ADR", marca: true, mes: (b, i) => adrCell(b.roomRev[i], b.occupied[i]), anio: b => adrCell(sum(b.roomRev), sum(b.occupied)) },
          ];

          /* Una TABLA POR SET, no una tabla con las tres mezcladas.
           *
           * Owner, 2026-10-27, viendo la version interleaveada: *"podemos hacer
           * 2 sets, separados (...) no quiero verlo asi todo junto"*. Con las
           * cinco metricas repetidas tres veces en la misma tabla hay que leer
           * el rotulo de CADA fila para saber de quien habla, y comparar dos
           * meses de Villas obliga a saltar dos filas cada vez. Separadas, cada
           * tabla se lee entera y sola.
           *
           * El TOTAL se queda, y primero: para disponibles, ocupadas y pax es
           * la suma de los sets, pero ocupacion% y ADR son promedios
           * PONDERADOS, y ese es el numero que va al P&L y al reporte a duenos.
           * No se puede deducir mirando los dos sets.
           *
           * Sin sets (un hotel sin villas) queda UNA tabla, igual que siempre. */
          const bloques: { titulo: string; b: Medible; total: boolean }[] =
            stats.sets.length > 0
              ? [{ titulo: "Rooms \u00b7 Total", b: stats, total: true },
                 ...stats.sets.map(sr => ({ titulo: sr.nombre, b: sr as Medible, total: false }))]
              : [{ titulo: "Rooms", b: stats, total: true }];

          return (
            <div className="fin-sticky" style={{ overflowX: "auto", marginBottom: 16 }}>
              {bloques.map(bl => (
                <table key={bl.titulo} className="fin-table"
                       style={{ minWidth: 1200, marginBottom: 14 }}>
                  <thead>
                    <tr>
                      <th style={{ textAlign: "left", minWidth: 150,
                                   color: bl.total ? undefined : "#c8a24a" }}>
                        {bl.titulo}
                      </th>
                      {MONTHS.map(m => <th key={m} style={{ textAlign: "right", minWidth: 80 }}>{m}</th>)}
                      <th style={{ textAlign: "right", minWidth: 100, borderLeft: "1px solid var(--border)" }}>Full Year</th>
                    </tr>
                  </thead>
                  <tbody>
                    {METRICAS.map(met => (
                      <tr key={met.label}>
                        <td style={{ textAlign: "left", fontWeight: 500 }}>{met.label}</td>
                        {MONTHS.map((_m, i) => <td key={i} className="mono" style={td}>{met.mes(bl.b, i)}</td>)}
                        <td className="mono" style={met.marca ? { ...yr, color: "var(--brand)" } : yr}>{met.anio(bl.b)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ))}
            </div>
          );
        })()}
        <div className="fin-sticky" style={{ overflowX: "auto" }}>
          <table className="fin-table" style={{ minWidth: 1200 }}>
            <thead>
              <tr>
                <th style={{ textAlign: "left", minWidth: 150 }}>{tc("line")}</th>
                {MONTHS.map(m => <th key={m} style={{ textAlign: "right", minWidth: 80 }}>{m}</th>)}
                <th style={{ textAlign: "right", minWidth: 100, borderLeft: "1px solid var(--border)" }}>Total</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r, ri) => (
                <Fragment key={r.line}>
                <tr>
                  <td style={{ textAlign: "left", fontWeight: 500 }}>
                    {/* La cuenta va al lado del nombre donde la línea ES una
                        cuenta — hoy las tres del Club. Ver el ojo del backend:
                        4500/4501/4502 los comparten tres departamentos, así que
                        el número solo no identifica nada. */}
                    {r.account && (
                      <span className="mono" style={{ color: "var(--text-disabled)", marginRight: 8 }}>
                        {r.account}
                      </span>
                    )}
                    {r.label}
                    {bloqueada(r) && (
                      <span title={t("ownerHint")}
                        style={{ fontSize: 10, marginLeft: 6, padding: "1px 6px", borderRadius: 8,
                                 background: "var(--bg-elevated)", color: "var(--text-secondary)" }}>
                        {r.dueno === "spa" ? t("ownerSpa") : r.dueno === "club" ? t("ownerClub") : t("ownerDrivers")}
                      </span>
                    )}
                  </td>
                  {MONTH_KEYS.map((mk, mi) => (
                    <td key={mk} style={{ padding: "1px 2px" }}>
                      <input
                        className="fin-input mono"
                        value={r[mk]}
                        disabled={sel?.is_locked || bloqueada(r)}
                        title={bloqueada(r) ? t("ownerHint") : undefined}
                        onChange={e => setCell(ri, mk, e.target.value)}
                        onPaste={e => handlePaste(ri, mi, e)}
                        onFocus={e => e.target.select()}
                        style={{ width: "100%", textAlign: "right", padding: "3px 4px" }}
                      />
                    </td>
                  ))}
                  <td className="mono" style={{ textAlign: "right", fontWeight: 600, borderLeft: "1px solid var(--border)" }}>
                    {fmtUsd(rowTotal(r))}
                  </td>
                </tr>
                {/* Room Revenue abierto por set: de donde sale cada dolar.
                    Es read-only y sale de los DRIVERS (noches x neta), no del
                    numero digitado arriba -- el checkbook guarda una sola linea
                    de Rooms y no tiene donde partirla. Si las dos cifras no
                    coinciden se dice abajo, porque una apertura que no cuadra
                    con la linea que abre es peor que no tenerla. */}
                {r.line === "ROOMS" && stats && stats.sets.length > 0 && (() => {
                  const sum = (a: number[]) => a.reduce((x, v) => x + v, 0);
                  const drivers = sum(stats.roomRev);
                  const dif = rowTotal(r) - drivers;
                  const cel: React.CSSProperties = { textAlign: "right", padding: "3px 6px" };
                  return (
                    <>
                      {stats.sets.map(sr => (
                        <tr key={sr.key} style={{ color: "var(--text-secondary)" }}>
                          <td style={{ textAlign: "left", paddingLeft: 26 }}>
                            {sr.nombre}
                            <span style={{ fontSize: 11, color: "var(--text-disabled)", marginLeft: 6 }}>drivers</span>
                          </td>
                          {MONTH_KEYS.map((_mk, mi) => (
                            <td key={mi} className="mono" style={cel}>{fmtUsd(sr.roomRev[mi])}</td>
                          ))}
                          <td className="mono" style={{ textAlign: "right", fontWeight: 500, borderLeft: "1px solid var(--border)" }}>
                            {fmtUsd(sum(sr.roomRev))}
                          </td>
                        </tr>
                      ))}
                      {Math.abs(dif) > 1 && (
                        <tr style={{ color: "#c8a24a" }}>
                          <td colSpan={MONTH_KEYS.length + 2} style={{ textAlign: "left", paddingLeft: 26, fontSize: 12 }}>
                            {t("setsVsDrivers", {
                              drivers: fmtUsd(drivers), linea: fmtUsd(rowTotal(r)), dif: fmtUsd(dif),
                            })}
                          </td>
                        </tr>
                      )}
                    </>
                  );
                })()}
                </Fragment>
              ))}
            </tbody>
            <tfoot>
              <tr style={{ fontWeight: 700, borderTop: "2px solid var(--border)" }}>
                <td style={{ textAlign: "left" }}>TOTAL REVENUE</td>
                {monthTotals.map((t, i) => (
                  <td key={i} className="mono" style={{ textAlign: "right" }}>{fmtUsd(t)}</td>
                ))}
                <td className="mono" style={{ textAlign: "right", borderLeft: "1px solid var(--border)" }}>{fmtUsd(grandTotal)}</td>
              </tr>
            </tfoot>
          </table>
        </div>
        </>
      )}

      {/* Quién movió el ingreso de esta versión, cuándo y cuánto. Owner,
        * 2026-12-03: «como me garantizo que no se repita». */}
      <details style={{ marginTop: 18 }} open={cambios.length > 0 && cambios.length <= 5}>
        <summary style={{ cursor: "pointer", fontSize: 13, color: "var(--text-secondary)" }}>
          {t("historyTitle", { n: cambios.length })}
        </summary>
        {cambios.length === 0 ? (
          <p style={{ fontSize: 12, color: "var(--text-disabled)", margin: "8px 0" }}>{t("historyEmpty")}</p>
        ) : (
          <div className="fin-scroll-x" style={{ marginTop: 8 }}>
            <table className="fin-table" style={{ fontSize: 12 }}>
              <thead>
                <tr>
                  <th style={{ textAlign: "left" }}>{t("histWhen")}</th>
                  <th style={{ textAlign: "left" }}>{t("histWho")}</th>
                  <th style={{ textAlign: "left" }}>{t("histWhat")}</th>
                  <th style={{ textAlign: "right" }}>{t("histBefore")}</th>
                  <th style={{ textAlign: "right" }}>{t("histAfter")}</th>
                  <th style={{ textAlign: "right" }}>{t("histDiff")}</th>
                  <th style={{ textAlign: "left" }}>{t("histDetail")}</th>
                </tr>
              </thead>
              <tbody>
                {cambios.map((c, i) => (
                  <tr key={i}>
                    <td className="mono">{c.cuando ? new Date(c.cuando).toLocaleString() : "—"}</td>
                    <td>{c.quien || "—"}</td>
                    <td>
                      {c.accion === "fuente" || c.accion === "fuente_conector"
                        ? t("histSource", { antes: c.antes, despues: c.despues }) + (c.accion === "fuente_conector" ? " (Claude)" : "")
                        : c.accion === "push" ? t("histPush") : t("histSave")}
                    </td>
                    <td className="mono" style={{ textAlign: "right" }}>{usd(c.total_antes)}</td>
                    <td className="mono" style={{ textAlign: "right" }}>{usd(c.total_despues)}</td>
                    <td className="mono" style={{ textAlign: "right",
                        color: c.diferencia < 0 ? "var(--negative)" : c.diferencia > 0 ? "var(--positive)" : undefined }}>
                      {Math.abs(c.diferencia) < 1 ? "—" : usdSigno(c.diferencia)}
                    </td>
                    <td style={{ color: "var(--text-secondary)", maxWidth: 420 }}>{c.detalle}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </details>
      </div>
    </div>
  );
}
