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

/** Piezas móviles, en el orden en que `posesDelta` escribe sus poses. */
export const PIEZAS_DELTA: readonly ('brazo' | 'barra' | 'plataforma')[] = [
  'brazo', 'brazo', 'brazo', 'barra', 'barra', 'barra', 'barra', 'barra', 'barra', 'plataforma',
];

/** Escribe la pose en el mundo de cada pieza móvil: x, y, z y qx, qy, qz, qw (7 números por
 * pieza). Como `poses` de delta.py: el brazo por su centro con x a lo largo, cada barra por su
 * centro con z a lo largo y la plataforma por su centro, girada. */
export function posesDelta(d: DeltaGuion, q: ArrayLike<number>, out: Float64Array): void {
  plataforma(d, q, centro);
  const [bx, by, bz] = d.base;
  const px = centro[0] - bx, py = centro[1] - by, pz = centro[2] - bz;
  for (let k = 0; k < 3; k++) {
    const phi = d.giro_base + k * TERCIO;
    const c = Math.cos(phi), s = Math.sin(phi);
    const radial = d.radio_base + d.brazo * Math.cos(q[k]);
    const jx = radial * c, jy = radial * s, jz = -d.brazo * Math.sin(q[k]); // codo
    const c1 = Math.cos(phi / 2), s1 = Math.sin(phi / 2), c2 = Math.cos(q[k] / 2), s2 = Math.sin(q[k] / 2);
    out.set([bx + (d.radio_base * c + jx) / 2, by + (d.radio_base * s + jy) / 2, bz + jz / 2,
      -s1 * s2, c1 * s2, s1 * c2, c1 * c2], 7 * k);
    // antebrazo: del codo a la rótula de la plataforma, z local en esa dirección
    const ax = px + d.radio_plataforma * c, ay = py + d.radio_plataforma * s;
    const vx = (ax - jx) / d.antebrazo, vy = (ay - jy) / d.antebrazo, vz = (pz - jz) / d.antebrazo;
    // el giro más corto de +z a la barra; solo falla con la barra vertical, que los límites no dejan
    const n = Math.hypot(1 + vz, vx, vy);
    for (let j = 0; j < 2; j++) {
      const lado = (j - 0.5) * d.separacion;
      out.set([bx + (jx + ax) / 2 - s * lado, by + (jy + ay) / 2 + c * lado, bz + (jz + pz) / 2,
        -vy / n, vx / n, 0, (1 + vz) / n], 7 * (3 + 2 * k + j));
    }
  }
  out.set([centro[0], centro[1], centro[2], 0, 0, Math.sin(q[3] / 2), Math.cos(q[3] / 2)], 63);
}
