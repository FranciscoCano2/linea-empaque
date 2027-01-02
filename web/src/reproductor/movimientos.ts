// Lo que el reproductor calcula del encabezado en vez de leer claves: la posición de cada
// cinta (encoder), la carrera de los mecanismos y los contadores en un instante. Usa los
// mismos perfiles que sim/linea/escena/indexada.py y linea.py.

import type { Arranques, CintaGuion, Encabezado, Indexado, Mecanismo, PerfilDosPosiciones, TorreGuion } from './guion';

/** Último índice i con v[i] <= t, o -1. */
export function ultimoHasta(v: number[], t: number): number {
  let lo = 0;
  let hi = v.length;
  while (lo < hi) {
    const m = (lo + hi) >> 1;
    if (v[m] <= t) lo = m + 1;
    else hi = m;
  }
  return lo - 1;
}

/** Lo mismo con una lista de movimientos que empiezan con su tiempo. */
export function ultimoTramo(v: readonly (readonly [number, ...unknown[]])[], t: number): number {
  let lo = 0;
  let hi = v.length;
  while (lo < hi) {
    const m = (lo + hi) >> 1;
    if (v[m][0] <= t) lo = m + 1;
    else hi = m;
  }
  return lo - 1;
}

/** Avance dentro de un indexado, tau segundos después de que empezó. */
export function tramoIndexado(ix: Indexado, tau: number): number {
  const a = ix.aceleracion_m_s2;
  const v = ix.velocidad_m_s;
  const ta = v / a;
  const tc = Math.max(ix.paso_m - v * ta, 0) / v;
  if (tau <= 0) return 0;
  if (tau < ta) return 0.5 * a * tau * tau;
  const s1 = 0.5 * a * ta * ta;
  if (tau < ta + tc) return s1 + v * (tau - ta);
  const t3 = tau - ta - tc;
  if (t3 < ta) return s1 + v * tc + v * t3 - 0.5 * a * t3 * t3;
  return ix.paso_m;
}

interface EstadoMotor {
  t: number[];
  x: number[]; // m, posición al recibir cada orden
  v: number[]; // m/s, velocidad en ese momento
}
const motores = new WeakMap<Arranques, EstadoMotor>();

/** Avance en `tau` segundos desde la velocidad v0 hacia `meta` con rampa, y la velocidad final. */
function conRampa(v0: number, meta: number, rampa: number, tau: number): [number, number] {
  const tr = Math.min(Math.abs(meta - v0) / rampa, tau);
  const v = v0 + Math.sign(meta - v0) * rampa * tr;
  return [0.5 * (v0 + v) * tr + v * (tau - tr), v];
}

function posicionMotor(a: Arranques, vMarcha: number, t: number): number {
  let e = motores.get(a);
  if (!e) {
    // estado al recibir cada orden, empezando por el inicial
    e = { t: [0], x: [0], v: [a.inicial * vMarcha] };
    let meta = a.inicial;
    for (const [ti, anda] of a.movimientos) {
      const k = e.t.length - 1;
      const [dx, v] = conRampa(e.v[k], meta * vMarcha, a.rampa_m_s2, ti - e.t[k]);
      e.t.push(ti);
      e.x.push(e.x[k] + dx);
      e.v.push(v);
      meta = anda;
    }
    motores.set(a, e);
  }
  const k = Math.max(ultimoHasta(e.t, t), 0);
  const meta = k > 0 ? a.movimientos[k - 1][1] : a.inicial;
  return e.x[k] + conRampa(e.v[k], meta * vMarcha, a.rampa_m_s2, Math.max(t - e.t[k], 0))[0];
}

type Tramos = NonNullable<CintaGuion['tramos']>;
const recorridos = new WeakMap<Tramos, number[]>();

