// Lo que la HMI calcula del guion, sin dibujar nada: las marcas de la línea de tiempo, los kits del
// último minuto y el histograma de pesos. Todo es función del instante, así que saltar da lo mismo.

import type { Encabezado, TorreGuion } from './guion';
import { ultimoHasta } from './movimientos';

export type TipoHito = 'rechazo' | 'danada' | 'interrumpido' | 'pack' | 'cierre' | 'palet' | 'bandejas' | 'parada' | 'marcha';
export interface Hito {
  t: number;
  tipo: TipoHito;
  detalle?: string;
}

/** Marcas de la línea de tiempo, en orden. Los rechazos van cuando deciden la balanza o la revisión de packs. */
export function hitos(enc: Encabezado): Hito[] {
  const de = (tipo: TipoHito, ts: number[] = []): Hito[] => ts.map((t) => ({ t, tipo }));
  const cortados = new Set(enc.plc?.pesajes_interrumpidos);
  const rechazados = (enc.pesajes ?? []).filter((p) => !p[3]);
  const danos = new Map(enc.danadas);
  return [
    ...de('rechazo', rechazados.filter((p) => !cortados.has(p[4]) && !danos.has(p[4])).map((p) => p[0])),
    ...rechazados.filter((p) => danos.has(p[4])).map((p): Hito => ({ t: p[0], tipo: 'danada', detalle: danos.get(p[4]) })),
    ...de('interrumpido', rechazados.filter((p) => cortados.has(p[4]) && !danos.has(p[4])).map((p) => p[0])),
    ...(enc.packs ?? []).flatMap(({ revision: r }): Hito[] => (r?.[1] ? [{ t: r[0], tipo: 'pack', detalle: r[1] }] : [])),
    ...de('cierre', enc.final?.cierres_s),
    ...de('palet', enc.final?.palets_s),
    ...de('bandejas', alertasTorre(enc.torre)),
    ...de('parada', enc.plc?.paradas.map((p) => p[0])),
    ...de('marcha', enc.plc?.paradas.map((p) => p[3])),
  ].sort((a, b) => a.t - b.t);
}

/** Cuándo empieza cada alerta: a la torre le quedan pocas bandejas. */
function alertasTorre(torre?: TorreGuion): number[] {
  const { aviso, bandejas } = torre ?? { aviso: 0, bandejas: [] };
  return bandejas.filter(([, n], k) => k > 0 && n <= aviso && bandejas[k - 1][1] > aviso).map(([t]) => t);
}

/** La marca siguiente (hacia = 1) o la anterior (hacia = -1), o null si no hay. Al retroceder no
 * vuelve a una marca que pasó hace menos de `margen` segundos: es la que se acaba de elegir. */
export function hitoVecino(lista: Hito[], t: number, hacia: 1 | -1, margen = 0.25): Hito | null {
  if (hacia === 1) return lista.find((h) => h.t > t + 1e-6) ?? null;
  return lista.filter((h) => h.t < t - margen).at(-1) ?? null;
}

/** Kits completados en los últimos 60 s. */
export function kitsUltimoMinuto(enc: Encabezado): (t: number) => number {
  const ts = (enc.kits ?? []).map((k) => k[0]);
  return (t) => ultimoHasta(ts, t) - ultimoHasta(ts, t - 60);
}

export interface Histograma {
  /** Límite inferior de la primera clase y ancho de cada una, en desvíos (σ). La primera y la
   * última juntan también lo que queda más afuera. */
  desde: number;
  ancho: number;
  limite: number; // ± σ que acepta la balanza
  aceptadas: number[];
  rechazadas: number[];
  interrumpidas: number; // rechazadas por la parada: su peso no vale y no entran en las clases
  danadas: number; // las rechazó la cámara, pesaran lo que pesaran: tampoco entran
}

const CLASES = 24;
const EXTREMO = 6; // σ

/** Pesos medidos hasta `t`, en desvíos respecto del nominal de cada formato. */
export function histograma(enc: Encabezado): (t: number) => Histograma {
  const formatos = enc.config?.formatos ?? {};
  const pesajes = enc.pesajes ?? [];
  const ts = pesajes.map((p) => p[0]);
  const interrumpidas = new Set(enc.plc?.pesajes_interrumpidos ?? []);
  const danadas = new Set((enc.danadas ?? []).map(([id]) => id));
  const ancho = (2 * EXTREMO) / CLASES;
  const clase = pesajes.map(([, f, gramos, , id]) => {
    if (danadas.has(id)) return -2;
    if (interrumpidas.has(id)) return -1;
    const z = (gramos - formatos[f].peso_g) / formatos[f].sigma_g;
    return Math.min(Math.max(Math.floor((z + EXTREMO) / ancho), 0), CLASES - 1);
  });
  return (t) => {
    const h: Histograma = {
      desde: -EXTREMO,
      ancho,
      limite: enc.config?.balanza.tolerancia_sigma ?? 3,
      aceptadas: new Array<number>(CLASES).fill(0),
      rechazadas: new Array<number>(CLASES).fill(0),
      interrumpidas: 0,
      danadas: 0,
    };
    for (let k = ultimoHasta(ts, t); k >= 0; k--) {
      if (clase[k] === -2) h.danadas++;
      else if (clase[k] < 0) h.interrumpidas++;
      else (pesajes[k][3] ? h.aceptadas : h.rechazadas)[clase[k]]++;
    }
    return h;
  };
}
