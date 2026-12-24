// Modo pack: dónde va cada caja y el film que las envuelve. Un pack sellado es una sola pieza del
// guion; acá se vuelve a separar en sus cajas para dibujarlas. Con el film roto no hay pack: las seis
// cajas siguen siendo piezas sueltas, y cada una se lleva un pedazo de film.

import type { Encabezado, FormaPack } from './guion';

type Terna = [number, number, number];
/** Una caja en el marco de la pieza: centro y medias. */
export interface Parte {
  centro: Terna;
  medias: Terna;
}

export const FILM = 0.0008; // m que sobresale el film
const JUNTA = 0.0004; // m que se achica cada caja por lado: deja ver dónde termina una y empieza la otra

/** La caja del lugar `n` de la grilla. Los lugares se cuentan a lo ancho, como en `_lugar` de linea.py. */
export function cajaEnPack({ fila, filas, medias: [x, y, z] }: FormaPack, n: number): Parte {
  const [mx, my] = [x / fila, y / filas];
  return {
    centro: [(2 * Math.floor(n / filas) - (fila - 1)) * mx, (2 * (n % filas) - (filas - 1)) * my, 0],
    medias: [mx - JUNTA, my - JUNTA, z],
  };
}

const crecer = ([x, y, z]: Terna): Terna => [x + FILM, y + FILM, z + FILM];

export function filmEntero(f: FormaPack): Parte {
  return { centro: [0, 0, 0], medias: crecer(f.medias) };
}

/** El pedazo que le queda a la caja del lugar `n` cuando el film se rompe: tapa la caja desde el borde del
 * pack hacia adentro, más o menos según el lugar. */
export function filmRoto(f: FormaPack, n: number): Parte {
  const caja = cajaEnPack(f, n);
  const medias = crecer(f.medias);
  const mx = f.medias[0] / f.fila + FILM;
  const largo = mx * (0.45 + 0.13 * (n % 4));
  const lado = caja.centro[0] < 0 ? -1 : 1;
  return { centro: [lado * (mx - largo), 0, 0], medias: [largo, f.medias[1] / f.filas + FILM, medias[2]] };
}

export interface Packs {
  /** Pieza de un pack → los lugares que tienen caja. */
  lugares: Map<number, number[]>;
  /** Caja que quedó suelta porque se rompió el film → desde cuándo, su pack y su lugar. */
  sueltas: Map<number, { desde: number; forma: FormaPack; lugar: number }>;
}

/** Lo más que hay a la vez de cada forma. */
export function maximoPorForma(piezas: readonly { forma: string; aparece_s: number; desaparece_s: number }[]): Map<string, number> {
  const cambios = new Map<string, [number, number][]>();
  for (const p of piezas) {
    if (!cambios.has(p.forma)) cambios.set(p.forma, []);
    cambios.get(p.forma)!.push([p.aparece_s, 1], [p.desaparece_s, -1]);
  }
  return new Map([...cambios].map(([forma, cs]) => {
    let hay = 0;
    // si una sale cuando entra otra, cuentan las dos
    return [forma, cs.sort((a, b) => a[0] - b[0] || b[1] - a[1]).reduce((max, c) => Math.max(max, (hay += c[1])), 0)];
  }));
}

export function leerPacks(enc: Encabezado): Packs {
  const out: Packs = { lugares: new Map(), sueltas: new Map() };
  for (const p of enc.packs ?? []) {
    if (p.film) out.lugares.set(p.id, p.cajas.map(([, lugar]) => lugar));
    else for (const [id, lugar] of p.cajas) out.sueltas.set(id, { desde: p.t, forma: enc.formas[p.formato] as FormaPack, lugar });
  }
  return out;
}
