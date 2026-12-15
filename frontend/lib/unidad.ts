"use client";
/**
 * La UNIDAD DE NEGOCIO que se está mirando: Hotel, Villas o las dos juntas.
 *
 * Owner, 2026-12-15: «unidades de negocio, hotel con todo por un lado y Villas por
 * otro… cuando yo me meta al checkbook de cada uno solo veo los datos de esa
 * unidad».
 *
 * ⚠️ **Esto elige qué se VE, nunca cambia el presupuesto.** Consolidado = Hotel +
 * Villas siempre, y el consolidado es el P&L de la versión
 * (`backend/app/engine/unidades.py`).
 *
 * Vive en `sessionStorage` y no en `localStorage` a propósito: se arrastra entre
 * pantallas mientras se trabaja, pero al día siguiente la app abre en el
 * consolidado. Abrir en Villas sin recordarlo sería leer un P&L que no es.
 *
 * Si la dirección trae `?set=0115` (los links del menú Villas) manda la dirección.
 */
import { useCallback, useEffect, useState } from "react";

import { useContexto, useFijarContexto } from "./contexto";

export type Unidad = "" | "hotel" | "villas";

/** El set de habitaciones de Villas. */
export const DEPTO_VILLAS = "0115";

const KEY = "finplan_unidad";
const EVT = "finplan-unidad";

function leer(): Unidad {
  try {
    const v = sessionStorage.getItem(KEY);
    return v === "hotel" || v === "villas" ? v : "";
  } catch { return ""; }
}

export function useUnidad(): [Unidad, (u: Unidad) => void] {
  const { set } = useContexto();
  const fijar = useFijarContexto();
  const [guardada, setGuardada] = useState<Unidad>("");

  useEffect(() => {
    const sync = () => setGuardada(leer());
    sync();                       // tras montar: en el servidor no hay storage
    window.addEventListener(EVT, sync);
    return () => window.removeEventListener(EVT, sync);
  }, []);

  const elegir = useCallback((u: Unidad) => {
    try {
      if (u) sessionStorage.setItem(KEY, u); else sessionStorage.removeItem(KEY);
    } catch { /* sin storage: vale solo en esta pantalla */ }
    setGuardada(u);
    window.dispatchEvent(new Event(EVT));
    if (set) fijar({ set: undefined });   // si no, la dirección seguiría mandando
  }, [set, fijar]);

  return [set === DEPTO_VILLAS ? "villas" : guardada, elegir];
}

/** Los departamentos de la unidad. Sin unidad, todos. */
export function deptosDeLaUnidad<T extends { dept_code: string }>(deptos: T[], u: Unidad): T[] {
  if (!u) return deptos;
  return deptos.filter(d => (d.dept_code === DEPTO_VILLAS) === (u === "villas"));
}