/** Tramos de aceleración constante: cada uno dura hasta el que sigue. */
function posicionTramos(tramos: Tramos, t: number): number {
  const en = (k: number, tau: number): number => tramos[k][1] * tau + 0.5 * tramos[k][2] * tau * tau;
  let x = recorridos.get(tramos); // m, posición al empezar cada tramo
  if (!x) {
    x = [0];
    for (let k = 1; k < tramos.length; k++) x.push(x[k - 1] + en(k - 1, tramos[k][0] - tramos[k - 1][0]));
    recorridos.set(tramos, x);
  }
  const k = ultimoTramo(tramos, t);
  return k < 0 ? 0 : x[k] + en(k, t - tramos[k][0]);
}

/** Posición de la cinta (m recorridos desde t = 0). */
export function posicionCinta(c: CintaGuion, t: number): number {
  if (c.tramos) return posicionTramos(c.tramos, t);
  if (c.arranques) return posicionMotor(c.arranques, c.velocidad_m_s, t);
  if (!c.indexado) return c.velocidad_m_s * t;
  const k = ultimoHasta(c.indexado.inicios_s, t);
  if (k < 0) return 0;
  return k * c.indexado.paso_m + tramoIndexado(c.indexado, t - c.indexado.inicios_s[k]);
}

/** Carrera del mecanismo en `t` (m, o rad si gira), con el mismo perfil que la simulación. El
 * empujador sale con smoothstep, espera y vuelve igual. */
export function carreraEn(m: Mecanismo, t: number): number {
  if (m.perfil.tipo === 'dos_posiciones') return dosPosiciones(m.perfil, m.movimientos ?? [], t);
  if (m.perfil.tipo === 'posiciones') return posiciones(m.perfil.inicial, m.movimientos ?? [], t);
  const disparos = m.disparos_s ?? [];
  const k = ultimoHasta(disparos, t);
  if (k < 0) return 0;
  const tau = t - disparos[k];
  const { carrera_m, t_salida_s: ts, t_espera_s: te } = m.perfil;
  let s: number;
  if (tau >= 2 * ts + te) return 0;
  if (tau < ts) s = tau / ts;
  else if (tau < ts + te) return carrera_m;
  else s = 1 - (tau - ts - te) / ts;
  return carrera_m * s * s * (3 - 2 * s);
}

/** Como perfil_tramos de sim/linea/plc/compuerta.py: cada movimiento va del estado anterior
 * a su destino con smoothstep. */
export function dosPosiciones(p: PerfilDosPosiciones, movs: NonNullable<Mecanismo['movimientos']>, t: number): number {
  const carrera = p.carrera_rad ?? p.carrera_m ?? 0;
  const k = ultimoTramo(movs, t);
  if (k < 0) return carrera * p.inicial;
  const [t0, destino] = movs[k];
  const origen = k > 0 ? movs[k - 1][1] : p.inicial;
  const s = (t - t0) / (destino === 0 ? (p.t_vuelta_s ?? p.t_mov_s) : p.t_mov_s);
  if (s >= 1 || destino === origen) return carrera * destino;
  const a = carrera * origen;
  const b = carrera * destino;
  return a + (b - a) * s * s * (3 - 2 * s);
}

/** Como Eje de sim/linea/plc/bandejas.py: cada movimiento sale de donde terminó el anterior. */
function posiciones(inicial: number, movs: NonNullable<Mecanismo['movimientos']>, t: number): number {
  const k = ultimoTramo(movs, t);
  if (k < 0) return inicial;
  const [t0, b, dura] = movs[k];
  const a = k > 0 ? movs[k - 1][1] : inicial;
  const s = Math.min((t - t0) / dura!, 1);
  return a + (b - a) * s * s * (3 - 2 * s);
}

/** Bandejas que quedan en la torre, y si son pocas. */
export function enTorre(torre: TorreGuion, t: number): { quedan: number; pocas: boolean } {
  const quedan = torre.bandejas[Math.max(ultimoTramo(torre.bandejas, t), 0)][1];
  return { quedan, pocas: quedan <= torre.aviso };
}

