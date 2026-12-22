// Delta: ángulos en un instante desde las claves del guion y cinemática directa. Las mismas
// cuentas que sim/linea/cinematica/delta.py (ahí están los marcos y las convenciones).

import type { DeltaGuion, Guion } from './guion';

const TERCIO = (2 * Math.PI) / 3;

/** Escribe en `q` los ángulos de los tres brazos y el giro (rad) en `instante`: lineal entre claves. */
export function angulosEn(g: Guion, instante: number, q: Float64Array | number[]): void {
  const { t, q: v } = g.delta!;
  let lo = 0;
  let hi = t.length - 1;
  let a = 0;
  if (instante >= t[hi]) lo = hi;
  else if (instante > t[0]) {
    while (hi - lo > 1) {
      const m = (lo + hi) >> 1;
      if (t[m] <= instante) lo = m;
      else hi = m;
    }
    a = (instante - t[lo]) / (t[hi] - t[lo]);
  }
  for (let c = 0; c < 4; c++) {
    const q0 = v[4 * lo + c];
    q[c] = a > 0 ? q0 + a * (v[4 * hi + c] - q0) : q0;
  }
}

/** Centro de la plataforma en el mundo para los ángulos `q`: el punto de abajo de la
 * intersección de tres esferas centradas en los codos corridos −r hacia el centro. */
export function plataforma(d: DeltaGuion, q: ArrayLike<number>, out: Float64Array | number[]): void {
  const c = centros;
  for (let k = 0; k < 3; k++) {
    const phi = d.giro_base + k * TERCIO;
    const radial = d.radio_base + d.brazo * Math.cos(q[k]) - d.radio_plataforma;
    c[3 * k] = radial * Math.cos(phi);
    c[3 * k + 1] = radial * Math.sin(phi);
    c[3 * k + 2] = -d.brazo * Math.sin(q[k]);
  }
  let ex = c[3] - c[0], ey = c[4] - c[1], ez = c[5] - c[2];
  const l = Math.hypot(ex, ey, ez);
  ex /= l; ey /= l; ez /= l;
  const vx = c[6] - c[0], vy = c[7] - c[1], vz = c[8] - c[2];
  const i = ex * vx + ey * vy + ez * vz;
  let fx = vx - i * ex, fy = vy - i * ey, fz = vz - i * ez;
  const j = Math.hypot(fx, fy, fz);
  fx /= j; fy /= j; fz /= j;
  const gx = ey * fz - ez * fy, gy = ez * fx - ex * fz, gz = ex * fy - ey * fx;
  const x = l / 2;
  const y = (i * i + j * j - 2 * i * x) / (2 * j);
  const z2 = d.antebrazo * d.antebrazo - x * x - y * y;
  if (z2 < 0) throw new Error('delta: ángulos imposibles');
  const z = gz < 0 ? Math.sqrt(z2) : -Math.sqrt(z2); // el de abajo
  out[0] = d.base[0] + c[0] + x * ex + y * fx + z * gx;
  out[1] = d.base[1] + c[1] + x * ey + y * fy + z * gy;
  out[2] = d.base[2] + c[2] + x * ez + y * fz + z * gz;
}
const centros = new Float64Array(9);

/** Pasa al mundo una pose dada en el marco de la plataforma (`pos` x y z, `quat` x y z w). */
export function deVentosaAMundo(g: Guion, instante: number, pos: Float32Array | number[], quat: Float32Array | number[]): void {
  angulosEn(g, instante, angulos);
  plataforma(g.encabezado.delta!, angulos, centro);
  const giro = angulos[3];
  const c = Math.cos(giro), s = Math.sin(giro);
  const [x, y, z] = [pos[0], pos[1], pos[2]];
  pos[0] = centro[0] + c * x - s * y;
  pos[1] = centro[1] + s * x + c * y;
  pos[2] = centro[2] + z;
  const c2 = Math.cos(giro / 2), s2 = Math.sin(giro / 2);
  const [qx, qy, qz, qw] = [quat[0], quat[1], quat[2], quat[3]];
  quat[0] = c2 * qx - s2 * qy;
  quat[1] = c2 * qy + s2 * qx;
  quat[2] = c2 * qz + s2 * qw;
  quat[3] = c2 * qw - s2 * qz;
}
const angulos = new Float64Array(4);
const centro = new Float64Array(3);
