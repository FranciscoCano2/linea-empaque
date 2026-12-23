// SCARA y paletizador: ejes en un instante desde las claves del guion y cinemática directa. Las
// mismas cuentas que sim/linea/cinematica/brazos.py (ahí están los marcos y las convenciones).

import type { Guion, RobotGuion, VentosasGuion } from './guion';
import { ultimoTramo } from './movimientos';

// m, arranque de las bielas del paralelogramo desde su articulación, en el plano del brazo (r, z)
const BIELA_1 = [-0.13, 0];
const BIELA_2 = [0, 0.11];

/** Escribe en `q` los cuatro ejes del robot `k` en `instante`: lineal entre claves. */
export function ejesEn(g: Guion, k: number, instante: number, q: Float64Array | number[]): void {
  const { t, q: v } = g.robots[k];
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

/** Piezas móviles de cada tipo de robot, en el orden en que `posesRobot` escribe sus poses. */
export const PIEZAS_ROBOT: Record<RobotGuion['tipo'], readonly string[]> = {
  scara: ['herramienta', 'brazo', 'antebrazo'],
  paletizador: ['herramienta', 'torreta', 'brazo', 'antebrazo', 'biela_1', 'biela_2', 'triangulo', 'muneca'],
};

/** Escribe x, y, z y qx, qy, qz, qw de cada pieza (7 números por pieza). La herramienta va primera. */
export function posesRobot(r: RobotGuion, q: ArrayLike<number>, out: Float64Array): void {
  const { base, l1, l2 } = r.medidas;
  const [x, y, z] = base;
  if (r.tipo === 'scara') {
    const a = q[0], b = q[0] + q[1];
    const cx = x + l1 * Math.cos(a), cy = y + l1 * Math.sin(a);
    const zb = z + r.medidas.z_brazos!;
    poner(out, 0, cx + l2 * Math.cos(b), cy + l2 * Math.sin(b), z + q[2], b + q[3], 0);
    poner(out, 1, x, y, zb, a, 0);
    poner(out, 2, cx, cy, zb, b, 0);
    return;
  }
  const [phi, a, b] = [q[0], q[1], q[2]];
  const c = Math.cos(phi), s = Math.sin(phi);
  const enPlano = (k: number, rr: number, zz: number, giro: number, sube: number) =>
    poner(out, k, x + rr * c, y + rr * s, z + zz, giro, sube);
  const rc = l1 * Math.cos(a), zc = l1 * Math.sin(a);
  const rm = rc + l2 * Math.cos(b), zm = zc + l2 * Math.sin(b);
  enPlano(0, rm, zm - r.medidas.muneca!, phi + q[3], 0);
  enPlano(1, 0, 0, phi, 0);
  enPlano(2, 0, 0, phi, a);
  enPlano(3, rc, zc, phi, b);
  enPlano(4, BIELA_1[0], BIELA_1[1], phi, a);
  enPlano(5, rc + BIELA_2[0], zc + BIELA_2[1], phi, b);
  enPlano(6, rc, zc, phi, 0);
  enPlano(7, rm, zm, phi, 0);
}

/** Cuánto bajó el cilindro `k` en el tiempo de máquina `tm`. La misma cuenta que `Cilindro.estado`
 * (sim/linea/plc/encajonado.py): arranca con rampa y se frena en seco donde apoya. */
export function carreraVentosa(v: VentosasGuion, k: number, tm: number): number {
  const movs = v.cilindros[k].movimientos;
  const i = ultimoTramo(movs, tm);
  if (i < 0) return 0;
  const [t0, desde, hasta] = movs[i];
  const tau = tm - t0;
  const rampa = v.velocidad_m_s / v.aceleracion_m_s2;
  const s = tau < rampa ? (v.aceleracion_m_s2 * tau * tau) / 2 : v.velocidad_m_s * (tau - rampa / 2);
  return s >= Math.abs(hasta - desde) ? hasta : desde + Math.sign(hasta - desde) * s;
}

/** Pose con giro `giro` alrededor de z y después elevación `sube` del eje x. */
function poner(out: Float64Array, k: number, x: number, y: number, z: number, giro: number, sube: number): void {
  const c1 = Math.cos(giro / 2), s1 = Math.sin(giro / 2);
  const c2 = Math.cos(-sube / 2), s2 = Math.sin(-sube / 2);
  out.set([x, y, z, -s1 * s2, c1 * s2, s1 * c2, c1 * c2], 7 * k);
}

/** Pasa al mundo una pose dada en el marco de la herramienta del robot `k` (`quat` x y z w). */
export function deHerramientaAMundo(g: Guion, k: number, instante: number, pos: Float32Array | number[], quat: Float32Array | number[]): void {
  ejesEn(g, k, instante, ejes);
  posesRobot(g.encabezado.robots![k], ejes, poses);
  const s2 = poses[5], c2 = poses[6]; // solo gira alrededor de z
  const c = c2 * c2 - s2 * s2, s = 2 * s2 * c2;
  const [x, y, z] = [pos[0], pos[1], pos[2]];
  pos[0] = poses[0] + c * x - s * y;
  pos[1] = poses[1] + s * x + c * y;
  pos[2] = poses[2] + z;
  const [qx, qy, qz, qw] = [quat[0], quat[1], quat[2], quat[3]];
  quat[0] = c2 * qx - s2 * qy;
  quat[1] = c2 * qy + s2 * qx;
  quat[2] = c2 * qz + s2 * qw;
  quat[3] = c2 * qw - s2 * qz;
}
const ejes = new Float64Array(4);
const poses = new Float64Array(7 * 8);
