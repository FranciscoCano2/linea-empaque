// Sección `plc` del guion: estados de las estaciones, señales y paradas de emergencia. El tiempo
// de máquina es el mismo de sim/linea/plc/emergencia.py: las cintas y los mecanismos se evalúan
// con él, y todo lo demás del guion va en tiempo real.

import type { PlcGuion } from './guion';
import { ultimoHasta } from './movimientos';

export type Estado = 'trabajando' | 'espera' | 'bloqueada' | 'falla' | 'parada';
/** En qué paso está la línea respecto de la parada de emergencia. */
export type Paso = 'marcha' | 'frenando' | 'parada' | 'liberada' | 'rearmada' | 'arrancando';

/** Tiempo de máquina que se perdió x segundos después de empezar una parada de H segundos. */
function perdido(R: number, H: number, x: number): number {
  if (x < R) return (x * x) / (2 * R);
  if (x < H) return x - R / 2;
  if (x < H + R) {
    const y = x - H;
    return H - R / 2 + y - (y * y) / (2 * R);
  }
  return H;
}

/** Tiempo de máquina en el tiempo real `t`. Sin paradas, el mismo. */
export function tiempoMaquina(plc: PlcGuion | undefined, t: number): number {
  let tau = t;
  for (const [desde, , , marcha] of plc?.paradas ?? []) {
    if (t <= desde) break;
    tau -= perdido(plc!.rampa_s, marcha - desde, t - desde);
  }
  return tau;
}

export function pasoEn(plc: PlcGuion | undefined, t: number): Paso {
  for (const [desde, suelta, rearme, marcha] of plc?.paradas ?? []) {
    if (t < desde) break;
    if (t >= marcha + plc!.rampa_s) continue;
    if (t < desde + plc!.rampa_s) return 'frenando';
    if (t < suelta) return 'parada';
    if (t < rearme) return 'liberada';
    return t < marcha ? 'rearmada' : 'arrancando';
  }
  return 'marcha';
}

/** Los estados de todas las estaciones en un instante, con búsquedas binarias. */
export function estados(plc: PlcGuion): (t: number) => { estado: Estado; motivo: string; desde: number }[] {
  const tiempos = plc.estaciones.map((e) => e.cambios.map((c) => c[0]));
  return (t) =>
    plc.estaciones.map((e, k) => {
      const [desde, estado, motivo] = e.cambios[Math.max(ultimoHasta(tiempos[k], t), 0)];
      return { estado, motivo, desde };
    });
}

/** Una digital está activa si tuvo una cantidad impar de flancos (el primero siempre es de subida). */
export function activa(flancos: number[], t: number): boolean {
  return ultimoHasta(flancos, t) % 2 === 0;
}