export interface Contadores {
  entradas: number;
  aceptadas: number;
  rechazadas: number;
  /** Rechazadas porque una parada interrumpió su pesaje: no cuentan como defecto. */
  interrumpidas?: number;
  /** De las rechazadas, las que la cámara 1 vio dañadas. Solo si el universo las tiene. */
  danadas?: number;
  ultimoPeso: { formato: string; gramos: number; aceptada: boolean } | null;
  // solo en modo pack
  packs?: number; // los que pasaron la revisión
  packsRechazados?: number;
  // solo con el delta
  kits?: number;
  enPulmon?: number;
  // solo con el final de la línea
  cajasEnvio?: number; // cerradas
  enPalet?: number;
  palets?: number;
}

/** Prepara los contadores de la entrada y del delta; la función que devuelve da los de un
 * instante (hasta t inclusive) con búsquedas binarias. */
export function contadores(enc: Encabezado): (t: number) => Contadores {
  const camara = enc.flancos?.camara ?? [];
  const pesajes = enc.pesajes ?? [];
  const tiempos = pesajes.map((p) => p[0]);
  const aceptadasHasta: number[] = [];
  let suma = 0;
  for (const p of pesajes) aceptadasHasta.push((suma += p[3]));
  const cortadas = new Set(enc.plc?.pesajes_interrumpidos);
  const danadas = new Set((enc.danadas ?? []).map(([id]) => id));
  const tCortadas = pesajes.filter((p) => cortadas.has(p[4]) && !danadas.has(p[4])).map((p) => p[0]);
  const tDanadas = pesajes.filter((p) => danadas.has(p[4])).map((p) => p[0]);
  const tKits = (enc.kits ?? []).map((k) => k[0]);
  const delPulmon = (enc.delta?.eventos ?? []).filter((e) => e[3] === 'pulmon');
  const tPulmon = delPulmon.map((e) => e[0]);
  const pulmonHasta: number[] = [];
  let hay = 0;
  for (const e of delPulmon) pulmonHasta.push((hay += e[1] === 'suelta' ? 1 : -1));
  const tPacks = (bien: boolean): number[] => (enc.packs ?? []).filter((p) => p.revision && !p.revision[1] === bien).map((p) => p.revision![0]);
  const [tBuenos, tMalos] = [tPacks(true), tPacks(false)];
  const fin = enc.final;
  const tPalet = (fin?.paletizadas ?? []).map((p) => p[0]);
  // cajas sobre el palet: la cuenta de la última que dejó, o cero si el palet ya salió
  const enPalet = (t: number): number => {
    const k = ultimoHasta(tPalet, t);
    const salio = ultimoHasta(fin!.palets_s, t);
    return k < 0 || (salio >= 0 && fin!.palets_s[salio] > tPalet[k]) ? 0 : fin!.paletizadas[k][1];
  };
  return (t) => {
    const k = ultimoHasta(tiempos, t);
    const aceptadas = k >= 0 ? aceptadasHasta[k] : 0;
    const u = k >= 0 ? pesajes[k] : null;
    const interrumpidas = ultimoHasta(tCortadas, t) + 1;
    return {
      entradas: ultimoHasta(camara, t) + 1,
      aceptadas,
      rechazadas: k + 1 - aceptadas - interrumpidas,
      ...(tCortadas.length && { interrumpidas }),
      ...(enc.danadas && { danadas: ultimoHasta(tDanadas, t) + 1 }),
      ultimoPeso: u ? { formato: u[1], gramos: u[2], aceptada: u[3] === 1 } : null,
      ...(enc.packs && { packs: ultimoHasta(tBuenos, t) + 1, packsRechazados: ultimoHasta(tMalos, t) + 1 }),
      ...(enc.delta && { kits: ultimoHasta(tKits, t) + 1, enPulmon: pulmonHasta[ultimoHasta(tPulmon, t)] ?? 0 }),
      ...(fin && {
        cajasEnvio: ultimoHasta(fin.cierres_s, t) + 1,
        enPalet: enPalet(t),
        palets: ultimoHasta(fin.palets_s, t) + 1,
      }),
    };
  };
}
