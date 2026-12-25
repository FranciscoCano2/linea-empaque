// Las bandejas rompecabezas: qué hay en cada puesto en un instante y cuántos dibujos distintos se armaron.
// Todo es función del instante, así que saltar en el tiempo da lo mismo que llegar reproduciendo.

import type { RompecabezasGuion } from './guion';
import { ultimoHasta } from './movimientos';

/** Una caja en la bandeja, en módulos desde la esquina de atrás. */
export interface Puesta {
  t: number;
  formato: string;
  x: number;
  y: number;
  largo: number;
  ancho: number;
}

export interface Armada {
  sale: number; // s; Infinity si no llegó a salir
  cajas: Puesta[];
}

/** Las bandejas de cada puesto, en orden. */
export function bandejas(g: RompecabezasGuion): Armada[][] {
  return Array.from({ length: g.puestos }, (_, k) => {
    const sale = g.salidas.filter((s) => s[1] === k).map((s) => s[0]);
    const lista: Armada[] = [...sale, Infinity].map((t) => ({ sale: t, cajas: [] }));
    let n = 0;
    for (const [t, puesto, formato, x, y, largo, ancho] of g.cajas) {
      if (puesto !== k) continue;
      while (t > lista[n].sale) n++;
      lista[n].cajas.push({ t, formato, x, y, largo, ancho });
    }
    return lista;
  });
}

/** El dibujo de una bandeja: qué formato va en cada lugar, sin mirar en qué orden llegaron. */
export const dibujo = (a: Armada): string => a.cajas.map((c) => `${c.formato}:${c.x},${c.y},${c.largo}`).sort().join(' ');

const area = (a: Armada): number => a.cajas.reduce((s, c) => s + c.largo * c.ancho, 0);

export interface Cuenta {
  salieron: number;
  llenas: number;
  dibujos: number; // distintos
  ocupacion: number; // 0 a 1, promedio de las que salieron
}

/** Lo que salió hasta cada instante. */
export function cuentas(g: RompecabezasGuion): (t: number) => Cuenta {
  const total = g.modulos[0] * g.modulos[1];
  const orden = bandejas(g).flat().filter((a) => a.sale < Infinity).sort((a, b) => a.sale - b.sale);
  const vistos = new Set<string>();
  let [llenas, suma] = [0, 0];
  const hasta = orden.map((a, k): Cuenta => {
    vistos.add(dibujo(a));
    llenas += Number(area(a) === total);
    suma += area(a) / total;
    return { salieron: k + 1, llenas, dibujos: vistos.size, ocupacion: suma / (k + 1) };
  });
  const tiempos = orden.map((a) => a.sale);
  return (t) => hasta[ultimoHasta(tiempos, t)] ?? { salieron: 0, llenas: 0, dibujos: 0, ocupacion: 0 };
}
