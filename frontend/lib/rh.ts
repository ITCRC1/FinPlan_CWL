// Personal y liquidaciones — CONFIDENCIAL. Ver backend/app/api/rh_api.py.
//
// Nada de esto se guarda en el navegador: ni localStorage ni caché. Cerrar la
// pestaña no deja salarios en la computadora.
import { api, authHeaders, bajarArchivo, BASE, errorLegible } from "@/lib/api";

/** D = devengado (lo realmente pagado), C = contractual, E = estimado con el salario base. */
export interface MesPagado { anio: number; mes: number; monto: number; fuente: "D" | "C" | "E" }

export interface Calculo {
  anios: number; meses: number; dias: number;
  promedio: number; salario_diario: number;
  vacaciones_dias: number; cesantia_dias: number; preaviso_dias: number;
  vacaciones: number; cesantia: number; preaviso: number;
  aguinaldo: number; aguinaldo_anterior: number; total: number;
  cesantia_otro_metodo: number; cesantia_dias_otro_metodo: number;
  aguinaldo_acumulado: number; aguinaldo_anio_pago: number;
  detalle_promedio: MesPagado[]; detalle_aguinaldo: MesPagado[]; detalle_aguinaldo_anterior: MesPagado[];
  meses_estimados: number; meses_contractuales: number;
  vacaciones_al: string | null; avisos: string[];
}
export interface PersonaRh extends Calculo {
  id: string; codigo: string; nombre: string; cedula: string | null;
  departamento: string | null; puesto: string | null;
  ingreso: string | null; antiguedad_desde: string | null; salario_base: number;
}
export interface Totales {
  personas: number; vacaciones_dias: number; vacaciones: number; cesantia: number; preaviso: number;
  aguinaldo: number; aguinaldo_anterior: number; total: number; cesantia_otro_metodo: number; salario_base: number;
}
export interface Grupo extends Totales { id?: string; grupo: string; detalle: Record<string, number> }
export interface Parametros {
  metodo_cesantia: "ACUMULADO" | "FILA_POR_ANIOS"; aguinaldos_pagados: number[]; tc: number | null;
}
export interface Nuevo {
  id: string; codigo: string; nombre: string; departamento: string | null; puesto: string | null;
  ingreso: string; salario_base: number; activo: boolean; reingreso: boolean;
}
export interface Saliente {
  id: string; codigo: string; nombre: string; departamento: string | null; puesto: string | null;
  ingreso: string | null; salida: string; confirmada: boolean; motivo: string | null;
  liquidacion: { id: string; total: number; motivo: string } | null;
}
export interface FilaSalarios {
  id: string; codigo: string; nombre: string; departamento: string | null; activo: boolean;
  valores: Record<string, [number, "D" | "C"]>;
}
export interface Tablero {
  vacio: boolean; corte: string; cortes: { fecha: string; cierre: boolean }[]; parametros: Parametros;
  ultimo_mes: [number, number] | null; ultima_lista: string | null;
  personas: PersonaRh[]; totales: Totales; por_departamento: Grupo[]; por_puesto: Grupo[];
  evolucion: ({ fecha: string; cierre: boolean } & Totales)[];
  nuevos: Nuevo[]; salientes: Saliente[];
  salarios: { meses: [number, number][]; filas: FilaSalarios[] };
}
export interface Ficha {
  id: string; codigo: string; nombre: string; cedula: string | null; sexo: string | null; nacimiento: string | null;
  ingreso: string | null; antiguedad_desde: string | null; departamento: string | null; puesto: string | null;
  cuenta_bancaria: string | null; direccion: string | null; salario_base: number; activo: boolean;
  salida: string | null; salida_confirmada: boolean; motivo_salida: string | null; nota: string | null;
  salarios: { anio: number; mes: number; contractual: number | null; devengado: number | null }[];
}
export const MOTIVOS = ["DESPIDO_CON_RESPONSABILIDAD", "RENUNCIA", "DESPIDO_SIN_RESPONSABILIDAD",
  "FIN_DE_CONTRATO", "PENSION_O_FALLECIMIENTO"] as const;

