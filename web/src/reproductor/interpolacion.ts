// Pose de una pieza en un instante: lineal en posición y slerp en giro entre claves,
// igual que la reducción de sim/linea/guion/reduccion.py.

import { deVentosaAMundo } from './delta';
import { deHerramientaAMundo } from './brazos';
import { ROBOTS, VENTOSA, type Guion, type Pieza } from './guion';

/** Índice de la última clave con t <= instante, entre `claves` claves desde `primera` (acotado). */
export function claveAnterior(g: Guion, p: { primera: number; claves: number }, instante: number): number {
  let lo = p.primera;
  let hi = p.primera + p.claves - 1;
  if (instante <= g.t[lo]) return lo;
  if (instante >= g.t[hi]) return hi;
  while (hi - lo > 1) {
    const m = (lo + hi) >> 1;
    if (g.t[m] <= instante) lo = m;
    else hi = m;
  }
  return lo;
}

/** Escribe la pose en el mundo en `pos` (x, y, z) y `quat` (x, y, z, w). Mientras la caja va
 * pegada a un robot, sale de los ángulos de sus brazos. */
export function poseEn(g: Guion, p: Pieza, instante: number, pos: Float32Array | number[], quat: Float32Array | number[]): void {
  if (!p.tramos) return entreClaves(g, p, instante, pos, quat);
  // el último tramo que ya empezó
  let k = 0;
  let primera = p.primera;
  while (k + 1 < p.tramos.length && p.tramos[k + 1][1] <= instante) primera += p.tramos[k++][2];
  const [marco, , claves] = p.tramos[k];
  entreClaves(g, { primera, claves }, instante, pos, quat);
  if (marco === VENTOSA) deVentosaAMundo(g, instante, pos, quat);
  else if (marco >= ROBOTS) deHerramientaAMundo(g, marco - ROBOTS, instante, pos, quat);
}

function entreClaves(g: Guion, p: { primera: number; claves: number }, instante: number, pos: Float32Array | number[], quat: Float32Array | number[]): void {
  const i = claveAnterior(g, p, instante);
  const ultima = p.primera + p.claves - 1;
  if (i === ultima || instante <= g.t[i]) {
    for (let c = 0; c < 3; c++) pos[c] = g.pos[3 * i + c];
    for (let c = 0; c < 4; c++) quat[c] = g.quat[4 * i + c];
    return;
  }
  const j = i + 1;
  const a = (instante - g.t[i]) / (g.t[j] - g.t[i]);
  for (let c = 0; c < 3; c++) pos[c] = g.pos[3 * i + c] + a * (g.pos[3 * j + c] - g.pos[3 * i + c]);
  slerp(g.quat, 4 * i, 4 * j, a, quat);
}

function slerp(q: Float32Array, i: number, j: number, a: number, out: Float32Array | number[]): void {
  let x1 = q[j], y1 = q[j + 1], z1 = q[j + 2], w1 = q[j + 3];
  const x0 = q[i], y0 = q[i + 1], z0 = q[i + 2], w0 = q[i + 3];
  let cos = x0 * x1 + y0 * y1 + z0 * z1 + w0 * w1;
  if (cos < 0) {
    // el exportador ya deja las claves en el mismo hemisferio; esto es por las dudas
    cos = -cos;
    x1 = -x1; y1 = -y1; z1 = -z1; w1 = -w1;
  }
  let k0: number, k1: number;
  if (cos > 0.9995) {
    k0 = 1 - a;
    k1 = a;
  } else {
    const th = Math.acos(cos);
    const s = Math.sin(th);
    k0 = Math.sin((1 - a) * th) / s;
    k1 = Math.sin(a * th) / s;
  }
  const x = k0 * x0 + k1 * x1, y = k0 * y0 + k1 * y1, z = k0 * z0 + k1 * z1, w = k0 * w0 + k1 * w1;
  const n = Math.hypot(x, y, z, w) || 1;
  out[0] = x / n; out[1] = y / n; out[2] = z / n; out[3] = w / n;
}

/** Primera pieza (en el orden por aparece_s) que puede estar viva en `instante`. */
export function primeraCandidata(g: Guion, instante: number): number {
  const desde = instante - g.vidaMaxima;
  let lo = 0;
  let hi = g.piezas.length;
  while (lo < hi) {
    const m = (lo + hi) >> 1;
    if (g.piezas[m].aparece_s < desde) lo = m + 1;
    else hi = m;
  }
  return lo;
}

/** Recorre las piezas vivas en `instante` (aparece <= t < desaparece). */
export function* piezasActivas(g: Guion, instante: number): Generator<Pieza> {
  for (let k = primeraCandidata(g, instante); k < g.piezas.length; k++) {
    const p = g.piezas[k];
    if (p.aparece_s > instante) break;
    // desaparece_s == duración: seguía en escena al terminar, no se retiró
    if (instante < p.desaparece_s || p.desaparece_s >= g.encabezado.duracion_s) yield p;
  }
}
