import { readLocaleCookie, writeLocaleCookie } from "@/lib/locale";
import { writeTemaCookie, type Tema } from "@/lib/tema";
import { HOTEL_ID } from "./hotel";

export const BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api";

const TOKEN_KEY = "finplan_token";
export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem(TOKEN_KEY);
}
export function setToken(t: string | null) {
  if (typeof window === "undefined") return;
  if (t) localStorage.setItem(TOKEN_KEY, t);
  else localStorage.removeItem(TOKEN_KEY);
}
/**
 * El idioma, para que los errores del backend vuelvan en el idioma correcto.
 *
 * Va por header y NO por la cookie: el backend vive en otro dominio
 * (`backend-production-*.up.railway.app`) que el frontend, así que la cookie
 * `finplan_locale` nunca llega hasta allá. Ver `backend/app/errores.py`.
 */
function localeHeader(): Record<string, string> {
  const l = readLocaleCookie();
  return l ? { "Accept-Language": l } : {};
}
// Header de auth para fetch crudos (uploads multipart).
export function authHeaders(): Record<string, string> {
  const t = getToken();
  return { ...(t ? { Authorization: `Bearer ${t}` } : {}), ...localeHeader() };
}
/**
 * URL de descarga (`<a href>`). El token y el IDIOMA van por query.
 *
 * ⚠️ **Un `href` no manda cabeceras.** Por eso el token viaja acá — y desde que
 * el backend arma los Excel en el idioma del usuario (2026-08-19), el idioma
 * tiene el mismo problema: sin esto el archivo sale en el idioma del NAVEGADOR
 * y no en el del selector de la app, y nadie entiende por qué.
 */
/**
 * Baja un archivo protegido PIDIENDOLO, no navegando a una URL con el token.
 *
 * ⚠️ `dlUrl` arma el link con el token que hay **cuando se dibuja la
 * pantalla**, y el token vive 10 minutos. Pasado ese rato el `<a href>` apunta
 * a una URL vencida: el backend contesta 401 en JSON, el navegador lo abre y no
 * baja nada — sin error, sin aviso, sin archivo.
 *
 * Owner, 2026-09-15: *«no baja nada en el upload file»*.
 *
 * Acá el token se lee en el MOMENTO DEL CLIC y el fallo se ve.
 */
export async function bajarArchivo(path: string, nombre?: string, cuerpo?: unknown): Promise<void> {
  const res = await fetch(`${BASE}${path}`, cuerpo === undefined ? { headers: authHeaders() } : {
    method: "POST", headers: { ...authHeaders(), "Content-Type": "application/json" }, body: JSON.stringify(cuerpo),
  });
  if (!res.ok) throw await errorLegible(res);
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  // El nombre que manda el servidor, si lo manda: es el que lleva el mes.
  const cd = res.headers.get("content-disposition") || "";
  const m = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(cd);
  a.download = nombre || (m ? decodeURIComponent(m[1]) : "descarga.xlsx");
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export function dlUrl(path: string): string {
  const t = getToken();
  const q = new URLSearchParams();
  if (t) q.set("token", t);
  const l = readLocaleCookie();
  if (l) q.set("lang", l);
  const s = q.toString();
  return `${BASE}${path}${s ? `?${s}` : ""}`;
}

/**
 * Cambia el token por uno nuevo. La llama el latido de `AuthGate` mientras haya
 * actividad — es lo que convierte los 10 minutos de `TOKEN_TTL` en 10 minutos
 * de INACTIVIDAD y no en un cierre por reloj a mitad del trabajo.
 *
 * No pasa por `apiFetch` a propósito: ese redirige a `/login` ante cualquier
 * 401, y acá un 401 es un caso NORMAL —el token ya venció— que el llamador
 * resuelve solo. Devuelve `false` en vez de arrastrar a nadie fuera de la
 * pantalla en la que está.
 */
export async function refrescarSesion(): Promise<boolean> {
  const t = getToken();
  if (!t) return false;
  try {
    const res = await fetch(`${BASE}/auth/refresh`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${t}` },
    });
    if (!res.ok) return false;
    const { token } = (await res.json()) as { token: string };
    if (!token) return false;
    setToken(token);
    return true;
  } catch {
    // Sin red no se renueva, pero tampoco se cierra la sesión: el token que hay
    // sigue sirviendo hasta que venza, y un corte de wifi de 20 segundos no
    // tiene por qué costarle a nadie lo que estaba escribiendo.
    return false;
  }
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const token = getToken();
  const res = await fetch(`${BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...localeHeader(),
      ...(init?.headers ?? {}),
    },
  });
  if (!res.ok) {
    if (res.status === 401 && typeof window !== "undefined" && !window.location.pathname.startsWith("/login")) {
      setToken(null);
      localStorage.removeItem("finplan_user");
      window.location.href = "/login";
    }
    const text = await res.text();
    // La CLAVE del error viaja aparte del texto: quien necesite DECIDIR segun
    // que error fue no puede mirar la prosa, que cambia de idioma. Ver
    // `backend/app/errores.py`.
    let clave: string | undefined;
    let detail: unknown;
    try { const j = JSON.parse(text); clave = j?.clave; detail = j?.detail; } catch { /* no era JSON */ }
    throw Object.assign(new Error(`API ${res.status}: ${text}`), { clave, detail, status: res.status });
  }
  // ⚠️ **Una respuesta SIN cuerpo no es JSON.**
  //
  // Owner, 2026-09-03, borrando un escenario: «json fallo, no se borro». Se
  // habia borrado — el servidor contesta `204 No Content`, que por definicion
  // no trae cuerpo, y `res.json()` sobre un cuerpo vacio tira «Unexpected end
  // of JSON input». El borrado ya habia ocurrido y el error salia despues, al
  // leer la respuesta: la pantalla mostraba un fallo de algo que funciono.
  //
  // Se mira el 204 y el `content-length: 0` porque no todos los servidores
  // mandan los dos, y basta uno para saber que no hay que parsear.
  if (res.status === 204 || res.headers.get("content-length") === "0") {
    return undefined as T;
  }
  return res.json() as Promise<T>;
}

export const api = {
  get:    <T>(path: string)                => apiFetch<T>(path),
  post:   <T>(path: string, body?: unknown) => apiFetch<T>(path, { method: "POST",  body: JSON.stringify(body) }),
  put:    <T>(path: string, body?: unknown) => apiFetch<T>(path, { method: "PUT",   body: JSON.stringify(body) }),
  patch:  <T>(path: string, body?: unknown) => apiFetch<T>(path, { method: "PATCH", body: JSON.stringify(body) }),
  delete: <T>(path: string)                => apiFetch<T>(path, { method: "DELETE" }),
};

// ── Colaboración (Fase 3): asignación + estados + bloqueo ─────────────────────

export interface SectionRow {
  section: string;
  label: string;
  status: string;            // pending | in_progress | in_review | approved
  locked: boolean;
  assignee: { id: string; name: string; email: string } | null;
}

export interface AssignmentRow {
  section: string; ref: string; label: string; status: string; locked: boolean;
  assignee: { id: string; name: string; email: string } | null;
}

export async function getAssignments(scenarioId: string): Promise<{ scenario_id: string; sections: SectionRow[]; assignments: AssignmentRow[] }> {
  return api.get(`/scenarios/${scenarioId}/assignments/`);
}
export interface Validation { section: string; level: string; message: string; }
export async function getValidations(scenarioId: string): Promise<{ validations: Validation[]; errors: number; warnings: number }> {
  return api.get(`/scenarios/${scenarioId}/validations/`);
}
const refQs = (ref?: string) => (ref ? `?ref=${encodeURIComponent(ref)}` : "");
export async function setAssignee(scenarioId: string, section: string, assigneeId: string | null, ref = "") {
  return api.put(`/scenarios/${scenarioId}/assignments/${section}/assignee/${refQs(ref)}`, { assignee_id: assigneeId });
}
export async function setSectionStatus(scenarioId: string, section: string, status: string, ref = "") {
  return api.patch(`/scenarios/${scenarioId}/assignments/${section}/status/${refQs(ref)}`, { status });
}
export async function setSectionLock(scenarioId: string, section: string, locked: boolean, ref = "") {
  return api.patch(`/scenarios/${scenarioId}/assignments/${section}/lock/${refQs(ref)}`, { locked });
}

// ── Totales de gasto por tipo (command center) ────────────────────────────────

export async function getExpenseTotals(
  scenarioId: string,
): Promise<{ scenario_id: string; payroll: number; cos: number; opex: number }> {
  return api.get(`/scenarios/${scenarioId}/expense-totals/`);
}

// ── Anotaciones: comentarios (narrativa) + Q&A ───────────────────────────────

export interface Annotation {
  id: string; section: string; label: string; ref: string; month: number;
  kind: string; body: string; resolved: boolean; author: string | null; created_at: string | null;
}

export async function getAnnotations(
  scenarioId: string, opts?: { kind?: string; section?: string },
): Promise<{ annotations: Annotation[] }> {
  const p = new URLSearchParams();
  if (opts?.kind) p.set("kind", opts.kind);
  if (opts?.section) p.set("section", opts.section);
  const qs = p.toString() ? `?${p.toString()}` : "";
  return api.get(`/scenarios/${scenarioId}/annotations/${qs}`);
}
export async function addAnnotation(
  scenarioId: string,
  body: { section: string; ref: string; month: number; kind: string; body: string },
): Promise<Annotation> {
  return api.post(`/scenarios/${scenarioId}/annotations/`, body);
}
export async function resolveAnnotation(id: string, resolved: boolean) {
  return api.patch(`/annotations/${id}/resolve/`, { resolved });
}
export async function deleteAnnotation(id: string) {
  return api.delete(`/annotations/${id}/`);
}

// ── Auth (Fase 0) ─────────────────────────────────────────────────────────────

export interface AuthUser {
  id: string; email: string; name: string; role: string; active: boolean;
  /** Preferencia propia. `null` = «usá el idioma del hotel». */
  locale?: string | null;
  /** Paleta propia. `null` = «usá la que viene por defecto». */
  tema?: string | null;
  /** Puede consultar FinPlan desde Claude (claude.ai) con su cuenta. Lo prende un admin. */
  acceso_claude?: boolean;
  /** Puede ver Personal y liquidaciones. Solo viaja a quien lo tiene. */
  acceso_rh?: boolean;
}
/** Vuelve a leer mis permisos: una sesión abierta antes de que me dieran uno no lo sabe. */
export async function releerMiUsuario(): Promise<AuthUser | null> {
  if (!getToken()) return null;
  const u = await api.get<AuthUser>("/auth/me");
  if (typeof window !== "undefined") localStorage.setItem("finplan_user", JSON.stringify(u));
  return u;
}
/** Lo que devuelve /auth/login y /auth/bootstrap: sesión + idioma YA RESUELTO. */
interface SessionResponse { token: string; user: AuthUser; locale?: string; tema?: string }
const USER_KEY = "finplan_user";

export function getStoredUser(): AuthUser | null {
  if (typeof window === "undefined") return null;
  const s = localStorage.getItem(USER_KEY);
  return s ? JSON.parse(s) as AuthUser : null;
}
function persistSession(token: string, user: AuthUser, locale?: string, tema?: string) {
  setToken(token);
  if (typeof window !== "undefined") localStorage.setItem(USER_KEY, JSON.stringify(user));
  // El idioma resuelto pasa a la cookie: el token vive en localStorage y el
  // render del servidor no lo puede leer. Sin esto, las páginas que renderiza
  // el servidor salen siempre en el default. Ver lib/locale.ts.
  writeLocaleCookie(locale);
  // Lo mismo con el tema, y por lo mismo: el `<html data-tema>` lo pone el
  // servidor en `app/layout.tsx`, antes de que exista JavaScript.
  writeTemaCookie(tema);
}
/**
 * Guarda la paleta elegida y sincroniza la cookie.
 *
 * Si el backend falla, el tema igual cambia en esta sesión: nadie se queda
 * mirando un botón que no hace nada porque se cayó la red. Lo que se pierde es
 * que quede guardado, no el cambio. Mismo criterio que el botón ES/EN.
 */
export async function guardarTema(tema: Tema): Promise<void> {
  writeTemaCookie(tema);
  try {
    await api.patch<unknown>("/auth/me/tema", { tema });
  } catch {
    /* sin sesión o backend caído: la cookie ya cambió */
  }
}

export function logout() {
  setToken(null);
  if (typeof window !== "undefined") localStorage.removeItem(USER_KEY);
}

export async function authStatus(): Promise<{ has_users: boolean }> {
  return api.get<{ has_users: boolean }>(`/auth/status`);
}
export async function login(email: string, password: string): Promise<AuthUser> {
  const r = await api.post<SessionResponse>(`/auth/login`, { email, password });
  persistSession(r.token, r.user, r.locale, r.tema);
  return r.user;
}
export async function bootstrapAdmin(email: string, password: string, name: string): Promise<AuthUser> {
  const r = await api.post<SessionResponse>(`/auth/bootstrap`, { email, password, name });
  persistSession(r.token, r.user, r.locale, r.tema);
  return r.user;
}

// ── Idioma de la propiedad (Master Data → Provisionamiento) ───────────────────
export interface HotelLocale { hotel_id: string; default_locale: string; opciones?: string[] }
export async function getHotelLocale(hotelId: string): Promise<HotelLocale> {
  return api.get<HotelLocale>(`/provisioning/${hotelId}/locale/`);
}
export async function setHotelLocale(hotelId: string, locale: string): Promise<HotelLocale> {
  return api.patch<HotelLocale>(`/provisioning/${hotelId}/locale/`, { locale });
}

/** Nombre visible de la propiedad. El `id` no se edita: es la llave del dato. */
export interface HotelIdentidad { id: string; name: string; short_name: string }
/** Renombra el CÓDIGO y arrastra el dato de las 26 tablas que lo llevan. */
export interface RenombreHotel {
  id: string; anterior: string; filas: number; migradas: Record<string, number>;
}
export async function setHotelCodigo(
  hotelId: string, codigo: string,
): Promise<RenombreHotel> {
  return api.patch<RenombreHotel>(`/provisioning/${hotelId}/codigo/`, { codigo });
}
export async function setHotelIdentidad(
  hotelId: string, name: string, short_name: string,
): Promise<HotelIdentidad> {
  return api.patch<HotelIdentidad>(
    `/provisioning/${hotelId}/identidad/`, { name, short_name });
}
export async function listUsers(): Promise<AuthUser[]> {
  return api.get<AuthUser[]>(`/auth/users`);
}
/** El enlace de un solo uso con el que la persona se pone SU clave. */
export interface Invitacion {
  /** Lo que el admin copia y manda. Puede venir relativo si el backend no
   *  tiene `APP_URL`; la pantalla lo completa con su propio origen. */
  url: string;
  vence: string;
  dias: number;
  /** Cuántas invitaciones anteriores quedaron anuladas al emitir ésta. */
  reemplazo: number;
}
export type UsuarioConInvitacion = AuthUser & { invitacion: Invitacion };

/** Crea el usuario SIN contraseña y devuelve su invitación.
 *
 * Owner, 2026-10-25: *«yo mando la invitación y ellos generan sus claves»*.
 * La cuenta nace sin clave utilizable: no se puede entrar con ella hasta que
 * su dueño canjee el enlace. */
export async function createUser(
  email: string, name: string, role: string,
): Promise<UsuarioConInvitacion> {
  return api.post<UsuarioConInvitacion>(`/auth/users`, { email, name, role });
}

/** Emite una invitación nueva para alguien que ya existe.
 *
 * ⚠️ **No le quita la clave que ya usa.** Owner, sobre Blake: *«deja que entre
 * con ambos métodos»*. Sólo canjear el enlace la reemplaza. */
export async function invitarDeNuevo(userId: string): Promise<UsuarioConInvitacion> {
  return api.post<UsuarioConInvitacion>(`/auth/users/${userId}/invitacion`, {});
}

/** ¿Sirve este enlace? Público: lo usa quien todavía no tiene sesión. */
export interface InvitacionAbierta {
  email: string; name: string; es_alta: boolean; largo_minimo: number;
}
export async function verInvitacion(token: string): Promise<InvitacionAbierta> {
  return api.get<InvitacionAbierta>(`/auth/invitacion/${token}`);
}

/** La persona pone su clave y queda adentro. */
export async function canjearInvitacion(
  token: string, password: string,
): Promise<AuthUser> {
  const r = await api.post<SessionResponse>(`/auth/invitacion/${token}`, { password });
  persistSession(r.token, r.user, r.locale, r.tema);
  return r.user;
}
export async function updateUser(
  userId: string,
  patch: { name?: string; role?: string; active?: boolean; password?: string; acceso_claude?: boolean; acceso_rh?: boolean },
): Promise<AuthUser> {
  return api.patch<AuthUser>(`/auth/users/${userId}`, patch);
}

// ── Scenario helpers ──────────────────────────────────────────────────────────

export interface Scenario {
  id: string;
  hotel_id: string;
  year: number;
  type: string;   // "ACTUAL" | "BUDGET" | "FORECAST"
  version: string;
  status: string;
  is_locked: boolean;
  actuals_through: number;  // 0=none, 1-12=month through which actuals override forecast
  corte_fijo?: number | null;  // con valor: el corte no se mueve (owner 2026-12-20)
  is_current_forecast?: boolean;  // el Forecast "Current" (target de uploads + auto-cut)
  source_mode?: string;    // "imported" | "checkbook"
  revenue_source?: string; // "drivers" | "checkbook"
  created_by?: string;
  created_at?: string;
  /** ¿Es un entregable que no se borra? Lo decide el BACKEND —la misma función
   *  que rechaza el DELETE—, así que la pantalla sólo lo obedece.
   *
   *  ⚠️ No deducirlo del nombre. Estuvo escrito tres veces, cada una con su
   *  regex de subcadena, y por eso un `Working-VIEJO` quedaba imborrable. */
  protected?: boolean;
  es_precierre?: boolean;
}

// ── Scenario data operations (planning) ───────────────────────────────────────

export async function setSourceMode(scenarioId: string, mode: "imported" | "checkbook") {
  return api.patch<{ id: string; source_mode: string }>(
    `/scenarios/${scenarioId}/source-mode/`, { source_mode: mode });
}

export async function recalculateScenario(scenarioId: string) {
  return api.post<{
    scenario_id: string; pl_lines: number; status: string;
    // Lo que NO se pudo recalcular (p.ej. escenario sin tipo de cambio).
    avisos?: string[];
    // Lo que el recálculo HIZO (reexpresar colones, repartir el INS…): detalle, no alarma.
    notas?: string[];
  }>(`/pl/${scenarioId}/recalculate/`);
}

/** Ingreso y costo de ventas de una unidad de negocio, mes a mes. */
export interface DetalleUnidad {
  noches: { rooms_available: number; rooms_occupied: number; guests: number; ingreso_habitaciones: number }[];
  ingreso: { linea: string; meses: number[] }[];
  costos: { dept_code: string; dept_name: string; account_code: string; account_name: string;
            modo: string; meses: number[] }[];
}
export async function getUnidad(scenarioId: string, unidad: string) {
  return api.get<DetalleUnidad>(`/unidades/${scenarioId}/${unidad}/`);
}

/** Tablero de servicios compartidos que Villas le paga al Hotel. */
export type BaseReparto = "OCC" | "AVAIL" | "PCT" | "MONTO" | "MARGEN";
export interface CuentaReparto {
  /** "subdepartamento|cuenta" */
  clave: string; dept_code: string; dept_name: string; account_code: string; account_name: string;
  aplica: boolean; meses: number[];
}
export interface FilaRepartoVillas {
  concepto: string; bajo_gop: boolean; tiene_pote: boolean;
  base: BaseReparto; base_propuesta: BaseReparto;
  pct: number; monto_anual: number; active: boolean;
  bruto: number[];
  /** De qué cuentas está hecha la línea. Vacío en las que no se abren (seguro). */
  cuentas: CuentaReparto[];
  /** Solo comida, tours y transporte, por mes: [ingreso, utilidad] del departamento y
   *  el ingreso de Villas. */
  margen: { todo: [number, number][]; villas: number[] } | null;
}
export interface TableroVillas {
  pct_noches: { OCC: number[]; AVAIL: number[] };
  gop_consolidado: number; gop_villas_antes: number;
  filas: FilaRepartoVillas[];
}
export async function getVillasAllocation(scenarioId: string) {
  return api.get<TableroVillas>(`/villas-allocation/${scenarioId}/`);
}
export async function saveVillasAllocation(scenarioId: string, filas: FilaRepartoVillas[]) {
  return api.put<TableroVillas>(`/villas-allocation/${scenarioId}/`, filas.map(
    ({ concepto, base, pct, monto_anual, active, cuentas }) => ({
      concepto, base, pct, monto_anual, active,
      excluidas: cuentas.filter(c => !c.aplica).map(c => c.clave),
    })));
}

export async function getScenarios(
  hotelId: string,
  // ⚠️ Los espejos del Pre-Cierre NO salen por defecto. Un espejo es un ACTUAL
  // del mismo año que el de verdad: si apareciera en los selectores, cada
  // pantalla ofreceria dos versiones del mismo mes. Solo Pre-Closing lo pide.
  // Ver migracion 140.
  incluirPrecierre = false,
): Promise<Scenario[]> {
  const q = incluirPrecierre ? "?incluir_precierre=true" : "";
  const all = await api.get<Scenario[]>(`/scenarios/${q}`);
  return all.filter(s => s.hotel_id === hotelId);
}

export async function getBudgetScenario(hotelId: string, year = 2026): Promise<Scenario | null> {
  const all = await getScenarios(hotelId);
  return all.find(s => s.type === "BUDGET" && s.year === year) ?? null;
}

export async function createScenario(payload: {
  hotel_id?: string;
  year: number;
  type: string;
  version: string;
  tc_default?: number;
  created_by?: string;
}): Promise<Scenario> {
  return api.post<Scenario>(`/scenarios/`, payload);
}

export async function setActualsThrough(
  scenarioId: string,
  month: number,
): Promise<{ id: string; actuals_through: number }> {
  return apiFetch<{ id: string; actuals_through: number }>(
    `/scenarios/${scenarioId}/actuals-through/`,
    { method: "PATCH", body: JSON.stringify({ actuals_through: month }) },
  );
}

export async function markCurrentForecast(
  scenarioId: string,
): Promise<{ id: string; is_current_forecast: boolean }> {
  return apiFetch<{ id: string; is_current_forecast: boolean }>(
    `/scenarios/${scenarioId}/mark-current/`,
    { method: "PATCH" },
  );
}

export async function snapshotForecastMonth(
  sourceId: string,
  month: number,
): Promise<Scenario & { label: string }> {
  return apiFetch<Scenario & { label: string }>(
    `/scenarios/${sourceId}/snapshot-month/?month=${month}`,
    { method: "POST" },
  );
}

/**
 * Qué meses de un escenario ya están cerrados, y si hay foto que los cubra.
 *
 * Es lo que separa los dos caminos de carga: una carga histórica sobre un
 * escenario que YA tiene meses tiene que avisar fuerte ANTES de escribir, no
 * después.
 */
export interface MesesCerrados {
  scenario_id: string;
  escenario: string;
  type: string;
  meses_cerrados: number[];
  tiene_datos: boolean;
  actuals_through: number;
  ultima_foto: { id: string; version: string; mes: number; etiqueta: string } | null;
  meses_cerrados_sin_foto: number[];
}

export async function getMesesCerrados(scenarioId: string): Promise<MesesCerrados> {
  return apiFetch<MesesCerrados>(`/scenarios/${scenarioId}/meses-cerrados/`);
}

/**
 * ¿Se movió algún mes CERRADO desde la última foto? Qué mes, qué línea, cuánto.
 *
 * No impide nada: muestra. Es el aviso barato que reemplaza al candado por
 * grilla —ese cubría lo chico y dejaba abierto el recálculo, que es el agujero
 * grande—. Sin foto previa no hay línea base, y lo dice con esas palabras en vez
 * de inventar una comparación que siempre daría cero.
 */
export interface Divergencia {
  scenario_id: string;
  escenario: string;
  meses_cerrados: number[];
  tolerancia: number;
  hay_foto: boolean;
  foto: { id: string; version: string; mes: number; etiqueta: string; created_at: string | null } | null;
  meses_cerrados_sin_foto: number[];
  diferencias: { mes: number; line_code: string; line_name: string; foto: number; ahora: number; delta: number }[];
  meses_movidos: number[];
  /** Los meses cerrados que la foto SI alcanzo a cubrir: los unicos comparables. */
  meses_comparables: number[];
  veredicto: "sin_meses_cerrados" | "sin_foto" | "foto_anterior_al_cierre" | "sin_cambios" | "cambio_en_mes_cerrado";
  /** El espanol de siempre — RESPALDO. Si hay `mensaje_key`, se prefiere esa. */
  mensaje: string;
  /** Clave dentro de `mesesCerrados`. El motor no puede enterarse del idioma, asi
   *  que nombra el aviso y la pantalla lo redacta. */
  mensaje_key?: "sin_meses_cerrados" | "sin_foto" | "foto_anterior_al_cierre" | "sin_cambios" | "cambio_en_mes_cerrado";
  /** Los numeros y las listas, SUELTOS: `lineas`/`meses` son conteos (el plural se
   *  resuelve con ICU en la pantalla) y `lista` son meses 1..12, que la pantalla
   *  nombra con su propio catalogo. */
  mensaje_params?: { foto?: string; lineas?: number; meses?: number; lista?: number[] };
}

export async function getDivergencia(scenarioId: string): Promise<Divergencia> {
  return apiFetch<Divergencia>(`/scenarios/${scenarioId}/divergencia/`);
}

export async function budgetToForecastCurrent(
  budgetId: string,
): Promise<Scenario & { label: string }> {
  return apiFetch<Scenario & { label: string }>(
    `/scenarios/${budgetId}/to-forecast-current/`,
    { method: "POST" },
  );
}

/**
 * Qué tiene adentro cada escenario, para elegir origen con criterio.
 *
 * Existe porque el aviso llegaba tarde: se elegía origen, se creaba el
 * escenario, se copiaba, y recién ahí salía un «copiadas 0 filas» fácil de
 * pasar por alto — con la copia ya creada y vacía.
 */
export interface InventarioCopia {
  id: string;
  etiqueta: string;
  year: number;
  type: string;
  version: string;
  source_mode: string;
  /** Filas totales, andamiaje incluido. Informativo. */
  filas: number;
  /** Filas que son datos de verdad. Es lo que decide `vacio`. */
  filas_utiles: number;
  /**
   * No sirve como origen de una copia. OJO: no es `filas === 0` — un escenario
   * recién creado ya trae 50 filas de andamiaje (mix de canales, config de
   * Villas, los 12 TC) y el P&L en cero.
   */
  vacio: boolean;
  tiene_mayor: boolean;
  por_dataset: Record<string, number>;
}

export async function getCopyInventory(
  hotelId = HOTEL_ID,
): Promise<{ hotel_id: string; escenarios: InventarioCopia[] }> {
  return apiFetch(`/scenarios/copia/inventario/?hotel_id=${encodeURIComponent(hotelId)}`);
}

/**
 * Copia un escenario entero a otro.
 *
 * NO lleva lista de datasets: la decide el backend, y es la MISMA que clona la
 * foto mensual. Cuando esta función mandaba sus propios 7 datasets, el mayor y
 * el snapshot del P&L se quedaban afuera mientras `source_mode` sí viajaba — y
 * la copia de un origen `imported` daba otros números sin ningún error.
 */
export async function copyScenarioFrom(
  targetId: string,
  sourceId: string,
  // El backend frena si el origen no tiene una sola fila. Se manda `true` solo
  // cuando la pantalla ya se lo preguntó al usuario y dijo que siga igual.
  permitirOrigenVacio = false,
): Promise<{
  target: string; source: string; copied: Record<string, number>;
  source_mode: string; actuals_through: number; avisos: string[];
}> {
  return api.post(`/scenarios/${targetId}/copy-from/${sourceId}/`,
    { replace: true, permitir_origen_vacio: permitirOrigenVacio });
}

export async function setScenarioStatus(
  scenarioId: string,
  status: "draft" | "approved" | "locked",
): Promise<{ id: string; status: string }> {
  return apiFetch<{ id: string; status: string }>(
    `/scenarios/${scenarioId}/status/`,
    { method: "PATCH", body: JSON.stringify({ status }) },
  );
}

// ── Inventario de habitaciones (Units Category) ───────────────────────────────

export interface RoomType {
  id: string;
  code: string;
  sort_order: number;
  name: string;
  short_name: string;
  units: number;
  pax_min: number;
  pax_max: number;
  dept_code: string;
  active: boolean;
}

/** Los SET de categorías: Rooms, Villas, Residencias. Es donde se mide el costo. */
export interface RoomDepartment { dept_code: string; dept_name: string; es_padre: boolean; }
export async function getRoomDepartments(hotelId: string): Promise<RoomDepartment[]> {
  return api.get<RoomDepartment[]>(`/hotels/${hotelId}/room-departments/`);
}

export interface RoomTypesResponse {
  hotel_id: string;
  room_types: RoomType[];
  total_units: number;
  closed_months: number[];   // 1-based months the hotel does not operate
  pax_per_night: string;     // factor de pax por noche ocupada
}

export async function getRoomTypes(hotelId: string, scenarioId?: string): Promise<RoomTypesResponse> {
  const qs = scenarioId ? `?scenario_id=${scenarioId}` : "";
  return api.get<RoomTypesResponse>(`/hotels/${hotelId}/room-types/${qs}`);
}

// ── Master data por escenario (units / meses cerrados / pax por año) ───────────

export interface ScenarioMasterResponse {
  scenario_id: string;
  seeded: boolean;
  room_types: RoomType[];     // incluye units (override del escenario o default)
  closed_months: number[];
  pax_per_night: string;
}

export async function getScenarioMaster(scenarioId: string): Promise<ScenarioMasterResponse> {
  return api.get<ScenarioMasterResponse>(`/scenarios/${scenarioId}/master/`);
}

export async function saveScenarioMaster(
  scenarioId: string,
  body: { closed_months: number[]; pax_per_night: number; units: Record<string, number> },
): Promise<{ saved: boolean }> {
  // POST, no PUT: el backend no acepta PUT aca y contestaba 405, o sea que
  // el Master Data del anio no guardaba nada. Verificado en el OpenAPI de
  // produccion: /scenarios/{id}/master/ -> GET, POST.
  return api.post(`/scenarios/${scenarioId}/master/`, body);
}

export async function setPaxPerNight(
  hotelId: string,
  paxPerNight: number,
): Promise<{ hotel_id: string; pax_per_night: string }> {
  return api.put(`/hotels/${hotelId}/pax-per-night/`, { pax_per_night: paxPerNight });
}

export async function setClosedMonths(
  hotelId: string,
  closedMonths: number[],
): Promise<{ hotel_id: string; closed_months: number[] }> {
  return api.put(`/hotels/${hotelId}/closed-months/`, { closed_months: closedMonths });
}

export async function createRoomType(
  hotelId: string,
  body: { name: string; code?: string; short_name?: string; units?: number; pax_min?: number; pax_max?: number },
): Promise<RoomType> {
  return api.post<RoomType>(`/hotels/${hotelId}/room-types/`, body);
}

export async function updateRoomType(
  hotelId: string,
  roomTypeId: string,
  patch: Partial<Pick<RoomType, "name" | "code" | "short_name" | "units" | "pax_min" | "pax_max" | "sort_order" | "dept_code" | "active">>,
): Promise<RoomType> {
  return api.put<RoomType>(`/hotels/${hotelId}/room-types/${roomTypeId}/`, patch);
}

export async function deleteRoomType(hotelId: string, roomTypeId: string): Promise<{ deleted: boolean }> {
  return api.delete(`/hotels/${hotelId}/room-types/${roomTypeId}/`);
}

// ── Revenue helpers ───────────────────────────────────────────────────────────

export interface MonthlyRevenue {
  month: number;
  year: number;
  rooms: string;
  food: string;
  beverage: string;
  activities: string;
  transport: string;
  sustainability: string;
  spa: string;
  retail: string;
  fnb_misc: string;
  innoceana: string;
  laundry: string;
  total_package: string;
  total_revenue: string;
  rooms_available: number;
  rooms_occupied: string;
  guests: string;
  net_factor: string;
  occupancy_pct: string;
  adr: string;
  revpar: string;
}

// ── Canales de Venta (mix % + comisión % → net factor) ────────────────────────

export interface ChannelRow {
  channel: string;
  label: string;
  mix: string[];    // 12 valores (fracción) Ene..Dic
  comm: string[];   // 12 valores (fracción) Ene..Dic
}

export interface ChannelsConfig {
  scenario_id: string;
  seeded: boolean;            // true = aún no guardado (defaults sugeridos)
  channels: ChannelRow[];
  net_factor: string[];       // 12 valores
}

export async function getChannelsConfig(scenarioId: string): Promise<ChannelsConfig> {
  return api.get<ChannelsConfig>(`/scenarios/${scenarioId}/revenue/channels/config/`);
}

export async function saveChannels(
  scenarioId: string,
  rows: { channel: string; month: number; mix_pct: number; commission_pct: number }[],
): Promise<{ saved: number; scenario_id: string }> {
  return api.put(`/scenarios/${scenarioId}/revenue/channels/bulk/`, rows);
}

// ── Paquete CWL (componentes por pax/noche) ───────────────────────────────────

export interface PackageComponent {
  component: string;
  label: string;
  rate_per_pax_night: string;
  is_commissionable: boolean;
}

export interface PackagesConfig {
  scenario_id: string;
  seeded: boolean;
  components: PackageComponent[];
  bev_food_ratio: string;
}

export async function getPackagesConfig(scenarioId: string): Promise<PackagesConfig> {
  return api.get<PackagesConfig>(`/scenarios/${scenarioId}/revenue/packages/config/`);
}

// Consulta libre sobre el GL. Formato LARGO (una fila por mes) porque el destino
// natural es una tabla dinamica: en formato ancho hay que despivotar primero.
export interface ConsultaFila {
  escenario: string; anio: number; mes: string; mes_num: number;
  dept_code: string; dept_name: string;
  account_code: string; account_name: string;
  clase: string; outlet: string; detalle: string; monto: number;
  linea_pl: string; grupo: string; dept_padre: string; tipo_dept: string;
  position_code: string; position_name: string; employee: string;
}
export interface ConsultaCatalogo {
  conjuntos: { key: string; label: string; nota: string }[];
  columnas: { key: string; label: string; tipo: string }[];
  escenarios: { id: string; label: string; year: number }[];
}

export async function getConsultaCatalogo(): Promise<ConsultaCatalogo> {
  return api.get("/consulta/conjuntos/");
}

export interface ConsultaFiltro {
  conjunto: string; escenarios: string[]; cuenta?: string; dept?: string;
  /** Digitos de clase: "6,7". Vacio = todas. */
  clase?: string;
  /** Codigo de posicion, por prefijo: "0111" o "0111-01". */
  posicion?: string;
  /** Rango de cuentas, inclusive. Se compara como numero, no como texto. */
  cuentaDesde?: string; cuentaHasta?: string;
  mesDesde?: number; mesHasta?: number;
}

function _qs(f: ConsultaFiltro): string {
  const p = new URLSearchParams({
    conjunto: f.conjunto,
    escenarios: f.escenarios.filter(Boolean).join(","),
    cuenta: f.cuenta ?? "", dept: f.dept ?? "", clase: f.clase ?? "",
    posicion: f.posicion ?? "",
    cuenta_desde: f.cuentaDesde ?? "", cuenta_hasta: f.cuentaHasta ?? "",
    mes_desde: String(f.mesDesde ?? 1), mes_hasta: String(f.mesHasta ?? 12),
  });
  return p.toString();
}

export async function correrConsulta(f: ConsultaFiltro): Promise<{
  filas: ConsultaFila[]; cantidad: number; truncado: boolean; total: number;
}> {
  return api.get(`/consulta/?${_qs(f)}`);
}

/** Baja el .xlsx. Va por fetch y no por <a href> porque el endpoint pide token. */
/** El informe operativo de variaciones del mes, en Word.
 *
 * ⚠️ Trae los CUADROS. El analisis sale solo si ya esta escrito para ese mes
 * —owner, 2026-10-08: *«si solo quiero que me generes los cuadros y despues lo
 * subo aca y me lo analizas»*—. El servidor no llama a ningun modelo.
 *
 * Devuelve el cuadre que viene en las cabeceras, para que la pantalla pueda
 * avisar sin volver a preguntar.
 */
export async function bajarInformeOperativo(
  anio: number, mes: number,
): Promise<{ cuadra: boolean; conAnalisis: boolean; gopReporte: string;
             gopMotor: string; analisisVigente: boolean; vigencia: string }> {
  const token = getToken();
  const res = await fetch(`${BASE}/informes/operativo/${anio}/${mes}/`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!res.ok) {
    let msg = `No se pudo armar el informe (HTTP ${res.status})`;
    try {
      const j = await res.json();
      if (j?.detail) msg = typeof j.detail === "string" ? j.detail : j.detail.mensaje;
    } catch { /* el cuerpo no era JSON */ }
    throw new Error(msg);
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = (res.headers.get("Content-Disposition") || "")
    .split("filename=")[1]?.replace(/"/g, "")
    || `Informe_Operativo_${anio}_${mes}.docx`;
  a.click();
  URL.revokeObjectURL(url);
  return {
    cuadra: res.headers.get("X-Informe-Cuadra") === "si",
    conAnalisis: res.headers.get("X-Informe-Con-Analisis") === "si",
    gopReporte: res.headers.get("X-Informe-GOP-Reporte") || "",
    gopMotor: res.headers.get("X-Informe-GOP-Motor") || "",
    // Los cuadros se rehacen solos; el analisis es texto a mano. Si describe
    // otra subida, el documento sale igual y hay que decirlo ANTES de abrirlo.
    analisisVigente: res.headers.get("X-Informe-Analisis-Vigente") !== "no",
    vigencia: decodeURIComponent(
      res.headers.get("X-Informe-Vigencia") || ""),
  };
}

export async function bajarConsultaExcel(f: ConsultaFiltro): Promise<void> {
  const token = getToken();
  const res = await fetch(`${BASE}/consulta/excel/?${_qs(f)}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!res.ok) throw new Error(`No se pudo bajar el Excel (HTTP ${res.status})`);
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `Consulta_${f.conjunto}.xlsx`;
  a.click();
  URL.revokeObjectURL(url);
}

// Gasto por CLASE de cuenta: 6 planilla, 5 costo, 7 opex, 8 propiedad.
// No sale del P&L porque sus lineas estan cortadas por DEPARTAMENTO: sumar los
// OPEX_* no da "todas las 7", porque la planilla y el costo de esos mismos
// departamentos entran en la misma linea. Es otro eje.
export interface GastoMes {
  month: number;
  payroll: number; cost: number; opex: number; property: number; total: number;
}
export interface GastoEscenario {
  scenario_id: string; type: string; version: string; year: number;
  meses: GastoMes[];
  /** Con detalle=true: {clase: {depto o cuenta: [12 meses]}} */
  detalle: Record<string, Record<string, number[]>> | null;
  /** Nombre de cada cuenta 8xxx: una lista de numeros sueltos no dice nada. */
  nombres_cuenta: Record<string, string>;
}

// ── La planilla abierta por CUENTA (owner, 2026-09-10) ───────────────────────
//
// El tercer corte de la planilla. Ya existian por DEPARTAMENTO y por MES; este
// contesta «cuanto pagamos de horas extra este mes» sin sumar a mano
// veintitantos departamentos. Sale de la misma tabla y con el mismo filtro que
// el reporte por departamento, para que los totales peguen.
export interface PlanillaCuenta { account_code: string; nombre: string }
export interface PlanillaPorCuentaEsc {
  scenario_id: string; type: string; version: string; year: number;
  /** {codigo de cuenta: monto} */
  montos: Record<string, number>;
  total: number;
}
// ── La planilla del mes, abierta por DEPARTAMENTO · CUENTA · POSICION ───────
//
// Owner, 2026-09-10: «la posición en las cuentas 6 es el tercer nivel», «eso
// solo para actuales del mes», «y pones el nombre de la posición».
//
// Sale del BORRADOR del Pre-Cierre —lo último subido, sin pasar a Final—, que
// es lo que significa «los actuales del mes» en esta pantalla. No es un total
// nuevo: suma exactamente la planilla del nivel cuenta.
export interface PlanillaPosicionFila {
  dept_code: string; dept_name: string;
  /** El departamento tal como viene de Integrity, antes de traducirlo. */
  depto_integrity: string;
  cuenta: string; cuenta_nombre: string;
  posicion: string;
  /** El NOMBRE del puesto: «FRONT DESK AGENT / RECEPTIONIST». Sale del
   *  catálogo de posiciones; si no está, del propio mayor; y si tampoco, va
   *  vacío y la pantalla muestra el código solo — inventarlo sería peor. */
  posicion_nombre: string;
  /** La descripción cruda del asiento, para el tooltip: la prueba de dónde
   *  salió el número. */
  descripcion: string;
  cuenta_completa: string;
  fila: number;
  monto: number;
  /** Lo mismo en las otras versiones, apareado por cuenta + NOMBRE del puesto.
   *  El Actual trae la posición de Integrity (`501`) y el Budget la del
   *  checkbook (`0112-01`): no comparten códigos, y aparear por número
   *  emparejaría puestos distintos sin fallar. */
  otros: Record<string, number>;
  /** `true` = lo que la planilla tiene y NINGUNA posición cobra: el reparto de
   *  cafetería (6025), que no existe en el mayor de Integrity. Se muestra
   *  rotulado para que el total pegue con Payroll x Cuenta sin inventar plata
   *  por posición. */
  sin_posicion: boolean;
}
export interface PlanillaPorPosicion {
  anio: number; mes: number; precierre_id: string | null;
  subido?: string;
  /** `false` = no hay borrador, o se subió antes de que esto existiera. La
   *  pantalla lo dice en vez de mostrar una tabla vacía, que se leería como
   *  «no hubo planilla». */
  hay_detalle: boolean;
  motivo: string;
  filas: PlanillaPosicionFila[];
  /** Lo calcula el backend. Sumar las filas dibujadas sería otra aritmética.
   *  INCLUYE las líneas sin posición, para que pegue con Payroll x Cuenta. */
  total: number;
  /** El desglose del total, por si hace falta explicarlo. */
  total_con_posicion: number;
  total_sin_posicion: number;
  comparar: {
    scenario_id: string; version: string; total: number;
    /** ⚠️ `false` = esa version NO abre el tercer nivel. Su columna de
     *  sub-linea va VACIA, no en cero: un cero diria «presupuesto cero aca»,
     *  y lo que pasa es que presupuesto al nivel de la cuenta y no mas abajo.
     *  Medido el 2026-10-09: los Forecast 2026 traen el detalle de gasto
     *  vacio y la planilla colgada de la posicion sintetica del GL. */
    abre_detalle?: boolean;
  }[];
  /** Lo que se sabe SIN aparear nombres: por «depto|cuenta» y por depto. El
   *  departamento y la cuenta son los mismos en los dos sistemas, así que
   *  estos totales son exactos aunque el nombre del puesto no coincida. */
  otros_por_cuenta: Record<string, Record<string, number>>;
  otros_por_depto: Record<string, Record<string, number>>;
  /** Lo que una versión tiene y el mes NO. Se muestra: un puesto
   *  presupuestado que este mes no se pagó es justo lo que hay que ver. */
  sin_pareja: { scenario_id: string; version: string; cuenta: string;
                puesto: string; monto: number }[];
}
// ── El gasto del mes, abierto por DEPARTAMENTO · CUENTA · DETALLE ───────────
//
// Owner, 2026-09-10: «el tercer nivel de gastos, 7310-0110-800 ROOMS / LAUNDRY
// AND DRY CLEANING […] un total por cuenta pero el split por detalle» y «un
// total de gasto por departamento».
//
// El gemelo de la planilla por posición: el mismo tercer segmento, que en las
// 6 es el puesto y en las 7 es el detalle del gasto.
export interface GastoDetalleFila {
  detalle: string; nombre: string; cuenta_completa: string;
  fila: number; monto: number;
  /** Lo mismo en las otras versiones, apareado por (depto, cuenta, detalle).
   *  Acá el apareo es EXACTO: el checkbook usa las subcuentas 800-810 y el
   *  tercer nivel de Integrity usa la misma numeración. */
  otros: Record<string, number>;
}
export interface GastoDetalleCuenta {
  cuenta: string;
  filas: GastoDetalleFila[];
  /** El total de la cuenta en cada versión: sale de SU cuenta entera, no de
   *  las filas que aparearon — el checkbook puede tener detalles que el mes no
   *  trajo, y esconderlos haría que la columna no fuera el presupuesto. */
  otros: Record<string, number>;
  /** El total de la CUENTA, del nivel que suma el P&L. Las filas cierran
   *  contra él: cuando no llegan, viene una «(sin detalle)» con la diferencia. */
  total: number;
}
export interface GastoDetalleDepto {
  dept_code: string; dept_name: string;
  cuentas: GastoDetalleCuenta[];
  total: number;
  otros: Record<string, number>;
}
export interface GastoPorDetalle {
  anio: number; mes: number; precierre_id: string | null;
  hay_detalle: boolean; motivo: string;
  departamentos: GastoDetalleDepto[];
  total: number;
  comparar: {
    scenario_id: string; version: string; total: number;
    /** ⚠️ `false` = esa version NO abre el tercer nivel. Su columna de
     *  sub-linea va VACIA, no en cero: un cero diria «presupuesto cero aca»,
     *  y lo que pasa es que presupuesto al nivel de la cuenta y no mas abajo.
     *  Medido el 2026-10-09: los Forecast 2026 traen el detalle de gasto
     *  vacio y la planilla colgada de la posicion sintetica del GL. */
    abre_detalle?: boolean;
  }[];
}
export async function getGastoPorDetalle(
  anio: number, mes: number, scenarioIds: string[] = [],
): Promise<GastoPorDetalle> {
  const ids = scenarioIds.filter(Boolean).join(",");
  return api.get(`/precierre/gasto-por-detalle/${anio}/${mes}/`
    + `?scenarios=${encodeURIComponent(ids)}`);
}

export async function getPlanillaPorPosicion(
  anio: number, mes: number, scenarioIds: string[] = [],
): Promise<PlanillaPorPosicion> {
  const ids = scenarioIds.filter(Boolean).join(",");
  return api.get(`/precierre/planilla-por-posicion/${anio}/${mes}/`
    + `?scenarios=${encodeURIComponent(ids)}`);
}

export async function getPlanillaPorCuenta(
  scenarioIds: string[], mes: number, horizonte: "month" | "ytd" | "full",
): Promise<{ cuentas: PlanillaCuenta[]; escenarios: PlanillaPorCuentaEsc[] }> {
  const ids = scenarioIds.filter(Boolean).join(",");
  return api.get(`/payroll/por-cuenta/?scenarios=${encodeURIComponent(ids)}`
    + `&mes=${mes}&horizonte=${horizonte}`);
}

export async function getGastoPorClase(
  scenarioIds: string[], detalle = false,
): Promise<{
  clases: Record<string, string>;
  escenarios: GastoEscenario[];
  departamentos: Record<string, string>;
}> {
  const ids = scenarioIds.filter(Boolean).join(",");
  return api.get(`/gasto-por-clase/?scenarios=${encodeURIComponent(ids)}&detalle=${detalle}`);
}

// ── A&B abierto en comida / bebida / miscelaneos ──────────────────────────────
//
// El P&L tiene UNA linea para todo el A&B. Este corte vive un nivel mas abajo,
// en la cuenta del mayor, y por eso tiene endpoint propio.
export interface FbMes {
  month: number;
  ing_comida: number; ing_bebida: number; ing_misc: number; ing_total: number;
  cos_comida: number; cos_bebida: number; cos_misc: number; cos_total: number;
}
export interface FbEscenario {
  scenario_id: string; type: string; version: string; year: number; meses: FbMes[];
}
export interface FbDetalle {
  escenarios: FbEscenario[];
  cuentas: { ingreso: { cuenta: string; nombre: string; grupo: string | null }[];
             costo: { cuenta: string; nombre: string; grupo: string | null }[] };
  /** Cuentas de A&B que no cayeron en ningun grupo. Si hay alguna, el desglose
   *  NO suma el total — y por eso se muestran en vez de esconderse. */
  sin_clasificar: string[];
}
// ── Ingreso por linea, calculado desde la CUENTA ──────────────────────────────
//
// El P&L del Actual sale del RESUMEN importado, que es mas grueso que el mayor:
// no tiene la apertura de A&B, ni "Other Rooms Revenue", y mete el ingreso
// miscelaneo dentro de Sustainability. Este endpoint lo calcula desde la cuenta,
// que si tiene todo, y devuelve ademas el total del P&L para poder compararlos.
export interface IngresoMes { month: number; [linea: string]: number }
export interface IngresoEscenario {
  scenario_id: string; type: string; version: string; year: number;
  meses: IngresoMes[];
  pl: { month: number; total_revenues: number }[];
}
export interface IngresoDetalle {
  escenarios: IngresoEscenario[];
  nombres: Record<string, string>;
}
export async function getIngresoDetalle(scenarioIds: string[]): Promise<IngresoDetalle> {
  const ids = scenarioIds.filter(Boolean).join(",");
  return api.get(`/reports/ingreso-detalle/?scenarios=${encodeURIComponent(ids)}`);
}

// ── Estadisticas (cuentas clase 9) ───────────────────────────────────────────
//
// Tabla aparte del catalogo contable, misma puerta en Master Data: una cuenta de
// dinero solo necesita saber a que linea del P&L va; una estadistica necesita
// ademas que unidad mide, por que dimensiones se abre y como se acumula el ano.
export interface CuentaEstadistica {
  code: string; grupo: string; nombre_es: string; nombre_en: string;
  unidad: string; dims: string[]; deptos: string[]; agrega: string;
  legado: string; activa: boolean;
}
export interface CatalogoEstadisticas {
  cuentas: CuentaEstadistica[];
  /** Las horas del mes son días del mes × `horas_dia` (owner 2026-11-10). */
  jornada: { horas_dia: number;
             cierran: string[]; por_encima: string[] };
}
export interface EstadisticasValores {
  scenario: { id: string; type: string; version: string; year: number; status: string };
  nombres: Record<string, string>;
  valores: { account_code: string; month: number; dept_code: string;
             position_code: string; room_type_code: string; value: number;
             origen: string }[];
  /** Posiciones cuyas horas no cierran su mes. Vacio = todas cierran. */
  jornada_descuadres: { dept_code: string; position_code: string;
                        month: number; diferencia: number }[];
}
export async function getCatalogoEstadisticas(): Promise<CatalogoEstadisticas> {
  return api.get("/estadisticas/catalogo/");
}
export async function editarCuentaEstadistica(
  code: string, body: { nombre_es?: string; nombre_en?: string; activa?: boolean },
): Promise<{ ok: boolean }> {
  // POST, no PUT (405). OpenAPI: /estadisticas/catalogo/{code}/ -> POST.
  return api.post(`/estadisticas/catalogo/${encodeURIComponent(code)}/`, body);
}
export async function getEstadisticas(scenarioId: string): Promise<EstadisticasValores> {
  return api.get(`/estadisticas/${scenarioId}/`);
}

// ── Stats de Integrity (clase 9 al mes, desde el Balance de Comprobación) ──
// Owner, 2026-11-10: «la contabilidad manda» · «solo full month». La pantalla
// solo LEE: el dato es el del mayor guardado; en Integrity el nivel 6 es el día
// y el backend lo suma al mes.
export interface StatsIntegrityCuenta {
  clave: string;            // código de Integrity sin el día (6 niveles)
  codigo: string;           // con DD en el lugar del día
  grupo: string;
  concepto: string;
  descripcion: string;
  depto: string;
  depto_nombre: string;
  nivel3: string;
  nivel4: string;
  nivel5: string;
  nivel7: string;
  unidad: string;
  estado_finplan: string;
  en_integrity: boolean;
  nota: string;
  cuenta_ingreso: string;
  meses: (number | null)[];  // 12
  con_dato: boolean;
  total: number;
}
export interface StatsIntegrityGrupo {
  grupo: string;
  concepto: string;
  unidad: string;
  cuentas: number;
  con_dato: number;
  meses: number[];
}
export interface StatsIntegrityVista {
  anio: number;
  hotel: string;
  version_catalogo: string;
  meses_cargados: number[];
  grupos: StatsIntegrityGrupo[];
  cuentas: StatsIntegrityCuenta[];
  fuera_de_catalogo: { clave: string; grupo: string; depto: string; meses: (number | null)[]; total: number }[];
  cuentas_con_dato: number;
}
export async function getStatsIntegrity(anio: number): Promise<StatsIntegrityVista> {
  return api.get(`/stats-integrity/${anio}/`);
}

/** Plan (Budget / Forecast) al lado de Integrity: noches por tipo de habitación
 *  —Rooms 0110, Villas 0115, Residencias 0116—, tratamientos de Spa y kilos. */
type Meses = (number | null)[];
export interface PlanTipoHab {
  codigo: string; nombre: string; n7: string; unidades: number; cuenta: string;
  disponibles: Meses; ocupadas: Meses; pax: Meses; ocupacion: Meses; real_ocupadas: Meses;
}
export interface PlanVsIntegrity {
  anio: number;
  escenario: { id: string; type: string; version: string; year: number; actuals_through: number };
  fuente: "motor" | "forecast_rodante" | "actual" | "actual_sin_tipo";
  habitaciones: { depto: string; rotulo: string; tipos: PlanTipoHab[];
    total: { disponibles: Meses; ocupadas: Meses; pax: Meses; ocupacion: Meses; real_ocupadas: Meses } }[];
  sin_tipo: { disponibles: Meses; ocupadas: Meses } | null;
  spa: { plan: Meses; real: Meses; cuentas: string };
  lavanderia: { plan: { area: string; rotulo: string; cuenta: string; plan: number[] }[];
    real: Record<string, Meses> };
  /** Horas regulares: plan = días del mes × 8 × FTE por depto de planilla; real = 9980.
   *  `horas_por_fte` = las horas de un FTE completo en cada mes (248, 224, 240…). */
  horas?: { horas_por_fte?: Meses; horas_por_fte_real?: Meses;
    deptos: { depto: string; nombre: string; plan: Meses; real: Meses; fte_plan?: Meses; fte_real?: Meses }[];
    total: { plan: Meses; real: Meses; fte_plan?: Meses; fte_real?: Meses } };
}
/** El reporte de FTE por depto y puesto de Integrity (owner, 2026-11-10). */
export interface FtePosicion { depto: string; codigo: string; nombre: string; empleado: string;
  fte: number[]; horas_plan: number[]; revisar: boolean; nota: string; mapeada: boolean }
export interface ReporteFte {
  anio: number;
  escenario: { id: string; type: string; version: string; year: number };
  /** Horas de 1 FTE de cada mes: 9979 del escenario o días del mes × 8. */
  base: number[];
  set_nombres: Record<string, string>; set_formulas: Record<string, string>;
  /** ¿Contabilidad registró alguna hora (9980-9986) ese año? */
  hay_horas: boolean;
  deptos: { depto: string; nombre: string;
    puestos: { puesto: string; nombre: string; revisar: boolean; posiciones: FtePosicion[];
      fte_plan: number[]; horas_plan: number[]; horas: Record<string, Meses>; set: Record<string, Meses> }[];
    sin_puesto: FtePosicion[];
    fte_plan: number[]; horas_plan: number[]; horas: Record<string, Meses>; set: Record<string, Meses> }[];
  total: { fte_plan: number[]; horas_plan: number[]; horas: Record<string, Meses>; set: Record<string, Meses> };
}
export async function getReporteFte(anio: number, scenarioId: string): Promise<ReporteFte> {
  return api.get(`/stats-integrity/${anio}/fte/${scenarioId}/`);
}
export async function getPlanVsIntegrity(anio: number, scenarioId: string): Promise<PlanVsIntegrity> {
  return api.get(`/stats-integrity/${anio}/plan/${scenarioId}/`);
}
/** Baja el archivo. Por fetch y no por <a href> porque el endpoint pide token. */
export async function bajarPlantillaEstadisticas(scenarioId: string): Promise<void> {
  const token = getToken();
  const res = await fetch(`${BASE}/estadisticas/${scenarioId}/plantilla.xlsx`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!res.ok) throw new Error(`No se pudo bajar el archivo (HTTP ${res.status})`);
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `Estadisticas_${scenarioId.slice(0, 8)}.xlsx`;
  a.click();
  URL.revokeObjectURL(url);
}
export async function importarEstadisticas(
  scenarioId: string, archivo: File, dryRun = false,
): Promise<{ ok?: boolean; valores_guardados?: number; filas_con_dato: number }> {
  const form = new FormData();
  form.append("archivo", archivo);
  const token = getToken();
  const res = await fetch(
    `${BASE}/estadisticas/${scenarioId}/importar/?dry_run=${dryRun}`,
    { method: "POST", body: form,
      headers: token ? { Authorization: `Bearer ${token}` } : {} });
  if (!res.ok) {
    const cuerpo = await res.json().catch(() => ({}));
    throw Object.assign(new Error("No se pudo cargar"), { detail: cuerpo.detail });
  }
  return res.json();
}

export async function getFbDetalle(scenarioIds: string[]): Promise<FbDetalle> {
  const ids = scenarioIds.filter(Boolean).join(",");
  return api.get(`/reports/fb-detalle/?scenarios=${encodeURIComponent(ids)}`);
}

// ── Origenes de actuales: el puente cuenta-de-alla -> cuenta-de-aca ───────────
//
// Oxigen y Ojochal llevan la contabilidad en QuickBooks; Corcovado va a traer la
// suya de un backoffice por API. Lo que cambia entre sistemas es el codigo de
// cuenta; el catalogo USALI de este lado no. El puente es DATO, no codigo: por
// eso abrir una propiedad es cargar su mapeo y no un desarrollo.
export interface ReglaOrigen {
  id?: string;
  origen?: string;
  cuenta_origen: string;
  nombre_origen: string;
  dept_origen: string;
  account_code: string;
  dept_code: string;
  outlet: string;
  activo: boolean;
  nota: string;
}

export interface EstadoOrigen {
  origen: string;
  reglas_activas: number;
  listo_para_importar: boolean;
}

export async function getOrigenes(): Promise<{ hotel_id: string; origenes: EstadoOrigen[]; nota: string }> {
  return api.get("/origenes/");
}

export async function getMapeoOrigen(origen: string): Promise<{ origen: string; reglas: ReglaOrigen[] }> {
  return api.get(`/origenes/${origen}/mapeo/`);
}

/** Reemplaza el mapeo ENTERO de ese origen. Se valida antes de borrar. */
export async function guardarMapeoOrigen(
  origen: string, reglas: ReglaOrigen[],
): Promise<{ origen: string; reglas: number }> {
  return api.put(`/origenes/${origen}/mapeo/`, { reglas });
}

// ── Etiquetas de componente, editables por propiedad ──────────────────────────
//
// El CÓDIGO (FOOD, ACTIVITIES, TRANSPORT, SUSTAINABILITY) es fijo: es con lo que
// el motor arma el ingreso y lo rutea al P&L. La ETIQUETA es lo que se lee, y
// cada propiedad la pone como le sirva — «Transportation» es la lancha desde
// Sierpe en Corcovado y puede ser «Traslado aeropuerto» en otro hotel.
export interface ComponentLabelRow {
  code: string; label: string; por_defecto: string; editado: boolean;
}

export async function getComponentLabels(
  hotelId: string, kind = "PACKAGE",
): Promise<{ labels: ComponentLabelRow[] }> {
  return api.get(`/hotels/${hotelId}/component-labels/?kind=${kind}`);
}

/** Etiqueta vacía = volver al texto por defecto. */
export async function updateComponentLabel(
  hotelId: string, code: string, label: string, kind = "PACKAGE",
): Promise<ComponentLabelRow> {
  return api.put(`/hotels/${hotelId}/component-labels/${code}/?kind=${kind}`, { label });
}

export async function savePackages(
  scenarioId: string,
  components: { component: string; rate_per_pax_night: number; is_commissionable: boolean }[],
  bevFoodRatio: number,
): Promise<{ saved: number; scenario_id: string }> {
  return api.put(`/scenarios/${scenarioId}/revenue/packages/bulk/`, {
    components, bev_food_ratio: bevFoodRatio,
  });
}

// ── Package Components (menú + experiencias) ──────────────────────────────────

export interface PkgItem {
  inclusion: string;
  unit: string;
  unit_price: string | null;
  enabled: boolean;
  notes: string;
  category: string;
  qty_mult_single: string;
  qty_mult_double: string;
  info: string;
  /** ¿El canal le cobra comisión? El Sustainability Fee NO: lo paga el huésped
   *  en el hotel. Lo decide el backend para que la regla viva en un solo lugar. */
  comisiona?: boolean;
}
export interface PkgExperienceCfg {
  name: string;
  nights: number;
  days: number;
  /** Cuál alimenta el tab «Package Component Rack and Net Rate». */
  es_base: boolean;
  items: PkgItem[];
}
export interface PackageComponentsConfig {
  scenario_id: string;
  seeded: boolean;
  experiences: PkgExperienceCfg[];
}

export interface PkgItemIn {
  inclusion: string; unit: string; unit_price: number | null; enabled: boolean;
  notes: string; category: string; qty_mult_single: number; qty_mult_double: number; info: string;
}

export async function getPackageComponents(scenarioId: string): Promise<PackageComponentsConfig> {
  return api.get<PackageComponentsConfig>(`/scenarios/${scenarioId}/packages/components/config/`);
}

/** Las tarifas del Revenue Checkbook sacadas del paquete DE ESTE escenario. */
export interface PackageDriverRates {
  disponible: boolean;
  experiencia: string | null;
  nights: number; days: number; factor_neto: number;
  /** RACK — es lo que va al recuadro, porque la fórmula aplica el factor del mes. */
  tarifas: Partial<Record<"food" | "tours" | "transport" | "sust_rate" | "nights_per_stay", number>>;
  /** Lo que se muestra debajo del recuadro. El Sustainability no comisiona: su neto es su rack. */
  neto: Partial<Record<"food" | "tours" | "transport" | "sust_rate", number>>;
  detalle: { caja: string; inclusiones: string[]; rack: number; neto: number }[];
  /** Inclusiones con precio que no encontraron recuadro — un renombre se ve acá. */
  sin_casa: string[];
  unidad_rara: { inclusion: string; unidad: string; esperada: string; caja: string }[];
}
export async function getPackageDriverRates(scenarioId: string): Promise<PackageDriverRates> {
  return api.get<PackageDriverRates>(`/scenarios/${scenarioId}/packages/driver-rates/`);
}

export async function savePackageComponents(
  scenarioId: string,
  // `es_base` = cuál alimenta el tab Rack & Net. Va con el resto porque el
  // guardado reemplaza las experiencias enteras: si no viajara, se perdería.
  experiences: { name: string; nights: number; days: number; es_base: boolean; items: PkgItemIn[] }[],
): Promise<{ saved_experiences: number; saved_items: number }> {
  return api.put(`/scenarios/${scenarioId}/packages/components/bulk/`, { experiences });
}

// ── Rack Rates (rooms only) ───────────────────────────────────────────────────

export interface RackRateRow {
  room_type_id: string;
  code?: string;
  name: string;
  jan: string; feb: string; mar: string; apr: string; may: string; jun: string;
  jul: string; aug: string; sep: string; oct: string; nov: string; dec: string;
}

export interface RackRatesResponse {
  scenario_id: string;
  year: number;
  rooms: RackRateRow[];
}

export async function getRackRates(scenarioId: string): Promise<RackRatesResponse> {
  return api.get<RackRatesResponse>(`/scenarios/${scenarioId}/revenue/rack-rates/`);
}

/** La tarifa NETA guardada, y cuáles de sus celdas puso una persona a mano.
 *
 *  ⚠️ `neto` es lo ALMACENADO, que es lo que lee el motor de ingresos — no
 *  `rack × factor` recalculado en la pantalla. Para las celdas que NO son
 *  manuales las dos cifras coinciden; la distinción importa en las que sí. */
export interface NetRateRow {
  room_type_id: string;
  code?: string;
  name: string;
  neto: Record<MonthKey, string>;
  manual: Record<MonthKey, boolean>;
}

export interface NetRatesResponse {
  scenario_id: string;
  year: number;
  rooms: NetRateRow[];
}

export async function getNetRates(scenarioId: string): Promise<NetRatesResponse> {
  return api.get<NetRatesResponse>(`/scenarios/${scenarioId}/revenue/net-rates/`);
}

/** Fija la neta de una celda, o la suelta para que vuelva a la fórmula.
 *
 *  `netRate = null` SUELTA la celda: el backend la recalcula desde el rack y el
 *  mix del mes en el acto, así que la pantalla muestra de una a qué volvió. */
export async function setNetRateManual(
  scenarioId: string, roomTypeId: string, month: number, netRate: number | null,
): Promise<{ net_rate: string; manual: boolean }> {
  return api.put(
    `/scenarios/${scenarioId}/revenue/net-rates/${roomTypeId}/${month}/`,
    { net_rate: netRate },
  );
}

export type RackRateBulkRow = { room_type_id: string } & Record<MonthKey, number>;

export async function saveRackRates(
  scenarioId: string,
  rows: RackRateBulkRow[],
): Promise<{ saved: number; scenario_id: string }> {
  return api.put(`/scenarios/${scenarioId}/revenue/rack-rates/bulk/`, rows);
}

// ── Ocupación (% por tipo de habitación × mes) ────────────────────────────────

export interface OccPctRow {
  room_type_id: string;
  name: string;
  jan: string; feb: string; mar: string; apr: string; may: string; jun: string;
  jul: string; aug: string; sep: string; oct: string; nov: string; dec: string;
}

export interface OccupancyPctResponse {
  scenario_id: string;
  year: number;
  seeded: boolean;
  rooms: OccPctRow[];
}

export async function getOccupancyPct(scenarioId: string): Promise<OccupancyPctResponse> {
  return api.get<OccupancyPctResponse>(`/scenarios/${scenarioId}/revenue/occupancy-pct/`);
}

export type OccPctBulkRow = { room_type_id: string } & Record<MonthKey, number>;

export async function saveOccupancyPct(
  scenarioId: string,
  rows: OccPctBulkRow[],
): Promise<{ saved: number; scenario_id: string }> {
  return api.put(`/scenarios/${scenarioId}/revenue/occupancy-pct/bulk/`, rows);
}

export async function getMonthlyRevenue(scenarioId: string): Promise<MonthlyRevenue[]> {
  // Backend returns { scenario_id, year, months: [...] } — return the months array.
  const res = await api.get<{ months: MonthlyRevenue[] }>(
    `/scenarios/${scenarioId}/revenue/monthly/`,
  );
  return res.months ?? [];
}

export interface FlowThroughRow { concept: string; variances: number[]; }
export interface FlowThrough { scenario_id: string; comparison_ids: string[]; has_data: boolean; rows: FlowThroughRow[]; }
export async function getFlowThrough(scenarioId: string, month: number, ytd: boolean, compare: string[] = []): Promise<FlowThrough> {
  const cmp = compare.filter(Boolean).map(c => `&compare=${encodeURIComponent(c)}`).join("");
  return api.get<FlowThrough>(`/scenarios/${scenarioId}/flow-through/?month=${month}&ytd=${ytd}${cmp}`);
}

export interface PLByDeptRow {
  group: string; name: string; kind: "operating" | "overhead";
  revenue: number; payroll: number;
  /** opex + cost (como lo muestra el P&L por departamento de siempre; sin repartos). */
  operating: number;
  /** Gasto 7xxx y costo de venta 5xxx por separado. */
  opex: number; cost: number;
  /** Repartos netos entre departamentos (cafetería, lavandería, salarios).
   *  Negativo si el departamento es ORIGEN del reparto. NO está dentro de
   *  `operating`; sí está dentro de la línea OPEX_x del P&L oficial.
   *
   *  Los `alloc_*` lo abren por clase de cuenta destino, porque el reparto no es
   *  un gasto aparte sino planilla/gasto/costo que cambió de departamento: 6xxx
   *  es planilla (salarios 6000, cafetería 6025), 7xxx gasto operativo
   *  (lavandería 7310/7685), 5xxx costo. `alloc_other` es la contracuenta 4999
   *  del crédito, que solo cae en el departamento ORIGEN. Los cuatro suman `alloc`. */
  alloc: number;
  alloc_payroll: number; alloc_opex: number; alloc_cost: number; alloc_other: number;
  total_expenses: number; gop: number;
}
export interface PLByDeptBelowGop {
  rent: number; fees: number; insurance: number; other: number; total_non_op: number;
  ebitda_before_capital: number; capital: number; financial: number; depreciation: number;
  ebt: number; income_taxes: number; net_profit: number;
}
export interface PLByDept {
  scenario_id: string; months: number[]; has_data: boolean;
  departments: PLByDeptRow[]; total_operating_profit: number; total_overhead: number;
  total_gop: number; below_gop: PLByDeptBelowGop;
}
export async function getPLByDept(scenarioId: string, month: number, ytd: boolean): Promise<PLByDept> {
  return api.get<PLByDept>(`/scenarios/${scenarioId}/pl-by-dept/?month=${month}&ytd=${ytd}`);
}

// ── Revenue checkbook (direct USD per line) ───────────────────────────────────

export type RevenueSource = "drivers" | "checkbook";

// Era un `const MONTH_KEYS` del que solo se derivaba este tipo — un arreglo que
// viajaba en el bundle sin que nadie lo leyera en tiempo de ejecución.
export type MonthKey =
  | "jan" | "feb" | "mar" | "apr" | "may" | "jun"
  | "jul" | "aug" | "sep" | "oct" | "nov" | "dec";

export interface RevenueCheckbookRow {
  line: string;
  label: string;
  /** La cuenta contable, cuando la línea ES una cuenta. `null` en las que
   *  agregan varias (Rooms, Food…): poner un código ahí sería mentir. */
  dept: string | null;
  account: string | null;
  /** De dónde sale la línea. En modo checkbook todo es «checkbook» (se escribe
   *  acá). En modo drivers solo las «manual» se escriben acá; las demás las
   *  calcula su pantalla (owner, 2026-12-10: «todo debe ser transparente»). */
  dueno?: "checkbook" | "drivers" | "spa" | "club" | "manual";
  jan: string; feb: string; mar: string; apr: string; may: string; jun: string;
  jul: string; aug: string; sep: string; oct: string; nov: string; dec: string;
}

export interface RevenueCheckbook {
  scenario_id: string;
  year: number;
  source: RevenueSource;
  lines: RevenueCheckbookRow[];
}

export async function getRevenueCheckbook(scenarioId: string): Promise<RevenueCheckbook> {
  return api.get<RevenueCheckbook>(`/scenarios/${scenarioId}/revenue/checkbook/`);
}

export type RevenueBulkRow = { line: string } & Record<MonthKey, number>;

export async function saveRevenueCheckbook(
  scenarioId: string,
  rows: RevenueBulkRow[],
): Promise<{ saved: number; scenario_id: string; total_antes?: number; total_despues?: number; mueve_el_pl?: boolean }> {
  return api.put(`/scenarios/${scenarioId}/revenue/checkbook/bulk/`, rows);
}

export async function setRevenueSource(
  scenarioId: string,
  source: RevenueSource,
): Promise<{ updated: boolean; revenue_source: RevenueSource; total_antes?: number; total_despues?: number }> {
  return api.patch(`/scenarios/${scenarioId}/revenue/source/`, { revenue_source: source });
}

/** Cuánto se movería el ingreso del año si la versión cambia de fuente. No escribe.
 *  Owner, 2026-12-03: el cambio de drivers a checkbook bajó $208.052 sin aviso. */
export interface ImpactoFuente {
  fuente_actual: RevenueSource; fuente_nueva: RevenueSource;
  total_actual: number; total_nuevo: number; diferencia: number;
  por_linea: { linea: string; actual: number; nuevo: number; diferencia: number }[];
}
export async function getRevenueSourceImpact(scenarioId: string, a: RevenueSource): Promise<ImpactoFuente> {
  return api.get<ImpactoFuente>(`/scenarios/${scenarioId}/revenue/source/impacto/?a=${a}`);
}

/** Quién movió el ingreso de la versión, cuándo y cuánto (lo más nuevo primero). */
export interface CambioIngreso {
  cuando: string | null; quien: string; accion: "fuente" | "checkbook" | "push" | "fuente_conector" | string;
  antes: string; despues: string; total_antes: number; total_despues: number; diferencia: number; detalle: string;
}
export async function getRevenueChanges(scenarioId: string, limite = 30): Promise<CambioIngreso[]> {
  return api.get<CambioIngreso[]>(`/scenarios/${scenarioId}/revenue/cambios/?limite=${limite}`);
}

// ── Parámetros de planilla por escenario (CCSS, aguinaldo) ────────────────────

/** Drivers de los conceptos de planilla que salen de una regla, no de digitación. */
export interface PayrollDrivers {
  overtime_pct: string;            // 6001 = S&W × %
  bonus_pct: string;               // 6027 = S&W × %
  vacaciones_rate: string;         // 6023 = BASE × %
  severance_annual_rate: string;   // 6026 = BASE × % ÷ 12
  cafeteria_daily_crc: string;     // 6025 = FTE × días trabajados × ₡/día
  transport_monthly_crc: string;   // 6029 = FTE × ₡/mes
  housing_monthly_crc: string;     // 6028 = FTE × ₡/mes
  other_monthly_crc: string;       // 6030 = FTE × ₡/mes
  ins_annual_crc: string;          // 6022 = monto del año repartido por FTE
  working_days: number[];          // 12 meses
  holidays: number[];              // 12 meses — feriados pagados
  days_off: number[];              // 12 meses — días libres pagados (6002)
  calendar_days: number[];         // 12 meses
}

export interface PayrollParamsResponse extends PayrollDrivers {
  scenario_id: string;
  ccss_rate: string;          // fracción (0.26830)
  aguinaldo_divisor: string;  // 12
  seeded: boolean;
}

export async function getPayrollParams(scenarioId: string): Promise<PayrollParamsResponse> {
  return api.get<PayrollParamsResponse>(`/scenarios/${scenarioId}/payroll/params/`);
}

/** Lo que se borraría al poner una tasa en 0 (el backend contesta 409 sin confirmación). */
export interface ConceptoABorrar { cuenta: string; concepto: string; col: string; meses: number; monto: number; }

export async function savePayrollParams(
  scenarioId: string, ccssRate: number, aguinaldoDivisor: number,
  drivers?: Partial<Record<keyof PayrollDrivers, number | number[]>>,
  confirmarBorrado = false,
): Promise<{ saved: boolean; ccss_rate: string; aguinaldo_divisor: string; aviso?: string; borrados?: string[] }> {
  return api.put(`/scenarios/${scenarioId}/payroll/params/`, {
    ccss_rate: ccssRate, aguinaldo_divisor: aguinaldoDivisor, ...(drivers ?? {}),
    confirmar_borrado: confirmarBorrado,
  });
}

// ── Spa (capture-rate model: pax × capture rate × precio promedio) ─────────────

export interface SpaMonthCfg { month: number; capture_pct: string; }
export interface SpaBudgetResponse {
  scenario_id: string;
  year: number;
  seeded: boolean;
  avg_price: string;
  months: SpaMonthCfg[];
  /** `false` = el escenario arma sus ingresos con drivers y no lee el checkbook,
   *  asi que la linea SPA que se escribe al guardar no llega al P&L. */
  llega_al_pl: boolean; modo_ingresos: string;
  /** Wellness (cuenta 4213, línea WELLNESS → Spa del P&L): doce montos manuales. */
  wellness?: string[];
}

export async function getSpaBudget(scenarioId: string): Promise<SpaBudgetResponse> {
  return api.get<SpaBudgetResponse>(`/scenarios/${scenarioId}/revenue/spa/`);
}

export async function saveSpaBudget(
  scenarioId: string,
  avgPrice: number,
  months: { month: number; capture_pct: number; revenue: number }[],
  wellness?: number[],   // Wellness (cuenta 4213): doce montos manuales, enero primero
): Promise<{ saved: boolean; scenario_id: string; spa_total: string; wellness_total?: string;
             llega_al_pl?: boolean; modo_ingresos?: string }> {
  return api.put(`/scenarios/${scenarioId}/revenue/spa/bulk/`, { avg_price: avgPrice, months, wellness });
}

export async function updateRackRate(
  scenarioId: string,
  roomTypeId: string,
  month: number,
  rackRate: number,
): Promise<void> {
  await api.put(`/scenarios/${scenarioId}/revenue/rate-cards/${roomTypeId}/${month}/`, { rack_rate: rackRate });
}

export async function updateOccupancy(
  scenarioId: string,
  roomTypeId: string,
  month: number,
  roomsOccupied: number,
): Promise<void> {
  await api.put(`/scenarios/${scenarioId}/revenue/occupancy/${roomTypeId}/${month}/`, { rooms_occupied: roomsOccupied });
}

// ── Historical KPI helpers ────────────────────────────────────────────────────

export interface HistoricalKpi {
  hotel_id: string;
  year: number;
  month: number;
  room_type_id: number;
  rooms_available: number;
  rooms_occupied: string;
  guests: string;
  occupancy_pct: string;
  adr_usd: string;
  revpar_usd: string;
  revenue_usd: string;
  source: string;
}

export async function getHistoricalKpis(hotelId: string, year?: number): Promise<HistoricalKpi[]> {
  const qs = year ? `?year=${year}` : "";
  return api.get<HistoricalKpi[]>(`/hotels/${hotelId}/historical/${qs}`);
}

// ── Payroll helpers ───────────────────────────────────────────────────────────

export interface Dept { dept_code: string; dept_name: string; }

export interface ConceptEntry {
  id: string; month: number;
  c6000_sw: number; c6001_overtime: number; c6002_day_off: number;
  c6003_working_holiday: number; c6010_commissions: number;
  c6024_vacations_taken: number; c6027_incentive_bonus: number;
  c6020_ccss: number; c6021_aguinaldo: number; c6004_disabilities: number;
  c6022_occ_hazard: number; c6023_vacation_prov: number;
  c6025_cafeteria: number; c6026_severance: number;
  c6028_housing: number; c6029_transport: number; c6030_other: number;
  c6031_contract_labour?: number;
  total: number;
}

export interface Position {
  id: string; dept_code: string; dept_name: string;
  position_code: string; position_name: string;
  employee_name: string; employee_type: string;
  salary_amount: number; salary_currency: string;
  /** Contract Labour: su salario va a 6031 y no genera cargas. */
  contract_labour?: boolean;
  categoria?: string; subcategoria?: string;
  months: { month: number; fte: number; entry: ConceptEntry | null }[];
}

export interface DeptCheckbook {
  scenario_id: string; dept_code: string; positions: Position[];
}

export interface DeptSummaryMonth {
  month: number;
  c6000: number; c6001: number; c6002: number; c6003: number;
  c6010: number; c6024: number; c6027: number; base: number;
  c6020: number; c6021: number; c6004: number; c6022: number;
  c6023: number; c6025: number; c6026: number; c6028: number;
  c6029: number; c6030: number; c6031?: number; total: number;
}

export interface FteReportRow {
  dept_code: string; dept_name: string;
  position_id: string; position_name: string; employee_name: string;
  fte_by_month: number[];  // index 0 = Jan
  /** Contract Labour: tiene FTE pero es externo — va aparte del headcount. */
  contract_labour?: boolean;
}

export async function getPayrollDepts(scenarioId: string): Promise<Dept[]> {
  const r = await api.get<{ depts: Dept[] }>(`/payroll/${scenarioId}/depts/`);
  return r.depts;
}

export async function getDeptCheckbook(scenarioId: string, deptCode: string): Promise<DeptCheckbook> {
  return api.get<DeptCheckbook>(`/payroll/${scenarioId}/dept/${deptCode}/`);
}

export async function getDeptSummary(scenarioId: string, deptCode: string): Promise<DeptSummaryMonth[]> {
  const r = await api.get<{ monthly: DeptSummaryMonth[] }>(`/payroll/${scenarioId}/dept/${deptCode}/summary/`);
  return r.monthly;
}

export async function getAllPositions(scenarioId: string): Promise<Position[]> {
  const depts = await getPayrollDepts(scenarioId);
  const all: Position[] = [];
  for (const d of depts) {
    const cb = await getDeptCheckbook(scenarioId, d.dept_code);
    all.push(...cb.positions);
  }
  return all;
}

export interface PayrollRow {
  dept_code: string; dept_name?: string;
  position_code?: string; position_name: string;
  employee_name?: string; salary_amount?: string | number; salary_currency?: string;
  [fte: string]: string | number | undefined;  // fte_jan..fte_dec
}

// Replace the whole roster (structure + values)
export async function bulkPayroll(scenarioId: string, rows: PayrollRow[]) {
  return api.put<{ imported: number }>(`/payroll/${scenarioId}/bulk/`, rows);
}

// Update salary/FTE only, matched by person (no structural change)
export async function updateSalaries(scenarioId: string, rows: PayrollRow[]) {
  return api.put<{ updated: number; unmatched: unknown[] }>(`/payroll/${scenarioId}/salaries/`, rows);
}

// Owner report → styled .xlsx. The frontend supplies the already-computed
// numbers (KPIs come from drivers) so the sheet matches the screen exactly.
export type OwnerReportExcelPayload = {
  scenario_label: string;
  kpis: { occ_pct: number; adr: number; revpar: number; pax: number };
  pl_rows: { label: string; value: number; strong: boolean }[];
  notes: { section: string; ref: string; month_name: string; body: string }[];
};
export async function downloadOwnerReportExcel(
  scenarioId: string, payload: OwnerReportExcelPayload,
): Promise<Blob> {
  const base = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api";
  const res = await fetch(`${base}/scenarios/${scenarioId}/owner-report/excel/`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...authHeaders() },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(`API ${res.status}: ${await res.text()}`);
  return res.blob();
}

// Download the locked payroll Excel (only salary + FTE editable) as a Blob
// `categoria`: "Operaciones", "Administrativo", "Gerencial" o varias separadas por
// coma; vacío = todas. Un Excel bajado filtrado, al subirlo, reemplaza SOLO las
// posiciones de esa Categoria (las demás del depto no se tocan).
// `filtro`: "cat:Operaciones" (Categoria) o "sub:On Property" (SubCategoria);
// vacío = todo. Sin prefijo se toma como Categoria.
export async function downloadPayrollExcel(scenarioId: string, filtro = ""): Promise<Blob> {
  const base = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api";
  const [clave, valor] = filtro.startsWith("sub:") ? ["subcategoria", filtro.slice(4)]
    : ["categoria", filtro.replace(/^cat:/, "")];
  const q = valor ? `?${clave}=${encodeURIComponent(valor)}` : "";
  const res = await fetch(`${base}/payroll/${scenarioId}/export/excel/${q}`, { headers: authHeaders() });
  if (!res.ok) throw new Error(`API ${res.status}: ${await res.text()}`);
  return res.blob();
}

// Los 17 conceptos YA CALCULADOS, un tab por departamento.
// ⚠️ Es un REPORTE, no la plantilla: no se vuelve a subir. La que se sube es
// `downloadPayrollExcel` de arriba, que trae posiciones y FTE.
export async function bajarConceptosPorDepto(scenarioId: string): Promise<Blob> {
  const base = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api";
  const res = await fetch(`${base}/payroll/${scenarioId}/conceptos/excel/`, { headers: authHeaders() });
  if (!res.ok) throw new Error(`API ${res.status}: ${await res.text()}`);
  return res.blob();
}

// Upload the filled payroll Excel (multipart) → re-applies salary + FTE
export async function uploadPayrollExcel(scenarioId: string, file: File) {
  const base = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api";
  const fd = new FormData();
  fd.append("file", file);
  const res = await fetch(`${base}/payroll/${scenarioId}/import/excel/`, { method: "POST", body: fd, headers: authHeaders() });
  if (!res.ok) throw new Error(`API ${res.status}: ${await res.text()}`);
  return res.json() as Promise<{ imported?: number; ignored_depts?: string[]; note?: string }>;
}

// Agrega N personas SIN tocar el resto de la planilla. No usar `bulkPayroll`
// para esto: reemplaza la planilla entera y se lleva los conceptos digitados.
export async function addPositions(scenarioId: string, body: {
  dept_code: string; dept_name?: string; position_name: string;
  position_code?: string; count: number;
  salary_amount?: number; salary_currency?: string; contract_labour?: boolean;
}) {
  return api.post<{ created: number; codes: string[]; ids: string[] }>(
    `/payroll/${scenarioId}/positions/add/`, body);
}

export async function getNextPositionCode(scenarioId: string, dept: string, count = 1) {
  return api.get<{ dept: string; codes: string[]; usados: number }>(
    `/payroll/${scenarioId}/next-position-code/?dept=${encodeURIComponent(dept)}&count=${count}`);
}

// ── Provisionamiento: qué departamentos usa cada propiedad ─────────────────
export interface ProvDim {
  /** Prendido = NADIE del paquete está apagado en esta dimensión. */
  enabled: boolean;
  aplica: boolean;
  /** Líneas cargadas en TODO el paquete, en todos los escenarios. */
  datos: number;
  /** Los del paquete que están apagados. Con una madre sola es ella misma. */
  apagados: string[];
  /** Unos apagados y otros no: la regla nueva no puede expresarlo. */
  mixto: boolean;
  /** Cuántos del paquete llevan esta dimensión. */
  miembros: number;
}
/** Un miembro del paquete de una madre: ella misma, sus hijos funcionales y
 *  sus sets de producto (Villas, Residencias). */
export interface ProvMiembro {
  dept_code: string; dept_name: string; room_set: boolean; es_madre: boolean;
}
/** Una fila de la matriz = un departamento MADRE con todo su paquete. Los
 *  hijos no tienen fila propia: se provisiona la madre y arrastra el paquete. */
export interface ProvDeptRow {
  dept_code: string; dept_name: string; name_en: string;
  pl_kind: string; pl_group: string; parent_dept_code: string;
  is_revenue_dept: boolean; is_allocation_source: boolean; room_set: boolean;
  paquete: ProvMiembro[];
  dims: Record<string, ProvDim>;
  datos_totales: number;
}
export interface ProvMatrix {
  hotel_id: string; hotel_name: string;
  dimensiones: { key: string; label: string }[];
  rows: ProvDeptRow[];
  /** Casillas apagadas guardadas (a nivel de departamento suelto, incluidos
   *  hijos: es lo que hay en la base, no lo que se puede tocar hoy). */
  apagados: number;
  /** 39 — el catálogo entero. */ total_departamentos: number;
  /** 23 — las filas de esta matriz. */ total_madres: number;
  /** Casillas donde la madre y sus hijos NO coinciden. Son estados que la regla
   *  nueva no puede representar; se muestran y no se tocan. */
  mixtos: number;
}
export async function getProvisioningHotels(): Promise<{
  hotels: { id: string; name: string; apagados: number; default_locale: string }[] }> {
  return api.get(`/provisioning/hotels/`);
}
export async function getProvisioningDepts(hotelId: string): Promise<ProvMatrix> {
  return api.get<ProvMatrix>(`/provisioning/${hotelId}/departments/`);
}
/** `rows` lleva SOLO departamentos madre: el backend abre cada uno en su
 *  paquete completo. Mandar un hijo devuelve 422. */
export async function saveProvisioningDepts(
  hotelId: string,
  rows: { dept_code: string; dimension: string; enabled: boolean; notes?: string }[],
  force = false,
): Promise<{ ok: boolean; apagados: number; prendidos: number;
             casillas: number; recibidas: number;
             con_datos: { dept_code: string; dimension: string; lineas: number }[] }> {
  return api.put(`/provisioning/${hotelId}/departments/`, { rows, force });
}
export async function copiarProvisioning(hotelId: string, origenId: string) {
  return api.post<{ ok: boolean; copiadas: number; reemplazadas: number }>(
    `/provisioning/${hotelId}/copiar-de/${origenId}/`);
}

// ── Reporte de planilla por código de posición ─────────────────────────────
export interface PayrollPositionRow {
  position_id: string; position_code: string; position_name: string;
  employee_name: string; dept_code: string; dept_name: string;
  salary_amount: number; salary_currency: string;
  fte: number[]; fte_prom: number;
  anual: Record<string, number>;
  meses: Record<string, number[]>;
  devengado: number; cargas: number; beneficios: number; costo: number;
}
export interface PayrollByPositionReport {
  scenario_id: string; year: number; dept: string;
  conceptos: { key: string; code: string; label: string; grupo: string }[];
  rows: PayrollPositionRow[];
  totales: {
    anual: Record<string, number>; meses: Record<string, number[]>;
    devengado: number; cargas: number; beneficios: number; costo: number;
    fte_prom: number;
  };
  auditoria: {
    sin_codigo: { dept_code: string; position_name: string; employee_name: string }[];
    duplicados: { position_code: string; posiciones: { dept_code: string; position_name: string; employee_name: string }[] }[];
    codigos_unicos: number; posiciones: number; filas_gl: number; limpio: boolean;
  };
}
export async function getPayrollByPosition(scenarioId: string, dept = ""): Promise<PayrollByPositionReport> {
  const q = dept ? `?dept=${encodeURIComponent(dept)}` : "";
  return api.get<PayrollByPositionReport>(`/reports/payroll-by-position/${scenarioId}/${q}`);
}

// Duplicate one position → adds one more person (VACANTE N+1) of the same position
export async function duplicatePosition(scenarioId: string, positionId: string) {
  return api.post<{ id: string; employee_name: string; position_name: string }>(
    `/payroll/${scenarioId}/position/${positionId}/duplicate/`);
}

// Delete a single position
export async function deletePosition(scenarioId: string, positionId: string) {
  return api.delete<void>(`/payroll/${scenarioId}/position/${positionId}/`);
}

// Edit one position in the app (currency, employee name, salary, etc.)
export async function updatePosition(
  scenarioId: string, positionId: string,
  fields: Partial<{ position_name: string; employee_name: string;
    salary_amount: number; salary_currency: string; contract_labour: boolean;
    dept_code: string; position_code: string; employee_type: string;
    categoria: string; subcategoria: string } & Record<string, string | number | boolean>>,
) {
  return api.put<{ id: string; updated: boolean }>(
    `/payroll/${scenarioId}/position/${positionId}/`, fields);
}

export async function getFteReport(scenarioId: string): Promise<FteReportRow[]> {
  // Build the per-position FTE report from the roster (the /fte-report/ endpoint
  // returns dept-level aggregates, not the per-person detail this view needs).
  const positions = await getAllPositions(scenarioId);
  return positions.map(p => ({
    dept_code: p.dept_code,
    dept_name: p.dept_name,
    position_id: p.id,
    position_name: p.position_name,
    employee_name: p.employee_name,
    contract_labour: !!p.contract_labour,
    fte_by_month: Array.from({ length: 12 }, (_, i) =>
      (p.months ?? []).find(m => m.month === i + 1)?.fte ?? 0),
  }));
}

// ── Cost of Sales helpers ─────────────────────────────────────────────────────

export type CalcMode = "MANUAL" | "DRIVER";
export type DriverType = "REVENUE_LINE" | "OCC_ROOMS" | "GUESTS" | "AVAIL_ROOMS" | "KILOS" | "";
// Las que el backend valida en `REVENUE_LINES` (app/models/revenue_entry.py).
// LAUNDRY y CLUB faltaban acá aunque el motor las acepta: sin ellas el
// checkbook de costos no podía tomar un % del ingreso de lavandería ni del
// Club (owner, 2026-11-05).
export type RevenueLine = "ROOMS" | "FOOD" | "BEVERAGE" | "ACTIVITIES" | "TRANSPORT"
  | "INNOCEANA" | "RETAIL" | "SPA" | "SUSTAINABILITY" | "LAUNDRY" | "CLUB" | "";

export interface CostEntry {
  id: string;
  scenario_id: string;
  hotel_id: string;
  dept_code: string;
  account_code: string;
  account_name: string;
  calc_mode: CalcMode;
  driver_type: DriverType;
  driver_pct_or_rate: string;
  revenue_line_ref: RevenueLine;
  months: Record<string, string>;  // "jan".."dec" → USD amount string
  rates?: Record<string, string | null>;  // "jan".."dec" → monthly % (fraction) or null=base
  annual_total: string;
  /** 'USD' | 'CRC'. En CRC el dato maestro son los colones y "months" trae el
   *  dólar DERIVADO con el tipo de cambio de cada mes. */
  currency?: string;
  crc_jan?: string; crc_feb?: string; crc_mar?: string; crc_apr?: string;
  crc_may?: string; crc_jun?: string; crc_jul?: string; crc_aug?: string;
  crc_sep?: string; crc_oct?: string; crc_nov?: string; crc_dec?: string;
}

export interface CostRevenueRef {
  rooms: string; food: string; beverage: string; activities: string;
  transport: string; sustainability: string; innoceana: string;
  retail: string; spa: string; total: string;
  // El motor las calcula desde siempre; faltaban en la respuesta y por eso la
  // fila de referencia de Lavandería, F&B Misc y el Club salía en cero.
  laundry: string; fnb_misc: string; club: string;
  rooms_occupied: string; guests: string; rooms_available: number;
}

/** Costo que le cayó al departamento por reparto (cafetería 0220, lavandería
 *  0161). No se edita —nadie lo digitó— pero el P&L SÍ lo suma. */
export interface LineaRepartida {
  account_code: string;
  account_name: string;
  /** A que departamento se cargo. Puede ser un hijo del que se esta viendo:
   *  abriendo A&B 0120 aparecen las lineas de Cocina 0122 y Restaurante 0123. */
  target_dept: string;
  source_dept: string;
  basis_type: string;
  jan: string; feb: string; mar: string; apr: string; may: string; jun: string;
  jul: string; aug: string; sep: string; oct: string; nov: string; dec: string;
  total: string;
  editable: false;
}

export interface CostDeptCheckbook {
  scenario_id: string;
  dept_code: string;
  entries: CostEntry[];
  allocated?: LineaRepartida[];
  revenue_reference: Record<number, CostRevenueRef>;
}

export interface CostMonthlySummary {
  month: number;
  total_cos: string;
  relevant_revenue: string;
  gross_profit: string;
  margin_pct: string;
}

export async function getCostDepts(scenarioId: string): Promise<{ dept_code: string }[]> {
  const r = await api.get<{ depts: { dept_code: string }[] }>(`/costs/${scenarioId}/depts/`);
  return r.depts;
}

export async function getCostDeptCheckbook(
  scenarioId: string,
  deptCode: string,
): Promise<CostDeptCheckbook> {
  return api.get<CostDeptCheckbook>(`/costs/${scenarioId}/dept/${deptCode}/`);
}

export async function getCostSummary(
  scenarioId: string,
  deptCode: string,
): Promise<CostMonthlySummary[]> {
  const r = await api.get<{ monthly: CostMonthlySummary[] }>(
    `/costs/${scenarioId}/dept/${deptCode}/summary/`,
  );
  return r.monthly;
}

export interface CostCatalogItem {
  dept_code: string; line_name: string; account_code: string; name: string;
}
export async function getCostCatalog(): Promise<CostCatalogItem[]> {
  return api.get<CostCatalogItem[]>(`/costs/catalog/`);
}

export async function createCostEntry(
  scenarioId: string,
  deptCode: string,
  body: Record<string, unknown>,  // accepts flat jan..dec for fixed amounts
): Promise<CostEntry> {
  return api.post<CostEntry>(`/costs/${scenarioId}/dept/${deptCode}/entry/`, body);
}

export async function updateCostEntry(
  scenarioId: string,
  entryId: string,
  body: Record<string, unknown>,  // accepts jan..dec amounts and rate_<month>
): Promise<CostEntry> {
  return api.put<CostEntry>(`/costs/${scenarioId}/entry/${entryId}/`, body);
}

export async function deleteCostEntry(scenarioId: string, entryId: string): Promise<void> {
  await api.delete(`/costs/${scenarioId}/entry/${entryId}/`);
}

/** Vuelve a pasar a dólares las líneas de OPEX en colones, al TC del escenario.
 *
 * El dólar de una línea en colones se calcula al importarla o editarla, con el TC
 * de ese momento. Si el tipo de cambio del budget cambia después, esas líneas
 * quedan con el dólar viejo: los colones dicen una cosa y el P&L otra. Esto las
 * refresca todas de una. Una línea en dólares no se toca. */
export async function recalcularOpexAlTc(scenarioId: string): Promise<{
  lineas_en_colones: number; tc_por_mes: Record<string, string>;
}> {
  return api.post(`/opex/${scenarioId}/recalcular-tc/`);
}

export async function recalculateCosts(scenarioId: string): Promise<{ recalculated: number }> {
  return api.post<{ recalculated: number }>(`/costs/${scenarioId}/recalculate/`);
}

// ── OPEX helpers ──────────────────────────────────────────────────────────────

export interface OpexEntry {
  id: string;
  scenario_id: string;
  dept_code: string;
  account_code: string;
  account_name: string;
  detail_code: string;
  detail_desc: string;
  months: Record<string, string>;  // "jan".."dec" → USD string
  annual_total: string;
  /** 'USD' | 'CRC'. En CRC los colones son el dato maestro y "months" trae el
   *  dólar DERIVADO con el tipo de cambio de cada mes. */
  currency?: string;
  crc_months?: Record<string, string>;
  crc_annual?: string;
}

export interface OpexAccount {
  account_code: string;
  account_name: string;
  lines: OpexEntry[];
  monthly_totals: Record<string, string>;
  annual_total: string;
}

export interface OpexDeptCheckbook {
  scenario_id: string;
  dept_code: string;
  accounts: OpexAccount[];
  dept_monthly_totals: Record<string, string>;
  dept_annual_total: string;
  allocated?: LineaRepartida[];
  allocated_annual_total?: string;
}

export interface OpexDeptSummaryAccount {
  account_code: string;
  account_name: string;
  monthly: Record<string, string>;
  annual_total: string;
}

export interface OpexDeptSummary {
  dept_code: string;
  accounts: OpexDeptSummaryAccount[];
  dept_monthly_totals: Record<string, string>;
  dept_annual_total: string;
}

export async function getOpexDepts(scenarioId: string): Promise<{ dept_code: string }[]> {
  const r = await api.get<{ depts: { dept_code: string }[] }>(`/opex/${scenarioId}/depts/`);
  return r.depts;
}

export async function getOpexDeptCheckbook(
  scenarioId: string,
  deptCode: string,
): Promise<OpexDeptCheckbook> {
  return api.get<OpexDeptCheckbook>(`/opex/${scenarioId}/dept/${deptCode}/`);
}

export async function getOpexDeptSummary(
  scenarioId: string,
  deptCode: string,
): Promise<OpexDeptSummary> {
  return api.get<OpexDeptSummary>(`/opex/${scenarioId}/dept/${deptCode}/summary/`);
}

export async function updateOpexEntry(
  scenarioId: string,
  entryId: string,
  body: Partial<OpexEntry>,
): Promise<OpexEntry> {
  return api.put<OpexEntry>(`/opex/${scenarioId}/entry/${entryId}/`, body);
}

export async function importAllOpex(scenarioId: string): Promise<{ imported: number }> {
  return api.post<{ imported: number }>(`/opex/${scenarioId}/import/`);
}

export function opexExcelUrl(scenarioId: string): string {
  return dlUrl(`/opex/${scenarioId}/export/excel/`);
}

export async function importOpexExcel(
  scenarioId: string,
  file: File,
): Promise<{ imported: number; depts: string[] }> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`${BASE}/opex/${scenarioId}/import/excel/`, {
    method: "POST",
    body: form,
    headers: authHeaders(),
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`API ${res.status}: ${text}`);
  }
  return res.json();
}

export interface PLUnmappedLine { row: number; label: string; months_with_data: number; total: number; }
export interface PLCheckFail { month: number; check: string; calculado: number; archivo: number; dif: number; }
export interface ImportPLSnapshotResult {
  dry_run?: boolean;
  merge?: boolean;
  /** El camino que se recorrio, dicho por el servidor y no supuesto aca. */
  mes_de_cierre?: number | null;
  /** Meses que traia el archivo y el cierre mensual NO escribio. */
  meses_descartados?: number[];
  total_unmapped?: number;
  total_checks_failed?: number;
  blocks: {
    label: string;
    matched: string | null;
    scenario_id?: string;
    merge?: boolean;
    months?: number[];
    months_touched?: number[];
    stats_months?: number;
    line_months?: number;
    lines_written?: number;
    lines_per_month?: number;
    unmapped?: PLUnmappedLine[];
    checks_failed?: PLCheckFail[];
    ok?: boolean;
    aviso?: string;
    /** Corte de meses cerrados con que quedo el escenario despues de cargar. */
    actuals_through?: number;
    /** Solo si se pidio `apagar_corte`: el corte que tenia antes. */
    corte_apagado?: number;
    /**
     * El destino tenia corte y se subio en reemplazo total. NO se toco — pero
     * hay que verlo, porque es la decision que antes se tomaba sola.
     */
    aviso_corte?: string;
  }[];
  cut_advanced?: { scenario_id: string; version: string; actuals_through: number }[];
}

/**
 * @param merge  `true` (default) = alcance del MES: reemplaza solo los meses que
 *   trae el archivo. `false` = reemplaza el escenario entero. El default sigue al
 *   del backend a proposito: dejarlo en `false` aca mandaria `merge=false` en la
 *   URL y anularia el default del servidor desde el cliente.
 */
export async function importPLSnapshot(file: File, merge = true, dryRun = false): Promise<ImportPLSnapshotResult> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`${BASE}/scenarios/import-pl-snapshot/?merge=${merge}&dry_run=${dryRun}`, {
    method: "POST", body: form, headers: authHeaders(),
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`API ${res.status}: ${text}`);
  }
  return res.json();
}

/**
 * El bloque de control de ARRIBA del archivo, comparado contra lo que consolida
 * el detalle de abajo.
 *
 * Owner (2026-08-16): «que el upload tenga la verificacion arriba versus el
 * detalle abajo». En una propiedad nueva no hay contra que comparar: el archivo
 * entra, el P&L sale, cuadra consigo mismo y nadie se entera. Por eso la
 * comparacion se muestra SIEMPRE, cuadre o no.
 */
export interface VerificacionLinea {
  codigo: string; etiqueta: string; seccion: string; line_code: string;
  bloquea: boolean; archivo: number; detalle: number; dif: number; cuadra: boolean;
  meses_comparados: number[];
  meses_que_no_cuadran: { mes: number; archivo: number; detalle: number; dif: number }[];
  nota: string;
}

export interface VerificacionReporte {
  hay_verificacion: boolean;
  cuadra?: boolean;
  bloquea?: boolean;
  tolerancia?: number;
  meses_comparados?: number[];
  meses_no_comparados?: number[];
  motivo_meses_no_comparados?: string;
  lineas?: VerificacionLinea[];
  bloqueantes?: string[];
  avisos?: string[];
  motivo?: string;
}

/** Lo que contesta el backend con 409 cuando la verificacion no cuadra. */
export interface VerificacionBloqueada {
  error: string; que_hacer: string; texto: string;
  bloques: { label: string; verificacion: VerificacionReporte }[];
}

export class ErrorDeVerificacion extends Error {
  constructor(public informe: VerificacionBloqueada) {
    super(informe.error);
    this.name = "ErrorDeVerificacion";
  }
}

export interface ImportGLDetailResult {
  dry_run: boolean;
  blocks: {
    label: string; matched: string | null;
    opex_accounts: number; opex_total: number;
    cost_accounts: number; cost_total: number;
    payroll_total?: number; payroll_note?: string;
    unmapped_depts: string[];
    // Detalle de Cafetería/Lavandería que la carga puso en cero por no cuadrar con su salida.
    allocation_limpiado?: { dept_code: string; month: number; amount: number }[];
    locked?: boolean;
    skipped_locked?: boolean;
    check_opex?: { pl_total_opex: number; gl_opex_plus_payroll: number; dif: number; ok: boolean; sin_snapshot: boolean };
    pl_preview?: { revenue: number; gop: number; ebitda: number; net: number; stat_months: number[] };
    verificacion?: VerificacionReporte;
  }[];
  /**
   * Forecasts «Current» cuyo corte se movió con esta subida.
   *
   * El corte decide qué meses del Forecast Working salen del Actual y cuáles
   * siguen siendo proyección. Se mueve solo, así que tiene que verse.
   */
  cut_advanced?: { scenario_id: string; version: string; actuals_through: number }[];
  /** El camino que se recorrió, dicho por el servidor y no supuesto acá. */
  mes_de_cierre?: number | null;
  /** Meses que traía el archivo y el cierre mensual NO escribió. */
  meses_descartados?: number[];
}

/**
 * @param mesDeCierre  Camino del CIERRE MENSUAL: escribe SOLO ese mes y descarta
 *   el resto del archivo. `undefined` = carga histórica (los 12 meses).
 *
 *   El tope vive en el BACKEND, no acá: una llamada directa por fuera de esta
 *   pantalla se topa con el mismo límite. Que el usuario elija bien no puede ser
 *   la protección.
 */
export async function importGLDetail(file: File, dryRun = false, merge = false, scenarioId?: string,
                                     confirmarDiferencias = false,
                                     mesDeCierre?: number): Promise<ImportGLDetailResult> {
  const form = new FormData();
  form.append("file", file);
  const sid = scenarioId ? `&scenario_id=${encodeURIComponent(scenarioId)}` : "";
  const mes = mesDeCierre ? `&mes_de_cierre=${mesDeCierre}` : "";
  const res = await fetch(`${BASE}/scenarios/import-gl-detail/?dry_run=${dryRun}&merge=${merge}${sid}&confirmar_diferencias=${confirmarDiferencias}${mes}`, {
    method: "POST", body: form, headers: authHeaders(),
  });
  if (!res.ok) {
    const text = await res.text();
    // 409 = la verificacion de arriba no cuadra con el detalle. No es un error
    // tecnico: es el informe que el owner tiene que ver antes de decidir. Se
    // devuelve tipado para poder mostrarlo, en vez de un texto crudo.
    if (res.status === 409) {
      try {
        const j = JSON.parse(text);
        if (j?.detail?.bloques) throw new ErrorDeVerificacion(j.detail as VerificacionBloqueada);
      } catch (e) { if (e instanceof ErrorDeVerificacion) throw e; }
    }
    throw new Error(`API ${res.status}: ${text}`);
  }
  return res.json();
}

export async function bulkCreateStandardVersions(year = 2027, hotelId = HOTEL_ID): Promise<{ created: string[]; created_count: number; skipped_count: number; year: number }> {
  return api.post(`/scenarios/bulk-create-standard/`, { year, hotel_id: hotelId });
}

// Borra una versión (solo escenarios en draft; permanente).
export async function deleteScenario(scenarioId: string): Promise<void> {
  await api.delete<void>(`/scenarios/${scenarioId}/`);
}

// Renombra la versión (bloquea duplicados del mismo tipo+año).
export async function renameScenario(scenarioId: string, version: string): Promise<Scenario> {
  return api.patch<Scenario>(`/scenarios/${scenarioId}/version/`, { version });
}

// Asegura que exista 'Budget Working {año}' para cada año del rango (idempotente).
export async function ensureWorkingBudgets(fromYear = 2027, toYear = 2035, hotelId = HOTEL_ID): Promise<{ created: string[]; created_count: number }> {
  return api.post(`/scenarios/ensure-working/`, { hotel_id: hotelId, from_year: fromYear, to_year: toYear });
}

/**
 * Descarga de la plantilla de Detalle de una versión (month=0 → año completo).
 *
 * `soloAbiertos` deja fuera los meses CERRADOS del escenario. Existe por las dos
 * horas y los siete 409 del 2026-10-06: la plantilla del año completo trae los
 * meses cerrados, y al volver a subirla el candado los frena —con razón—. Lo
 * que destrabó aquello fue sacar a mano las columnas de enero a agosto en
 * Excel; esto lo hace el sistema, con la misma definición de «cerrado» que usa
 * el candado.
 */
export function exportDetailUrl(
  scenarioId: string, month = 0, soloAbiertos = false,
): string {
  const t = getToken();
  const q = `month=${month}`
    + (soloAbiertos ? "&solo_abiertos=true" : "")
    + (t ? `&token=${encodeURIComponent(t)}` : "");
  return `${BASE}/scenarios/${scenarioId}/export-detail/?${q}`;
}

export interface ImportAllResult {
  dry_run: boolean;
  merge: boolean;
  pl: ImportPLSnapshotResult;
  gl: ImportGLDetailResult;
}

/** @param merge  `true` (default) = alcance del MES, igual que el backend. */
export async function importAll(file: File, merge = true, dryRun = false): Promise<ImportAllResult> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`${BASE}/scenarios/import-all/?merge=${merge}&dry_run=${dryRun}`, {
    method: "POST", body: form, headers: authHeaders(),
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`API ${res.status}: ${text}`);
  }
  return res.json();
}

// ── Control & Auditoría (trazabilidad cuenta → línea del P&L) ────────────────
export interface TraceRow {
  origin: string; dept_code: string; dept_name: string; grupo: string;
  account_code: string; account_name: string; amount: number;
  line_code: string | null; line_name: string; section: string;
  mode: "exact" | "dept-agnostic" | "FALLBACK" | "DROP";
  rollup: string; fallback_from: string;
}
export interface TraceLine {
  line_code: string; line_name: string; section: string;
  amount_sources: number; amount_pl: number; dif: number; ok: boolean;
  rows: number; depts: string[];
}
export interface AuditAviso {
  tipo: string; titulo: string; detalle: string;
  monto_depto_reparto?: number; monto_concepto_6025?: number;
}
export interface AuditTrace {
  avisos: AuditAviso[];
  scenario: string; source_mode: string; month: number;
  totales: {
    filas_fuente: number; monto_fuente: number; monto_perdido_DROP: number;
    filas_DROP: number; filas_FALLBACK: number; filas_dept_agnostic: number;
    filas_exact: number;
  };
  pl_control: Record<string, number>;
  by_line: TraceLine[];
  rows: TraceRow[];
  problems: { DROP: TraceRow[]; FALLBACK: TraceRow[]; "dept-agnostic": TraceRow[] };
}
export async function getAuditTrace(scenarioId: string, month = 0): Promise<AuditTrace> {
  return api.get<AuditTrace>(`/audit/scenario/${scenarioId}/trace/?month=${month}`);
}

export interface MappingHealth {
  reglas_activas: number; reglas_sin_dept_code: number; riesgo_misruteo: boolean;
  cuentas_multi_linea: number; cuentas_multi_linea_detalle: Record<string, string[]>;
  pares_ambiguos: { dept_code: string; account_code: string; lineas: string[] }[];
  pares_ambiguos_total: number; mapeos_a_linea_inexistente: string[]; veredicto: string;
}
export async function getMappingHealth(): Promise<MappingHealth> {
  return api.get<MappingHealth>(`/audit/mapping/health/`);
}

export interface PushRevenueResult {
  dry_run: boolean; scenario_id: string;
  total_antes: number; total_despues: number;
  /** Noches ocupadas: viajan con la plata, si no la ocupación se queda atrás. */
  noches_antes?: number; noches_despues?: number;
  lineas: { linea: string; antes: number; despues: number; dif: number }[];
}
/** Pasa el ingreso calculado (tarifas × ocupación × canales) al checkbook de ingresos,
 *  que es de donde el P&L lo toma. dryRun muestra el antes/después sin escribir. */
export async function pushRevenueToCheckbook(scenarioId: string, dryRun = false): Promise<PushRevenueResult> {
  return api.post<PushRevenueResult>(
    `/scenarios/${scenarioId}/revenue/push-to-checkbook/?dry_run=${dryRun}`, {});
}

export function uploadTemplateUrl(): string {
  const t = getToken();
  return `${BASE}/audit/upload-template/${t ? `?token=${encodeURIComponent(t)}` : ""}`;
}

export interface ValidateUploadResult {
  archivo: string; filas: number; filas_ok: number; filas_con_problema: number;
  monto_que_llega: number; monto_que_se_perderia: number; veredicto: string;
  detalle: {
    fila: number; dept_code: string; dept_name: string; account_code: string;
    account_name: string; monto: number; line_code: string | null; line_name: string;
    section: string; mode: string; fallback_from: string; ok: boolean;
  }[];
}
export async function validateUpload(file: File): Promise<ValidateUploadResult> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`${BASE}/audit/validate-upload/`, {
    method: "POST", body: form, headers: authHeaders(),
  });
  if (!res.ok) throw new Error(`API ${res.status}: ${await res.text()}`);
  return res.json();
}

// ── Excel export/import helpers (all checkbooks) ──────────────────────────────

export function nonopExcelUrl(scenarioId: string): string {
  return dlUrl(`/nonop/${scenarioId}/export/excel/`);
}
export async function importNonopExcel(scenarioId: string, file: File): Promise<{ imported: number }> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`${BASE}/nonop/${scenarioId}/import/excel/`, { method: "POST", body: form, headers: authHeaders() });
  if (!res.ok) throw new Error(`API ${res.status}: ${await res.text()}`);
  return res.json();
}

export function costsExcelUrl(scenarioId: string): string {
  return dlUrl(`/costs/${scenarioId}/export/excel/`);
}
export async function importCostsExcel(scenarioId: string, file: File): Promise<{ imported: number }> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`${BASE}/costs/${scenarioId}/import/excel/`, { method: "POST", body: form, headers: authHeaders() });
  if (!res.ok) throw new Error(`API ${res.status}: ${await res.text()}`);
  return res.json();
}

export function payrollExcelUrl(scenarioId: string): string {
  return dlUrl(`/payroll/${scenarioId}/export/excel/`);
}
export async function importPayrollExcel(scenarioId: string, file: File): Promise<{ imported: number; note?: string }> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`${BASE}/payroll/${scenarioId}/import/excel/`, { method: "POST", body: form, headers: authHeaders() });
  if (!res.ok) throw new Error(`API ${res.status}: ${await res.text()}`);
  return res.json();
}

export function statsExcelUrl(scenarioId: string): string {
  return dlUrl(`/scenarios/${scenarioId}/stats/export/excel/`);
}
export async function importStatsExcel(scenarioId: string, file: File): Promise<{ imported: number }> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`${BASE}/scenarios/${scenarioId}/stats/import/excel/`, { method: "POST", body: form, headers: authHeaders() });
  if (!res.ok) throw new Error(`API ${res.status}: ${await res.text()}`);
  return res.json();
}

export async function addOpexLines(
  scenarioId: string,
  deptCode: string,
  accountCode: string,
  accountName: string,
  count = 10,
): Promise<{ added: number }> {
  return api.post(`/opex/${scenarioId}/dept/${deptCode}/add-lines/`, {
    account_code: accountCode,
    account_name: accountName,
    count,
  });
}

// ── Below-GOP / Owner (non-operating) mini checkbooks ─────────────────────────
// 8xxx accounts (rent, insurance, capex, financial, depreciation, other) broken
// into named detail lines. Mgmt fees and income tax are NOT here — they are
// computed drivers in the P&L engine.

export interface NonOpEntry {
  id: string;
  report_line_code: string;
  account_code: string;
  account_name: string;
  detail_code: string;
  detail_desc: string;
  jan: string; feb: string; mar: string; apr: string; may: string; jun: string;
  jul: string; aug: string; sep: string; oct: string; nov: string; dec: string;
  annual: string;
}

export interface NonOpLineGroup {
  report_line_code: string;
  account_code: string;
  lines: NonOpEntry[];
  monthly_totals: Record<string, string>;
  annual_total: string;
}

export interface NonOpBulkRow {
  report_line_code: string;
  account_code: string;
  account_name: string;
  detail_code: string;
  detail_desc: string;
  jan: number; feb: number; mar: number; apr: number; may: number; jun: number;
  jul: number; aug: number; sep: number; oct: number; nov: number; dec: number;
}

export async function getNonOp(scenarioId: string): Promise<{ lines: NonOpLineGroup[] }> {
  return api.get<{ lines: NonOpLineGroup[] }>(`/nonop/${scenarioId}/`);
}

export async function bulkReplaceNonOp(
  scenarioId: string,
  rows: NonOpBulkRow[],
): Promise<{ imported: number }> {
  // El backend tiene POST en esta puerta, no PUT. Con `put` contestaba
  // **405 Method Not Allowed** y «Guardar cambios» del auxiliar below-GOP
  // no guardaba nada. Comprobado contra produccion: PUT -> 405, POST -> 401.
  return api.post<{ imported: number }>(`/nonop/${scenarioId}/bulk/`, rows);
}

/**
 * Reemplaza SÓLO las líneas que van en `rows`, y ninguna otra.
 *
 * `bulkReplaceNonOp` borra todo el below-GOP del escenario antes de insertar:
 * sirve para el auxiliar, que manda el set completo, y NO para una pantalla que
 * toca dos o tres líneas — se llevaría la renta, el seguro y el resto sin decir
 * nada. Usar esta desde cualquier pantalla parcial.
 */
export async function replaceNonOpLines(
  scenarioId: string,
  rows: NonOpBulkRow[],
): Promise<{ imported: number; lineas: string[] }> {
  return api.put<{ imported: number; lineas: string[] }>(
    `/nonop/${scenarioId}/lines/`, rows);
}

// ── Allocations ───────────────────────────────────────────────────────────────

export interface CafeteriaConfigRow {
  dept_code: string;
  dept_name: string;
  participates: boolean;
  notes: string;
}

export interface LaundryConfigRow {
  dept_code: string;
  dept_name: string;
  kilos_historicos: number;
  kilos_monthly: number[];   // 12 valores Ene..Dic
  participates: boolean;
  notes: string;
}

export interface AllocationRow {
  id: string;
  allocation_type: "CAFETERIA" | "LAUNDRY";
  source_dept: string;
  target_dept: string;
  amount_usd: number;
  basis_value: number;
  basis_type: string;
  account?: string;
}

export interface LaundryParams {
  kilos_uniformes: number;
  kilos_huespedes: number;
  uniformes_monthly: number[];   // 12 valores Ene..Dic
  huespedes_monthly: number[];   // 12 valores Ene..Dic
  account_linen: string;
  account_uniform: string;
  account_servicios: string;
}

export interface LaundryBreakdown {
  accounts: { linen: string; uniform: string; servicios: string };
  /** codigo -> nombre, para que el asiento se lea como asiento. */
  account_names?: Record<string, string>;
  linen: Record<string, number[]>;   // dept → [m1..m12]  (account 7310, by kilos)
  uniform: Record<string, number[]>; // dept → [m1..m12]  (account 7685, by FTE)
  credit: number[];                  // 0161 credit (account 4999, negative)
  guest_cogs: number[];              // stays in 0161 (account 5301)
  total_cost: number[];              // 0161 source cost
}

export interface AllocationSummary {
  CAFETERIA: Record<string, number[]>; // dept → [m1..m12]
  LAUNDRY: Record<string, number[]>;
  /** ⚠️ Puede traer MÁS tipos. CWL reparte también Habitaciones (por posición)
   *  y salarios: el endpoint devuelve los que el escenario tenga, no una lista
   *  fija —estaba fija y devolvía 500 para cualquier escenario con otro tipo—. */
  [tipo: string]: Record<string, number[]>
                | Record<string, Record<string, Record<string, number[]>>>
                | undefined;
  /** CON QUÉ se repartió: `{tipo: {base: {departamento: doce meses}}}`.
   *
   *  ⚠️ Es `basis_value`, el peso que el motor USÓ — no el FTE de la plantilla
   *  ni los kilos de la configuración vueltos a sumar. Una segunda definición
   *  del mismo reparto coincide casi siempre, y el día que no, el cuadro
   *  explica un reparto que no ocurrió.
   *
   *  ⚠️ Separado POR BASE. La lavandería de CWL reparte la lencería por kilos y
   *  los uniformes por FTE: en un solo número serían kilos sumados con
   *  personas, que no es ninguna cifra. */
  BASES?: Record<string, Record<string, Record<string, number[]>>>;
}

export interface CalculateResult {
  ok: boolean;
  total_entries: number;
  /** Avisos del recálculo — meses cerrados que no se tocaron, y demás. */
  avisos?: string[];
  /**
   * El desglose mes a mes.
   *
   * ⚠️ **OPCIONAL, y no es un descuido.** `POST /allocations/{id}/calculate/`
   * dejó de mandarlo cuando pasó a delegar en `_recalc_allocations` —el mismo
   * paso del recálculo completo—, y la pantalla lo seguía leyendo: de ahí salía
   * el «Cannot read properties of undefined (reading 'laundry')» que dejaba la
   * pantalla en blanco al apretar Recalcular.
   *
   * Se marca opcional para que el compilador OBLIGUE a preguntar antes de
   * usarlo. Lo que el reparto realmente hizo se lee en `/summary/` y
   * `/laundry-breakdown/`, que la pantalla vuelve a pedir enseguida.
   */
  monthly?: {
    cafeteria: { month: number; total_cost: number; rows: number; nets_zero: boolean }[];
    laundry: {
      month: number; total_cost: number; rows: number; nets_zero: boolean;
      linen_cost?: number; uniform_cost?: number; guest_cost?: number;
    }[];
  };
}

/**
 * Saca un departamento de la matriz de reparto.
 *
 * ⚠️ `dept` va como parámetro, no en la ruta: la fila que más hay que poder
 * borrar es la que tiene el departamento VACÍO —un renglón en blanco guardado
 * sin llenar—, y `.../config//` no es una URL válida.
 *
 * No recalcula: saca la fila y deja los asientos. Rehacer el reparto es una
 * decisión aparte.
 */
export async function borrarFilaReparto(
  tipo: "laundry" | "cafeteria", scenarioId: string, dept: string,
): Promise<{ ok: boolean; borradas: number }> {
  return api.delete<{ ok: boolean; borradas: number }>(
    `/allocations/${tipo}/${encodeURIComponent(scenarioId)}/config/`
    + `?dept=${encodeURIComponent(dept)}`);
}

export async function getCafeteriaConfig(scenarioId: string): Promise<CafeteriaConfigRow[]> {
  return api.get<CafeteriaConfigRow[]>(`/allocations/cafeteria/${scenarioId}/config/`);
}

// ── Salary Allocation ──────────────────────────────────────────────────────
export interface SalaryDept { dept_code: string; dept_name: string; fte: number[]; }
export interface SalaryPosition { dept_code: string; dept_name: string; position_code: string; position_name: string; sw: number[]; }
export interface SalaryRule {
  source_dept: string; position_code: string; position_name: string;
  portion_pct: number; cafeteria_pct: number; salary_override?: number[]; dummy_monthly?: number[]; target_depts: string[]; account: string; active: boolean;
}
export interface SalaryCalcRule {
  source_dept: string; position_code: string; position_name: string; portion_pct: number; cafeteria_pct: number;
  dummy: number[]; targets: string[];
  concepts: { sw: number[]; ccss: number[]; aguinaldo: number[]; cafeteria: number[]; loaded: number[]; reassigned: number[] };
  dist: Record<string, number[]>;
  totals: Record<string, number>; nets_zero: boolean;
}
export async function getSalaryCalc(scenarioId: string): Promise<{ rules: SalaryCalcRule[] }> {
  return api.get(`/allocations/salary/${scenarioId}/calc/`);
}
export interface SalaryPreviewRule {
  source_dept: string; position_code: string; position_name: string;
  portion_pct: number; cafeteria_pct: number;
  breakdown: { sw: number; ccss: number; aguinaldo: number; cafeteria: number; total: number };
  movements: { dept: string; amount: number; type: string }[]; nets_zero: boolean;
}
export async function getSalaryPositions(scenarioId: string): Promise<{ depts: SalaryDept[]; positions: SalaryPosition[]; ccss_rate: number; aguinaldo_divisor: number }> {
  return api.get(`/allocations/salary/${scenarioId}/positions/`);
}
export async function getSalaryConfig(scenarioId: string): Promise<SalaryRule[]> {
  return api.get<SalaryRule[]>(`/allocations/salary/${scenarioId}/config/`);
}
export async function saveSalaryConfig(scenarioId: string, rows: SalaryRule[]): Promise<{ ok: boolean; rules: number }> {
  return api.put(`/allocations/salary/${scenarioId}/config/`, rows);
}
export async function getSalaryPreview(scenarioId: string, month: number): Promise<{ month: number; rules: SalaryPreviewRule[] }> {
  return api.get(`/allocations/salary/${scenarioId}/preview/?month=${month}`);
}

// ── Reparto de Rooms a sus sets (Villas / Residencias) ─────────────────────
export interface RoomsAllocRow {
  dept_code: string;
  dept_name: string;
  pct_monthly: number[];      // 12 fracciones (0.30 = 30%)
  active: boolean;
  monto_mensual: number[];
}
export interface RoomsAllocConfig {
  scenario_id: string;
  source_dept: string;
  source_name: string;
  rows: RoomsAllocRow[];
  base_mensual: number[];
  fte_mensual: number[];
  resto_rooms: number[];
  meses_pasados_de_100: number[];
}
export async function getRoomsAllocConfig(scenarioId: string): Promise<RoomsAllocConfig> {
  return api.get<RoomsAllocConfig>(`/allocations/rooms/${scenarioId}/config/`);
}
export async function saveRoomsAllocConfig(
  scenarioId: string,
  rows: { dept_code: string; pct_monthly: number[]; active: boolean }[],
): Promise<{ ok: boolean; rows: number }> {
  return api.put(`/allocations/rooms/${scenarioId}/config/`, rows);
}

export interface RoomsSetRow {
  key: string;
  dept_code: string;
  name: string;
  es_residuo: boolean;
  unidades: number;
  categorias: { code: string; name: string; units: number }[];
  payroll: number[]; opex: number[]; cos: number[];
  distribucion: number[];     // crédito 4999: lo que Rooms entregó (negativo)
  costo: number[];
  recibido_por_reparto: number[];
  revenue: number[]; fte: number[];
  noches_disponibles: number[]; noches_ocupadas: number[];
  costo_anual: number; revenue_anual: number;
}
export interface RoomsSetsReport {
  scenario_id: string; year: number; source_dept: string;
  rows: RoomsSetRow[];
  consolidado: {
    costo: number[]; revenue: number[]; unidades: number;
    costo_anual: number; revenue_anual: number;
  };
  asiento_neto: number; cuadra: boolean; hay_reparto: boolean;
}
export async function getRoomsSetsReport(scenarioId: string): Promise<RoomsSetsReport> {
  return api.get<RoomsSetsReport>(`/reports/rooms-sets/${scenarioId}/`);
}

// ── P&L Full Detail (Fase 2) ──────────────────────────────────────────────────
// El P&L abierto CUENTA POR CUENTA, en la forma del Excel de Amarena. Convive
// con /reports/pl-full y /reports/pl-by-dept; no los reemplaza.
export interface PLDetalleFila {
  /** `stat` = estadística (noches, unidades): número pelado, sin `$`. */
  tipo: "seccion" | "detalle" | "subtotal" | "total" | "pct" | "stat";
  nivel: number;
  cuenta: string;
  etiqueta: string;
  clave: string;
  meses: number[];
  total: number;
  seccion?: string;
  line_code?: string;
}
export interface PLDetalleBloque {
  clave: string; dept_code: string; titulo: string; titulo_en: string;
  tipo: "OPERATIVO" | "OVERHEAD";
  /** Los tres sets de Rooms: son el consolidado ABIERTO, no departamentos
   *  aparte. No se suman a ningún total — sumarlos contaría Rooms dos veces. */
  es_apertura?: boolean;
  apertura_de?: string;
  /** Presente en el consolidado cuando su apertura no da lo mismo que él. */
  apertura_no_cuadra?: { dif_ingresos: number; dif_gastos: number };
  apertura_no_aplica?: boolean;
  ingreso_anual: number; gasto_anual: number; utilidad_anual: number;
  filas: PLDetalleFila[];
}
export interface PLDetalleSet {
  clave: string; nombre: string; unidades: number;
  noches_disponibles: number[]; noches_ocupadas: number[];
  revenue: number[]; costo?: number[];
  ocupacion: number[]; adr: number[]; revpar: number[];
  ocupacion_anual: number; adr_anual: number; revpar_anual: number;
  revenue_anual: number; costo_anual?: number;
  sin_ocupacion?: boolean;
}
export interface PLFullDetail {
  scenario_id: string; scenario: string; year: number;
  source_mode: string; moneda: string;
  avisos: string[];
  kpis: { sets: PLDetalleSet[]; consolidado: PLDetalleSet | null;
          disponible: boolean; diluyen?: string[] };
  club: { filas: ClubMembershipFila[]; hay_datos: boolean; total_es_cierre: boolean } | null;
  resumen: PLDetalleFila[];
  bloques: PLDetalleBloque[];
  propiedad: PLDetalleFila[];
  cuadre: {
    ingresos_detalle: number; ingresos_pl: number; dif_ingresos: number;
    gastos_detalle: number; gastos_pl: number; dif_gastos: number;
    gop_pl: number; net_pl: number;
    ingreso_por_cuenta: boolean; ok: boolean;
  };
}
// ── Socios del Club Madresal (estadístico, no plata) ──────────────────────────
// El Club vende ACCESO a las instalaciones; el desarrollo inmobiliario de atrás
// no es parte de este P&L. La cuota ya está en REV_CLUB — esto explica de dónde
// sale. El campo `visible` viene de la matriz de provisionamiento del depto
// 260: el día que el Club se opere por fuera, se desmarca ahí y esto se apaga
// solo, sin tocar código.
export interface ClubMembershipFila {
  campo: string; etiqueta: string; meses: number[]; total_anio: number;
}
export interface ClubMembership {
  scenario_id: string; year: number; visible: boolean;
  filas: ClubMembershipFila[]; nota_total: string;
}
export async function getClubMembership(scenarioId: string): Promise<ClubMembership> {
  return api.get<ClubMembership>(`/scenarios/${scenarioId}/club-membership/`);
}

// ── Cuadre Resumen vs Detalle — A0.-2 ──────────────────────────────────────────
// El validador ya existe (`GET /reports/cuadre/{id}/`); esto solo tipa la
// respuesta para poder mostrar el veredicto al lado de un selector de
// escenario, sin recalcularlo en el front.
export interface VeredictoCuadre {
  manda: "detalle" | "resumen";
  motivo: string;
  meses_evaluados: number[];
  meses_con_detalle: number[];
  actuals_through: number;
  tolerancia: number;
  totales_clave: string[];
  diferencias: { total: string; resumen: number; detalle: number; diferencia: number }[];
}
export interface Cuadre {
  scenario: { id: string; type: string; version: string; year: number; status: string };
  hay_resumen: boolean;
  hay_detalle: boolean;
  meses_con_detalle: number;
  comparable: boolean;
  filas: { line_code: string; line_name: string; resumen: number; detalle: number;
           diferencia: number; cuadra: boolean }[];
  descuadres: number;
  neto_resumen: number;
  neto_detalle: number;
  neto_diferencia: number;
  manda: "detalle" | "resumen";
  veredicto: VeredictoCuadre;
}
export async function getCuadre(scenarioId: string): Promise<Cuadre> {
  return api.get<Cuadre>(`/reports/cuadre/${scenarioId}/`);
}
export async function saveClubMembership(
  scenarioId: string,
  meses: { month: number; total: number; condicionados: number; pagando: number; acuerdo_pago: number }[],
): Promise<ClubMembership> {
  return api.put<ClubMembership>(`/scenarios/${scenarioId}/club-membership/`, { meses });
}

// El DRIVER de la cuota del Club: socios x precio -> linea CLUB del checkbook.
// Misma forma que el Spa. Hasta ahora el checkbook no tenia linea de Club, por
// eso REV_CLUB daba cero en los escenarios armados dentro de la app.
export interface ClubFeeFila {
  month: number; socios: number; precio: number;
  /** Las tres fuentes por separado: la cuota (4500, del driver), la actividad de
   *  fin de año (4501) y los visitantes (4502). `ingreso` es la suma. */
  cuotas: number; actividad: number; visitantes: number; ingreso: number;
}
/** Una línea del Club con su cuenta y su nombre, como los lleva el catálogo.
 *  Vienen del backend para que la pantalla no se invente rótulos. */
export interface ClubFeeLinea {
  linea: string; cuenta: string; dept: string; nombre: string;
}
export interface ClubFee {
  scenario_id: string; year: number; visible: boolean;
  /** `false` = el escenario arma sus ingresos con drivers y no lee el checkbook,
   *  así que lo que se guarde acá no va a llegar al P&L. */
  llega_al_pl: boolean; modo_ingresos: string;
  base: string; bases: string[]; etiquetas_base: Record<string, string>;
  filas: ClubFeeFila[]; lineas: ClubFeeLinea[];
  total: number; totales: Record<string, number>; nota: string;
}
/** Abre en CERO las cuentas que el catálogo le da a un departamento, para poder
 *  empezar a presupuestarlo. No mueve el P&L y no pisa lo que ya existe. */
export interface CuentasSembradas {
  dept_code: string; creadas: number; nota: string;
  detalle: { clase: string; nombre: string; en_el_catalogo: number;
             ya_estaban: number; nuevas: number }[];
}
export async function sembrarCuentas(
  scenarioId: string, deptCode: string, clases?: string[],
): Promise<CuentasSembradas> {
  return api.post<CuentasSembradas>(`/scenarios/${scenarioId}/sembrar-cuentas/`,
    { dept_code: deptCode, ...(clases ? { clases } : {}) });
}

export async function getClubFee(scenarioId: string): Promise<ClubFee> {
  return api.get<ClubFee>(`/scenarios/${scenarioId}/club-fee/`);
}
export async function saveClubFee(
  scenarioId: string, base: string,
  meses: { month: number; precio: number; actividad: number; visitantes: number }[],
): Promise<ClubFee> {
  return api.put<ClubFee>(`/scenarios/${scenarioId}/club-fee/`, { base, meses });
}

export async function getPLFullDetail(
  scenarioId: string, incluirVacios = false,
): Promise<PLFullDetail> {
  return api.get<PLFullDetail>(
    `/reports/pl-full-detail/${scenarioId}/?incluir_vacios=${incluirVacios}`);
}
/** El mismo reporte en .xlsx. El token va por query: un <a href> no manda headers.
 *  `dlUrl` solo agrega el `?` cuando hay token, así que el separador se decide acá. */
export function plFullDetailExcelUrl(scenarioId: string, incluirVacios = false): string {
  const base = dlUrl(`/reports/pl-full-detail/${scenarioId}/export/`);
  return `${base}${base.includes("?") ? "&" : "?"}incluir_vacios=${incluirVacios}`;
}

export async function saveCafeteriaConfig(
  scenarioId: string,
  rows: CafeteriaConfigRow[],
): Promise<{ ok: boolean }> {
  return api.put<{ ok: boolean }>(`/allocations/cafeteria/${scenarioId}/config/`, rows);
}

export async function getLaundryConfig(scenarioId: string): Promise<LaundryConfigRow[]> {
  return api.get<LaundryConfigRow[]>(`/allocations/laundry/${scenarioId}/config/`);
}

export async function saveLaundryConfig(
  scenarioId: string,
  rows: LaundryConfigRow[],
): Promise<{ ok: boolean }> {
  return api.put<{ ok: boolean }>(`/allocations/laundry/${scenarioId}/config/`, rows);
}

export async function getLaundryParams(scenarioId: string): Promise<LaundryParams> {
  return api.get<LaundryParams>(`/allocations/laundry/${scenarioId}/params/`);
}

export async function saveLaundryParams(
  scenarioId: string,
  body: LaundryParams,
): Promise<{ ok: boolean }> {
  return api.put<{ ok: boolean }>(`/allocations/laundry/${scenarioId}/params/`, body);
}

export async function getLaundryBreakdown(scenarioId: string): Promise<LaundryBreakdown> {
  return api.get<LaundryBreakdown>(`/allocations/${scenarioId}/laundry-breakdown/`);
}

export async function calculateAllocations(scenarioId: string): Promise<CalculateResult> {
  return api.post<CalculateResult>(`/allocations/${scenarioId}/calculate/`);
}

export async function initAllocationConfig(scenarioId: string): Promise<{ ok: boolean; cafeteria_added: number; laundry_added: number }> {
  return api.post(`/allocations/${scenarioId}/init-config/`);
}

export async function getAllocationSummary(scenarioId: string): Promise<AllocationSummary> {
  return api.get<AllocationSummary>(`/allocations/${scenarioId}/summary/`);
}

// ── P&L helpers (Fase 8) ──────────────────────────────────────────────────────

export interface PLLine {
  line_code: string;
  line_name: string;
  section: string;
  dept_code: string;
  amount_usd: number;
  is_calculated: boolean;
  par?: number;   // Per Available Room (USALI)
  por?: number;   // Per Occupied Room (USALI)
}

// ── Los doce meses de una version, sin agregar (owner, 2026-08-28) ───────────
export interface PLDoceMeses {
  scenario_id: string;
  escenario: string;
  year: number;
  /** Meses que el forecast da por CERRADOS y que el Actual enlazado no tiene
   *  cargados. Esos meses salen en CERO —un mes cerrado se lee del Actual, no
   *  del checkbook— y tapan la proyección que el forecast sí tenía, sin error y
   *  sin aviso. Vacío en Budget y en Actual. */
  meses_cerrados_sin_dato?: number[];
  meses: { month: number; kpis: PLKpis; lines: PLLine[] }[];
}
export async function getPLDoceMeses(scenarioId: string): Promise<PLDoceMeses> {
  return api.get<PLDoceMeses>(`/pl/${encodeURIComponent(scenarioId)}/doce-meses/`);
}

// ── Estadísticas del cierre (owner, 2026-09-02) ──────────────────────────────
//
// «Ponlo en todos los sub tabs, ya que es información básica» · «ocupo que me
// derives el ADR y precio cobro promedio de membresías».
//
// ⚠️ **Vienen DOS tarifas y no es redundancia.** `adr` es el de las
// estadísticas del escenario —el que usa el P&L, nunca pasó por las cuentas— y
// `adr_derivado` es ingreso sobre noches, como lo arma el owner en su hoja. En
// julio 2026 dan $255,44 y $274,38: la diferencia son $2.500 de «Otros ingresos
// de operación» que están en `REV_ROOMS` y no son noches vendidas.
export interface EstadisticasCierre {
  scenario_id: string; escenario: string; year: number;
  desde: number; hasta: number;
  rooms_available: number;
  rooms_occupied: number;
  guests: number;
  occupancy_pct: number;
  rooms_revenue: number;
  /** El de las estadísticas del escenario — el que usa el reporte. */
  adr: number;
  /** Ingreso de habitaciones ÷ noches ocupadas. */
  adr_derivado: number;
  /** Sale del `adr` de las estadísticas, para ser coherente con la tarifa que
   *  se muestra al lado. */
  revpar: number;
  /** El mismo, pero sobre el ingreso completo de habitaciones. */
  revpar_bruto: number;
  /** El PROMEDIO de socios de los meses CON socios del período.
   *
   *  Owner, 2026-09-02: «cuando presentes un YTD socios pagando, quiero que me
   *  des un promedio de los meses y no que sume». Los meses en cero quedan
   *  fuera: Amarena abrió el Club en marzo, e incluir enero y febrero bajaría
   *  el promedio de 103 a 74.
   *
   *  `null` cuando la propiedad NO tiene Club — distinto de cero socios. */
  club_pagando: number | null;
  /** El saldo del ÚLTIMO mes: «cuántos socios hay hoy». En un mes suelto
   *  coincide con el promedio; la diferencia sólo se ve en YTD. */
  club_pagando_cierre: number | null;
  club_meses_con_socios: number | null;
  club_total: number | null;
  club_socios_mes: number | null;
  club_revenue: number | null;
  /** Ingreso del Club ÷ socios-mes. Ponderado, no promedio simple. */
  club_cuota_promedio: number | null;
}
export async function getEstadisticasCierre(
  scenarioId: string, desde: number, hasta: number,
): Promise<EstadisticasCierre> {
  return api.get<EstadisticasCierre>(
    `/pl/${encodeURIComponent(scenarioId)}/estadisticas/?desde=${desde}&hasta=${hasta}`);
}

// ── Auditoría del detalle (owner, 2026-09-02) ────────────────────────────────
//
// «El otro para ver la auditoría de los detalles.» Cada monto del GL y en qué
// renglón del P&L terminó, más el cuadre línea a línea contra el motor.
//
// ⚠️ La atribución la hace el BACKEND con `pl_engine.linea_de_fila`, que reusa
// las mismas funciones que arman el P&L. Recalcularla acá sería una segunda
// verdad — y una auditoría que clasifica distinto que el motor cuadra consigo
// misma y aprueba justo cuando algo está mal.
export interface AuditoriaFila {
  dept_code: string; dept_name: string;
  account_code: string; account_name: string; outlet: string;
  /** Las cuentas del mayor que formaron este renglón, separadas por coma.
   *
   *  Solo el INGRESO la usa: se junta por renglón —lo único comparable contra
   *  un presupuesto, que no tiene cuentas de ingreso— y `account_code` queda
   *  vacío. Sin esto la columna «Cuenta» se ve en blanco y parece que Rooms no
   *  tuviera cuenta, cuando tiene la 4000, la 4001 y la 4002. */
  cuentas: string;
  /** Ingresos · Costo de ventas · Payroll · Opex · Reparto · Bajo GOP */
  tipo: string;
  /** La línea del P&L a la que cae. `null` = huérfana: NO suma en ningún lado. */
  linea: string | null;
  monto: number;
  /** ¿Tuvo movimiento este mes?
   *
   *  `false` = es una OPCIÓN del catálogo GL del departamento que este mes no
   *  se usó, y viene en cero. Owner, 2026-09-03: «todas las opciones que tiene
   *  cada departamento en cuanto a GL».
   *
   *  ⚠️ No es lo mismo que un cero: una cuenta que debería tener monto y no lo
   *  tiene es invisible si sólo se muestran las que se movieron — el error más
   *  difícil de encontrar, porque no se ve nada raro, se ve menos. */
  movimiento: boolean;
}
export interface AuditoriaCuadre {
  /** Qué clase de renglón es, para dibujarlo como un P&L de verdad:
   *
   *  - `sec` encabezado de sección (REVENUES, Operating Expenses, OVERHEAD…)
   *  - `det` un renglón con detalle: es el único que se audita
   *  - `tot` un total o subtotal
   *  - `der` derivado (el bloque de Operating Profit): se muestra porque es
   *    parte del P&L, pero no se compone de asientos
   *  - `esp` una línea en blanco, para que respire
   *
   *  ⚠️ Sin esto salía una lista plana donde **«Rooms» aparecía dos veces**
   *  —el ingreso y el gasto— sin nada que dijera cuál era cuál. */
  tipo: "sec" | "det" | "sub" | "tot" | "der" | "esp";
  /** Un renglón que se busca de un vistazo: Total Revenues, Operating Profit,
   *  GOP, EBITDA, Net Profit.
   *
   *  ⚠️ Lo marca el BACKEND por `line_code`, no la pantalla por el rótulo: el
   *  texto cambia («TOTAL GROSS OPERATING PROFIT» hoy, otra cosa mañana) y
   *  comparar textos acá dejaría de resaltar la línea sin que nada fallara. */
  hito: boolean;
  linea: string; nombre: string; seccion: string;
  /** Lo que dice el motor. `null` en secciones y blancos. */
  motor: number | null;
  /** Lo que suma el detalle atribuido. `null` cuando no hay nada que auditar:
   *  un total es suma de otros renglones y un derivado no tiene asientos. */
  detalle: number | null;
  dif: number | null;
}
export interface AuditoriaDepto {
  dept_code: string; dept_name: string; total_gasto: number;
  /** Ingresos − Total gasto de ESTE departamento. */
  resultado: number;
  /** Lo que dice el motor para ese departamento (`PROFIT_<grupo>`), o `null`
   *  cuando no tiene línea propia — el overhead no tiene utilidad, se resta
   *  después. Viaja para poder CONTRASTAR, no para reemplazar: si difiere del
   *  `resultado`, la pantalla lo marca. */
  resultado_motor: number | null;
  [columna: string]: string | number | null;
}
export interface Auditoria {
  scenario_id: string; escenario: string; year: number; mes: number;
  /** El ámbito que se auditó, tal como lo mandó la pantalla. Viaja de vuelta
   *  para que el reporte —y su Excel— digan qué período son. */
  horizonte: "month" | "ytd" | "full";
  /** Los meses que se acumularon. Es la prueba de qué se sumó: en `ytd` de
   *  julio son [1..7], en `full` los doce. */
  meses: number[];
  /** El rótulo listo para mostrar: «Julio», «Acumulado a Julio», «Año completo». */
  periodo: string;
  detalle: AuditoriaFila[];
  cuadre: AuditoriaCuadre[];
  departamentos: AuditoriaDepto[];
  totales: Record<string, number>;
  columnas: string[];
  avisos: string[];
  nota_cuenta_local: string;
  /** La prueba de que no se descartó nada. Owner: «que haya el 100% de los
   *  datos siempre». Sin esto, un reporte al que le falta media hoja se ve
   *  exactamente igual que uno completo. */
  cobertura: {
    asientos: number; con_monto: number; en_cero: number;
    estadisticos: number; monto_estadistico: number;
    opciones_gl: number; suma_detalle: number;
  };
  /** Los tres números de cabecera. `gastos` NO es una línea del P&L: sale de
   *  la identidad del estado —ingresos menos resultado—, para no inventar una
   *  segunda aritmética que el día que cambie el P&L deje de cuadrar. */
  resumen: { ingresos: number; gastos: number; neto: number };
}
/** ⚠️ El `horizonte` NO tiene default acá a propósito.
 *
 *  Owner, 2026-09-08: *«todo debe moverse con la parte de arriba… no debe
 *  haber variable de decisión intermedia»*. Un default en esta función sería
 *  exactamente esa variable intermedia: el día que un llamador se olvide de
 *  pasarlo, la auditoría contestaría por un período que nadie eligió y se
 *  vería igual de bien. Que el compilador lo exija es más barato. */
export async function getAuditoria(
  scenarioId: string, mes: number, horizonte: "month" | "ytd" | "full",
): Promise<Auditoria> {
  return api.get<Auditoria>(
    `/pl/${encodeURIComponent(scenarioId)}/auditoria/`
    + `?mes=${mes}&horizonte=${horizonte}`);
}

// ── P&L Detail: Consolidado · Hotel · Club (owner, 2026-08-27) ───────────────
export interface PLDetailFila {
  /** sec = encabezado · det = detalle · sub = subtotal · tot = total · esp = espacio */
  tipo: "sec" | "det" | "sub" | "tot" | "esp";
  rotulo: string;
  /** Los doce meses POR VERSION, en el orden de `versiones`. `null` en
   *  encabezados y espacios: no son filas de numeros. */
  series: (number[] | null)[];
}
export interface PLDetailVersion {
  scenario_id: string;
  escenario: string;
  /** Numeradores y denominadores POR MES: ocupacion, ADR y RevPAR se rederivan
   *  en el corte que se elija — son razones, no se suman. */
  kpis: { rooms_available: number[]; rooms_occupied: number[];
          guests: number[]; rooms_revenue: number[] };
}
export interface PLDetail {
  ambito: string;
  scenario_id: string;
  escenario: string;
  year: number;
  versiones: PLDetailVersion[];
  club: { meses: Record<string, number[]>;
          cierre: Record<string, number> } | null;
  filas: PLDetailFila[];
  /** Los cuatro totales por naturaleza, uno por version. */
  clases: Record<string, number[]>[];
  /** El cuadre del owner, con la diferencia calculada — no escrita a mano. */
  control: { ingresos: number; gastos: number; utilidad: number; diferencia: number };
}
export async function getPLDetail(
  ambito: string, scenarioId: string, comparar: string[] = [],
): Promise<PLDetail> {
  const cmp = comparar.length
    ? `&comparar=${encodeURIComponent(comparar.join(","))}` : "";
  return api.get<PLDetail>(
    `/reports/pl-detail/${encodeURIComponent(ambito)}/?scenario_id=${encodeURIComponent(scenarioId)}${cmp}`);
}
/** El cuadre del formato por categoría, por versión. Tiene que dar cero: es el
 *  MISMO GOP sumado en otro orden. Si deja de dar cero, la pantalla lo dice en
 *  vez de mostrar un GOP distinto al del P&L de al lado. */
export interface CuadrePorCategoria {
  scenario_id: string;
  gop_resta: number;
  gop_motor: number;
  diferencia: number;
  peor_mes: number;
  cuadra: boolean;
}

/** El P&L agrupado por NATURALEZA del gasto, no por departamento.
 *
 * Owner, 2026-11-09: *«Ingreso − Costo − Planilla − Opex igual a GOP … solo
 * necesito poder ir viendo los totales por departamento de cada categoría»*.
 *
 * Viene con la MISMA forma que `PLDetail` a propósito: así la pantalla y el
 * Excel reusan el armador de cuadros y no hay un segundo formato de payload
 * que mantener.
 */
export interface PLPorCategoria extends Omit<PLDetail, "club" | "clases" | "control"> {
  formato: "categoria";
  cuadre: CuadrePorCategoria[];
}

export async function getPLPorCategoria(
  ambito: string, scenarioId: string, comparar: string[] = [],
): Promise<PLPorCategoria> {
  const cmp = comparar.length
    ? `&comparar=${encodeURIComponent(comparar.join(","))}` : "";
  return api.get<PLPorCategoria>(
    `/reports/pl-por-categoria/${encodeURIComponent(ambito)}/`
    + `?scenario_id=${encodeURIComponent(scenarioId)}${cmp}`);
}

/** El Excel con la FORMA del cuadro (dos pisos de encabezado). Lo arma el
 *  servidor con los mismos parametros de la pantalla: mandarle el cuadro ya
 *  armado seria una segunda forma de llegar al numero. */
export async function bajarPLDetailExcel(
  ambito: string, scenarioId: string, comparar: string[], mes: number,
): Promise<Blob> {
  const base = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api";
  const cmp = comparar.length
    ? `&comparar=${encodeURIComponent(comparar.join(","))}` : "";
  const res = await fetch(
    `${base}/reports/pl-detail/${encodeURIComponent(ambito)}/excel/`
    + `?scenario_id=${encodeURIComponent(scenarioId)}${cmp}&mes=${mes}`,
    { headers: authHeaders() });
  if (!res.ok) throw new Error(`API ${res.status}: ${await res.text()}`);
  return res.blob();
}

export interface PLKpis {
  rooms_available: number;
  rooms_occupied: number;
  guests: number;
  occupancy_pct: number;
  adr: number;
  revpar: number;
  // Club Madresal. OPCIONALES a propósito: el backend no manda la clave cuando
  // la propiedad no tiene socios cargados, y así la pantalla distingue «no hay
  // Club» de «hay Club con cero socios». El owner avisó que el Club se va a
  // operar por fuera; el día que salga, dejan de venir y los renglones se
  // apagan solos.
  /** Socios pagando: el SALDO del último mes del período, NO la suma. */
  club_pagando?: number;
  /** Miembros TOTALES: incluye condicionados y en acuerdo de pago. Mismo
   *  criterio de saldo. En Amarena hoy llega en 0 —sólo se cargó «pagando»—
   *  y por eso la fila de la junta no se dibuja hasta que haya dato. */
  club_total?: number;
  /** Socios-mes del período — el denominador de la cuota, como las noches del ADR. */
  club_socios_mes?: number;
  /** Ingreso del Club ÷ socios-mes: la cuota mensual promedio.
   *
   *  En un MES suelto el denominador son los socios de ese mes, así que es
   *  simplemente ingreso ÷ socios. En un período agregado se pondera por
   *  socios-mes, igual que el ADR por noches. */
  club_cuota_promedio?: number;
}

export interface PLMonth {
  month: number;
  kpis: PLKpis;
  lines: PLLine[];
}

export interface PLMonthly {
  scenario_id: string;
  year: number;
  months: PLMonth[];
  annual: Record<string, number>;
  annual_kpis?: PLKpis;
}

// ─── Multi-version compare (A4) ───────────────────────────────────────────────
export interface PLColumn {
  kpis: PLKpis;
  lines: PLLine[];
}

export interface PLCompareVersion {
  scenario_id: string;
  label: string;
  type: string;
  year: number;
  version: string;
  month: PLColumn;   // single month
  ytd: PLColumn;     // jan..month
  full: PLColumn;    // 12 months
  /** Meses que este forecast da por CERRADOS y que el Actual no tiene cargados.
   *
   *  ⚠️ Es el cero más caro del sistema: un mes dentro del corte no se calcula
   *  con el checkbook del forecast, se lee del Actual enlazado. Si ese mes no se
   *  subió, la columna sale en CERO y tapa la proyección que el forecast sí
   *  tenía — sin error y sin aviso. */
  meses_cerrados_sin_dato?: number[];
}

export interface PLCompare {
  month: number;
  versions: PLCompareVersion[];
}

export interface PLManualInput {
  month: number;
  rent: string;
  mgmt_fee_pct_3: string;
  mgmt_fee_pct_5: string;
  /** Piso del management fee en USD: fee = max(ingreso × %, mínimo). */
  mgmt_fee_min?: string;
  properties_insurance: string;
  capital_reserve: string;
  capital_reserve_pct: string;
  large_capex: string;
  bank_interest: string;
  depreciation: string;
  income_tax_rate: string;
}

export interface RecalcResult {
  scenario_id: string;
  payroll_entries_updated: number;
  allocation_entries: number;
  pl_lines: number;
  status: string;
}

export async function getPLMonth(scenarioId: string, month: number) {
  return api.get<{ scenario_id: string; month: number; year: number; kpis: PLKpis; lines: PLLine[] }>(
    `/pl/${scenarioId}/month/${month}/`,
  );
}

export async function getPLMonthly(scenarioId: string, unidad?: "" | "hotel" | "villas"): Promise<PLMonthly> {
  return api.get<PLMonthly>(`/pl/${scenarioId}/monthly/${unidad ? `?unidad=${unidad}` : ""}`);
}

// ── Budget Big Picture ────────────────────────────────────────────────────────
export interface BPGroupBlock { group: string; name: string; revenue: number; payroll: number; opex: number; cost: number; }
export interface BigPictureBreakdown { scenario_id: string; operating: BPGroupBlock[]; overhead: BPGroupBlock[]; }
export async function getBigPictureBreakdown(scenarioId: string): Promise<BigPictureBreakdown> {
  return api.get<BigPictureBreakdown>(`/scenarios/${scenarioId}/big-picture-breakdown/`);
}
export interface BPVersionMeta { id: string; name: string; base_scenario_id: string | null; target_year: number; updated_at: string | null; }
export interface BPVersion { id: string; name: string; base_scenario_id: string | null; target_year: number; growth: Record<string, number>; }
export async function listBigPictureVersions(hotelId = HOTEL_ID): Promise<BPVersionMeta[]> {
  return api.get<BPVersionMeta[]>(`/big-picture-versions/?hotel_id=${hotelId}`);
}
export async function getBigPictureVersion(id: string): Promise<BPVersion> {
  return api.get<BPVersion>(`/big-picture-versions/${id}/`);
}
export interface ApplyBPResult { dry_run: boolean; target: string; preview: { revenue: number; gop: number; ebitda: number; net: number }; }
export async function applyBigPicture(targetId: string, body: { base_scenario_id: string; groups: Record<string, { revenue: number; payroll: number; opex: number; cost: number }>; belowgop_total: number; stats: { rooms_available: number; rooms_occupied: number; guests: number } }, dryRun = false): Promise<ApplyBPResult> {
  return api.post<ApplyBPResult>(`/scenarios/${targetId}/apply-big-picture/?dry_run=${dryRun}`, body);
}

export async function saveBigPictureVersion(body: { id?: string; name: string; base_scenario_id?: string | null; target_year?: number; growth: Record<string, number> }): Promise<{ id: string; name: string }> {
  return api.post<{ id: string; name: string }>(`/big-picture-versions/`, body);
}
export async function deleteBigPictureVersion(id: string): Promise<{ ok: boolean }> {
  return api.delete<{ ok: boolean }>(`/big-picture-versions/${id}/`);
}

export interface PLCompareRangeVersion {
  scenario_id: string; label: string; type: string; year: number; version: string;
  range: PLColumn;
}
export interface PLCompareRange {
  from_month: number; to_month: number; versions: PLCompareRangeVersion[];
}
export async function getPLCompareRange(scenarioIds: string[], fromMonth: number, toMonth: number): Promise<PLCompareRange> {
  const ids = scenarioIds.join(",");
  return api.get<PLCompareRange>(`/pl/compare-range/?scenarios=${encodeURIComponent(ids)}&from_month=${fromMonth}&to_month=${toMonth}`);
}

export async function getPLCompare(scenarioIds: string[], month = 12): Promise<PLCompare> {
  const ids = scenarioIds.filter(Boolean).join(",");
  return api.get<PLCompare>(`/pl/compare/?scenarios=${encodeURIComponent(ids)}&month=${month}`);
}

// ─── Revenue por tipo de habitación (A3) ──────────────────────────────────────
export interface RoomTypeRow {
  room_type_id: string;
  room_type_code?: string;
  room_type_name: string;
  units: number;
  nights_available: number;
  nights_occupied: number;
  occupancy_pct: number;
  revenue: number;
  adr: number;
  pax: number;
  pct_of_total?: number;
}
export interface RevenueByRoomType {
  scenario_id: string;
  year: number;
  room_types: { id: string; code?: string; name: string; units: number }[];
  months: { month: number; rows: RoomTypeRow[] }[];
  annual: RoomTypeRow[];
  /** Meses fijados para reporting: se leen de la foto, no del escenario. */
  fijados?: Record<string, { tipo: "ACTUAL" | "FORECAST"; origen: string | null; fijado_en: string | null }>;
}

// Etiqueta unificada de room type en TODA la app: "CÓDIGO · Nombre" (código fijo).
export const rtLabel = (code: string | undefined | null, name: string | undefined | null): string =>
  code ? `${code} · ${name ?? ""}` : (name ?? "");
export async function getRevenueByRoomType(scenarioId: string): Promise<RevenueByRoomType> {
  return api.get<RevenueByRoomType>(`/scenarios/${scenarioId}/revenue/by-room-type/`);
}

export interface ImportRoomStatsResult {
  dry_run: boolean; imported?: boolean; scenario: string;
  months_present: number[]; room_types: string[]; rows: number;
  total_revenue: number; total_nights_occupied: number;
}
export interface OtbMonth {
  month: number; total_revenue: number; rooms_revenue: number; rooms_available: number;
  rooms_occupied: number; guests: number; adr: number; occupancy_pct: number;
}
export interface OnTheBooks { scenario_id: string; year: number; week: number; has_data: boolean; months: OtbMonth[]; }
export async function getOnTheBooks(scenarioId: string, week: number, year?: number): Promise<OnTheBooks> {
  return api.get<OnTheBooks>(`/scenarios/${scenarioId}/onthebooks/?week=${week}${year != null ? `&year=${year}` : ""}`);
}
export async function getOtbYears(scenarioId: string, week?: number): Promise<{ scenario_id: string; years: number[] }> {
  return api.get(`/scenarios/${scenarioId}/otb-years/${week != null ? `?week=${week}` : ""}`);
}
/** Baja la plantilla EDITABLE del country mix (la grilla cruda, re-subible).
 *  Distinta del «⬇ Excel», que es un reporte con variance y no vuelve. */
export function urlPlantillaCountry(scenarioId: string): string {
  return `${BASE}/scenarios/${scenarioId}/country-mix/plantilla.xlsx`;
}

/** Sube la plantilla corregida. Sin `confirmar`, solo REVISA y no guarda. */
export async function subirPlantillaCountry(scenarioId: string, archivo: File, confirmar: boolean): Promise<{
  guardado: boolean; filas: number; celdas?: number; total_cambios: number;
  cambios: { pais: string; metric: string; antes: number | null; ahora: number | null }[];
}> {
  const form = new FormData();
  form.append("file", archivo);
  const res = await fetch(`${BASE}/scenarios/${scenarioId}/country-mix/plantilla/?confirmar=${confirmar}`, { method: "POST", body: form, headers: authHeaders() });
  if (!res.ok) { throw new Error(`API ${res.status}: ${await res.text()}`); }
  return res.json();
}

/** Sube el `res_statistics1` de Opera: país de origen por mes, noches y pax.
 *  Devuelve qué países cayeron en «Others» y con cuánto, para poder decidir a
 *  quién promover a la lista con criterio y no de memoria. */
export interface CountryXmlOk {
  imported: boolean; year: number; anios_en_el_archivo: number[]; meses: number[];
  month?: number; meses_ya_cargados: number[]; meses_sobrescritos_a_mano: number[];
  paises: number; lista_inferida: boolean; filas: number;
  total_noches: number; total_pax: number;
  en_others: { pais: string; noches: number; pax: number }[];
}

/** El backend frenó porque esos meses ya se corrigieron a mano. No es un error:
 *  es una decisión que le toca a quien sube. Se distingue del resto de fallos
 *  para poder ofrecer «sobrescribir» en vez de mostrar un `API 409:` crudo. */
export class CountryXmlPisaria extends Error {
  constructor(public meses: number[], mensaje: string) { super(mensaje); this.name = "CountryXmlPisaria"; }
}

/** El archivo trae varios meses y se sube uno por vez: hay que elegir cuál.
 *  Tampoco es un error — es la pregunta que falta. */
export class CountryXmlElegirMes extends Error {
  constructor(public meses: number[], public year: number, mensaje: string) {
    super(mensaje); this.name = "CountryXmlElegirMes";
  }
}

export async function importCountryXml(
  scenarioId: string, archivo: File,
  opts?: { year?: number; month?: number; sobrescribir?: boolean },
): Promise<CountryXmlOk> {
  const form = new FormData();
  form.append("file", archivo);
  const q = new URLSearchParams();
  if (opts?.year != null) q.set("year", String(opts.year));
  if (opts?.month != null) q.set("month", String(opts.month));
  if (opts?.sobrescribir) q.set("sobrescribir", "true");
  const res = await fetch(`${BASE}/scenarios/${scenarioId}/import-country-xml/${q.toString() ? `?${q}` : ""}`,
    { method: "POST", body: form, headers: authHeaders() });
  if (res.status === 409) {
    const d = await res.json().catch(() => null);
    const det = d?.detail;
    if (det?.motivo === "meses_corregidos_a_mano") throw new CountryXmlPisaria(det.meses ?? [], det.mensaje ?? "");
    if (det?.motivo === "elegir_mes") throw new CountryXmlElegirMes(det.meses_disponibles ?? [], det.year, det.mensaje ?? "");
  }
  if (!res.ok) { throw new Error(`API ${res.status}: ${await res.text()}`); }
  return res.json();
}

export async function importOtbXml(scenarioId: string, week: number, fullRevenue: File, onlyRooms?: File): Promise<{ imported: boolean; week: number; years: number[]; days: number; daily_cells: number; months: number; dias_en_ambos_bloques: number; por_anio: { year: number; revenue: number; noches: number; meses: number }[] }> {
  const form = new FormData();
  form.append("full_revenue", fullRevenue);
  if (onlyRooms) form.append("only_rooms", onlyRooms);
  const res = await fetch(`${BASE}/scenarios/${scenarioId}/import-otb-xml/?week=${week}`, { method: "POST", body: form, headers: authHeaders() });
  if (!res.ok) { throw new Error(`API ${res.status}: ${await res.text()}`); }
  return res.json();
}

export interface OtbEntryRow { month: number; total_revenue: number; rooms_revenue: number; rooms_occupied: number; guests: number; }
export async function getOtbEntry(scenarioId: string, week: number, year?: number): Promise<{ scenario_id: string; week: number; year: number; rows: OtbEntryRow[] }> {
  return api.get(`/scenarios/${scenarioId}/onthebooks-entry/?week=${week}${year != null ? `&year=${year}` : ""}`);
}
export async function saveOtbEntry(scenarioId: string, week: number, rows: OtbEntryRow[], year?: number): Promise<{ saved: boolean; rows_saved: number }> {
  return api.put(`/scenarios/${scenarioId}/onthebooks-entry/?week=${week}${year != null ? `&year=${year}` : ""}`, { rows });
}
export async function getOtbWeeks(scenarioId: string): Promise<{ scenario_id: string; weeks: number[] }> {
  return api.get(`/scenarios/${scenarioId}/otb-weeks/`);
}
export async function clearOtb(scenarioId: string, week?: number): Promise<{ cleared: boolean; week: number | null; months_deleted: number; daily_deleted: number }> {
  return api.delete(`/scenarios/${scenarioId}/otb/${week != null ? `?week=${week}` : ""}`);
}
export async function getOtbParams(scenarioId: string): Promise<{ scenario_id: string; default: number; by_week: Record<string, number> }> {
  return api.get(`/scenarios/${scenarioId}/otb-params/`);
}
export async function saveOtbParam(scenarioId: string, week: number, onPropPct: number): Promise<{ week: number; on_prop_pct: number }> {
  return api.put(`/scenarios/${scenarioId}/otb-params/?week=${week}`, { on_prop_pct: onPropPct });
}

export interface OtbPacingSnapshot { week: number; total_revenue: number; rooms_occupied: number; delta_vs_prev: number | null; }
export interface OtbPacing { scenario_id: string; year: number; rooms_available: number; snapshots: OtbPacingSnapshot[]; }
export async function getOtbPacing(scenarioId: string, year?: number): Promise<OtbPacing> {
  return api.get<OtbPacing>(`/scenarios/${scenarioId}/otb-pacing/${year != null ? `?year=${year}` : ""}`);
}

export interface DailyOccDay { day: number; rooms_sold: number; occ_pct: number; }
export interface DailyOccMonth { month: number; ndays: number; avg_occ: number; days: (DailyOccDay | null)[]; }
export interface DailyOcc { scenario_id: string; year: number; week: number; inventory: number; has_data: boolean; months: DailyOccMonth[]; }
export async function getDailyOcc(scenarioId: string, week: number, year?: number): Promise<DailyOcc> {
  return api.get<DailyOcc>(`/scenarios/${scenarioId}/daily-occ/?week=${week}${year != null ? `&year=${year}` : ""}`);
}
export async function getDailyOccEntry(scenarioId: string, week: number): Promise<{ rows: { month: number; days: number[] }[] }> {
  return api.get(`/scenarios/${scenarioId}/daily-occ-entry/?week=${week}`);
}
export async function saveDailyOccEntry(scenarioId: string, week: number, rows: { month: number; days: number[] }[]): Promise<{ saved: boolean; cells_saved: number }> {
  return api.put(`/scenarios/${scenarioId}/daily-occ-entry/?week=${week}`, { rows });
}

// ─── Channel Mix (Market Set) ──────────────────────────────────────────────
export type ChannelMetric = "rooms" | "pax";
export interface ChannelMixRow { channel: string; value: number; pct: number; }
export interface ChannelMix { scenario_id: string; ytd: number; metric: ChannelMetric; has_data: boolean; total: number; channels: ChannelMixRow[]; }
export async function getChannelMix(scenarioId: string, ytd: number, metric: ChannelMetric = "rooms"): Promise<ChannelMix> {
  return api.get(`/scenarios/${scenarioId}/channel-mix/?ytd=${ytd}&metric=${metric}`);
}
export interface ChannelMixEntryRow { month: number; values: number[]; }
export async function getChannelMixEntry(scenarioId: string, metric: ChannelMetric = "rooms"): Promise<{ scenario_id: string; metric: ChannelMetric; channels: string[]; rows: ChannelMixEntryRow[] }> {
  return api.get(`/scenarios/${scenarioId}/channel-mix-entry/?metric=${metric}`);
}
export async function saveChannelMixEntry(scenarioId: string, rows: ChannelMixEntryRow[], metric: ChannelMetric = "rooms"): Promise<{ saved: boolean; metric: ChannelMetric; rows_saved: number }> {
  return api.put(`/scenarios/${scenarioId}/channel-mix-entry/?metric=${metric}`, { rows });
}

// ─── Country Mix (país / mercado) ──────────────────────────────────────────
export interface CountryMixRow { country: string; value: number; pct: number; }
export interface CountryMix { scenario_id: string; ytd: number; metric: ChannelMetric; has_data: boolean; total: number; countries: CountryMixRow[]; }
export async function getCountryMix(scenarioId: string, ytd: number, metric: ChannelMetric = "rooms"): Promise<CountryMix> {
  return api.get(`/scenarios/${scenarioId}/country-mix/?ytd=${ytd}&metric=${metric}`);
}
export interface CountryMixEntryRow { country: string; values: number[]; }
export async function getCountryMixEntry(scenarioId: string, metric: ChannelMetric = "rooms"): Promise<{ scenario_id: string; metric: ChannelMetric; rows: CountryMixEntryRow[] }> {
  return api.get(`/scenarios/${scenarioId}/country-mix-entry/?metric=${metric}`);
}
export async function saveCountryMixEntry(scenarioId: string, rows: CountryMixEntryRow[], metric: ChannelMetric = "rooms"): Promise<{ saved: boolean; metric: ChannelMetric; rows_saved: number }> {
  return api.put(`/scenarios/${scenarioId}/country-mix-entry/?metric=${metric}`, { rows });
}

// ─── Ops KPI (tabla manual de indicadores operativos) ─────────────────────────
export interface OpsKpiRow { kpi: string; target: string; actual: string; owner: string; action: string; }
export async function getOpsKpi(scenarioId: string): Promise<{ scenario_id: string; rows: OpsKpiRow[] }> {
  return api.get(`/scenarios/${scenarioId}/ops-kpi/`);
}
export async function saveOpsKpi(scenarioId: string, rows: OpsKpiRow[]): Promise<{ saved: boolean; rows_saved: number }> {
  return api.put(`/scenarios/${scenarioId}/ops-kpi/`, { rows });
}

// ─── Balance Sheet (Integrity) ────────────────────────────────────────────────
export interface BalanceSheetRow { label: string; indent: number; section: string; is_total: boolean; usd: number; crc: number; }
export interface BalanceSheetPeriod { year: number; month: number; }
export async function getBalanceSheetPeriods(scenarioId: string): Promise<{ scenario_id: string; periods: BalanceSheetPeriod[] }> {
  return api.get(`/scenarios/${scenarioId}/balance-sheet/periods/`);
}
export async function getBalanceSheet(scenarioId: string, year: number, month: number): Promise<{ scenario_id: string; year: number; month: number; has_data: boolean; rows: BalanceSheetRow[] }> {
  return api.get(`/scenarios/${scenarioId}/balance-sheet/?year=${year}&month=${month}`);
}
export interface BalanceSheetMatrixRow { order_idx: number; label: string; indent: number; section: string; is_total: boolean; usd: Record<number, number>; crc: Record<number, number>; }
export async function getBalanceSheetMatrix(scenarioId: string, year: number): Promise<{ scenario_id: string; year: number; months: number[]; has_data: boolean; rows: BalanceSheetMatrixRow[] }> {
  return api.get(`/scenarios/${scenarioId}/balance-sheet/matrix/?year=${year}`);
}
// ─── Cash Flow Budget ─────────────────────────────────────────────────────────
export interface CashFlowBudgetRow {
  section: string; key: string; label: string;
  /** Clave dentro de `cfbFila`. El motor NOMBRA y la pantalla traduce; viene solo
   *  cuando el rotulo es una etiqueta fija (los que salen de la BASE no la traen,
   *  porque eso es dato y se muestra tal cual llega). Ver `rotuloFila()`. */
  label_key?: string;
  kind: "auto" | "input" | "subtotal" | "subtotal_strong" | "total" | "total_strong";
  editable: boolean; values: number[]; full_year: number;
  mode?: "manual" | "pct_sales" | "days" | "lead_lag"; pct?: number | null; lag?: number; driven?: boolean;
  actual_months?: number[]; override_months?: number[];
}
export interface CashFlowCalib { ytd: number; ytd_sales: number; implied_pct: number | null; months: number; }
export type WcParams = Record<string, number | number[] | number[][] | boolean | null>;
export interface WcModel { enabled: boolean; params: WcParams; timing_matrix?: number[][]; timing_offsets?: number[]; }
export interface BalanceProjectionLine { label: string; section: string; is_total: boolean; indent: number; anchor: number; values: number[]; }
export interface BalanceProjection {
  scenario_id: string; year: number; anchor_year: number; anchor_month: number; horizon: number;
  lines: BalanceProjectionLine[];
  fuentes?: { anio: number; label: string; scenario_id: string }[];
  checks?: { cuadre: number[]; caja_cf: (number | null)[]; caja_vs_cf: (number | null)[]; residuo_noi: number[] };
  avisos?: string[];
}
export async function getBalanceSheetProjection(scenarioId: string, months = 24): Promise<BalanceProjection> {
  return api.get<BalanceProjection>(`/scenarios/${scenarioId}/balance-sheet-projection/?months=${months}`);
}
/** De dónde salió la caja inicial. null = se escribió a mano. */
export interface OpeningAnchor {
  scenario_id: string; label: string | null; anchored_at: string | null;
}
export interface CashFlowBudget {
  scenario_id: string; year: number; opening_cash: number; rows: CashFlowBudgetRow[];
  opening_anchor?: OpeningAnchor | null;
  /** El mismo flujo corrido sin las Villas (solo lectura) y cuánto de la caja inicial es de ellas. */
  sin_villas?: boolean;
  criterios_de?: { scenario_id: string; label: string } | null;
  calibration?: Record<string, CashFlowCalib>; wc_model?: WcModel;
  wc_integrated?: { prior?: { id: string; year: number; label: string } | null; next?: { id: string; year: number; label: string } | null } | null;
  has_overrides?: boolean;
  copy_result?: { version_name: string; months: number[]; mapped: string[]; skipped: string[] };
  renta?: { tasa: number; ebt: number; a_pagar: number; mes_pago: number; pago_manual: number; pasa_al_flujo: number } | null;
  /** Detalle del cálculo (sub-pestañas Supuestos / Fórmulas / Cruce / Control). */
  calculo?: {
    series: Record<string, number[]>;
    prev: Record<string, number>;
    inputs: { revenue: number[]; costs: number[]; model_costs: number[]; payroll: number[]; fb: number[]; insurance: number[] };
    has_prior: boolean; has_next: boolean;
    planilla?: Record<string, number[]>;
    honorarios?: { pct_fee: number[]; pct_roy: number[]; minimo: number[]; fee: number[]; roy: number[]; revenue: number[]; proc?: number[] };
  } | null;
}
export async function getCashflowBudget(scenarioId: string, sinVillas = false): Promise<CashFlowBudget> {
  return api.get<CashFlowBudget>(`/scenarios/${scenarioId}/cashflow-budget/${sinVillas ? "?sin_villas=true" : ""}`);
}
export async function copyCashflowFromVersion(scenarioId: string, versionId: string, months: number[] = [1, 2, 3, 4, 5]): Promise<CashFlowBudget> {
  return api.post<CashFlowBudget>(`/scenarios/${scenarioId}/cashflow-budget/copy-from-version/?version_id=${encodeURIComponent(versionId)}&months=${months.join(",")}`, {});
}
export async function saveCashflowWcOverrides(scenarioId: string, overrides: Record<string, Record<string, number>>): Promise<CashFlowBudget> {
  return api.put<CashFlowBudget>(`/scenarios/${scenarioId}/cashflow-budget/wc-overrides/`, { overrides });
}
/** Un componente del drill-down: el `label` es el respaldo en espanol y
 *  `label_key` + `label_params` son lo que arma la frase en el idioma del
 *  usuario (namespace `cfbParte`). Ver `rotuloParte()`. */
export interface WcBreakdownParte {
  label: string; amount: number;
  label_key?: string;
  label_params?: Record<string, string | number>;
}
export interface WcBreakdown {
  row: string; month_label: string; total: number; check: number;
  parts: WcBreakdownParte[];
}
export async function getWcBreakdown(scenarioId: string, row: string, month: number): Promise<WcBreakdown> {
  return api.get<WcBreakdown>(`/scenarios/${scenarioId}/cashflow-budget/wc-breakdown/?row=${encodeURIComponent(row)}&month=${month}`);
}
export interface PlBreakdown {
  line: string; month: number; month_label: string;
  source: string; link: string; link_label: string;
  parts: { code: string; label: string; amount: number }[]; total: number;
}
export async function getPlBreakdown(scenarioId: string, line: string, month: number): Promise<PlBreakdown> {
  return api.get<PlBreakdown>(`/scenarios/${scenarioId}/pl-breakdown/?line=${encodeURIComponent(line)}&month=${month}`);
}
/** ¿El reporte refleja lo último que se editó, o hay cambios sin recalcular?
 *  Editar un salario o una regla de reparto NO se propaga solo: hay que
 *  Recalcular. Esto lo detecta comparando marcas de tiempo. */
export interface RecalcState {
  last_recalc_at: string | null;
  stale: boolean;
  changed: { que: string; cuando: string }[];
}
export async function getRecalcState(scenarioId: string): Promise<RecalcState> {
  return api.get<RecalcState>(`/scenarios/${scenarioId}/recalc-state/`);
}

/** ¿La caja inicial anclada sigue siendo el cierre de su escenario fuente?
 *  Va aparte del payload a propósito: recalcular el cierre del origen cuesta
 *  otro P&L completo y duplicaría el tiempo de carga de la pantalla. */
export interface AnchorCheck {
  anchored: boolean; label?: string | null; anchored_at?: string | null;
  stored?: number; current?: number; diff?: number; stale?: boolean;
  source_missing?: boolean;
}
export async function checkOpeningAnchor(scenarioId: string): Promise<AnchorCheck> {
  return api.get<AnchorCheck>(`/scenarios/${scenarioId}/cashflow-budget/anchor-check/`);
}
export async function anchorOpeningCash(scenarioId: string, sourceScenarioId: string): Promise<CashFlowBudget & { anchored_from?: { scenario_id: string; year: number; label?: string; ending_cash: number; anchored_at?: string } }> {
  return api.post(`/scenarios/${scenarioId}/cashflow-budget/anchor-opening/?source_scenario_id=${encodeURIComponent(sourceScenarioId)}`, {});
}
export async function saveCashflowBudgetInputs(
  scenarioId: string, openingCash: number, rows: { row_key: string; values: number[] }[]
): Promise<CashFlowBudget> {
  return api.put<CashFlowBudget>(`/scenarios/${scenarioId}/cashflow-budget/inputs/`, { opening_cash: openingCash, rows });
}
export async function saveCashflowBudgetDrivers(
  scenarioId: string, drivers: { row_key: string; mode: "manual" | "pct_sales" | "days" | "lead_lag"; pct: number | null; lag?: number }[]
): Promise<CashFlowBudget> {
  return api.put<CashFlowBudget>(`/scenarios/${scenarioId}/cashflow-budget/drivers/`, { drivers });
}
export async function saveCashflowBudgetWcModel(
  scenarioId: string, enabled: boolean, params: WcParams
): Promise<CashFlowBudget> {
  return api.put<CashFlowBudget>(`/scenarios/${scenarioId}/cashflow-budget/wc-model/`, { enabled, params });
}

// ── Cash Flow Método Directo (portado de Luz de Mono) ──────────────────────
export interface CfDirectoRow {
  label: string; values: number[]; full_year: number; kind: string;
  key?: string; editable?: boolean;
  /** La CLAVE de la explicación; el texto vive en el catálogo (`cfdAyuda`). */
  ayuda?: { clave: string };
  /** La clave del rótulo. Ausente en las filas por departamento: ahí el
   *  `label` es el nombre que viene de la base, o sea dato. */
  label_key?: string;
  /** Datos del rótulo (p. ej. la tasa de IVA, que es un criterio editable y
   *  por eso NO puede ir escrita dentro del texto). */
  label_params?: Record<string, string | number>;
}
export interface CashFlowDirecto {
  renta?: RentaAnual;
  sin_villas?: boolean;
  opening_cash: number;
  params: Record<string, number | number[]>;
  manual: Record<string, number[]>;
  defaults: Record<string, number | number[]>;
  resumen: CfDirectoRow[];
  aux_ingresos: CfDirectoRow[];
  aux_nomina: CfDirectoRow[];
  aux_proveedores: CfDirectoRow[];
  aux_gastos_propiedad: CfDirectoRow[];
  aux_iva: CfDirectoRow[];
  // Tabs para justificar al dueño (owner 2026-12-14).
  supuestos?: CfdSupuesto[];
  matriz_cobro?: { columnas: string[]; filas: number[][] };
  puente?: CfDirectoRow[];
  capex_fin?: CfDirectoRow[];
}
export interface CfdSupuesto { grupo: string; label: string; valor: number | string; tipo: "pct" | "int" | "usd" | "x" | "txt"; fuente: string; }
export async function getCashflowDirecto(scenarioId: string, sinVillas = false): Promise<CashFlowDirecto> {
  return api.get<CashFlowDirecto>(`/scenarios/${scenarioId}/cashflow-directo/${sinVillas ? "?sin_villas=true" : ""}`);
}

// ── Retención de renta al salario (impuesto por tramos, por persona) ─────────
export interface TramoRenta { n: number; desde: number; hasta: number | null; tasa: number; etiqueta: string; }
export interface EmpleadoRetencion {
  position_id: string; empleado: string; puesto: string;
  dept_code: string; dept_name: string;
  base_usd: number[]; impuesto_usd: number[]; tramo: number[];
  base_anual: number; impuesto_anual: number; afecto: boolean;
}
export interface Retenciones {
  scenario_id: string; year: number;
  tramos: TramoRenta[]; tc_mes: number[];
  deduce_ccss: boolean; ccss_obrera_rate: number;
  empleados: EmpleadoRetencion[];
  total_mes: number[]; base_mes: number[];
  total_anual: number; base_anual: number;
  empleados_afectos: number; empleados_total: number;
}
export async function getRetenciones(scenarioId: string, sinVillas = false): Promise<Retenciones> {
  return api.get<Retenciones>(`/scenarios/${scenarioId}/retenciones/${sinVillas ? "?sin_villas=true" : ""}`);
}
export interface RentaAnual {
  tasa: number; ebt: number; impuesto_bruto: number; creditos_tarjeta: number;
  neto: number; a_pagar: number; saldo_a_favor: number;
  mes_pago: number; pago_manual: number; pasa_al_flujo: number;
}
export async function saveTramosRenta(
  scenarioId: string, tramos: Partial<TramoRenta>[], deduceCcss: boolean,
  renta?: { renta_tasa?: number; renta_pago_manual?: number; renta_mes_pago?: number },
) {
  return api.put(`/scenarios/${scenarioId}/retenciones/tramos/`,
    { tramos, deduce_ccss: deduceCcss, ...(renta ?? {}) });
}
export async function saveCashflowDirecto(
  scenarioId: string, params: Record<string, number | number[]>, manual: Record<string, number[]>
): Promise<{ ok: boolean }> {
  return api.put<{ ok: boolean }>(`/scenarios/${scenarioId}/cashflow-directo/`, { params, manual });
}

export function balanceSheetTemplateUrl(scenarioId: string, year?: number, month?: number): string {
  const base = dlUrl(`/scenarios/${scenarioId}/balance-sheet/export/excel/`);
  const extra = (year && month) ? `&year=${year}&month=${month}` : "";
  return base + extra;
}
export async function importBalanceSheet(scenarioId: string, file: File, dryRun = false): Promise<{ dry_run: boolean; imported?: boolean; rows_saved?: number; periods: BalanceSheetPeriod[]; lines: number; check: { year: number; month: number; total_assets: number | null; total_liab_equity: number | null }[] }> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`${BASE}/scenarios/${scenarioId}/import-balance-sheet/?dry_run=${dryRun}`, { method: "POST", body: form, headers: authHeaders() });
  if (!res.ok) throw new Error(`API ${res.status}: ${await res.text()}`);
  return res.json();
}

export interface RoomStatsEntryRow {
  room_type_name: string; units: number; nights_available: number;
  nights_occupied: number; revenue: number; pax: number;
}
export interface RoomStatsEntry {
  scenario_id: string; year: number; month: number; days_in_month: number; rows: RoomStatsEntryRow[];
}
export async function getRoomStatsEntry(scenarioId: string, month: number): Promise<RoomStatsEntry> {
  return api.get<RoomStatsEntry>(`/scenarios/${scenarioId}/room-stats-entry/${month}/`);
}
/**
 * Trae los room stats del ACTUAL del mismo año a este escenario.
 *
 * Owner, 2026-10-13: *«puedes copiar los actuales en forecast September»* ·
 * *«de enero a setiembre»*. Un forecast nuevo arranca sin estadísticas y los
 * meses cerrados hay que traerlos del Actual — a mano son seis categorías por
 * nueve meses, y basta una fila en blanco para que se vayan sus noches
 * disponibles y la ocupación salga más alta de lo real.
 *
 * ⚠️ Solo toca los meses 1..`hasta_mes`. Lo que el escenario tenga de ahí en
 * adelante es SU proyección y no se pisa. Sin `hastaMes` llega hasta el último
 * mes que el Actual tiene con noches ocupadas.
 */
export async function copiarRoomStatsDeActuales(
  scenarioId: string, hastaMes?: number,
): Promise<{ scenario_id: string; desde: string; hasta_mes: number;
             meses: number[]; filas: number }> {
  return api.post(`/scenarios/${scenarioId}/room-stats/copiar-actuales/`,
                  { hasta_mes: hastaMes ?? null });
}

export async function saveRoomStatsEntry(scenarioId: string, month: number,
  rows: { room_type_name: string; units: number; nights_occupied: number; revenue: number; pax: number }[],
): Promise<{ saved: boolean; month: number; rows_saved: number;
             /** Cuántas TENÍA que guardar: las categorías con inventario. Si
              *  `rows_saved` es menor, falta una y sus noches disponibles no
              *  entran al denominador de la ocupación. */
             categorias?: number }> {
  return api.put(`/scenarios/${scenarioId}/room-stats-entry/${month}/`, { rows });
}

export async function importRoomStats(scenarioId: string, file: File, dryRun = false): Promise<ImportRoomStatsResult> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`${BASE}/scenarios/${scenarioId}/import-room-stats/?dry_run=${dryRun}`, {
    method: "POST", body: form, headers: authHeaders(),
  });
  if (!res.ok) { throw new Error(`API ${res.status}: ${await res.text()}`); }
  return res.json();
}

// ─── Planilla por departamento (C4) ───────────────────────────────────────────
export interface PayrollDeptRow {
  dept_code: string;
  dept_name: string;
  headcount: number;
  fte_avg: number;
  sw_annual: number;
  total_annual: number;
}
export interface PayrollDeptReport {
  scenario_id: string;
  depts: PayrollDeptRow[];
  totals: {
    headcount: number; fte_avg: number; sw_annual: number; total_annual: number;
    /** false = la versión no tiene posiciones reales (Actual, meses cerrados del
     *  Forecast: solo el monto del mayor). Su headcount 0 es «no se sabe». */
    con_posiciones?: boolean;
  };
}
/** `porPadre`: junta los sub-departamentos bajo su departamento raíz del
 *  catálogo. Lo usa la Junta para cruzar el Budget (por posición) con el
 *  Forecast y el Actual (planilla del mayor, por código padre). */
export async function getPayrollDeptReport(scenarioId: string, porPadre = false): Promise<PayrollDeptReport> {
  return api.get<PayrollDeptReport>(`/payroll/${scenarioId}/dept-report/${porPadre ? "?por_padre=true" : ""}`);
}

export interface PayrollDeptMonthlyRow {
  dept_code: string; dept_name: string;
  headcount: number[]; fte: number[]; total: number[]; total_annual: number;
}
export interface PayrollDeptMonthlyReport {
  scenario_id: string;
  depts: PayrollDeptMonthlyRow[];
  totals: { headcount: number[]; fte: number[]; total: number[]; total_annual: number };
}
export async function getPayrollDeptReportMonthly(scenarioId: string): Promise<PayrollDeptMonthlyReport> {
  return api.get<PayrollDeptMonthlyReport>(`/payroll/${scenarioId}/dept-report-monthly/`);
}

// ─── FTE real por depto — carga manual/Excel cuando no hay planilla al detalle ─
export async function downloadDeptFteTemplate(scenarioId: string): Promise<Blob> {
  const res = await fetch(`${BASE}/payroll/${scenarioId}/dept-fte-template/`, { headers: authHeaders() });
  if (!res.ok) { throw new Error(`API ${res.status}: ${await res.text()}`); }
  return res.blob();
}
export async function importDeptFte(scenarioId: string, file: File, dryRun = false): Promise<{ dry_run: boolean; imported?: boolean; months_present: number[]; rows: number }> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`${BASE}/payroll/${scenarioId}/import-dept-fte/?dry_run=${dryRun}`, {
    method: "POST", body: form, headers: authHeaders(),
  });
  if (!res.ok) { throw new Error(`API ${res.status}: ${await res.text()}`); }
  return res.json();
}

// ─── Gastos por depto y cuenta (C6: OPEX / Costos) ────────────────────────────
export interface DeptAccountReport {
  scenario_id: string;
  depts: {
    dept_code: string;
    annual: number;
    accounts: { account_code: string; account_name: string; annual: number }[];
  }[];
}
export async function getOpexReport(scenarioId: string): Promise<DeptAccountReport> {
  return api.get<DeptAccountReport>(`/opex/${scenarioId}/report/`);
}

// ─── Flujo de caja proyectado (D1) ────────────────────────────────────────────
export interface CashFlowParams {
  opening_cash: number; dso_days: number; dpo_days: number; distributions_annual: number;
}
export interface CashFlowRow {
  month: number; ebitda: number; ar_change: number; ap_change: number; tax_paid: number;
  operating: number; capex: number; investing: number; distributions: number;
  financing: number; net: number; ending_cash: number;
}
export interface CashFlow {
  scenario_id: string; year: number; params: CashFlowParams;
  opening_cash: number; rows: CashFlowRow[]; ending_cash: number;
}
export async function saveCashflowParams(scenarioId: string, p: CashFlowParams): Promise<{ ok: boolean }> {
  return api.put<{ ok: boolean }>(`/scenarios/${scenarioId}/cashflow/params/`, p);
}

// ─── Panorama fiscal (D2) ─────────────────────────────────────────────────────
export interface TaxParams {
  wh_rate: number; income_tax_rate: number;
  card_pct_rooms: number; card_pct_fb: number; card_pct_spa: number;
  card_pct_tours: number; card_pct_private_bar: number; card_pct_other: number;
}
export interface TaxPanorama {
  scenario_id: string; year: number; params: TaxParams;
  monthly: { month: number; card_revenue: number; withholding: number }[];
  cumulative_wh: number; annual_ebt: number; annual_revenue: number;
  gross_income_tax: number; wh_credit: number; net_income_tax: number;
  credit_balance: number; effective_tax_rate: number;
}
export async function getTax(scenarioId: string): Promise<TaxPanorama> {
  return api.get<TaxPanorama>(`/scenarios/${scenarioId}/tax/`);
}
export async function saveTaxParams(scenarioId: string, p: TaxParams): Promise<{ ok: boolean }> {
  return api.put<{ ok: boolean }>(`/scenarios/${scenarioId}/tax/params/`, p);
}
export async function getCostsReport(scenarioId: string): Promise<DeptAccountReport> {
  return api.get<DeptAccountReport>(`/costs/${scenarioId}/report/`);
}
export async function getRevenueDetailReport(scenarioId: string): Promise<DeptAccountReport> {
  return api.get<DeptAccountReport>(`/scenarios/${scenarioId}/revenue-detail/report/`);
}
export async function getBelowGopReport(scenarioId: string): Promise<DeptAccountReport> {
  return api.get<DeptAccountReport>(`/scenarios/${scenarioId}/belowgop-detail/report/`);
}

export async function getPLManualInputs(scenarioId: string): Promise<PLManualInput[]> {
  return api.get<PLManualInput[]>(`/pl/${scenarioId}/manual/`);
}

export async function savePLManualInput(
  scenarioId: string,
  month: number,
  payload: Partial<Omit<PLManualInput, "month">>,
): Promise<{ ok: boolean; month: number }> {
  // POST, no PUT (405). OpenAPI: /pl/{id}/manual/{month}/ -> POST.
  // Esta es la que guarda renta, seguro, depreciacion y el % de management
  // fee: mientras contesto 405, esas lineas se quedaron en cero.
  return api.post<{ ok: boolean; month: number }>(`/pl/${scenarioId}/manual/${month}/`, payload);
}

export async function recalculatePL(scenarioId: string): Promise<RecalcResult> {
  return api.post<RecalcResult>(`/pl/${scenarioId}/recalculate/`);
}

// ── Mapping admin helpers ──────────────────────────────────────────────────────

export interface ReportLine {
  id: string;
  report_id: string;
  display_order: number;
  line_code: string;
  section: string;
  line_name: string;
  line_type: string;
  parent_line_code: string | null;
  calculation_logic: string | null;
  format_hint: string | null;
  active: boolean;
}

export interface AccountMappingRow {
  id: string;
  active_status: string;
  report_id: string;
  report_line_code: string;
  report_line_name: string | null;
  report_section: string | null;
  display_order: number | null;
  source_origin: string | null;
  source_department: string | null;
  /** El código es lo que RUTEA el P&L; el nombre es la etiqueta. Cuando falta,
   *  la cuenta cae en la línea del primer departamento — por eso se muestra. */
  dept_code: string | null;
  account_code: string;
  account_name_example: string | null;
  financial_nature: string;
  rollup_operator: string;
  sign_rule: string | null;
  notes: string | null;
}

export interface UnmappedAccount {
  dept_code: string;
  account_code: string;
  account_name: string;
  total_activity: number;
}

export interface AccountMappingCreate {
  active_status?: string;
  report_id?: string;
  report_line_code: string;
  report_line_name?: string;
  report_section?: string;
  source_origin?: string;
  source_department?: string;
  /** Si va vacío, el backend lo deriva del nombre del departamento. Se escribe
   *  a mano cuando el nombre no es de los que sabe reconocer. */
  dept_code?: string;
  account_code: string;
  account_name_example?: string;
  financial_nature: string;
  rollup_operator?: string;
  notes?: string;
}

export async function getReportLines(reportId = "P%26L_DETAIL_OWNERS"): Promise<ReportLine[]> {
  return api.get<ReportLine[]>(`/mapping/lines/?report_id=${reportId}`);
}

export async function getAccountMappings(params?: {
  report_line_code?: string;
  active_only?: boolean;
}): Promise<AccountMappingRow[]> {
  const qs = new URLSearchParams({ report_id: "P&L_DETAIL_OWNERS" });
  if (params?.report_line_code) qs.set("report_line_code", params.report_line_code);
  if (params?.active_only) qs.set("active_only", "true");
  return api.get<AccountMappingRow[]>(`/mapping/accounts/?${qs}`);
}

export async function createAccountMapping(body: AccountMappingCreate): Promise<AccountMappingRow> {
  return api.post<AccountMappingRow>(`/mapping/accounts/`, body);
}

export async function updateAccountMapping(
  id: string,
  body: Partial<AccountMappingRow>,
): Promise<AccountMappingRow> {
  return api.put<AccountMappingRow>(`/mapping/accounts/${id}/`, body);
}

export async function deleteAccountMapping(id: string): Promise<void> {
  await api.delete(`/mapping/accounts/${id}/`);
}

export async function getUnmappedAccounts(hotelId = HOTEL_ID): Promise<UnmappedAccount[]> {
  return api.get<UnmappedAccount[]>(`/mapping/unmapped/?hotel_id=${hotelId}`);
}

// ── Cash Flow: versiones presentadas a dueños (planas / congeladas) ───────────
export interface CashFlowVersionRow { section: string; label: string; values: number[]; full_year: number; is_total: boolean; }
export interface CashFlowVersionMeta { id: string; name: string; kind: string; order_idx: number; n_rows: number; created_at: string | null; }
export interface CashFlowVersionFull { id: string; name: string; kind: string; order_idx: number; rows: CashFlowVersionRow[]; }

export async function getCashflowVersions(hotelId = HOTEL_ID): Promise<CashFlowVersionMeta[]> {
  return api.get<CashFlowVersionMeta[]>(`/cashflow-versions/?hotel_id=${hotelId}`);
}
export async function getCashflowVersion(id: string): Promise<CashFlowVersionFull> {
  return api.get<CashFlowVersionFull>(`/cashflow-versions/${id}/`);
}
export async function importCashflowVersion(
  file: File, name: string, opts?: { hotelId?: string; orderIdx?: number; dryRun?: boolean }
): Promise<{ id?: string; name: string; n_rows: number; rows?: CashFlowVersionRow[] }> {
  const q = new URLSearchParams({
    name, hotel_id: opts?.hotelId ?? HOTEL_ID,
    order_idx: String(opts?.orderIdx ?? 0), dry_run: String(opts?.dryRun ?? false),
  });
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`${BASE}/cashflow-versions/import/?${q}`, { method: "POST", body: form, headers: authHeaders() });
  if (!res.ok) throw new Error(`API ${res.status}: ${await res.text()}`);
  return res.json();
}
export async function deleteCashflowVersion(id: string): Promise<{ ok: boolean }> {
  return api.delete<{ ok: boolean }>(`/cashflow-versions/${id}/`);
}
export async function createWorkingVersion(scenarioId: string, name: string, orderIdx = 99): Promise<{ id: string; name: string; kind: string; n_rows: number }> {
  const q = new URLSearchParams({ scenario_id: scenarioId, name, order_idx: String(orderIdx) });
  return api.post(`/cashflow-versions/working/?${q}`);
}
export async function updateCashflowVersion(id: string, body: { name?: string; rows?: CashFlowVersionRow[] }): Promise<{ id: string; name: string; n_rows: number }> {
  return api.put(`/cashflow-versions/${id}/`, body);
}

// ── Excel de conceptos MANUALES de planilla, por departamento y posición ──────
// Horas extra, bono, cesantía, transporte, vivienda y otros no salen de una
// fórmula: se negocian caso por caso y el owner los pone a mano.
export async function bajarBeneficiosExcel(scenarioId: string): Promise<Blob> {
  const base = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api";
  const res = await fetch(`${base}/payroll/${scenarioId}/beneficios/excel/`,
    { headers: authHeaders() });
  if (!res.ok) throw new Error(`API ${res.status}: ${await res.text()}`);
  return res.blob();
}

export interface SubidaBeneficios {
  celdas_escritas: number;
  posiciones_tocadas: number;
  conceptos: string[];
  avisos: string[];
  aviso?: string;
}

export async function subirBeneficiosExcel(
  scenarioId: string, file: File,
): Promise<SubidaBeneficios> {
  const base = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api";
  const fd = new FormData();
  fd.append("file", file);
  const res = await fetch(`${base}/payroll/${scenarioId}/beneficios/excel/`,
    { method: "POST", body: fd, headers: authHeaders() });
  if (!res.ok) throw new Error(`API ${res.status}: ${await res.text()}`);
  return res.json() as Promise<SubidaBeneficios>;
}

// ── Tipo de cambio del año (Master Data) ─────────────────────────────────────
// Vive por escenario, un valor por mes. Mueve TODO lo que está en colones:
// salarios, CCSS, aguinaldo, vacaciones, el reparto del INS y los beneficios.
export interface TipoCambioMes {
  month: number;
  tc_crc_usd: string | null;
  is_explicit: boolean;
  notes: string;
}

export interface TipoCambioResponse {
  scenario_id: string;
  scenario_type: string;
  year: number;
  months: TipoCambioMes[];
}

export async function getTipoCambio(scenarioId: string): Promise<TipoCambioResponse> {
  return api.get<TipoCambioResponse>(`/scenarios/${scenarioId}/exchange-rates/`);
}

export async function saveTipoCambio(
  scenarioId: string, porMes: Record<string, number>, notes = "",
): Promise<{ updated?: number[] }> {
  return api.put(`/scenarios/${scenarioId}/exchange-rates/`,
    { tc_by_month: porMes, notes });
}

// ── El pote que se va a repartir, abierto por clase de cuenta ────────────────
// Costo de ventas (5) + planilla (6) + OPEX (7) del departamento origen, mes a
// mes. Es de dónde sale el monto que después se distribuye.
export interface FuenteLinea {
  clase: string;
  nombre: string;
  meses: number[];   // 12
  total: number;
  /** Cuantas lineas existen en ese depto. Un total en cero puede ser «no hay
   *  lineas» o «hay lineas sin monto», y no es lo mismo. */
  lineas_cargadas?: number;
  /** Donde se cargan, para poder decirlo en la pantalla. */
  donde?: string;
}

export interface CostoAReparto {
  scenario_id: string;
  dept_code: string;
  lineas: FuenteLinea[];
  totales_mes: number[];   // 12
  total: number;
}

export async function getCostoAReparto(
  scenarioId: string, dept: string,
): Promise<CostoAReparto> {
  return api.get<CostoAReparto>(`/allocations/${scenarioId}/fuente/?dept=${dept}`);
}

// ── FTE por departamento y por mes (el endpoint crudo del backend) ───────────
// `getFteReport` arma el detalle por persona; esto trae el agregado por depto,
// que es lo que sirve para revisar un reparto.
export interface FtePorDepto {
  scenario_id: string;
  by_dept: Record<string, Record<string, number>>;  // dept → { "1".."12" }
  totals: Record<string, number>;
  annual_avg?: Record<string, number>;
  // Contract Labour: no suman en by_dept ni en totals.
  externos_by_dept?: Record<string, Record<string, number>>;
  externos_totals?: Record<string, number>;
  // FTE en el hotel (sin contrato ni Outside): la base de cafetería y uniformes.
  en_hotel_by_dept?: Record<string, Record<string, number>>;
}

export async function getFtePorDepto(scenarioId: string): Promise<FtePorDepto> {
  return api.get<FtePorDepto>(`/payroll/${scenarioId}/fte-report/`);
}

// ── Control: ¿el dólar de las líneas en colones quedó viejo? ─────────────────
// Si el TC se mueve y nadie recalcula, el P&L muestra el dólar anterior y nada
// lo avisa. Un análisis con esa cifra sale mal sin que se note.
export interface EstadoMoneda {
  scenario_id: string;
  lineas_en_colones: number;
  desactualizadas: number;
  sin_tipo_de_cambio: boolean;
  detalle: { tipo: string; dept_code: string; account_code: string;
             account_name?: string; meses?: number[]; motivo?: string }[];
}

export async function getEstadoMoneda(scenarioId: string): Promise<EstadoMoneda> {
  return api.get<EstadoMoneda>(`/checkbook/${scenarioId}/moneda/estado/`);
}

// ── Detalle de proyectos de capital (por área, mes a mes) ─────────────────────

export interface CapitalProjectRow {
  id: string; area: string; name: string; notes: string; sort_order: number;
  jan: number; feb: number; mar: number; apr: number; may: number; jun: number;
  jul: number; aug: number; sep: number; oct: number; nov: number; dec: number;
  total: number;
}
export interface CapitalProjectArea {
  area: string; count: number; total: number;
  jan: number; feb: number; mar: number; apr: number; may: number; jun: number;
  jul: number; aug: number; sep: number; oct: number; nov: number; dec: number;
}
export interface CapitalDetail {
  scenario_id: string;
  entries: CapitalProjectRow[];
  areas: CapitalProjectArea[];
  months: Record<string, number>;
  total: number;
}
export type CapitalPatch = Partial<Omit<CapitalProjectRow, "id" | "total">>;

export async function getCapitalDetail(scenarioId: string): Promise<CapitalDetail> {
  return api.get<CapitalDetail>(`/capital/${scenarioId}/`);
}
export async function createCapitalProject(scenarioId: string, row: CapitalPatch): Promise<CapitalProjectRow> {
  return api.post<CapitalProjectRow>(`/capital/${scenarioId}/`, row);
}
export async function updateCapitalProject(scenarioId: string, id: string, patch: CapitalPatch): Promise<CapitalProjectRow> {
  return api.put<CapitalProjectRow>(`/capital/${scenarioId}/entry/${id}/`, patch);
}
export async function deleteCapitalProject(scenarioId: string, id: string): Promise<{ ok: boolean }> {
  return api.delete<{ ok: boolean }>(`/capital/${scenarioId}/entry/${id}/`);
}

/** Descarga «Capital Project». Va por blob y no por dlUrl para no mandar el
 *  token en la URL: acá no hace falta, el navegador guarda igual el archivo. */
export async function downloadCapitalExcel(scenarioId: string): Promise<Blob> {
  const res = await fetch(`${BASE}/capital/${scenarioId}/excel/`, { headers: authHeaders() });
  if (!res.ok) throw new Error(`API ${res.status}: ${await res.text()}`);
  return res.blob();
}
export async function uploadCapitalExcel(
  scenarioId: string, file: File,
): Promise<{ ok: boolean; count: number; total: number }> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`${BASE}/capital/${scenarioId}/excel/`, {
    method: "POST", body: form, headers: authHeaders(),
  });
  if (!res.ok) throw new Error(`API ${res.status}: ${await res.text()}`);
  return res.json();
}

// ── El mixer de canales ───────────────────────────────────────────────────────
// Se planifica en los 7 sub-canales; los 3 de comisión se derivan. Ver
// backend/app/engine/mixer_canales.py y docs/MIXER_DE_CANALES.md.

export interface SubCanal {
  code: string; nombre: string; entrada: string; destino: string;
  eje: "entrada" | "atribucion";
  mix_pct: number; comision_pct: number;
  origen: "base" | "escenario" | "mes";
}
export interface CanalDerivado {
  channel: string; mix_pct: number; commission_pct: number;
}
export interface ImpactoMixer {
  rooms_usd: number; delta_usd: number | null; delta_pct: number | null;
}
/** Un canal de COMISIÓN: a dónde ruedan los sub-canales. Es tabla, no una
 *  constante de tres — por eso se puede agregar un cuarto. */
export interface CanalComision {
  code: string; nombre: string; orden: number;
}
export interface MixerVista {
  scenario_id: string; month: number;
  subcanales: SubCanal[];
  /** Los destinos que existen. Alimenta el desplegable de «rueda a». */
  canales: CanalComision[];
  derivados: CanalDerivado[];
  mix_suma: number; mix_cierra: boolean;
  net_factor_nuevo: number; net_factor_hoy: number | null;
  /** De dónde sale el factor que el motor usa HOY. "tarifas" gana sobre "mix". */
  manda: "tarifas" | "mix" | "nada";
  /** Las tres bases posibles, en NETO (salen del P&L, ya con comisión
   *  descontada). Para repartirlas por canal hay que devolverlas a rack. */
  bases: { rooms: number; comisionable: number; total: number };
  impacto: ImpactoMixer | null;
}
export interface EscenarioMixer {
  id: string; nombre: string; year: number; type: string; version: string;
  locked: boolean; aplica: boolean; motivo: string;
  net_factor_hoy: number | null; net_factor_nuevo: number;
  manda: "tarifas" | "mix" | "nada";
  impacto: ImpactoMixer;
}

export async function getMixer(scenarioId: string, month = 0): Promise<MixerVista> {
  const q = new URLSearchParams({ scenario_id: scenarioId, month: String(month) });
  return api.get<MixerVista>(`/canales/mixer/?${q}`);
}

/** Los doce meses del mix de un escenario, resueltos con la misma cascada que
 *  la vista de un mes. Es lo que come la grilla donde se pega el Excel. */
export interface MixerDoce {
  scenario_id: string;
  subcanales: { code: string; nombre: string; destino: string }[];
  canales: { code: string; nombre: string }[];
  meses: {
    month: number;
    filas: Record<string, { mix_pct: number; comision_pct: number; origen: string }>;
    derivados: CanalDerivado[];
    mix_suma: number; mix_cierra: boolean; net_factor: number;
  }[];
}

export async function getMixerDoce(scenarioId: string): Promise<MixerDoce> {
  return api.get<MixerDoce>(`/canales/mixer/${scenarioId}/doce/`);
}

export async function guardarMixer(
  scenarioId: string,
  filas: { code: string; month: number; mix_pct: number; comision_pct: number }[],
): Promise<{ guardadas: number; scenario_id: string }> {
  return api.put(`/canales/mixer/${scenarioId}/`, filas);
}

/** Guarda el mix BASE: el que hereda todo lo que no tiene excepción, y con el
 *  que nace un escenario nuevo. Sobrevive al redeploy (el seed no lo pisa). */
export async function guardarBaseMixer(
  filas: { code: string; month: number; mix_pct: number; comision_pct: number;
           rueda_a?: string }[],
): Promise<{ guardados: number; suma: number }> {
  return api.put(`/canales/base/`, filas);
}

// ─── Crear y borrar. Owner 2026-08-17: «dejame crear más mix y borrar» ───────

export async function crearSubCanal(c: {
  code: string; nombre: string; rueda_a: string; entrada?: string;
  mix_pct?: number; comision_pct?: number;
}): Promise<{ creado: string; rueda_a: string }> {
  return api.post(`/canales/subcanal/`, c);
}

/** Borra el sub-canal y sus excepciones por escenario. Devuelve la suma que
 *  queda: después de borrar casi nunca da 100%, y hay que decirlo. */
export async function borrarSubCanal(code: string): Promise<{
  borrado: string; excepciones_borradas: number;
  mix_suma: number; mix_cierra: boolean; aviso: string | null;
}> {
  return api.delete(`/canales/subcanal/${encodeURIComponent(code)}/`);
}

export async function getCanalesComision(): Promise<{
  canales: (CanalComision & { subcanales: number; se_puede_borrar: boolean })[];
}> {
  return api.get(`/canales/comision/`);
}

export async function crearCanalComision(c: {
  code: string; nombre: string; orden?: number;
}): Promise<{ creado: string }> {
  return api.post(`/canales/comision/`, c);
}

/** Se niega (409) si tiene sub-canales colgando: su mix quedaría sin destino y
 *  el Net Factor saldría sobre menos del 100%. */
export async function borrarCanalComision(code: string): Promise<{ borrado: string }> {
  return api.delete(`/canales/comision/${encodeURIComponent(code)}/`);
}

export async function getEscenariosMixer(): Promise<{
  escenarios: EscenarioMixer[]; desde_el_ano: number;
}> {
  return api.get(`/canales/mixer/escenarios/`);
}

export async function aplicarMixer(
  scenarioIds: string[], regenerarTarifas = false,
): Promise<{
  aplicados: { id: string; nombre: string; tarifas: number }[];
  saltados: { id: string; nombre: string; motivo: string }[];
  regenero_tarifas: boolean;
  aviso: string;
}> {
  return api.post(`/canales/mixer/aplicar/`, {
    scenario_ids: scenarioIds, regenerar_tarifas: regenerarTarifas,
  });
}

// ── El panorama: las tres listas de canales, confrontadas ────────────────────

/** Sube el `res_statistics1` de Opera abierto por MARKET CODE. Mismas reglas
 *  que el de países: un mes por vez, y no pisa lo corregido a mano. Reusa las
 *  dos excepciones (`CountryXmlElegirMes`, `CountryXmlPisaria`) porque los dos
 *  importadores responden igual. */
export async function importChannelXml(
  scenarioId: string, archivo: File,
  opts?: { year?: number; month?: number; sobrescribir?: boolean },
): Promise<{
  imported: boolean; year: number; month: number; meses_disponibles: number[];
  canales: string[]; filas: number; filas_detalle: number;
  total_noches: number; total_pax: number;
  sin_canal: { code: string; noches: number; pax: number }[];
}> {
  const form = new FormData();
  form.append("file", archivo);
  const q = new URLSearchParams();
  if (opts?.year != null) q.set("year", String(opts.year));
  if (opts?.month != null) q.set("month", String(opts.month));
  if (opts?.sobrescribir) q.set("sobrescribir", "true");
  const res = await fetch(`${BASE}/scenarios/${scenarioId}/import-channel-xml/${q.toString() ? `?${q}` : ""}`,
    { method: "POST", body: form, headers: authHeaders() });
  if (res.status === 409) {
    const d = await res.json().catch(() => null);
    const det = d?.detail;
    if (det?.motivo === "elegir_mes") throw new CountryXmlElegirMes(det.meses_disponibles ?? [], det.year, det.mensaje ?? "");
    if (det?.motivo === "meses_corregidos_a_mano") throw new CountryXmlPisaria(det.meses ?? [], det.mensaje ?? "");
  }
  if (!res.ok) { throw new Error(`API ${res.status}: ${await res.text()}`); }
  return res.json();
}

/** El reporte del Channel Mix: 4 pestañas (canal y market code × noches y pax). */
export function urlExcelCanales(scenarioId: string): string {
  return `${BASE}/scenarios/${scenarioId}/channel-mix/excel.xlsx`;
}
/** La plantilla EDITABLE: 2 pestañas, filas = market code. */
export function urlPlantillaCanales(scenarioId: string): string {
  return `${BASE}/scenarios/${scenarioId}/channel-mix/plantilla.xlsx`;
}
/** Sube la plantilla corregida. Sin `confirmar`, solo REVISA. */
export async function subirPlantillaCanales(scenarioId: string, archivo: File, confirmar: boolean): Promise<{
  guardado: boolean; filas: number; celdas?: number; total_cambios: number;
  cambios: { code: string; metric: string; antes: number | null; ahora: number | null }[];
  sin_canal: string[];
}> {
  const form = new FormData();
  form.append("file", archivo);
  const res = await fetch(`${BASE}/scenarios/${scenarioId}/channel-mix/plantilla/?confirmar=${confirmar}`, { method: "POST", body: form, headers: authHeaders() });
  if (!res.ok) { throw new Error(`API ${res.status}: ${await res.text()}`); }
  return res.json();
}

// ── Opex Checkbook Planning ───────────────────────────────────────────────────
export interface CheckbookDepto { dept_code: string; dept_name: string; cuentas: number; lineas: number }
export interface CheckbookPreview {
  departamento: string; anio_version: number; cuentas: number;
  detalles_por_cuenta: number; filas_de_captura: number; con_estadisticas: boolean;
  referencias: Record<string, { escenario: string; escenario_id: string; cuentas: number;
                                opciones: { id: string; label: string }[] }>;
  cuentas_detalle: { cuenta: number; descripcion: string }[];
}
export async function getCheckbookDeptos(scenarioId: string): Promise<{ departamentos: CheckbookDepto[] }> {
  return api.get(`/checkbook/${scenarioId}/departamentos/`);
}
/** `refs` = {"2026": "<scenario_id>"} — pisa la regla por defecto de ese año. */
function qsRefs(detalles: number, refs?: Record<string, string>): string {
  const q = new URLSearchParams({ detalles: String(detalles) });
  for (const [anio, id] of Object.entries(refs ?? {})) if (id) q.append("ref", `${anio}:${id}`);
  return q.toString();
}
export async function getCheckbookPreview(scenarioId: string, deptCode: string, detalles = 11,
                                          refs?: Record<string, string>): Promise<CheckbookPreview> {
  return api.get(`/checkbook/${scenarioId}/${deptCode}/preview/?${qsRefs(detalles, refs)}`);
}
export function urlCheckbookExcel(scenarioId: string, deptCode: string, detalles = 11,
                                  refs?: Record<string, string>): string {
  return `${BASE}/checkbook/${scenarioId}/${deptCode}/excel.xlsx?${qsRefs(detalles, refs)}`;
}

/** Lo que dice la subida: qué hizo, o qué haría con `dryRun`. */
export interface CheckbookSubida {
  dry_run?: boolean;
  ok?: boolean;
  departamento: string;
  anio: number | null;
  lineas_actualizadas: number;
  lineas_vaciadas: number;
  lineas_nuevas: number;
  lineas_en_colones: number;
  gran_total_del_archivo: number;
  estadisticas_en_el_archivo?: { noches_disponibles?: number[]; noches_ocupadas?: number[] };
}

/**
 * Sube el checkbook lleno.
 *
 * Se llama SIEMPRE primero con `dryRun` y se le muestra al usuario qué va a
 * pasar. Vaciar líneas es un efecto perfectamente posible —el owner borró una
 * fila en el Excel— pero no es algo que deba ocurrir sin que lo vea antes.
 */
export async function subirCheckbook(
  scenarioId: string, deptCode: string, archivo: File, dryRun: boolean,
): Promise<CheckbookSubida> {
  const fd = new FormData();
  fd.append("archivo", archivo);
  const res = await fetch(
    `${BASE}/checkbook/${scenarioId}/${deptCode}/importar/?dry_run=${dryRun}`,
    { method: "POST", body: fd, headers: authHeaders() });
  const cuerpo = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof cuerpo?.detail === "string" ? cuerpo.detail : `API ${res.status}`);
  return cuerpo as CheckbookSubida;
}

export interface PanoramaCanales {
  canales_pms: string[];
  market_codes: { code: string; nombre: string; canal: string; canal_comision: string; activo: boolean }[];
  comerciales: { code: string; nombre: string; comision_pct: number; entrada: string; eje: string }[];
  comision_finplan: Record<string, number>;
  discrepancias: { tipo: string; gravedad: string; detalle: string; porque: string }[];
}

export async function getPanoramaCanales(scenarioId = ""): Promise<PanoramaCanales> {
  const q = scenarioId ? `?scenario_id=${encodeURIComponent(scenarioId)}` : "";
  return api.get<PanoramaCanales>(`/canales/panorama/${q}`);
}

// ── Chequeo de la propiedad ───────────────────────────────────────────────────
// Pregunta lo que puede haber salido mal en una instalación y no se nota
// mirando. Ver backend/app/api/chequeo_api.py y docs/CLONAR_PROPIEDAD.md.

export interface ChequeoItem {
  clave: string;
  titulo: string;
  estado: "error" | "aviso" | "ok" | "info";
  detalle: string;
  porque: string;
  que_hacer: string;
}
export interface Chequeo {
  hotel_id: string;
  hotel_name: string;
  errores: number;
  avisos: number;
  chequeos: ChequeoItem[];
}

export async function getChequeo(): Promise<Chequeo> {
  return api.get<Chequeo>(`/chequeo/`);
}

// ── El setup de la cuenta ─────────────────────────────────────────────────────
// Las cinco preguntas que cada cuenta tiene que responder antes de clonar una
// propiedad: qué es, qué departamento, en qué línea del P&L, cómo llegó ahí y
// si se alinea entre años. Ver backend/app/api/setup_cuenta_api.py.

export interface SetupFila {
  dept_code: string;
  dept_name: string;
  dept_tipo: string;
  dept_padre: string;
  cuenta: string;
  cuenta_nombre: string;
  clase: string;
  clase_nombre: string;
  linea_code: string;
  linea_nombre: string;
  seccion: string;
  como: string;
  como_nombre: string;
  regla_de: string;
  regla_propia: boolean;
  /** Año (como texto) → USD. Solo los años con movimiento. */
  montos: Record<string, number>;
  con_movimiento: boolean;
  limpia: boolean;
  desalineada: boolean;
  alerta: string;
}
export interface SetupCelda { anio: number; estado: string; monto: number; }
export interface SetupLineaDesalineada {
  linea_code: string;
  linea_nombre: string;
  deptos: string[];
  celdas: SetupCelda[];
}
export interface SetupDesalineada {
  cuenta: string;
  cuenta_nombre: string;
  clase: string;
  clase_nombre: string;
  anios: number[];
  lineas: SetupLineaDesalineada[];
  monto_en_juego: number;
}
export interface SetupCuenta {
  hotel_id: string;
  anios: { anio: number; escenario_id: string; escenario: string }[];
  clases: { clase: string; nombre: string; cuentas: number }[];
  departamentos: { dept_code: string; dept_name: string; dept_tipo: string }[];
  resumen: {
    filas: number; cuentas: number; limpias: number; a_revisar: number;
    por_descarte: number; sin_regla: number; desalineadas: number;
    sin_movimiento: number; anios_comparados: number[];
  };
  filas: SetupFila[];
  desalineadas: SetupDesalineada[];
}

export async function getSetupCuenta(): Promise<SetupCuenta> {
  return api.get<SetupCuenta>(`/setup-cuenta/`);
}
/** El Excel lo arma el backend (tres hojas). Va por <a href>, con token en la query. */
export function setupCuentaExcelUrl(soloRevisar = false): string {
  const base = dlUrl(`/setup-cuenta/excel/`);
  return soloRevisar ? `${base}${base.includes("?") ? "&" : "?"}solo_revisar=true` : base;
}

// ── Líneas obligatorias ───────────────────────────────────────────────────────
// El par de la verificación del upload: aquélla cuida los actuales en la puerta,
// ésta avisa cuando un PRESUPUESTO deja en cero una línea que el histórico usa.
// AVISA, NO BLOQUEA. Ver backend/app/engine/lineas_obligatorias.py.

export interface LineaObligatoria {
  line_code: string;
  nombre: string;
  seccion: string;
  donde_se_carga: string;
  pantalla: string;
  departamentos: string[];
  reglas_de_mapeo: number;
  historico: Record<string, number>;
  referencia_usd: number;
  referencia_anio: number | null;
  escenario_usd: number;
}
export interface AvisoObligatorias {
  hay_lista: boolean;
  generado: string;
  obligatorias: number;
  vacio: boolean;
  faltan: LineaObligatoria[];
  presentes: LineaObligatoria[];
  cuantas_faltan: number;
  magnitud_historica_usd: number;
  meses_revisados: number[];
  meses_no_revisados: number[];
  motivo_meses_no_revisados: string;
  etiqueta?: string;
  texto?: string;
}
export interface FilaReporteObligatorias extends Partial<AvisoObligatorias> {
  scenario_id: string;
  etiqueta: string;
  type?: string;
  version?: string;
  year?: number;
  status?: string;
  actuals_through?: number;
  error?: string;
}
export interface ReporteObligatorias {
  generado: string;
  criterio: { umbral_anual_usd?: number; anos_historicos?: string[]; regla?: string[] };
  obligatorias: number;
  escenarios: FilaReporteObligatorias[];
}
export interface ListaObligatorias {
  _nota: string[];
  generado: string;
  criterio: { umbral_anual_usd?: number; anos_historicos?: string[]; regla?: string[] };
  lineas: LineaObligatoria[];
}

export async function getAvisoObligatorias(scenarioId: string): Promise<AvisoObligatorias> {
  return api.get<AvisoObligatorias>(`/lineas-obligatorias/${encodeURIComponent(scenarioId)}/`);
}
export async function getListaObligatorias(): Promise<ListaObligatorias> {
  return api.get<ListaObligatorias>(`/lineas-obligatorias/lista/`);
}
export async function getReporteObligatorias(anio?: number): Promise<ReporteObligatorias> {
  const q = anio ? `?anio=${anio}` : "";
  return api.get<ReporteObligatorias>(`/lineas-obligatorias/reporte/${q}`);
}

// ── Semillas de arranque, POR PROPIEDAD ────────────────────────────────────
//
// Dos listas de Corcovado vivian escritas a mano dentro de estas pantallas: las
// tarifas del paquete con que el Checkbook llena doce meses de ingreso, y las
// nueve reasignaciones de puesto de la plantilla de Salary. Viajaban en el
// bundle, asi que una propiedad nueva abria la pantalla con el producto de otro
// hotel y a un clic de guardarlo. Ahora viven en
// `backend/app/seed_data/<HOTEL_ID>/` y se piden por aca.
//
// `seeded: false` NO es un error: es una propiedad que todavia no cargo lo
// suyo, y la pantalla lo dice en vez de rellenarlo.
export interface DriverRates {
  food: number; tours: number; transport: number; nights_per_stay: number;
  bev_ratio: number; retail_pct: number; innoceana_pct: number;
  sust_rate: number; sust_non_pay: number;
}
export async function getDriverRatesSeed(): Promise<{ seeded: boolean; tarifas: Partial<DriverRates> }> {
  return api.get(`/semillas/driver-rates/`);
}

export interface ReasignacionSalario {
  name: string; legacy: string; source: string; target: string; fte: number;
}
export async function getReasignacionesSalarioSeed(): Promise<{ seeded: boolean; reasignaciones: ReasignacionSalario[] }> {
  return api.get(`/semillas/reasignaciones-salario/`);
}

// ─── Catálogo de departamentos (B6.4) ────────────────────────────────────────
//
// La PUERTA que faltaba. El motor ya leía `department_catalog`
// (`pl_engine.set_dept_catalog()` corre en el startup), pero la tabla solo se
// cambiaba por SQL o migración: un clon no podía renombrar nada sin que alguien
// escribiera código.
//
// ⚠️ No hay `delete`. Un departamento se DESACTIVA. Borrar libera el código y el
// día que alguien cree otro podría reutilizarlo, apuntando historia vieja a algo
// que no es — la misma regla que los códigos de categoría de habitación.
export interface DeptCatalogo {
  dept_code: string; dept_name: string; name_en: string; name_aliases: string[];
  default_pl_group: string; pl_kind: string; is_revenue_dept: boolean;
  is_allocation_source: boolean; room_set: boolean;
  parent_dept_code: string | null; display_order: number; active: boolean;
}
export interface DeptCatalogoResp {
  departamentos: DeptCatalogo[]; grupos: string[]; pl_kinds: string[];
}
export async function getDeptCatalogo(): Promise<DeptCatalogoResp> {
  return api.get(`/department-catalog/`);
}
export async function crearDept(body: Partial<DeptCatalogo>): Promise<{ ok: boolean; departamento: DeptCatalogo; aviso: string }> {
  return api.post(`/department-catalog/`, body);
}
// `dept_code` NO va en el cuerpo: el código no se edita jamás.
export async function editarDept(code: string, body: Partial<DeptCatalogo>): Promise<{ ok: boolean; departamento: DeptCatalogo; cambios: string[]; aviso: string }> {
  return api.put(`/department-catalog/${encodeURIComponent(code)}/`, body);
}

// ─── Break-Even (Fase 1) ─────────────────────────────────────────────────────
//
// ⚠️ `data_version` Y `scenario_id` van los DOS, y el backend exige que
// coincidan. No es redundancia: la versión sola no alcanza para elegir entre
// seis presupuestos 2027, y el escenario solo haría decorativo al parámetro que
// el spec puso obligatorio — un equilibrio calculado sobre la base equivocada
// se ve idéntico a uno correcto.
export type DataVersion = "ACTUAL" | "BUDGET" | "FORECAST";

export interface BeDepto {
  slug: string; name: string; display_order: number;
  generates_revenue: boolean; dept_codes: string; status: string; activo: boolean;
}
export interface BeFila {
  id: string; dept_code: string; account: string; account_name: string;
  pl_line: string; be_section: string; original_class: string;
  pct_variable: number; pct_fixed: number; map_source: string;
  excluded_from_be: boolean;
  amount: number; amount_variable: number; amount_fixed: number;
  updated_at: string | null;
}
export interface BeResultado {
  scenario_id: string; data_version: DataVersion; month: number;
  resumen: {
    revenue: number; variable_cost: number; fixed_cost: number;
    excluded_cost: number; contribution_margin: number; cm_pct: number;
    ebt: number; net: number;
  };
  equilibrio: {
    be_revenue: number | null; be_pct_of_revenue: number | null;
    margin_of_safety: number | null; margin_of_safety_pct: number | null;
    operating_leverage: number | null;
    /** Por qué vino en `null`. Vacío si trae número. */
    operating_leverage_motivo?: string;
    be_revenue_monthly_linear: number | null; es_prorrateo_lineal: boolean;
  };
  habitaciones: {
    rooms_mix: number | null; be_room_nights: number | null;
    be_occupancy: number | null; be_trevpar: number | null;
    supone_mezcla_constante: boolean;
  };
  por_departamento: {
    slug: string; variable_cost: number; fixed_cost: number;
    excluded_cost: number; total_cost: number; revenue: number;
    contribution_margin: number; cm_pct: number | null;
  }[];
  motivo: string; sin_clasificar: number; reglas_huerfanas: number;
}

export async function getBeDeptos(): Promise<{ departamentos: BeDepto[] }> {
  return api.get(`/break-e/departments/`);
}
export async function getBeResultado(scenarioId: string, dataVersion: DataVersion, month = 0): Promise<BeResultado> {
  return api.get(`/break-e/result/?scenario_id=${scenarioId}&data_version=${dataVersion}&month=${month}`);
}
export async function getBeClasificacion(deptSlug: string, scenarioId: string, dataVersion: DataVersion, month = 0): Promise<{ departamento: { slug: string; name: string; generates_revenue: boolean }; filas: BeFila[]; lineas_linea: number }> {
  return api.get(`/break-e/classification/?dept_slug=${encodeURIComponent(deptSlug)}&scenario_id=${scenarioId}&data_version=${dataVersion}&month=${month}`);
}
export async function getBeSinClasificar(scenarioId: string, dataVersion: DataVersion, month = 0): Promise<{ sin_regla: { dept_code: string; account: string; pl_line: string; amount: number }[]; reglas_huerfanas: string[] }> {
  return api.get(`/break-e/unclassified/?scenario_id=${scenarioId}&data_version=${dataVersion}&month=${month}`);
}
// `pct_variable` es lo ÚNICO editable. El % fijo se deriva, nunca se manda.
export async function setBePct(rowId: string, pctVariable: number): Promise<{ ok: boolean; pct_variable: number; pct_fixed: number }> {
  return api.patch(`/break-e/classification/${rowId}/`, { pct_variable: pctVariable });
}
export async function setBePctMasivo(body: { pct_variable: number; row_ids?: string[]; department_slug?: string; be_section?: string }): Promise<{ ok: boolean; actualizadas: number }> {
  return api.post(`/break-e/classification/bulk/`, body);
}
export async function resetBeDepto(deptSlug: string): Promise<{ ok: boolean; restablecidas: number }> {
  return api.post(`/break-e/classification/${encodeURIComponent(deptSlug)}/reset/`, {});
}

/** La plantilla de clasificación fijo/variable, para llenar en Excel.
 *
 *  Owner, 2026-09-09: *«veo esa asignación muy complicada, debe ser muy fácil;
 *  inclusive que se baje a Excel y ahí se haga la asignación y se vuelva a
 *  subir»*.
 *
 *  ⚠️ **No lleva departamento ni mes.** Baja la propiedad ENTERA en un solo
 *  archivo — que es todo el punto: la pantalla obliga a recorrer 22
 *  departamentos— y la clasificación no tiene mes: una cuenta es variable o
 *  fija por su naturaleza. El escenario sólo decide qué MONTO se muestra al
 *  lado, para no clasificar a ciegas. */
export function beClasificacionPlantillaUrl(
  scenarioId: string, dataVersion: DataVersion,
): string {
  return dlUrl(`/break-e/classification/plantilla.xlsx`
    + `?scenario_id=${scenarioId}&data_version=${dataVersion}`);
}

export interface BeSubidaResultado {
  aplicado: boolean;
  cambios: number;
  sin_cambio: number;
  rechazadas: number;
  no_venian_en_el_archivo: number;
  detalle: { id: string; dept_code: string; cuenta: string; nombre: string;
             de: number; a: number }[];
  rechazos: { id: string; cuenta?: string; valor?: string; motivo: string }[];
}

/** Sube la plantilla llena.
 *
 *  ⚠️ `aplicar=false` por omisión: primero se ve QUÉ cambiaría. Mover el % de
 *  una cuenta mueve el punto de equilibrio, y el que sube tiene derecho a
 *  mirar la lista antes de que se escriba. */
export async function subirBeClasificacion(
  archivo: File, aplicar = false,
): Promise<BeSubidaResultado> {
  const form = new FormData();
  form.append("file", archivo);
  const token = getToken();
  const res = await fetch(
    `${BASE}/break-e/classification/upload/?aplicar=${aplicar}`,
    { method: "POST", body: form,
      headers: token ? { Authorization: `Bearer ${token}` } : {} });
  if (!res.ok) {
    const cuerpo = await res.json().catch(() => ({}));
    throw Object.assign(new Error("No se pudo leer el archivo"),
                        { detail: cuerpo.detail });
  }
  return res.json();
}

// ─── Break-Even Fase 2 ───────────────────────────────────────────────────────
export interface BeSensibilidad {
  ocupaciones: number[]; factores_adr: number[];
  celdas: (number | null)[][];
  celda_presupuesto: [number, number] | null;
  motivo: string;
  base: { cm_pct: number; fixed_cost: number; adr: number; rooms_mix: number; rooms_available: number };
  supuestos: string[];
}
export interface BeMensual {
  meses: { month: number; revenue: number; variable_cost: number; fixed_cost: number;
           cm_pct: number | null; be_revenue: number | null; holgura: number | null;
           motivo: string; cierra: boolean }[];
  suma_be_mensual: number | null;
  nota: string;
}
export async function getBeSensibilidad(scenarioId: string, dataVersion: DataVersion, r: { occ_min: number; occ_max: number; occ_paso: number; adr_min: number; adr_max: number; adr_paso: number }): Promise<BeSensibilidad> {
  const q = new URLSearchParams({ scenario_id: scenarioId, data_version: dataVersion,
    occ_min: String(r.occ_min), occ_max: String(r.occ_max), occ_paso: String(r.occ_paso),
    adr_min: String(r.adr_min), adr_max: String(r.adr_max), adr_paso: String(r.adr_paso) });
  return api.get(`/break-e/sensitivity/?${q}`);
}
export async function getBeMensual(scenarioId: string, dataVersion: DataVersion): Promise<BeMensual> {
  return api.get(`/break-e/monthly/?scenario_id=${scenarioId}&data_version=${dataVersion}`);
}

// ─── Break-Even · comparar 4 versiones (en NOCHES) ───────────────────────────
export interface BeComparar {
  modo: "mes" | "ytd" | "full"; month: number; meses: number[];
  versiones: {
    scenario_id: string; nombre: string; data_version: DataVersion;
    nights_available: number | null; nights_occupied: number | null;
    occupancy_pct: number | null; adr: number | null;
    variable: number | null; fixed: number | null; total_cost: number | null;
    average_expense_per_month: number | null;
    revenue_per_night: number | null; variable_cost_per_night: number | null;
    contribution_per_night: number | null;
    be_nights: number | null; be_occupancy_pct: number | null;
    variance_nights: number | null; pierde_por_noche: boolean;
    sin_noches: boolean;
    validacion: {
      variable_cost: number | null; fix_amount: number | null;
      total_cost: number | null; incomes: number | null; excluded: number | null;
      /** El costo del MISMO periodo según el P&L: el número traído de afuera
       *  que convierte esta fila en un control. */
      costo_del_pl: number | null;
      diferencia: number | null;
      /** ⚠️ `null` = **sin control**, que NO es lo mismo que cuadra. */
      cuadra: boolean | null;
    };
  }[];
}
export async function getBeComparar(ids: string[], modo: "mes" | "ytd" | "full", month = 0): Promise<BeComparar> {
  const q = new URLSearchParams({ scenarios: ids.join(","), modo, month: String(month) });
  return api.get(`/break-e/compare/?${q}`);
}

// ── Owners Q — reporte mensual al propietario (POR/PAR) ──────────────────────
// El nombre interno es "Owners Q"; el archivo que se entrega se sigue
// llamando `Statement of Income`.

export interface OwnersQCelda { [columna: string]: string | null }

export interface OwnersQFila {
  row_no: number;
  report_code: string;
  label: string;
  indent: number;
  line_type: "STAT" | "HEADER" | "DETAIL" | "SUBTOTAL" | "CALC";
  nature: "stat" | "header" | "revenue" | "expense" | "profit" | "signed";
  celdas: OwnersQCelda;
}

export interface OwnersQExcepcion {
  dept_code: string; account_code: string; monto: string;
  fila_destino: string; motivo: string; bloque?: string;
}

export interface OwnersQBloque {
  escenario_id: string | null;
  etiqueta: string;
  tipo: string | null;
  anio: number;
  mes: number;
  periodo: string;
  periodo_etiqueta: string;
  por_defecto: boolean;
}

export interface OwnersQEscenario {
  id: string; etiqueta: string; tipo: string;
  anio: number; version: string; actuals_through: number;
}

/** Las tres posiciones del reporte. `budget` y `py` son COLUMNAS del formato, no una
 *  obligación sobre qué escenario va ahí. */
export interface OwnersQSeleccion {
  escenario?: string | null;
  /** `M01`..`M12`, `Q1`..`Q4` o `FY`. */
  periodo?: string | null;
}

export interface OwnersQPeriodo {
  clave: string; etiqueta: string; tipo: "mes" | "trimestre" | "anio";
  mes_cierre: number;
}

export interface OwnersQReporte {
  report_key: string;
  entidad: string; anio: number; mes: number;
  bloques: Record<"actual" | "budget" | "py", OwnersQBloque>;
  es_estandar: boolean;
  periodo: string;
  periodo_etiqueta: string;
  /** Solo un mes simple es el estándar; un trimestre o el año no. */
  es_un_mes: boolean;
  periodos_disponibles: OwnersQPeriodo[];
  convencion: "raw" | "favorable";
  mapping_version: string;
  rooms_available_ptd: number;
  rooms_available_ytd: number;
  escenarios: { actual: string | null; budget: string | null; py: string | null };
  columnas: string[];
  filas: OwnersQFila[];
  identidades_falladas: { identidad: string; esperado: string; obtenido: string; delta: string; columna: string }[];
  verificacion_d1: { ok: boolean | null; brecha?: string; rev_rooms_other?: string; delta?: string; motivo?: string };
  excepciones: OwnersQExcepcion[];
}

export interface OwnersQSnapshot {
  id: string; anio: number; mes: number; version: number;
  convencion: string; mapping_version: string;
  enviado_el: string | null; nota: string;
}

type OwnersQOpts = {
  entidad?: string;
  convencion?: string;
  seleccion?: Partial<Record<"actual" | "budget" | "py", OwnersQSeleccion>>;
};

function paramsOwnersQ(anio: number, periodo: string, opts: OwnersQOpts) {
  const q = new URLSearchParams({
    // ⚠️ La entidad es la de ESTA instalación, no una constante. El backend ya
    // lo había arreglado (`entidad: str = HOTEL_ID`); acá quedaba escrito
    // «CWL», así que Amarena habría pedido —y guardado— sus fotos del reporte
    // bajo la entidad de Corcovado.
    entidad: opts.entidad ?? HOTEL_ID, anio: String(anio), periodo,
    convencion: opts.convencion ?? "favorable",
  });
  for (const pos of ["actual", "budget", "py"] as const) {
    const sel = opts.seleccion?.[pos];
    if (sel?.escenario) q.set(`escenario_${pos}`, sel.escenario);
    if (sel?.periodo) q.set(`periodo_${pos}`, sel.periodo);
  }
  return q;
}

export async function getOwnersQ(
  anio: number, periodo: string, opts: OwnersQOpts = {},
): Promise<OwnersQReporte> {
  return api.get<OwnersQReporte>(`/reports/owners-q/?${paramsOwnersQ(anio, periodo, opts)}`);
}

export async function getOwnersQPeriodos(): Promise<OwnersQPeriodo[]> {
  return api.get<OwnersQPeriodo[]>(`/reports/owners-q/periodos/`);
}

export async function getOwnersQEscenarios(entidad = HOTEL_ID): Promise<OwnersQEscenario[]> {
  return api.get<OwnersQEscenario[]>(`/reports/owners-q/escenarios/?entidad=${entidad}`);
}

export async function getOwnersQCobertura(): Promise<{
  ok: boolean; lineas_en_reglas: number; lineas_ruteadas: number;
  huerfanas: string[]; ruteadas_sin_regla: string[]; destino_inexistente: string[];
}> {
  return api.get(`/reports/owners-q/cobertura/`);
}

export async function getOwnersQSnapshots(entidad = HOTEL_ID): Promise<OwnersQSnapshot[]> {
  return api.get<OwnersQSnapshot[]>(`/reports/owners-q/snapshots/?entidad=${entidad}`);
}

export async function crearOwnersQSnapshot(body: {
  entidad?: string; anio: number; mes: number; convencion?: string; nota?: string;
}): Promise<{ ok: boolean; id: string; version: number }> {
  return api.post(`/reports/owners-q/snapshots/`, body);
}

export async function downloadOwnersQExcel(
  anio: number, periodo: string, opts: OwnersQOpts = {},
): Promise<Blob> {
  const base = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api";
  const q = paramsOwnersQ(anio, periodo, opts);
  const res = await fetch(`${base}/reports/owners-q/excel/?${q}`, { headers: authHeaders() });
  if (!res.ok) throw new Error(`API ${res.status}: ${await res.text()}`);
  return res.blob();
}

// ── Costos para Negociación de Grupos ───────────────────────────────────────
//
// ⚠️ Este tarifario NO es el de `/revenue/rack-rates`. Aquél vive en el
// escenario y MUEVE el ingreso del presupuesto; éste vive en el módulo y es
// sólo la referencia desde la que se negocia. Editarlo no mueve ningún P&L, y
// es a propósito: el módulo entero se sostiene en que ningún piso dependa del
// precio.

export type MesRack = { mes: number; rack: string; neto: string; pax: string };
export type CategoriaRack = {
  room_type_code: string; nombre: string; orden: number;
  unidades: number; meses: MesRack[];
};

export async function getTarifarioGrupos(): Promise<{ categorias: CategoriaRack[] }> {
  return api.get(`/costos-grupos/tarifario/`);
}

export type FilaRackGuardar = {
  room_type_code: string; mes: number; rack: string; neto: string; pax: string;
};

export async function saveTarifarioGrupos(
  filas: FilaRackGuardar[],
): Promise<{ guardadas: number }> {
  return api.put(`/costos-grupos/tarifario/`, { filas });
}

export type PisosTemporada = {
  marginal: string; departamental: string; integral: string;
  con_margen: string; costo_propio: string; overhead_unitario: string;
  meses: number[]; meses_con_ocupacion: number[];
};
export type FilaDescuento = {
  mes: number; temporada: string; cerrado: boolean;
  categoria: string; orden: number;
  rack: string; piso: string; descuento_max: string; alcanza: boolean;
};
export type DescuentosGrupos = {
  escenario_costos: string; comision: string; factor_neto: string | null;
  marginal_estimado: boolean;
  pisos: Record<string, PisosTemporada>;
  filas: FilaDescuento[];
};

export async function getDescuentosGrupos(): Promise<DescuentosGrupos> {
  return api.get(`/costos-grupos/descuentos/`);
}

// ── Simulador de grupos ─────────────────────────────────────────────────────
//
// ⚠️ Son DOS funciones contra DOS endpoints, no una con un parámetro. En modo
// Ventas el costo **nunca llega al navegador**: no se esconde con CSS ni con
// un `if` de render, no viaja. Un `?ocultar_costos` que alguien olvide poner
// filtra el costo y no falla nada.

export type Cotizacion = {
  habitaciones: number; noches: number; pax: number; mes: number;
  precio_pax_noche?: string; amenidades_usd?: string;
};

export type SimulacionGrupo = {
  escenario: string; mes: number; temporada: string; comision: string;
  grupo: Record<string, string>;
  costo: Record<string, string>;
  desplazamiento: {
    aplica: boolean; motivo: string; noches: string; adr_esperado: string;
    contribucion: string; ocupacion_pct: string; habitaciones_libres: string;
  };
  escalones: { descripcion: string; driver: string; umbral: string; costo: string }[];
  minimos: {
    por_pax_noche: Record<string, string>;
    por_pax_estadia: Record<string, string>;
    ingreso: Record<string, string>;
  };
  propuesta: {
    ingreso: string | null; margen: string | null;
    zona: string | null; autoriza: string | null;
  };
  marginal_estimado: boolean;
  prorrateados: string[];
};

export type SalidaVentas = {
  mes: number; temporada: string;
  grupo: Record<string, string>;
  precio_minimo: {
    recomendado_pax_noche: string; recomendado_pax_estadia: string;
    recomendado_total: string;
    limite_pax_noche: string; limite_pax_estadia: string; limite_total: string;
  };
  zona: string | null; autoriza: string | null;
  bajo_el_limite_requiere: string;
};

export async function simularGrupo(c: Cotizacion): Promise<SimulacionGrupo> {
  return api.post(`/costos-grupos/simular/`, c);
}

export async function salidaVentasGrupo(c: Cotizacion): Promise<SalidaVentas> {
  return api.post(`/costos-grupos/salida-ventas/`, c);
}

// ── SUMMARY COST: la vista de entrada del tab Cost ──────────────────────────
export type ResumenGrupos = {
  vacio?: boolean; motivo?: string; escenario: string;
  seleccion?: { meses: number[]; meses_con_ocupacion: number[];
                cerrados: number[]; temporadas: string[] };
  parametros?: Record<string, string>;
  bloque_a?: { concepto: string; costo: string; revenue_neto: string;
               factor_neto: string; margen_integral: string;
               capa1: string; capa2: string }[];
  bloque_b?: {
    hab_propio_por_ocupada: string; fb_propio_por_huesped: string;
    tours_propio_por_huesped: string; transp_propio_por_ocupada: string;
    spa_propio_por_huesped: string; overhead_por_disponible: string;
    overhead_por_ocupada: string;
    pisos: Record<string, string>; marginal_estimado: boolean;
  };
  bloque_c?: {
    tarifa: string; requerido: string; costo_propio_rooms: string;
    overhead: string; no_operativo: string; capital: string;
    contribucion_ajena: string; hab_ocupadas: string;
    detalle_contribucion: Record<string, string>;
    adr_real: string; brecha: string;
  };
  calidad?: string[];
  escenario_id?: string;
  // Cuál es la base configurada, y si se está mirando otra.
  base_configurada?: string;
  es_base?: boolean;
};

export async function getResumenGrupos(sel: SeleccionCostos = {}): Promise<ResumenGrupos> {
  return api.get(`/costos-grupos/resumen/${qsCostos(sel)}`);
}

// ── Guillermo ───────────────────────────────────────────────────────────────
//
// ⚠️ El estado SIEMPRE sale del backend (`docs/GUILLERMO.md` §10.2.7). El
// componente no infiere ni recuerda nada: si la UI y la base discrepan, gana
// la base.

export type EstadoGuillermo = {
  state: "off" | "idle" | "running" | "pending" | "stuck";
  color: "gris" | "verde" | "ambar" | "rojo";
  pendientes: number;
  mensaje: string;
  detalles: string[];
  autonomia: string;
  gato_encendido: boolean;
  ultima_ronda: string | null;
  reportes_esperados: number;
  sin_manifiesto: boolean;
};

export type LoteImport = {
  id: string; estado: string; modo: string; endpoint: string; origen: string;
  scenario_id: string | null; disparado_por: string; iniciado_en: string | null;
  archivos: { nombre: string; checksum: string; tamano: number; subido_por: string }[];
};

export type ExcepcionGuillermo = {
  id: string; batch_id: string; tipo: string; linea: number;
  valor_crudo: string; valor_normalizado: string; destino_sugerido: string;
  confianza: string; rationale: string; estado: string; creado_en: string | null;
};

export async function getEstadoGuillermo(): Promise<EstadoGuillermo> {
  return api.get(`/guillermo/estado/`);
}
export async function getConfigGuillermo(): Promise<{
  parametros: { clave: string; valor: string; descripcion: string }[];
}> {
  return api.get(`/guillermo/config/`);
}
export async function saveConfigGuillermo(clave: string, valor: string) {
  return api.put<{ clave: string; valor: string }>(`/guillermo/config/`, { clave, valor });
}
// ── Propuesta de descuentos · costo fully loaded (COSTOS_GRUPOS §5) ─────────
//
// El cuadro que la Junta aprobó. ⚠️ `advertencia` viaja EN LA RESPUESTA a
// propósito: estos porcentajes fijan techos de comisión, no pisos de precio, y
// esa distinción no puede quedar en un comentario del código.
export type FilaFullyLoaded = {
  concepto: string;
  revenue: string;
  costo_departamento: string;
  costo_departamento_pct: string;
  overhead: string;
  overhead_pct: string;
  fee: string;
  fee_pct: string;
  costo_fully_loaded_pct: string;
  utilidad: string;
  margen_actual: string;
  descuento_maximo: string;
  cubre: boolean;
  estado: string;
};

export type FullyLoaded = {
  vacio: boolean;
  motivo?: string;
  escenario: string;
  escenario_id?: string;
  // Cuál es la base configurada, y si se está mirando otra. Sin esto, un piso
  // calculado sobre otro escenario parece el piso oficial.
  base_configurada?: string;
  es_base?: boolean;
  seleccion?: { etiqueta: string; periodo: string; meses: number[]; temporadas: string[] };
  totales: {
    revenue: string; costo_departamental: string; overhead: string;
    fee: string; utilidad: string; margen_ponderado: string;
    overhead_pct: string;
  };
  filas: FilaFullyLoaded[];
  pierden: string[];
  advertencia: string;
};

// Los tres selectores del §5, independientes y combinables.
export type SeleccionCostos = {
  periodo?: "full" | "ytd" | "mes";
  mes?: number;
  /** Los meses marcados. ⚠️ Si hay alguno, MANDA sobre `periodo`. */
  meses?: number[];
  temporada?: string;
  escenarioId?: string;
};

function qsCostos(sel: SeleccionCostos): string {
  const q = new URLSearchParams();
  if (sel.periodo) q.set("periodo", sel.periodo);
  if (sel.periodo === "mes" && sel.mes) q.set("mes", String(sel.mes));
  if (sel.meses?.length) q.set("meses", sel.meses.join(","));
  if (sel.temporada) q.set("temporada", sel.temporada);
  // ⚠️ Es un filtro de LECTURA: elegir otra base no reescribe
  // `cfg_parametros.escenario_base`, que es el que gobierna los Pisos.
  if (sel.escenarioId) q.set("escenario_id", sel.escenarioId);
  const qs = q.toString();
  return qs ? `?${qs}` : "";
}

export async function getFullyLoaded(sel: SeleccionCostos = {}): Promise<FullyLoaded> {
  return api.get(`/costos-grupos/fully-loaded/${qsCostos(sel)}`);
}

// ── Master Data · «Mi Resumen» (COSTOS_GRUPOS §5, sub-tab 3) ────────────────
//
// Réplica del `FULL YEAR ANALYSIS 2026.xlsx` del owner. Vista DERIVADA: cada
// cifra sale del motor del escenario, no se carga nada.
export type FilaMaster = {
  label: string;
  formato: string;                       // usd | num | num2 | pct
  nota: string;
  es_total?: boolean;
  valores: Record<string, string>;       // una clave por columna de temporada + ANIO
};
export type BloqueMaster = { clave: string; titulo: string; filas: FilaMaster[] };
export type ColumnaMaster = {
  escenario: { id: string; tipo: string; anio: number; version: string; etiqueta: string };
  bloques: BloqueMaster[];
};

export async function getMasterDataCostos(a: string, b?: string): Promise<{
  columnas: ColumnaMaster[];
  // ⚠️ Las columnas de temporada las decide `cfg_temporadas`, no el frontend:
  // una lista escrita acá dejaría afuera la temporada que alguien agregue.
  columnas_clave: string[];
  meses_por_columna: Record<string, number[]>;
  meses_sin_temporada: number[];
}> {
  const q = new URLSearchParams({ a });
  if (b) q.set("b", b);
  return api.get(`/costos-grupos/master-data/?${q.toString()}`);
}

// ── Escalones de costo (Costos de Grupos §4.4) ──────────────────────────────
//
// ⚠️ La tabla existía y el motor la leía, pero nadie la podía llenar: sin
// escalones cargados el modelo SUBESTIMA los grupos grandes, que son justo los
// que se negocian. `sin_cargar` viene explícito para que la pantalla pueda
// decir «nadie los cargó» en vez de mostrar un cero que se lee como «no aplica».
export type Escalon = {
  id?: string;
  dept_code: string;
  driver: string;
  umbral: string;
  costo_adicional: string;
  descripcion: string;
  activo: boolean;
};

export async function getEscalones(): Promise<{
  escalones: Escalon[]; drivers: string[]; sin_cargar: boolean;
}> {
  return api.get(`/costos-grupos/escalones/`);
}
export async function crearEscalon(e: Escalon) {
  return api.post<Escalon>(`/costos-grupos/escalones/`, e);
}
export async function editarEscalon(id: string, e: Escalon) {
  return api.put<Escalon>(`/costos-grupos/escalones/${encodeURIComponent(id)}/`, e);
}
export async function borrarEscalon(id: string) {
  return api.delete<{ borrado: string }>(`/costos-grupos/escalones/${encodeURIComponent(id)}/`);
}

// ── Avisos por correo (pendiente 20) ────────────────────────────────────────
//
// ⚠️ Contesta POR QUÉ no puede mandar. Un correo que no sale porque falta una
// variable es indistinguible de uno que no salía porque no había nada que
// avisar — y esa diferencia es la que sostiene el dead-man switch.
export type EstadoCorreo = {
  configurado: boolean;
  servidor: string;
  remitente: string;
  destinatarios: string[];
  motivo: string;
  clave_destinatarios: string;
  variables_de_entorno: string[];
};

export async function getCorreoGuillermo(): Promise<EstadoCorreo> {
  return api.get(`/guillermo/correo/`);
}

// ── El manifiesto: qué reportes espera ESTA propiedad ───────────────────────
//
// ⚠️ Es la decisión D-1 y es POR PROPIEDAD (owner, 2026-08-20: «cada propiedad
// decide cómo manejar a Guillermo»). Una instalación nueva nace con el
// manifiesto VACÍO a propósito: no reclama nada que su owner no haya prometido.
export type ReporteEsperado = {
  id?: string;
  report_id: string;
  notas: string;
  frecuencia: string;
  verifica: string;
  objetivo: string;
  gracia_dias: number;
  obligatorio: boolean;
  activo: boolean;
  patron: string;
  formato: string;
  tamano_min: number;
};

export async function getManifiestoGuillermo(): Promise<{
  hotel_id: string;
  reportes: ReporteEsperado[];
  verificaciones: string[];
  frecuencias: string[];
}> {
  return api.get(`/guillermo/manifiesto/`);
}
export async function crearEsperadoGuillermo(r: ReporteEsperado) {
  return api.post<ReporteEsperado>(`/guillermo/manifiesto/`, r);
}
export async function editarEsperadoGuillermo(id: string, r: ReporteEsperado) {
  return api.put<ReporteEsperado>(`/guillermo/manifiesto/${encodeURIComponent(id)}/`, r);
}
export async function borrarEsperadoGuillermo(id: string) {
  return api.delete<{ borrado: string }>(`/guillermo/manifiesto/${encodeURIComponent(id)}/`);
}

export async function getImportacionesGuillermo(): Promise<{ lotes: LoteImport[] }> {
  return api.get(`/guillermo/importaciones/`);
}
export async function getExcepcionesGuillermo(
  estado = "pending",
): Promise<{ excepciones: ExcepcionGuillermo[] }> {
  return api.get(`/guillermo/excepciones/?estado=${encodeURIComponent(estado)}`);
}
export async function resolverExcepcionGuillermo(
  id: string, decision: "approved" | "rejected", destino?: string,
) {
  return api.put(`/guillermo/excepciones/${id}/`, { decision, destino });
}

export type ReporteFaltante = {
  report_id: string; etiqueta: string; frecuencia: string;
  como_se_mide: string; al_dia: boolean; ultimo: string | null;
  faltan: string[]; mensaje: string;
};

export async function getFaltantesGuillermo(): Promise<{
  reportes: ReporteFaltante[]; al_dia: boolean; cuantos_faltan: number;
}> {
  return api.get(`/guillermo/faltantes/`);
}

export type CuadreEscenario = {
  escenario: string; estado: "cuadra" | "no_cuadra" | "sin_verificar";
  manda: string; motivo: string; meses_evaluados: number[];
  conocida: string; peor_diferencia: number;
  que_hacer: string; meses_culpables: number[];
  diferencias: { total: string; resumen: number; detalle: number; diferencia: number }[];
};

export async function getCuadreGuillermo(): Promise<{
  resumen: {
    total: number; cuadran: number; no_cuadran: number;
    descuadres_nuevos: number; descuadres_conocidos: number;
    sin_verificar: number; todo_cuadra: boolean; hay_ciegos: boolean;
  };
  escenarios: CuadreEscenario[];
}> {
  return api.get(`/guillermo/cuadre/`);
}

export type NivelGuillermo = {
  clave: string; nombre: string; resumen: string;
  capacidades: Record<string, boolean>;
};

export async function getNivelesGuillermo(): Promise<{
  actual: string; niveles: NivelGuillermo[];
}> {
  return api.get(`/guillermo/niveles/`);
}

export type RecalculoEscenario = {
  id: string; nombre: string; enllavado: boolean; ultimo: string | null;
};

export async function getRecalculosGuillermo(): Promise<{
  escenarios: RecalculoEscenario[];
}> {
  return api.get(`/guillermo/recalculos/`);
}

export async function correrRecalculoGuillermo(scenario_ids: string[]): Promise<{
  corridos: number; saltados: number; fallaron: number;
  resultados: { escenario: string; estado: string; detalle: string }[];
}> {
  return api.post(`/guillermo/recalcular/`, { scenario_ids });
}

export type ConexionIA = {
  conectado: boolean; motivo: string;
  modelo_chico: string; modelo_grande: string;
  donde_va_la_llave: string;
  para_que_se_usa: string[]; para_que_NO_se_usa: string[];
  nunca_se_envia: string[];
  ejemplo_de_payload: Record<string, unknown>;
  ejemplo_limpio: boolean; ejemplo_motivos: string[];
  system_prompt: string;
};

export async function getIAGuillermo(): Promise<ConexionIA> {
  return api.get(`/guillermo/ia/`);
}

export async function correrRondaGuillermo(): Promise<{
  resultado: string; detalle: string; nuevas: number;
  cerradas: number; abiertas: number;
}> {
  return api.post(`/guillermo/ronda/`, {});
}


// ── El detalle de UNA celda del cuadro ───────────────────────────────────────
//
// Owner, 2026-09-03: «toco la línea de Rooms Revenue y me abre el detalle, sin
// ir… si abro payroll de Rooms se me despliegan los GL que suman eso, como un
// cuadro sin salir a la otra ventana».
export interface DetalleCeldaVersion {
  scenario_id: string;
  escenario: string;
  /** De dónde sale el detalle: «Mayor (GL)», «Auxiliar (checkbook)», o —en un
   *  forecast vivo— «Actual hasta julio · auxiliar de ahí en adelante». */
  fuente: string;
  /** Hasta qué mes los números son ACTUALES. 0 = ninguno.
   *
   *  ⚠️ Un forecast vivo está compuesto por dos cosas: hasta el corte son los
   *  actuales cargados y de ahí en adelante lo proyectado. Mostrar las doce
   *  columnas iguales haría leer como presupuesto lo que ya pasó. */
  actuals_through?: number;
  /** El ingreso presupuestado de una línea que agrega VARIAS cuentas del mayor
   *  (`ROOMS` = 4000 + 4001 + 4002) se muestra como línea, no como cuenta:
   *  elegir una de las que agrupa sería inventar. */
  agregado?: boolean;
}
export interface DetalleCeldaFila {
  /** ⚠️ Cada fila trae SU departamento, aunque se haya pedido «todos».
   *
   *  Sumando por cuenta a secas, la 7065 de Habitaciones y la 7065 del Club
   *  caían en la misma fila y el resultado no era de nadie (owner, 2026-09-03:
   *  «los checkbooks deben estar por departamentos, si no no se puede saber a
   *  qué corresponde»). */
  dept_code: string;
  dept_name: string;
  cuenta: string;
  nombre: string;
  /** Los doce meses, por escenario. */
  series: Record<string, number[]>;
  /** Las SUB-LÍNEAS de esta cuenta, cuando se pidió `abrir`. Ausente si no se
   *  pidió; vacío si esa clase no tiene nivel de abajo —el costo de ventas lo
   *  explica su driver y el ingreso ya está en su nivel más fino—. */
  subs?: DetalleCeldaSub[];
}
/** Una SUB-LÍNEA de una cuenta: de qué está hecha la celda, un nivel más abajo.
 *
 *  Owner, 2026-10-01: *«por qué los checkbooks no tienen los detalles. todos
 *  deben tener detalle»*. La 7105 de Habitaciones dice $1.447,83 y esto dice que
 *  son Coral, Fumigación Hotel y Reservation Fee.
 *
 *  ⚠️ **Sólo las versiones que ABRIERON están en `series`.** La que lee del
 *  mayor no tiene sub-líneas —el mayor trae la cuenta y se acabó—, así que no
 *  aparece. Su celda queda VACÍA, que no es lo mismo que en cero. */
export interface DetalleCeldaSub {
  /** El código de la sub-línea del checkbook: `800`, `801`. Vacío en planilla,
   *  donde el nivel de abajo es la posición y no tiene código. */
  code: string;
  nombre: string;
  series: Record<string, number[]>;
}
export interface DetalleCelda {
  clase: string; clave: string; rotulo: string;
  versiones: DetalleCeldaVersion[];
  filas: DetalleCeldaFila[];
}
export async function getDetalleDeCelda(
  scenarioIds: string[], clase: string, clave: string,
  /** El mes que se cierra, para la nota de «qué había en el presupuesto».
   *
   *  ⚠️ **Este backend todavía no la arma**, y el parámetro viaja igual: la
   *  firma es la MISMA en las cuatro propiedades, así que la pantalla del
   *  Budget Package se copia sin tocar. FastAPI descarta el parámetro que no
   *  conoce; el día que esta propiedad traiga la nota, empieza a usarse sin
   *  cambiar a quien la llama. */
  mes = 0,
  /** Agrega las SUB-LÍNEAS de cada cuenta (`filas[].subs`). Cuesta una pasada
   *  más por el auxiliar de cada versión, así que se pide cuando se van a
   *  mostrar y no «por las dudas». */
  abrir = false,
): Promise<DetalleCelda> {
  const ids = scenarioIds.filter(Boolean).join(",");
  return api.get<DetalleCelda>(
    `/gasto-por-clase/detalle-de-celda/?scenarios=${encodeURIComponent(ids)}`
    + `&clase=${encodeURIComponent(clase)}&clave=${encodeURIComponent(clave)}`
    + `&mes=${mes}&abrir=${abrir}`);
}


// ── La columna «Commentary» del P&L Statement ────────────────────────────────
//
// Owner, 2026-09-03: «hay una celda al final del P&L que dice Commentary pero
// no tiene forma para que sea editable».
export async function getComentariosPL(
  scenarioId: string, mes: number,
): Promise<{ comentarios: Record<string, string> }> {
  return api.get(
    `/pl/${encodeURIComponent(scenarioId)}/comentarios/?mes=${mes}`);
}
export async function guardarComentarioPL(
  scenarioId: string, ref: string, mes: number, texto: string,
): Promise<{ guardado: boolean; texto: string }> {
  return api.put(`/pl/${encodeURIComponent(scenarioId)}/comentarios/`,
                 { ref, mes, texto });
}


// ── Pre-Cierre ────────────────────────────────────────────────────────────────
//
// El carril donde los actuales se revisan antes de declararlos finales. Ver
// `backend/app/api/precierre_api.py`.

/** El mensaje que el backend escribio, no el JSON crudo.
 *
 * ⚠️ El resto de este archivo tira `API 422: {"detail":"..."}` y el usuario ve
 * el JSON. Hay un catalogo de errores bilingue en `backend/app/errores.py` que
 * no llega a la pantalla. Acá se desenvuelve; el arreglo general de las otras
 * 29 llamadas es una tarea aparte. */
export async function errorLegible(res: Response): Promise<Error> {
  const texto = await res.text();
  let mensaje = texto, clave: string | undefined, detalle: unknown;
  try {
    const j = JSON.parse(texto);
    clave = j?.clave;
    detalle = j?.detail;
    mensaje = typeof j?.detail === "string" ? j.detail
            : (j?.detail?.mensaje ?? j?.detail?.error ?? texto);
  } catch { /* no era JSON */ }
  return Object.assign(new Error(mensaje), { clave, detalle, status: res.status });
}

export interface PrecierreHallazgo {
  clave: string; titulo: string; gravedad: "critico" | "aviso" | "info";
  detalle: string; porque: string; que_hacer: string;
  monto: number; nivel: number; referencias: Record<string, unknown>[];
}
export interface PrecierreFilaHoja {
  fila: number; etiqueta: string; clave: string | null; actual: number | null;
}
export interface PrecierreResumen {
  id: string; anio: number; mes: number; estado: string; tc: number;
  moneda?: MonedaArchivo; archivo: string; subido_por: string; creado_en: string | null;
  hallazgos_abiertos: number;
}

/** En qué moneda vienen los montos del archivo. La elige quien lo sube. */
export type MonedaArchivo = "CRC" | "USD";

/** Si la moneda elegida no cuadra con la escala de los otros meses, el servidor no
 *  guarda y avisa; acá se pregunta, y con el sí se sube igual. */
export async function subirPrecierre(
  archivo: File, opts: { tc: string; mes: number; anio: number; moneda: MonedaArchivo },
  confirmado = false,
): Promise<{ id: string; filas: number; vuelta: number;
             reemplaza_a: { archivo: string; subido_en: string } | null;
             sin_mapeo: { depto: string; mes_usd: number }[];
             // El espejo es lo que lee Pre-Closing. Si no quedó escrito, el mes
             // se guardó igual pero ESE TAB sigue con los números viejos — y
             // hasta el 2026-09-11 nadie leía este campo.
             espejo?: { escrito: boolean; error?: string | null };
             hallazgos: PrecierreHallazgo[] }> {
  const form = new FormData();
  form.append("file", archivo);
  const q = new URLSearchParams({ tc: opts.tc, mes: String(opts.mes),
                                  anio: String(opts.anio), moneda: opts.moneda });
  if (confirmado) q.set("confirmar_moneda", "true");
  const res = await fetch(`${BASE}/precierre/?${q}`, {
    method: "POST", body: form, headers: authHeaders(),
  });
  if (!res.ok) {
    const e = await errorLegible(res);
    const pregunta = readLocaleCookie() === "en" ? "Upload it anyway?" : "¿Subirlo igual?";
    if ((e as { clave?: string }).clave === "precierre.moneda_dudosa"
        && window.confirm(`${e.message}\n\n${pregunta}`))
      return subirPrecierre(archivo, opts, true);
    throw e;
  }
  return res.json();
}

// ── Qué cambió entre una vuelta y la siguiente ───────────────────────────────
// La revisión es iterativa: se sube, se mira, se corrige en Integrity y se
// vuelve a subir. Esto cierra el lazo — dice qué se movió sin tener que
// compararlo a ojo contra una pantalla que ya no está.
export interface PrecierreCambio {
  cuenta: string; descripcion: string; depto: string; categoria: string;
  fila: number; mes_usd: number; mes_usd_antes: number | null; delta?: number;
}
export interface PrecierreVuelta {
  id: string; archivo: string; estado: string; tc: number; moneda?: MonedaArchivo;
  creado_en: string | null;
}
export interface PrecierreCambios {
  precierre_id: string;
  anterior: { id: string; archivo: string; estado: string; tc: number;
              creado_en: string | null } | null;
  /** Las otras vueltas del mismo mes: las opciones contra las que comparar. */
  vueltas?: PrecierreVuelta[];
  /** El P&L de las dos vueltas lado a lado, en el layout de la hoja de
   *  revisión. `clave` en null = título de sección. */
  hoja?: { fila: number; etiqueta: string; clave: string | null;
           antes: number | null; ahora: number | null;
           var: number | null; var_pct: number | null }[];
  tc_cambio?: boolean;
  moneda_cambio?: boolean;
  movidas: PrecierreCambio[];
  nuevas: PrecierreCambio[];
  ausentes: PrecierreCambio[];
  total_antes: number | null; total_ahora: number | null;
  delta_total: number | null;
}
/**
 * `contra` elige la vuelta con la que medir. Vacío = la inmediatamente anterior.
 *
 * Con veintiuna vueltas del mismo mes, «la anterior» suele ser el mismo archivo
 * subido de nuevo y la comparación dice «sin cambios» con razón, mientras el
 * cambio que importa quedó cinco vueltas atrás (owner, 2026-09-11).
 */
export function cambiosPrecierre(id: string, contra?: string): Promise<PrecierreCambios> {
  const q = contra ? `?contra=${encodeURIComponent(contra)}` : "";
  return api.get(`/precierre/${id}/cambios/${q}`);
}

/**
 * ¿El tab de Pre-Closing muestra la última subida, o una anterior?
 *
 * Pre-Closing no lee el borrador: lee el ESPEJO, que se escribe aparte y puede
 * quedar atrás sin que nada lo delate. Esto compara los dos totales del mes.
 */
export interface PrecierreEspejo {
  anio: number; mes: number;
  hay_borrador: boolean;
  al_dia: boolean;
  borrador?: { id: string; archivo: string; tc: number;
               subido_en: string | null; total: number };
  espejo?: { id: string | null; total: number };
  diferencia?: number;
}
export function espejoAlDia(anio: number, mes: number): Promise<PrecierreEspejo> {
  return api.get(`/precierre/${anio}/${mes}/espejo/`);
}

export function listarPrecierres(): Promise<{ precierres: PrecierreResumen[] }> {
  return api.get("/precierre/");
}

/**
 * La hoja de revisión. `moneda` la muestra en colones tal como vino del mayor.
 *
 * No es una conversión de pantalla: son los colones guardados fila por fila, y
 * por eso cuadran contra Integrity al céntimo. `hay_crc=false` = esta vuelta se
 * subió antes de que hubiera dónde guardarlos y la hoja viene en CERO.
 */
export function verPrecierre(id: string, moneda: "USD" | "CRC" = "USD"): Promise<{
  id: string; anio: number; mes: number; estado: string; tc: number;
  moneda: "USD" | "CRC"; hay_crc: boolean; moneda_archivo?: MonedaArchivo;
  hoja: PrecierreFilaHoja[]; filas: number;
}> {
  return api.get(`/precierre/${id}/?moneda=${moneda}`);
}

export function hallazgosPrecierre(id: string, opts?: {
  umbralMonto?: number; umbralPct?: number;
  roomsDisponibles?: number; roomsOcupadas?: number; huespedes?: number;
}): Promise<{
  umbrales: { monto: number; pct: number };
  comparativos: Record<string, string>;
  hallazgos: PrecierreHallazgo[];
  resumen: Record<string, number>;
  sin_revisar: string[];
}> {
  const q = new URLSearchParams();
  if (opts?.umbralMonto != null) q.set("umbral_monto", String(opts.umbralMonto));
  if (opts?.umbralPct != null) q.set("umbral_pct", String(opts.umbralPct));
  if (opts?.roomsDisponibles != null) q.set("rooms_disponibles", String(opts.roomsDisponibles));
  if (opts?.roomsOcupadas != null) q.set("rooms_ocupadas", String(opts.roomsOcupadas));
  if (opts?.huespedes != null) q.set("huespedes", String(opts.huespedes));
  return api.get(`/precierre/${id}/hallazgos/${q.toString() ? `?${q}` : ""}`);
}

/** Una línea del cotejo entre el borrador y lo que se escribió. */
export interface DifCotejo {
  dept_code: string; cuenta: string; descripcion: string;
  linea_pl: string; borrador: number; destino: number; diferencia: number;
  donde: string;
}

export interface LadoCotejo {
  hay: boolean; vacio?: boolean; motivo?: string;
  escenario?: string;
  pares_borrador?: number; pares_destino?: number;
  omitidas_por_allocation?: number;
  coinciden?: number; difieren?: number; difieren_relevantes?: number;
  cuadra?: boolean;
  total_borrador?: number; total_destino?: number;
  diferencias?: DifCotejo[]; recortado?: boolean;
  /** Las líneas del P&L que de verdad cambiaron de monto. Vacía = todo lo que
   *  difiere es diferencia de CÓDIGO y el estado de resultados dice lo mismo. */
  lineas_movidas?: { linea_pl: string; diferencia: number }[];
}

export interface Cotejo {
  precierre_id: string; anio: number; mes: number; estado: string;
  archivo: string;
  espejo: LadoCotejo;
  actual: LadoCotejo;
}

/**
 * «¿Quedó igual que lo que revisé?» — el borrador contra lo que se escribió.
 *
 * Compara contra los dos destinos porque fallan distinto: el ESPEJO puede
 * quedarse atrás si la subida se corta a medias (no es todo-o-nada), y el
 * ACTUAL responde si pasar a final cambió algo en el camino.
 */
export async function cotejarPrecierre(id: string): Promise<Cotejo> {
  return api.get(`/precierre/${id}/contra-actual/`);
}

export async function pasarPrecierreAFinal(id: string, opts?: {
  dryRun?: boolean; confirmarDiferencias?: boolean;
}): Promise<{ estado?: string; hallazgos_abiertos?: number; dry_run?: boolean }> {
  const q = new URLSearchParams();
  if (opts?.dryRun) q.set("dry_run", "true");
  if (opts?.confirmarDiferencias) q.set("confirmar_diferencias", "true");
  const res = await fetch(`${BASE}/precierre/${id}/pasar-a-final/?${q}`, {
    method: "POST", headers: authHeaders(),
  });
  if (!res.ok) {
    // ⚠️ El informe de verificación, NO un error pelado.
    //
    // El backend manda bucket por bucket —lo que declara el archivo, lo que
    // consolida el detalle y la diferencia— y hasta el 2026-09-15 esta función
    // lo tiraba: el owner veía «los totales de control no coinciden» sin saber
    // CUÁL no coincide ni por cuánto. La pantalla de import-actuals ya lo
    // mostraba; ésta no. Mismo informe, misma clase de error.
    try {
      const j = await res.clone().json();
      if (j?.detail?.bloques) throw new ErrorDeVerificacion(j.detail as VerificacionBloqueada);
    } catch (e) { if (e instanceof ErrorDeVerificacion) throw e; }
    throw await errorLegible(res);
  }
  return res.json();
}

export async function descartarPrecierre(id: string): Promise<{ estado: string }> {
  const res = await fetch(`${BASE}/precierre/${id}/`, {
    method: "DELETE", headers: authHeaders(),
  });
  if (!res.ok) throw await errorLegible(res);
  return res.json();
}

/** Las cuatro descargas. Todas editables: valores, no formulas.
 *
 * El nombre sigue la convencion de la app para los helpers de descarga
 * (`...ExcelUrl`), que es por lo que `test_todo_baja_a_excel` reconoce que una
 * pantalla deja bajar lo que muestra. */
/** Las RUTAS, sin token. Se bajan con `bajarArchivo`, que lo lee al hacer clic
 *  — ver el comentario de `bajarArchivo`. */
export const precierreExcelUrl = (id: string) => ({
  detalle: `/precierre/${id}/detalle.xlsx`,
  hoja: `/precierre/${id}/hoja.xlsx`,
  filas: `/precierre/${id}/filas.xlsx`,
  listado: `/precierre/listado.xlsx`,
});

// ── PACING (2026-09-30) ──────────────────────────────────────────────────────
// Fotos History & Forecast y Reservations Entered On de Opera, de la PROPIEDAD
// (no del escenario). El cálculo vive en `backend/app/engine/pacing.py`.

export type PacingKind = "rooms" | "total";
export type PacingEscenario = "avail" | "add" | "mult" | "otb";
export type PacingFuente = "auto" | "snap" | "resv" | "rm";

export interface PacingArchivo {
  nombre: string;
  tipo?: "history_forecast" | "reservations";
  error?: string; detalle?: string;
  as_of?: string; has_forecast?: boolean; date_from?: string; date_to?: string;
  total_revenue?: number; dias?: number;
  kind?: PacingKind; kind_detectado?: "par" | "confirmar"; reemplazo?: boolean;
  cuenta?: number; descartadas_pi?: number; min_ins?: string | null; max_ins?: string | null;
  nuevas?: number; actualizadas?: number;
}

export interface PacingSnapshotRow {
  id: string; kind: PacingKind; as_of: string; date_from: string; date_to: string;
  has_forecast: boolean; file_name: string | null; total_revenue: number; dias: number;
  uploaded_at: string | null; uploaded_by: string | null;
}

export interface PacingResvSummary {
  cuenta: number; activas: number; canceladas: number; desde: string | null; hasta: string | null;
  cargas: { id: string; file_name: string | null; cuenta: number; nuevas: number; actualizadas: number;
            descartadas_pi: number; min_ins: string | null; max_ins: string | null;
            uploaded_at: string | null; uploaded_by: string | null }[];
}

export interface PacingYearBlock {
  rn?: number[]; rooms?: number[]; total?: number[]; avail?: number[];
  asOf?: string; source?: string; actualMonths?: number; scenario_id?: string; tomado?: string;
  [k: string]: unknown;
}
export interface PacingConfig {
  stly: { years: Record<string, PacingYearBlock> };
  meta: { years: Record<string, PacingYearBlock> };
  onsite_mode: "pct" | "ratio"; onsite_pct: number;
  updated_at?: string | null; updated_by?: string | null;
}

export interface PacingRow {
  i: number; cap: number; otb_rn: number; otb_rev: number; adr: number; occ: number; grp: number;
  st_rn: number | null; st_rev: number | null; pace: number | null; base_pace: number | null; bloqueos: number;
  tasa: number | null; ly_rn: number; ly_rev: number; ly_adr: number; ly_h: number; ly_n: number;
  pick: number; proj: number; proj_rev: number; proj_occ: number; cap_ly: number; cerrado: boolean;
  ly_de_reservas: boolean; ly_alcance: boolean; falta: number; asegurado: number; ly_cerrado_hotel: boolean;
  canc_max: number; en_sitio?: number; proj_rev_reservado?: number; estado: string;
}
export interface PacingTot {
  cap: number; otb_rn: number; otb_rev: number; st_rn: number; st_rev: number; ly_rn: number; ly_rev: number;
  pick: number; proj: number; proj_rev: number; grp: number; base_pace: number; bloqueos: number; falta: number;
  adr: number; pace: number | null; occ: number; proj_occ: number; asegurado: number; ly_adr: number;
  proj_rev_reservado?: number; en_sitio?: number;
}
export interface PacingMeta {
  rn: number[]; avail: number[]; rev: number[]; total: number[]; rooms: number[];
  source?: string; actual_months: number; scenario_id?: string | null;
}
export interface PacingAlerta { nivel: "corregir" | "revisar" | "info"; clave: string; datos: Record<string, number | string | boolean | null> }
export interface PacingAnalisis {
  vacio: boolean; anio?: number; anios: number[]; kind?: PacingKind; corte?: string | null;
  escenario?: PacingEscenario; fuente?: PacingFuente; en_sitio?: { modo: string; pct: number };
  posicion?: { T: number; kind: PacingKind; corte: string; rows: PacingRow[]; tot: PacingTot; escenario: string;
               st: { src: string; as_of: string | null; gap: number | null; source?: string; migracion?: string | null } | null;
               rc: number };
  meta_anterior?: PacingMeta | null;
  cierre_meta?: { year: number; meta: PacingMeta | null;
                  filas: { i: number; base: string; meta_rn: number; meta_rev: number; otb_rn: number; otb_rev: number;
                           pick: number; proj: number; proj_rev: number; en_sitio: number; cerrado: boolean }[];
                  ytd: { meta_rn: number; meta_rev: number; rn: number; rev: number };
                  total: { meta_rn: number; meta_rev: number; rn: number; rev: number; otb_rn: number; otb_rev: number; en_sitio: number } } | null;
  curva?: { xs: string[]; anio: (number | null)[]; anterior: (number | null)[]; hoy_anio: number; hoy_anterior: number;
            hitos: { fecha: string; deberia: number }[]; migracion: string | null } | null;
  pickup?: { ventanas: { dias: number; anio: { rn: number; tarifa: number; canceladas: number; migracion: boolean };
                         anterior: { rn: number; tarifa: number; canceladas: number; migracion: boolean } }[];
             ultimos_30_por_mes: number[] } | null;
  canales?: { canal: string; rn: number; tarifa: number; rn_anterior: number }[];
  cancelaciones?: { anterior: { a: number; x: number; b: number[]; mig: number }[]; anio: { a: number; x: number; b: number[]; mig: number }[] };
  historico?: { anio: number; meses: { rn: number; rev: number; n: number; dias: number }[] }[];
  evolucion?: { id: string | null; as_of: string; rn: number; rev: number; has_forecast: boolean; file_name: string | null }[];
  alertas?: PacingAlerta[];
  fotos: { id: string | null; kind: PacingKind; as_of: string; file_name: string | null; has_forecast: boolean }[];
  reservas: { cuenta: number; desde: string | null; hasta: string | null };
  config: PacingConfig;
}
export interface PacingFlagged {
  reservas: { id: string; guest: string | null; arr: string; nts: number; rms: number; amt: number; noche: number;
              mediana_mes: number | null; potencial: number; rate: string | null; ch: string | null;
              grupo: string | null; ins: string; motivo: "sin_tarifa" | "tarifa_baja" | "cortesia" }[];
  potencial: number;
}

async function pacingForm<T>(path: string, files: File[], extra?: Record<string, string>): Promise<T> {
  const form = new FormData();
  files.forEach(f => form.append("files", f));
  Object.entries(extra ?? {}).forEach(([k, v]) => form.append(k, v));
  const res = await fetch(`${BASE}${path}`, { method: "POST", body: form, headers: authHeaders() });
  if (!res.ok) throw await errorLegible(res);
  return res.json();
}

export const pacingPreview = (files: File[]) =>
  pacingForm<{ archivos: PacingArchivo[] }>(`/pacing/preview`, files);
export const pacingUpload = (files: File[], kinds?: Record<string, PacingKind>) =>
  pacingForm<{ archivos: PacingArchivo[] }>(`/pacing/upload`, files, kinds ? { kinds: JSON.stringify(kinds) } : undefined);
export const getPacingSnapshots = () => api.get<PacingSnapshotRow[]>(`/pacing/snapshots`);
export const deletePacingSnapshot = (id: string) => api.delete<{ ok: boolean }>(`/pacing/snapshots/${id}`);
export const getPacingResvSummary = () => api.get<PacingResvSummary>(`/pacing/reservations/summary`);
export const deletePacingReservations = () => api.delete<{ ok: boolean }>(`/pacing/reservations`);
export const getPacingFlagged = (year?: number, month?: number) =>
  api.get<PacingFlagged>(`/pacing/reservations/flagged?${new URLSearchParams({
    ...(year ? { year: String(year) } : {}), ...(month ? { month: String(month) } : {}) })}`);
export const getPacingConfig = () => api.get<PacingConfig>(`/pacing/config`);
export const putPacingConfig = (body: Partial<Pick<PacingConfig, "stly" | "meta" | "onsite_mode" | "onsite_pct">>) =>
  api.put<PacingConfig>(`/pacing/config`, body);
export const pacingMetaFromScenario = (scenarioId: string, year?: number) => {
  const qs = year ? `?year=${year}` : "";
  return api.post<{ anio: number; meta: PacingYearBlock }>(`/pacing/meta-from-scenario/${scenarioId}${qs}`);
};
export const getPacingAnalisis = (p: { year?: number; kind?: PacingKind; escenario?: PacingEscenario; fuente?: PacingFuente }) =>
  api.get<PacingAnalisis>(`/pacing/analisis?${new URLSearchParams(
    Object.fromEntries(Object.entries(p).filter(([, v]) => v !== undefined).map(([k, v]) => [k, String(v)])))}`);

// Análisis técnico del año (debajo de «Posición mensual») y su Excel para la Junta.
// Los textos vienen redactados del backend en el idioma pedido: así la pantalla y
// el Excel dicen exactamente lo mismo.
export type PacingConfianza = "alta" | "media" | "baja" | "sin_operacion";
export interface PacingTecnicoMes {
  i: number; cerrado: boolean; sin_operacion: boolean; cap: number; otb: number; otb_rev: number; occ_otb: number | null;
  stly: number | null; pace: number | null; ly: number; ly_rev: number; ly_base: "real" | "alcance" | "reservas" | "sin";
  proj: number; proj_rev: number; proj_occ: number | null; proj_vs_ly: number | null; rev_vs_ly: number | null;
  falta: number; asegurado: number | null; ly_pick: number | null; esfuerzo: number | null; tasa: number | null;
  por_semana: number | null; ritmo_semana: number | null; otb_adr: number | null; st_adr: number | null;
  tarifa_vs_stly: number | null; proj_adr: number | null; libres: number; rn_5pp: number; valor_5pp: number;
  valor_tarifa_5: number; bloqueos: number | null; bloqueos_pct: number | null;
  metodos: Record<"avail" | "add" | "mult", number>; metodos_rev: Record<"avail" | "add" | "mult", number>;
  confianza: PacingConfianza; confianza_txt: string; puntos: number; razones: string[]; razones_txt: string[]; comentario: string;
}
export interface PacingTecnicoBaseFila {
  i: number; cerrado: boolean; abierto: boolean; cap: number; rn: number; rev: number; occ: number | null; adr: number | null;
  meta_rn: number | null; meta_rev: number | null; stly: number | null; pick: number | null; tasa: number | null;
  reconcilia: number | null;
}
export interface PacingTecnico {
  vacio: boolean; anio: number; corte: string; kind: PacingKind; escenario: "avail" | "add" | "mult"; lang: string;
  stly: { src: string; as_of: string | null; gap: number | null } | null;
  meses: PacingTecnicoMes[];
  base: { anio: number; filas: PacingTecnicoBaseFila[];
          tot: { cap: number; rn: number; rev: number; occ: number | null; adr: number | null; meta_rn: number | null;
                 meta_rev: number | null; reconcilia: number | null; meses_reales: number; meses_abiertos: number };
          ventana: { i: number; puntos: Record<string, number | null> }[] };
  general: {
    otb: number; otb_rev: number; occ_otb: number | null; stly: number | null; pace: number | null; proj: number;
    proj_rev: number; proj_occ: number | null; ly: number; ly_rev: number; asegurado: number | null; falta: number;
    ly_pick: number; esfuerzo: number | null; valor_5pp: number; valor_tarifa_5: number;
    metodos: Record<"avail" | "add" | "mult", { rn: number; rev: number }>; orden: string[];
    ventanas: { dias: number; rn: number; ly: number; comparable: boolean }[];
    confianza: Record<"alta" | "media" | "baja", number>;
    conclusiones: string[]; porque: { titulo: string; texto: string }[]; limites: string[];
  };
}
export interface PacingTecnicoParams { year?: number; kind?: PacingKind; escenario?: PacingEscenario; fuente?: PacingFuente; lang: string }
const _qsTecnico = (p: PacingTecnicoParams) => new URLSearchParams(
  Object.fromEntries(Object.entries(p).filter(([, v]) => v !== undefined).map(([k, v]) => [k, String(v)]))).toString();
export const getPacingTecnico = (p: PacingTecnicoParams) => api.get<PacingTecnico>(`/pacing/tecnico?${_qsTecnico(p)}`);
export const bajarPacingTecnicoExcel = (p: PacingTecnicoParams) => bajarArchivo(`/pacing/tecnico/excel?${_qsTecnico(p)}`);

// Análisis de un mes (el estudio «Pacing Diciembre 2026», para cualquier mes).
export interface PacingMesEscenario { clave: "libros" | "ritmo30" | "ritmo90" | "ritmoLy" | "meta"; rn: number; ingreso: number; occ: number; vs_meta: number | null; por_semana?: number | null; tasa?: number }
export interface PacingMesTarifa {
  id: string; guest: string | null; canal: string; rate: string; arr: string; nts: number; rms: number; pax: number;
  tarifa: number; pp: number; mediana: number | null; mediana_pp: number | null; grupo: string | null; garantia: string | null;
  bajo: number; alto: number; tope?: number; motivo: "cero" | "por_persona" | "itinerario" | "sin_garantia" | "perfil_hold";
}
export interface PacingMes {
  vacio: boolean; anio: number; mes: number; corte: string; stly_fecha: string; pct_en_sitio: number; migracion: string | null;
  semanas: number; cap: number; dias: number;
  meta: { rn: number; total: number; rooms: number; avail: number; source: string | null; manual?: boolean } | null;
  libros: { rn: number; rn_reservas: number; bloqueos: number; occ: number; reservas: number; estancia: number; rooms: number;
            adr_rooms: number; total: number; en_sitio: number; ingreso: number; valor_noche: number; valor_total: number };
  anterior: { rn: number; occ: number; stly: number; stly_valor: number; hf: { rn: number; total: number; rooms: number; cap: number }; valor_noche: number; valor_total: number; pickup: number; por_semana: number;
              cancel_rn: number; cancel_tasa: number };
  ritmo: { ventanas: { dias: number; rn: number; por_semana: number }[]; necesario: number | null;
           llenado_ly: { mes: string | null; rn: number; acum: number; pct: number }[];
           lead_ly: { desde: number; hasta: number; rn: number }[];
           creadas: { mes: string; activas: number; canceladas: number }[];
           curva: { dias: number; anio: number | null; anterior: number | null }[] };
  escenarios: PacingMesEscenario[]; noche_para_meta: number | null; t_adr: number;
  hitos: { fecha: string; ritmo: number; ruta: number | null; alerta: number | null }[];
  noches: { dia: number; rn: number; cap: number; ly: number; reservas: number; adr_rooms: number | null; bloqueo: number }[];
  periodos: { desde: number; hasta: number; noches: number; cap: number; rn: number; ly: number }[];
  garantias: { codigo: string; rn: number }[]; tipos: { tipo: string; rn: number }[];
  canales: { canal: string | null; otros?: number; rn: number; valor: number; rn_ly: number; pick_ly: number; canc: number }[];
  canc_por_canal: { canal: string; rn: number }[];
  cancelaciones: { rn: number; tasa: number; hold_reservas: number; hold_rn: number };
  tarifas: { filas: PacingMesTarifa[]; bajo: number; alto: number; por_motivo: Record<string, number> };
  bloqueos: { rn: number; desde: number | null; hasta: number | null; por_noche: number };
  riesgo: { garantia_debil: number; agencia: number; semana_max: { desde: number; hasta: number; rn: number; ly: number } | null; en_sitio_punto: number };
}
export const getPacingMes = (year: number, month: number, meta?: { rn?: number; total?: number }) => {
  const q = new URLSearchParams({ year: String(year), month: String(month) });
  if (meta?.rn) q.set("meta_rn", String(meta.rn));
  if (meta?.total) q.set("meta_total", String(meta.total));
  return api.get<PacingMes>("/pacing/mes?" + q.toString());
};

// ── La plantilla: posiciones por departamento, con salario y FTE ─────────────
//
// Owner, 2026-10-01, armando el Budget Package: *«quisiera también bajar las
// posiciones por departamento con salario y FTE»* · *«este fte report también
// en el tab»*.
//
// ⚠️ **Dos cifras distintas por posición, y no son la misma.** `salary_amount`
// es el salario CONTRATADO, en su moneda; `sw` es lo que cada mes cuesta en
// dólares —salario × FTE ÷ TC del mes—, y lo calcula el motor. Mostrar una
// donde va la otra hace que la plantilla y el P&L digan cosas distintas.
export interface PosicionPlanilla {
  id: string;
  dept_code: string; dept_name: string;
  position_code: string; position_name: string;
  employee_name: string; employee_type: string;
  /** El salario contratado, en `salary_currency`. */
  salary_amount: number;
  salary_currency: string;
  /** Los doce FTE, de 0.00 a 1.00. */
  fte: number[];
  /** El sueldo del mes en USD, del motor (`c6000_sw`). */
  sw: number[];
}
export interface PosicionesVersion {
  scenario_id: string; escenario: string; year: number;
  posiciones: PosicionPlanilla[];
}
export async function getPosiciones(
  scenarioIds: string[],
): Promise<{ escenarios: PosicionesVersion[] }> {
  const ids = scenarioIds.filter(Boolean).join(",");
  return api.get(`/payroll/posiciones/?scenarios=${encodeURIComponent(ids)}`);
}

// ── La grilla de pax: huéspedes por habitación ocupada, categoría × mes ──────
//
// Owner, 2026-10-04: *«que tome los datos por mes y por unidad, y después haga
// la explosión por habitación»* · *«y que permita poner decimales»*.
//
// ⚠️ Va sobre `rate_cards.pax_per_room`, que es **el campo que el motor
// multiplica**: de ahí salen los huéspedes y, con ellos, Food, Activities,
// Transportation y Sustainability. El `pax_per_night` del hotel quedó como
// SEMILLA —con eso nace una tarjeta nueva— y de ahí en adelante manda la
// grilla.
export interface PaxCelda {
  month: number;
  pax: string;
  /** ⚠️ `false` = esa categoría NO está en el presupuesto de ese mes: no tiene
   *  tarifa, y el motor la saltea entera —sin noches, sin ingreso, sin
   *  huéspedes—. La celda no se escribe: inventarle una tarjeta para guardar un
   *  pax la metería en el cálculo con tarifa cero y movería la ocupación y el
   *  ADR sin que nadie lo pidiera. */
  hay_tarifa: boolean;
}
export interface PaxFila {
  room_type_id: string; code: string; name: string; units: number;
  meses: PaxCelda[];
}
export interface PaxGrid {
  scenario_id: string; year: number;
  /** Con qué nace una tarjeta nueva: el pax del escenario, o el del hotel. */
  semilla: string;
  filas: PaxFila[];
}
export async function getPaxGrid(scenarioId: string): Promise<PaxGrid> {
  return api.get<PaxGrid>(
    `/scenarios/${encodeURIComponent(scenarioId)}/revenue/pax-grid/`);
}
export async function setPaxGrid(
  scenarioId: string,
  celdas: { room_type_id: string; month: number; pax: number }[],
): Promise<{ guardadas: number;
             sin_tarifa: { room_type_id: string; month: number }[] }> {
  return api.put(
    `/scenarios/${encodeURIComponent(scenarioId)}/revenue/pax-grid/`, { celdas });
}

// ── Auditoría del detalle del mayor ──────────────────────────────────────────
//
// Owner, 2026-10-05: «que herramienta puedes hacerme para yo solo subir el
// archivo en este detalle y me salgan automáticamente la auditoría con las
// discrepancias». Se sube el Full Detail P&L de Integrity y vuelven los casos a
// revisar. NO guarda nada: es una lupa sobre un archivo, no una carga.
export interface AuditoriaLinea {
  asiento: string; linea: string; fecha: string; cuenta: string;
  descripcion: string; referencia: string; origen: string;
  monto_crc: number; monto_usd: number;
}
export interface AuditoriaHallazgo {
  /** Costos (5) · Planilla (6) · Opex (7) · Gastos de propiedad (8) ·
   *  Ingresos (4). Sale de la cuenta SEÑALADA, no de la sugerida. */
  grupo: string;
  regla: string;
  /** `alta` · `media` · `baja` — la tabla sale ordenada por esto y por monto. */
  severidad: string;
  cuenta: string; dept: string; concepto: string;
  n_lineas: number; monto_crc: number; monto_usd: number;
  porque: string;
  /** La cuenta donde parece ir. Vacía cuando el reparto quedó partido al medio
   *  y no hay un lado dominante: ahí hay que decidir, no mover. */
  sugerencia: string;
  lineas: AuditoriaLinea[];
}
export interface AuditoriaGL {
  archivo: string; titulo: string; periodo: string; moneda: string;
  /** El mes en el que quedó guardado (sólo en la respuesta de una subida). */
  guardado?: { guardado: boolean; anio?: number; mes?: number };
  hojas: string[];
  lineas_del_archivo: number; lineas_revisadas: number; lineas_senaladas: number;
  monto_en_revision_crc: number;
  /** Las subidas anteriores al 2026-12-17 no lo traen. */
  monto_en_revision_usd?: number;
  por_regla: Record<string, number>;
  por_severidad: Record<string, number>;
  /** Por tipo de cuenta, en el orden en que se revisa. Un tipo sin hallazgos NO
   *  viene: una pestaña vacía se lee como «no revisé esto». */
  por_grupo: Record<string, { casos: number; lineas: number; monto_crc: number; monto_usd?: number; alta: number }>;
  que_mira: Record<string, string>;
  hallazgos: AuditoriaHallazgo[];
}

/** Lo que el estandar aprueba como renglones del reporte de un departamento. */
export interface UsaliSchedule {
  schedule: string;
  /** 1 Rooms, 2 F&B, … 14 Payroll-Related. Nulo si no es un solo schedule. */
  numero: number | null;
  titulo?: string;
  /** El titulo en espanol. Vacio si el glosario no lo tiene — vacio y NO el
   *  ingles repetido: «Building — Building» se lee como un error. */
  titulo_es?: string;
  /** Los MISMOS renglones en espanol y en el mismo orden. */
  renglones_es?: string[];
  /** ⚠️ Falso en el Schedule 3 —Spa, Tours, Transporte, Retail—: el libro NO da
   *  lista para esos. Decirlo es la mitad util de la respuesta. */
  lista_aprobada: boolean;
  motivo: string;
  renglones: string[];
}

/** Los renglones aprobados del reporte de un departamento del USALI. */
export async function usaliSchedule(schedule: string): Promise<UsaliSchedule> {
  return api.get(`/usali/schedule/?schedule=${encodeURIComponent(schedule)}`);
}

/** Lo que el USALI dice de una cuenta del hotel. */
export interface UsaliParaCuenta {
  nombre: string;
  /** `exacto` = el nombre es el mismo · `parecido` = variante · `ninguno`. */
  grado: "exacto" | "parecido" | "ninguno";
  parecido: number;
  cuenta_usali: string | null;
  /** Las definiciones de esa cuenta. El libro define «cualquier gasto de este
   *  departamento que no encaje en los otros renglones» UNA VEZ POR
   *  DEPARTAMENTO, asi que «Miscellaneous» trae trece. Vienen ordenadas con la
   *  del departamento de la cuenta primero. */
  definiciones: {
    cuenta: string; texto: string; pagina: number;
    /** De que departamento del USALI habla esta definicion. */
    schedule: string;
    /** `true` si es la del departamento de la cuenta que se abrio. */
    es_del_depto: boolean;
  }[];
  items: { item: string; schedule: string }[];
  /** Que lleva ESE departamento segun el estandar. Nulo si no se dijo cual. */
  schedule: UsaliSchedule | null;
}

/**
 * Que dice el estandar de una cuenta del hotel.
 *
 * ⚠️ NO afirma nada: devuelve lo que el libro dice de una cuenta que se llama
 * parecido, con el parecido a la vista. Aparear ASIENTO contra estandar no se
 * puede —el mayor dice el proveedor en espanol y el libro el articulo en
 * ingles, y el 98,3% no comparte una palabra—; aparear NOMBRE DE CUENTA si,
 * porque el catalogo del hotel se armo sobre USALI.
 */
export async function usaliParaCuenta(
  nombre: string, dept = "",
): Promise<UsaliParaCuenta> {
  // Se manda el departamento de la contabilidad —«0110»— y el puente al
  // departamento del USALI vive en el servidor: la pantalla no tiene por que
  // saber que Rooms es el Schedule 1 y el Spa el 3.
  return api.get(`/usali/para-cuenta/?nombre=${encodeURIComponent(nombre)}`
    + `&dept=${encodeURIComponent(dept)}`);
}

/** Una linea del AUDIT INTEGRAL: una cuenta del mes contra las versiones. */
export interface DetalleIntegral {
  detalle: string; nombre: string; actual: number; lineas: number;
}

export interface FilaIntegral {
  grupo: string; dept_code: string; dept_name: string;
  cuenta: string; nombre: string;
  actual: number; lineas: number;
  versiones: Record<string, number>;
  /** El tercer segmento de la cuenta — en las 6 el puesto, en las 7 el detalle
   *  del gasto. Owner, 2026-10-07: *«e internamente por Detalle»*.
   *
   *  ⚠️ Sin comparacion a proposito: el presupuesto numera sus detalles por su
   *  cuenta, y apareados darian una correspondencia inventada. Lo que se compara
   *  es el total por CUENTA. Igual que `Opex by Detail`. */
  detalles: DetalleIntegral[];
}

export interface AuditIntegralResp {
  anio: number; mes: number; hay: boolean; motivo?: string;
  archivo?: string; moneda?: string; subido_en?: string | null;
  orden_grupos?: string[];
  versiones?: { scenario_id: string; escenario: string }[];
  filas?: FilaIntegral[];
}

/**
 * El mes real a maximo detalle contra Budget y Forecast.
 *
 * Sale del MAYOR guardado, no del espejo del Pre-Cierre: el espejo llega a la
 * cuenta y se acaba, y aca hace falta poder bajar al asiento.
 */
export async function getAuditIntegral(
  anio: number, mes: number, scenarios: string[],
): Promise<AuditIntegralResp> {
  const q = encodeURIComponent(scenarios.filter(Boolean).join(","));
  return api.get(`/mayor/${anio}/${mes}/integral/?scenarios=${q}`);
}

/** Un mes del mayor que ya quedo guardado. */
export interface MesGuardado {
  anio: number; mes: number; movimientos: number;
  archivo: string | null; subido_en: string | null;
}

/** Que meses del mayor estan guardados, del mas nuevo al mas viejo. */
export async function mesesDelMayor(): Promise<{ meses: MesGuardado[] }> {
  return api.get(`/mayor/meses/`);
}

/**
 * Los hallazgos de un mes YA SUBIDO, recalculados del mayor guardado.
 *
 * Owner, 2026-10-07: *«que el analisis no desaparezca… veo que todo desaparece
 * una vez que uno sale y entra otra vez»*.
 *
 * ⚠️ Devuelve `hay: false` cuando el mes no esta subido, en vez de un cuadro
 * vacio: «no subido» y «sin hallazgos» son dos cosas distintas.
 */
export async function auditoriaGuardada(
  anio: number, mes: number,
): Promise<AuditoriaGL & { hay: boolean; motivo?: string; de_lo_guardado?: boolean;
                           subido_en?: string | null; subido_por?: string }> {
  return api.get(`/auditoria-gl/${anio}/${mes}/`);
}

/** `moneda` vacía = la que dice el encabezado del archivo. Si se elige otra y no
 *  coincide, el servidor no guarda y lo dice. */
export async function auditarMayor(file: File, moneda: "" | "CRC" | "USD" = ""): Promise<AuditoriaGL> {
  const fd = new FormData();
  fd.append("file", file);
  const res = await fetch(`${BASE}/auditoria-gl/revisar/${moneda ? `?moneda=${moneda}` : ""}`,
    { method: "POST", body: fd, headers: authHeaders() });
  if (!res.ok) throw await errorLegible(res);
  return res.json();
}

/** El mismo análisis como hoja de trabajo. Va por POST porque lleva el archivo,
 *  así que no puede usar `bajarArchivo`, que es GET. */
export async function auditarMayorExcel(file: File): Promise<void> {
  const fd = new FormData();
  fd.append("file", file);
  const res = await fetch(`${BASE}/auditoria-gl/excel/`,
    { method: "POST", body: fd, headers: authHeaders() });
  if (!res.ok) throw await errorLegible(res);
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  const cd = res.headers.get("content-disposition") || "";
  const m = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(cd);
  a.download = m ? decodeURIComponent(m[1]) : "auditoria.xlsx";
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

// ── Deposit Ledger (2026-11-04) ───────────────────────────────────────────────
// La plata de huéspedes que el hotel tiene en custodia, corte a corte. Cada
// subida se guarda entera para poder comparar una contra otra; ver
// `backend/app/models/deposit.py`.
//
// ⚠️ `total_paid_amt` llega NEGATIVO, igual que en el XML de Opera: el depósito
// es un crédito a favor del huésped. La pestaña Ledger lo muestra así a
// propósito. Todo lo demás (`monto`) ya viene positivo desde el motor.

export interface DepositLoad {
  id: string;
  as_of: string;
  file_name: string | null;
  cuenta: number;
  total_amt: number;          // negativo
  min_arrival: string | null;
  max_arrival: string | null;
  nota: string | null;
  uploaded_at: string | null;
  uploaded_by: string | null;
}

export interface DepositRow {
  resv_name_id: string;
  confirmation_no: string | null;
  name: string | null;
  sname: string | null;
  room: string | null;
  arrival: string | null;
  departure: string | null;
  last_date: string | null;
  resv_status: string | null;
  guarantee_code: string | null;
  external_reference: string | null;
  total_paid_amt: number;     // negativo, como el XML
  nights: number;
}

export interface DepositBloque { reservas: number; monto: number; promedio: number; nights?: number; noches: number }
export interface DepositMes extends DepositBloque {
  mes: string; etiqueta: string; pct: number; acumulado: number;
  pct_acumulado: number; por_estado: Record<string, number>;
}
export interface DepositGrupo extends DepositBloque { clave: string; pct: number }
export interface DepositTramo extends DepositBloque { tramo: string; pct: number }
export interface DepositVencido extends DepositRow { monto: number; dias_vencido: number }
export interface DepositMayor {
  resv_name_id: string; name: string | null; arrival: string | null;
  resv_status: string | null; nights: number; monto: number; pct: number;
}

export interface DepositAnalisis {
  corte: DepositLoad;
  total: DepositBloque;
  por_mes: { meses: DepositMes[]; sin_llegada: DepositBloque | null; total: DepositBloque };
  por_estado: DepositGrupo[];
  por_garantia: DepositGrupo[];
  antiguedad: { corte: string; tramos: DepositTramo[]; sin_fecha: DepositBloque | null };
  vencidos: DepositVencido[];
  concentracion: { top: DepositMayor[]; pct_top: number; total: number; reservas: number };
}

export interface DepositCambio {
  resv_name_id: string; name: string | null; arrival: string | null;
  departure: string | null; room: string | null; resv_status: string | null;
  nights: number; last_date: string | null; monto: number;
  monto_antes?: number; delta?: number; estado_antes?: string | null;
}
export interface DepositGrupoCambio { reservas: number; monto: number; filas: DepositCambio[] }

export interface DepositComparacion {
  corte_antes: DepositLoad;
  corte_despues: DepositLoad;
  antes: { reservas: number; monto: number };
  despues: { reservas: number; monto: number };
  variacion: { reservas: number; monto: number };
  entraron: DepositGrupoCambio;
  salieron: DepositGrupoCambio;
  subieron: DepositGrupoCambio;
  bajaron: DepositGrupoCambio;
  iguales: { reservas: number; monto: number };
  /** Debe ser 0: entraron − salieron + subieron + bajaron = variación. */
  cuadre: number;
}

export async function getDepositLoads(): Promise<{ cortes: DepositLoad[] }> {
  return api.get("/deposits/loads");
}
export async function getDepositLedger(loadId?: string): Promise<{
  corte: DepositLoad; filas: DepositRow[]; total_paid_amt: number;
}> {
  return api.get(`/deposits/ledger${loadId ? `?load_id=${loadId}` : ""}`);
}
export async function getDepositAnalisis(loadId?: string): Promise<DepositAnalisis> {
  return api.get(`/deposits/analisis${loadId ? `?load_id=${loadId}` : ""}`);
}
export async function compararDepositos(antes?: string, despues?: string): Promise<DepositComparacion> {
  const q = new URLSearchParams();
  if (antes) q.set("antes", antes);
  if (despues) q.set("despues", despues);
  return api.get(`/deposits/comparar${q.toString() ? `?${q}` : ""}`);
}
export async function borrarDepositLoad(loadId: string): Promise<{ ok: boolean; as_of: string }> {
  return api.delete(`/deposits/loads/${loadId}`);
}

export async function subirDepositLedger(
  file: File, asOf?: string, nota?: string,
): Promise<{
  load_id: string; as_of: string; reemplazo: boolean; cuenta: number;
  total_amt: number; min_arrival: string | null; max_arrival: string | null;
  sin_llegada: number;
  cambio: { contra: string; entraron: number; salieron: number; monto: number } | null;
}> {
  const form = new FormData();
  form.append("file", file);
  if (asOf) form.append("as_of", asOf);
  if (nota) form.append("nota", nota);
  const res = await fetch(`${BASE}/deposits/upload`, {
    method: "POST", body: form, headers: authHeaders(),
  });
  if (!res.ok) {
    const text = await res.text();
    let clave: string | undefined;
    try { clave = JSON.parse(text)?.clave; } catch { /* no era JSON */ }
    throw Object.assign(new Error(`API ${res.status}: ${text}`), { clave });
  }
  return res.json();
}

/** Un rango de fechas de llegada, con los mismos análisis que el corte entero. */
export interface DepositRango {
  corte: DepositLoad;
  desde: string | null;
  hasta: string | null;
  total: DepositBloque;
  /** Cuánto pesa el rango dentro del corte completo. */
  pct_del_corte: number;
  /** Días del rango, con los dos extremos adentro. */
  dias: number | null;
  por_dia: { fecha: string; reservas: number; monto: number; promedio: number; noches: number }[];
  por_estado: DepositGrupo[];
  concentracion: { top: DepositMayor[]; pct_top: number; total: number; reservas: number };
  antiguedad: { corte: string; tramos: DepositTramo[]; sin_fecha: DepositBloque | null };
  filas: DepositRow[];
  sin_llegada: DepositBloque | null;
}

export async function getDepositRango(
  desde?: string, hasta?: string, loadId?: string,
): Promise<DepositRango> {
  const q = new URLSearchParams();
  if (desde) q.set("desde", desde);
  if (hasta) q.set("hasta", hasta);
  if (loadId) q.set("load_id", loadId);
  return api.get(`/deposits/rango${q.toString() ? `?${q}` : ""}`);
}

/** Saldo por cobrar: OTB total revenue × (1+IVA) − depósitos recibidos. */
export interface DepositMesPorCobrar {
  year: number; month: number; etiqueta: string;
  otb_total: number; otb_rooms: number; otb_noches: number;
  iva: number; con_iva: number;
  deposito: number; reservas: number;
  saldo: number;
  /** null cuando no hay OTB contra qué medir. */
  pct_cobrado: number | null;
  /** Llegan este mes y se van en otro: su depósito está entero acá, su ingreso no. */
  cruzan: { reservas: number; monto: number };
  /** Hay depósito y no hay OTB: la llegada cae más allá del horizonte del forecast. */
  sin_otb: boolean;
  /** El mes ya cerró antes del corte: lo vendido ahí se cobró al salir. */
  pasado: boolean;
}

export interface DepositTotalPorCobrar {
  otb_total: number; iva: number; con_iva: number; deposito: number;
  saldo: number; meses: number; reservas: number; pct_cobrado: number | null;
}

export interface DepositPorCobrar {
  corte: DepositLoad;
  /** La semana del corte de On the Books que se usó. */
  otb_week: number;
  otb_week_es_la_ultima: boolean;
  otb_weeks: number[];
  iva_pct: number;
  meses: DepositMesPorCobrar[];
  /** El que sirve para cobrar: solo los meses que todavía no cerraron. */
  total_abierto: DepositTotalPorCobrar;
  total_pasado: DepositTotalPorCobrar;
  total: DepositTotalPorCobrar;
  sin_llegada: DepositBloque | null;
}

export async function getDepositPorCobrar(
  week?: number, iva?: number, loadId?: string,
): Promise<DepositPorCobrar> {
  const q = new URLSearchParams();
  if (week) q.set("week", String(week));
  if (iva !== undefined) q.set("iva", String(iva));
  if (loadId) q.set("load_id", loadId);
  return api.get(`/deposits/por-cobrar${q.toString() ? `?${q}` : ""}`);
}

// ─── Cuentas del mayor por mes, y su conciliación contra el P&L ──────────────
//
// El reporte que el owner pidió el 2026-11-05 «para poder conciliar los
// resultados». La convención de signo viaja en `meta.signo` y NO se decide
// acá: el backend ya entrega los montos con el ingreso en negativo, para que
// la grilla, el resumen, el Excel y la validación sumen lo mismo.

export interface GlRow {
  dept_code: string;
  dept_name: string;
  account_code: string;
  account_name: string;
  outlet: string;
  clase: string;
  pl_line_code: string;
  pl_line_name: string;
  pl_section: string;
  /** 'exact' | 'parent' | 'dept-agnostic' | 'FALLBACK' | 'DROP' */
  mapeo: string;
  mapeo_cambio: boolean;
  codigo_corporativo: string;
  categoria: string;
  clase_discrepa: boolean;
  /** Viene del catálogo del mapeo y el escenario no la usó: toda en cero. */
  sin_movimiento?: boolean;
  /** El monto viene de la LÍNEA del P&L, puesto en su cuenta de asiento. */
  por_linea?: boolean;
  meses: number[];
  total: number;
}

export interface GlResumenFila {
  categoria: string;
  /** Las estadísticas (9xxx) NO suman: son noches y kilos, no plata. */
  suma: boolean;
  meses: number[];
  total: number;
}

export interface GlMeta {
  scenario_id: string;
  hotel_id: string;
  year: number;
  type: string;
  version: string;
  source_mode: string;
  revenue_source: string;
  actuals_through: number;
  /** 'actual_entries' | 'checkbook' */
  fuente: string;
  /** false = la grilla NO lleva todo el ingreso que dice el P&L. */
  completo: boolean;
  /** Cuánto ingreso lleva la grilla, cuánto dice el P&L, y el hueco. */
  ingreso_grilla: number;
  ingreso_pl: number;
  falta_ingreso: number;
  cuentas: number;
  /** Cuántas cuentas existen en el mapeo (Admin · Account Mapping). */
  cuentas_catalogo: number;
  /** De ésas, cuántas este escenario no tocó. */
  cuentas_sin_movimiento: number;
  /** Si la grilla las está mostrando en cero. */
  catalogo: boolean;
  filas: number;
  signo: string;
}

export interface GlRespuesta {
  meta: GlMeta;
  rows: GlRow[];
  resumen: GlResumenFila[];
}

export interface GlHallazgo {
  dept_code: string;
  account_code: string;
  account_name: string;
  total: number;
  pl_line_code?: string;
  pl_section?: string;
}

export interface GlValidacion {
  /** null cuando la igualdad no aplica a este escenario. */
  cuadra: boolean | null;
  aplica_igualdad: boolean;
  /** Clave de traducción: "" | "vacio" | "checkbook" | "mezcla". */
  motivo: string;
  /** El `actuals_through` del escenario, para el motivo "mezcla". */
  motivo_mes: number;
  total_reporte: number;
  utilidad_pl: number;
  esperado: number;
  diferencia: number;
  tolerancia: number;
  sin_mapeo: GlHallazgo[];
  sin_mapeo_total: number;
  por_descarte: GlHallazgo[];
  por_descarte_total: number;
  clase_discrepa: GlHallazgo[];
  clase_discrepa_total: number;
  mapeo_cambio: GlHallazgo[];
  por_linea: { pl_line_code: string; gl: number; pl: number; diferencia: number }[];
  fuente: string;
}

export async function getGl(scenarioId: string,
                            catalogo = false): Promise<GlRespuesta> {
  return api.get(`/gl/${scenarioId}/${catalogo ? "?catalogo=1" : ""}`);
}

export async function getGlValidacion(scenarioId: string): Promise<GlValidacion> {
  return api.get(`/gl/${scenarioId}/validacion/`);
}

// ─── Las perillas del botón «Llenar desde drivers», por escenario ───────────
//
// ⚠️ Antes NO se guardaban: eran estado del navegador y se perdían al recargar.
// El owner puso 2,80 de estadía promedio, no vio cambiar el revenue, y al
// volver a la pantalla el recuadro estaba otra vez en 3 (el valor del paquete,
// que además es un entero). Un recuadro que olvida invita a poner un supuesto
// y después lo pierde sin avisar.

export type PerillaDriver =
  | "food" | "tours" | "transport" | "nights_per_stay" | "bev_ratio"
  | "retail_pct" | "innoceana_pct" | "sust_rate" | "sust_non_pay"
  | "no_consume_pct";

export interface DriverRatesGuardadas {
  scenario_id: string;
  /** false = nadie las tocó; la pantalla se cae al paquete y luego a la semilla. */
  guardadas: boolean;
  tarifas: Partial<Record<PerillaDriver, number>>;
}

export async function getScenarioDriverRates(
  scenarioId: string,
): Promise<DriverRatesGuardadas> {
  return api.get(`/scenarios/${scenarioId}/driver-rates/`);
}

export async function saveScenarioDriverRates(
  scenarioId: string, tarifas: Partial<Record<PerillaDriver, number>>,
): Promise<{ saved: boolean; tarifas: Record<string, number> }> {
  // PUT, no POST: es la puerta que abre el backend. Y NO se reusa `/master/`,
  // que escribe closed_months, pax y units — los tres — y acá no se conoce
  // ninguno: llamarlo desde el checkbook se los borraría al escenario.
  return api.put(`/scenarios/${scenarioId}/driver-rates/`, { tarifas });
}

// ── Mis libros: los Excels del owner en un solo lugar ─────────────────────────
// Owner, 2026-11-24: «quiero ir a un lugar solo y bajar mis proyectos, mis
// creaciones, pero que no se rompa nada» y «no quiero llenarme de versiones».
// El archivo se guarda y se baja TAL CUAL (con su Power Query). Uno por título:
// subir con el mismo título lo reemplaza y guarda solo la versión anterior.
// Las carpetas son los sub-tabs: solo ordenan la vista. El repositorio sigue
// siendo uno y el título sigue siendo la llave — mover no duplica nada.
export type CarpetaLibro = "CIERRE" | "BUDGET" | "FORECAST" | "JUNTA" | "OTROS";
export interface CarpetaConteo { clave: CarpetaLibro; rotulo: string; libros: number }

export interface Libro {
  id: string; titulo: string; carpeta: CarpetaLibro;
  nombre_archivo: string; tamano: number;
  nota: string | null; subido_por: string | null; subido_el: string | null;
  anterior: { nombre_archivo: string; tamano: number;
              subido_por: string | null; subido_el: string | null } | null;
}
export const TITULO_BUDGET_PACKAGE = "Budget Package (todo en un libro)";

export async function getLibros(): Promise<Libro[]> {
  return api.get<Libro[]>("/libros/");
}
export async function getLibroBudgetPackage(): Promise<({ existe: true } & Libro) | { existe: false }> {
  return api.get("/libros/budget-package/");
}
export function libroUrl(id: string, anterior = false): string {
  return dlUrl(`/libros/${id}/descargar/${anterior ? "anterior/" : ""}`);
}
export async function getCarpetasDeLibros(): Promise<CarpetaConteo[]> {
  return api.get<CarpetaConteo[]>("/libros/carpetas/");
}
export async function moverLibro(id: string, carpeta: CarpetaLibro): Promise<Libro> {
  const form = new FormData();
  form.append("carpeta", carpeta);
  const res = await fetch(`${BASE}/libros/${id}/carpeta/`,
                          { method: "POST", body: form, headers: authHeaders() });
  if (!res.ok) throw new Error(`API ${res.status}: ${await res.text()}`);
  return res.json();
}
export async function subirLibro(titulo: string, file: File, nota = "",
                                 carpeta: CarpetaLibro = "OTROS"): Promise<Libro> {
  const form = new FormData();
  form.append("titulo", titulo);
  form.append("nota", nota);
  form.append("carpeta", carpeta);
  form.append("file", file);
  const res = await fetch(`${BASE}/libros/`, { method: "POST", body: form, headers: authHeaders() });
  if (!res.ok) throw new Error(`API ${res.status}: ${await res.text()}`);
  return res.json();
}
export async function volverLibroAAnterior(id: string): Promise<Libro> {
  return api.post<Libro>(`/libros/${id}/volver-a-anterior/`);
}
export async function quitarLibro(id: string): Promise<void> {
  await api.delete(`/libros/${id}/`);
}

// ── Supuestos del ingreso (modo drivers) ─────────────────────────────────────
// Owner, 2026-12-10: «¿dónde quedó el descuento por los que no pagan, el % de
// Retail… todo lo que había en el modelo antiguo?» · «sí, mete todo».
export interface SupuestosIngreso {
  no_consume_pct: number;
  sust_no_paga_pct: number | null;   // null = la semilla del hotel
  retail_modo: "manual" | "pct_rooms";
  retail_pct: number;
  innoceana_modo: "manual" | "pct_rooms";
  innoceana_pct: number;
  /** Owner, 2026-12-11: valor propio por mes; `null` = el anual. Solo trae los
   *  supuestos con algún mes escrito. */
  mensual?: Partial<Record<SupuestoMensual, (number | null)[]>>;
}

export type SupuestoMensual =
  | "no_consume_pct" | "sust_no_paga_pct" | "retail_pct" | "innoceana_pct" | "bev_pct"
  | "no_consume_food_pct" | "no_consume_bev_pct" | "no_consume_tours_pct" | "no_consume_transport_pct"
  | "tours_hotel_pct"
  | "food_rate" | "tours_rate" | "transport_rate" | "sust_rate";

export interface SupuestosRespuesta {
  scenario_id: string;
  source: RevenueSource;
  supuestos: SupuestosIngreso;
  sust_no_paga_efectivo: number;
  sust_no_paga_semilla: number;
  beverage_pct: number | null;
  modelo_anterior: Record<string, number>;
  mensuales?: SupuestoMensual[];
  /** Las tarifas del paquete que hoy valen todo el año (base de un mes vacío). */
  anual_paquete?: {
    food_rate?: number | null; tours_rate?: number | null; transport_rate?: number | null;
    sust_rate?: number | null; experiencia?: string | null; noches?: number | null;
  };
}

export interface SupuestosSimulacion {
  supuestos: SupuestosIngreso;
  total_antes: number;
  total_despues: number;
  diferencia: number;
  lineas: { linea: string; antes: number; despues: number; diferencia: number }[];
  saved?: boolean;
  falta_recalcular?: boolean;
}

export async function getSupuestosIngreso(scenarioId: string): Promise<SupuestosRespuesta> {
  return api.get(`/scenarios/${scenarioId}/revenue/supuestos/`);
}

export async function simularSupuestosIngreso(scenarioId: string, supuestos: SupuestosIngreso): Promise<SupuestosSimulacion> {
  return api.post(`/scenarios/${scenarioId}/revenue/supuestos/simular/`, { supuestos });
}

export async function guardarSupuestosIngreso(scenarioId: string, supuestos: SupuestosIngreso): Promise<SupuestosSimulacion> {
  return api.put(`/scenarios/${scenarioId}/revenue/supuestos/`, { supuestos });
}

// ── Revisión del mes (2026-12-16) ─────────────────────────────────────────────
// Se elige el mes y se corre: Pre-Cierre + Audit Report + Opera contra el mes
// pasado, el Budget y el Forecast. No guarda nada; cada corrida lee lo que esté
// subido. Ver `backend/app/api/revision_mes_api.py`.

export type RevisionFormato =
  "t" | "usd" | "usd2" | "pct" | "pct2" | "n" | "n1" | "var" | "varp" | "fav" | "favp" | "est" | "cero" | "pase";
export type RevisionCelda = string | number | null;
export interface RevisionFila {
  /** sec sección · tot total · sub/dep subtotal · det detalle · n normal · nota · aire separador */
  t: "sec" | "tot" | "sub" | "dep" | "det" | "n" | "nota" | "aire";
  /** Nivel: una fila con otra de nivel mayor debajo se puede abrir. */
  n: number;
  /** Con qué botón de nivel aparece, cuando no es el de su sangría. */
  h?: number;
  v: RevisionCelda[];
  /** Formato de una celda cuando no es el de su columna. */
  f?: Record<string, RevisionFormato>;
  /** Celda pintada: x se pasó del Forecast y del Budget, f falta algo que se esperaba. */
  m?: Record<string, "x" | "f">;
  /** Cuenta que se puede correr al Forecast (Actual vs Forecast): depto, cuenta, nombre y sugerido. */
  p?: { d: string; c: string; nom: string; sug: number };
}
export interface RevisionHoja {
  clave: string; titulo: string; grupo: string; sub: string; vacia: string;
  /** Cómo se llama cada nivel que se abre: línea, cuenta, detalle, factura. */
  niveles?: string[];
  /** v = de qué versión es la columna: A el mes que se revisa, F Forecast, B Budget. */
  cols: { t: string; f: RevisionFormato; w: number; v?: "A" | "F" | "B" }[];
  filas: RevisionFila[];
}
export interface RevisionMes {
  anio: number; mes: number; nombre_mes: string; hotel: string;
  /** a = el mes · b = Budget · fc = Forecast (null si la versión viene en cero). */
  tarjetas: { t: string; a: number | null; b: number | null; fc: number | null; f: "usd" | "pct"; gasto: boolean }[];
  hallazgos: { total: number; alta: number; media: number };
  controles: { total: number; ver: number };
  umbral: { usd: number; pct: number };
  version: Record<string, string>;
  avisos: string[];
  hojas: RevisionHoja[];
}
export interface RevisionReporte {
  clave: string; grupo: "contabilidad" | "opera"; obligatorio: boolean;
  estado: "ok" | "parcial" | "falta"; detalle: string;
  archivo: string | null; subido_en: string | null;
}
export interface RevisionVersion {
  id: string; version: string; status: string; current: boolean;
  actuals_through: number; por_defecto: boolean;
}
export interface RevisionEstado {
  anio: number; mes: number; puede_correr: boolean; reportes: RevisionReporte[];
  budget: RevisionVersion[]; forecast: RevisionVersion[];
}
export interface RevisionFiltros {
  budget?: string; forecast?: string; umbral_usd?: number; umbral_pct?: number;
}
const revisionQ = (f: RevisionFiltros) => {
  const q = new URLSearchParams();
  if (f.budget) q.set("budget", f.budget);
  if (f.forecast) q.set("forecast", f.forecast);
  if (f.umbral_usd != null) q.set("umbral_usd", String(f.umbral_usd));
  if (f.umbral_pct != null) q.set("umbral_pct", String(f.umbral_pct));
  const s = q.toString();
  return s ? `?${s}` : "";
};
export const revisionOpciones = () =>
  api.get<{ umbral_usd: number; umbral_pct: number;
            meses: { anio: number; mes: number; mayor: boolean; precierre: boolean }[] }>(
    `/revision-mes/opciones/`);
export const revisionEstado = (anio: number, mes: number) =>
  api.get<RevisionEstado>(`/revision-mes/${anio}/${mes}/estado/`);
async function subirRevision<T>(ruta: string, form: FormData): Promise<T> {
  const res = await fetch(`${BASE}${ruta}`, { method: "POST", body: form, headers: authHeaders() });
  if (!res.ok) {
    const texto = await res.text();
    let detail: unknown;
    try { detail = JSON.parse(texto)?.detail; } catch { /* no era JSON */ }
    throw Object.assign(new Error(typeof detail === "string" ? detail : `API ${res.status}`), { detail });
  }
  return res.json();
}
/** El Trial Balance (PDF) de un día: la fecha sale del archivo. */
export const subirTrialBalance = (file: File) => {
  const f = new FormData();
  f.append("file", file);
  return subirRevision<{ fecha: string; reemplazo: boolean }>(`/revision-mes/trial-balance/`, f);
};
/** El reporte de ajustes de Opera con usuario. */
export const subirAjustesOpera = (file: File, anio: number, mes: number) => {
  const f = new FormData();
  f.append("file", file); f.append("anio", String(anio)); f.append("mes", String(mes));
  return subirRevision<{ filas: number; usuarios: number; fuera_del_mes: number; reemplazo: boolean }>(`/revision-mes/ajustes/`, f);
};
export const correrRevision = (anio: number, mes: number, f: RevisionFiltros) =>
  api.get<RevisionMes>(`/revision-mes/${anio}/${mes}/${revisionQ(f)}`);
/** A qué Forecast y mes se puede correr plata desde la revisión. */
export interface DestinosPase {
  mes: number | null;
  forecast: { id: string; version: string; current: boolean; desde_mes: number }[];
}
export const destinosPase = (anio: number, mes: number) =>
  api.get<DestinosPase>(`/revision-mes/destinos-pase/${anio}/${mes}/`);
export interface PaseHecho {
  forecast: string; mes: number; depto: string; cuenta: string; monto: number;
  cuenta_antes: number; cuenta_despues: number; gop_cambio: number;
  gop_antes: number; gop_despues: number; neta_antes: number; neta_despues: number;
}
export const pasarAlForecast = (body: { scenario_id: string; mes: number; depto: string; cuenta: string; monto: number; nombre: string }) =>
  api.post<PaseHecho>(`/revision-mes/pase-forecast/`, body);
export const bajarRevisionExcel = (anio: number, mes: number, f: RevisionFiltros) =>
  bajarArchivo(`/revision-mes/${anio}/${mes}/excel/${revisionQ(f)}`,
    `Revision_${anio}-${String(mes).padStart(2, "0")}.xlsx`);