export interface PedidoTerminacion {
  empleado_id: string; fecha_salida: string; motivo: string; preaviso_trabajado: boolean;
  vacaciones_dias: number | null; aguinaldo_anterior_pagado: boolean | null; otros: number; otros_detalle: string;
}
export interface Terminacion extends Calculo {
  id?: string;
  empleado: {
    id: string; codigo: string; nombre: string; cedula: string | null; departamento: string | null;
    puesto: string | null; ingreso: string | null; antiguedad_desde: string | null; salario_base: number;
    cuenta_bancaria: string | null;
  };
  fecha_salida: string; motivo: string; preaviso_trabajado: boolean; metodo_cesantia: string; tc: number | null;
  otros: number; otros_detalle: string;
}
/** Un activo con su liquidación a la fecha pedida. Vienen del más nuevo al más antiguo. */
export interface Candidato extends Omit<Calculo, "detalle_promedio" | "detalle_aguinaldo" | "detalle_aguinaldo_anterior"> {
  id: string; codigo: string; nombre: string; departamento: string | null; puesto: string | null;
  /** Desde cuándo cuenta la antigüedad: la reconocida o, si no hay, la de ingreso. */
  desde: string | null; salario_base: number;
}
export interface PedidoGrupo {
  fecha_salida: string; motivo: string; preaviso_trabajado: boolean; aguinaldo_anterior_pagado: boolean | null; ids: string[];
}
export interface GrupoGuardado { ids: string[]; personas: number; total: number }
export interface ResultadoCarga {
  tipo: "LISTA" | "SALARIOS" | "BASE" | "COMPLEMENTO"; corte: string; serie: string | null; personas: number;
  nuevos: string[]; reingresos: string[]; salientes: string[]; sin_dueno: string[]; repetidos: string[];
  meses: { anio: number; mes: number; total: number; cuadra: boolean | null }[]; meses_nuevos: number;
  salarios_cambiados: { nombre: string; anio: number; mes: number; antes: number; ahora: number }[];
  salarios_cambiados_total: number; sin_puesto: string[]; lista_parcial: boolean; lista_vieja: boolean;
  aplicado: boolean;
}
export interface Accion { cuando: string | null; usuario: string; accion: string; detalle: Record<string, unknown> | null }

/** El mensaje que el backend escribió para la persona, sin el «API 422: {…}». */
export function mensaje(e: unknown): string {
  const d = (e as { detail?: unknown })?.detail;
  return typeof d === "string" ? d : e instanceof Error ? e.message : "Error";
}

export const rh = {
  tablero: (corte?: string) => api.get<Tablero>(`/rh/${corte ? `?corte=${corte}` : ""}`),
  ficha: (id: string) => api.get<Ficha>(`/rh/empleados/${id}/`),
  cambiarFicha: (id: string, c: Partial<Ficha>) => api.patch<Ficha>(`/rh/empleados/${id}/`, c),
  corregirSalario: (id: string, anio: number, mes: number, devengado: number | null) =>
    api.put<Ficha>(`/rh/empleados/${id}/salario/`, { anio, mes, devengado }),
  calcular: (p: PedidoTerminacion) => api.post<Terminacion>("/rh/terminacion/calcular/", p),
  guardar: (p: PedidoTerminacion) => api.post<Terminacion>("/rh/terminacion/", p),
  grupo: (p: PedidoGrupo) => api.post<Candidato[]>("/rh/grupo/", p),
  grupoGuardar: (p: PedidoGrupo) => api.post<GrupoGuardado>("/rh/grupo/guardar/", p),
  grupoDeshacer: (ids: string[]) => api.post<{ personas: number }>("/rh/grupo/deshacer/", { ids }),
  grupoExcel: (p: PedidoGrupo) => bajarArchivo("/rh/grupo/excel/", `${p.fecha_salida}_Terminaciones.xlsx`, p),
  parametros: (p: Partial<Parametros>) => api.put<Parametros>("/rh/parametros/", p),
  cargas: () => api.get<Accion[]>("/rh/cargas/"),
  excel: (corte: string) => bajarArchivo(`/rh/excel/?corte=${corte}`, `${corte}_Actuarial.xlsx`),
  async cargar(f: File, corte: string, serie: string, aplicar: boolean): Promise<ResultadoCarga> {
    const d = new FormData();
    d.append("file", f);
    d.append("corte", corte);
    d.append("serie", serie);
    d.append("aplicar", String(aplicar));
    const r = await fetch(`${BASE}/rh/cargar/`, { method: "POST", headers: authHeaders(), body: d });
    if (!r.ok) throw await errorLegible(r);
    return r.json();
  },
};
