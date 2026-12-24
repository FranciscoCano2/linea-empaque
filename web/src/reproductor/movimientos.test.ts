// Tests del lector v2 (F1): lo que el reproductor calcula del encabezado. Los valores esperados
// son los mismos que usa sim/tests/test_f1.py contra PerfilIndexado y _perfil_empujador, así
// que si Python y TypeScript se separan, falla alguno de los dos lados.

import { existsSync, readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { abrirGuion, VERSION_LINEA, type CintaGuion, type Encabezado, type Mecanismo } from './guion';
import { carreraEn, contadores, enTorre, posicionCinta, tramoIndexado, ultimoHasta } from './movimientos';

// C2 de f1-suelto: paso 360 mm, 0,6 m/s, 2 m/s² (trapecio: 0,3 s acelerando, 0,3 s a velocidad)
const c2 = { paso_m: 0.36, velocidad_m_s: 0.6, aceleracion_m_s2: 2, inicios_s: [0, 2, 4] };
// un paso corto que no llega a la velocidad máxima (triángulo)
const corto = { paso_m: 0.05, velocidad_m_s: Math.sqrt(0.05 * 2), aceleracion_m_s2: 2, inicios_s: [1] };

describe('ultimoHasta', () => {
  it('da el último índice con v[i] <= t', () => {
    const v = [0, 1, 1, 3];
    expect(ultimoHasta(v, -0.5)).toBe(-1);
    expect(ultimoHasta(v, 0)).toBe(0);
    expect(ultimoHasta(v, 1)).toBe(2);
    expect(ultimoHasta(v, 2)).toBe(2);
    expect(ultimoHasta(v, 9)).toBe(3);
    expect(ultimoHasta([], 1)).toBe(-1);
  });
});

describe('cinta indexada', () => {
  it('sigue el trapecio', () => {
    expect(tramoIndexado(c2, 0)).toBe(0);
    expect(tramoIndexado(c2, 0.15)).toBeCloseTo(0.0225, 9);
    expect(tramoIndexado(c2, 0.45)).toBeCloseTo(0.18, 9);
    expect(tramoIndexado(c2, 0.75)).toBeCloseTo(0.3375, 9);
    expect(tramoIndexado(c2, 0.9)).toBeCloseTo(0.36, 9);
    expect(tramoIndexado(c2, 1.5)).toBe(0.36);
  });

  it('sigue el triángulo cuando el paso no alcanza para llegar a la velocidad', () => {
    const ta = corto.velocidad_m_s / corto.aceleracion_m_s2;
    expect(tramoIndexado(corto, ta)).toBeCloseTo(0.025, 9);
    expect(tramoIndexado(corto, 2 * ta)).toBeCloseTo(0.05, 9);
  });

  it('es continua y no retrocede', () => {
    let antes = 0;
    for (let tau = 0; tau <= 1; tau += 0.001) {
      const s = tramoIndexado(c2, tau);
      expect(s).toBeGreaterThanOrEqual(antes - 1e-12);
      expect(s - antes).toBeLessThan(0.6 * 0.001 + 1e-9);
      antes = s;
    }
  });

  it('acumula un paso por indexado', () => {
    const cinta: CintaGuion = { geom: 'c2', velocidad_m_s: 0, direccion: [-1, 0, 0], indexado: c2 };
    expect(posicionCinta(cinta, -1)).toBe(0);
    expect(posicionCinta(cinta, 1.5)).toBeCloseTo(0.36, 9);
    expect(posicionCinta(cinta, 2.45)).toBeCloseTo(0.36 + 0.18, 9);
    expect(posicionCinta(cinta, 10)).toBeCloseTo(3 * 0.36, 9);
  });

  it('una cinta continua avanza a su velocidad', () => {
    expect(posicionCinta({ geom: 'c1', velocidad_m_s: 0.25, direccion: [1, 0, 0] }, 8)).toBeCloseTo(2, 9);
  });
});

describe('empujador', () => {
  const emp: Mecanismo = {
    nombre: 'empujador', tipo: 'caja', medias: [0.07, 0.005, 0.015], pos: [1.12, 0.1, 0.82], quat: [1, 0, 0, 0],
    color: [1, 1, 1, 1], eje: [0, -1, 0],
    perfil: { tipo: 'ida_y_vuelta', carrera_m: 0.2, t_salida_s: 0.07, t_espera_s: 0.01 },
    disparos_s: [1, 3],
  };

  it('sale, espera y vuelve con smoothstep', () => {
    expect(carreraEn(emp, 0.5)).toBe(0);
    expect(carreraEn(emp, 1.035)).toBeCloseTo(0.1, 9);
    expect(carreraEn(emp, 1.075)).toBeCloseTo(0.2, 9);
    expect(carreraEn(emp, 1.115)).toBeCloseTo(0.1, 9);
    expect(carreraEn(emp, 1.15)).toBeCloseTo(0, 9);
    expect(carreraEn(emp, 1.2)).toBe(0);
    expect(carreraEn(emp, 3.07)).toBeCloseTo(0.2, 9);
  });
});

describe('mecanismo que gira', () => {
  const ele: Mecanismo = {
    nombre: 'volteador_base_0', tipo: 'caja', medias: [0.04, 0.008, 0.003], pos: [1.15, 0.036, 0.796], quat: [1, 0, 0, 0],
    color: [1, 1, 1, 1], eje: [0, 1, 0], pivote: [1.195, 0, 0.799],
    perfil: { tipo: 'dos_posiciones', carrera_rad: Math.PI / 2, t_mov_s: 0.8, t_vuelta_s: 0.3, inicial: 0 },
    movimientos: [[1, 1], [2, 0]],
  };

  it('va en t_mov_s y vuelve en t_vuelta_s', () => {
    expect(carreraEn(ele, 0.9)).toBe(0);
    expect(carreraEn(ele, 1.4)).toBeCloseTo(Math.PI / 4, 9);
    expect(carreraEn(ele, 1.9)).toBeCloseTo(Math.PI / 2, 9);
    expect(carreraEn(ele, 2.15)).toBeCloseTo(Math.PI / 4, 9);
    expect(carreraEn(ele, 2.31)).toBe(0);
  });
});

describe('circuito de bandejas', () => {
  it('la horquilla va de una posición a otra, cada vez desde donde quedó', () => {
    const h: Mecanismo = {
      nombre: 'torre_diente_0', tipo: 'caja', medias: [0.01, 0.1, 0.005], pos: [1.73, 0.27, -0.005], quat: [1, 0, 0, 0],
      color: [1, 1, 1, 1], eje: [0, 0, 1],
      perfil: { tipo: 'posiciones', inicial: 0.4 },
      movimientos: [[1, 0.6, 0.5], [2, 0.5, 0.2]],
    };
    expect([0, 1.25, 1.8, 2.1, 9].map((t) => +carreraEn(h, t).toFixed(9))).toEqual([0.4, 0.5, 0.6, 0.55, 0.5]);
  });

  it('una cinta con tramos integra la velocidad de cada uno', () => {
    // arranca en 1 s a 2 m/s², sigue a 0,8 m/s, frena y queda quieta
    const cinta: CintaGuion = { geom: 'reparto', velocidad_m_s: 0, direccion: [1, 0, 0], tramos: [[1, 0, 2], [1.4, 0.8, 0], [2.4, 0.8, -2], [2.8, 0, 0]] };
    expect([0.5, 1.2, 1.4, 2.4, 2.8, 50].map((t) => +posicionCinta(cinta, t).toFixed(9))).toEqual([0, 0.04, 0.16, 0.96, 1.12, 1.12]);
    expect(posicionCinta({ ...cinta, tramos: [] }, 5)).toBe(0);
  });

  it('avisa cuando a la torre le quedan pocas', () => {
    const torre = { aviso: 3, bandejas: [[0, 5], [10, 4], [20, 3], [30, 2], [40, 12]] as [number, number][] };
    expect([0, 19.9, 20, 35, 41].map((t) => enTorre(torre, t))).toEqual([
      { quedan: 5, pocas: false }, { quedan: 4, pocas: false }, { quedan: 3, pocas: true }, { quedan: 2, pocas: true }, { quedan: 12, pocas: false },
    ]);
  });
});

describe('contadores', () => {
  const enc = {
    flancos: { camara: [1, 2, 3, 4] },
    pesajes: [
      [2.5, 'F1', 25.1, 1, 0],
      [3.5, 'F2', 30.0, 0, 1],
      [4.5, 'F1', 24.9, 1, 2],
    ],
  } as unknown as Encabezado;
  const en = contadores(enc);

  it('cuentan hasta t inclusive', () => {
    expect(en(0.5)).toEqual({ entradas: 0, aceptadas: 0, rechazadas: 0, ultimoPeso: null });
    expect(en(3.5)).toEqual({
      entradas: 3, aceptadas: 1, rechazadas: 1, ultimoPeso: { formato: 'F2', gramos: 30, aceptada: false },
    });
    expect(en(9)).toMatchObject({ entradas: 4, aceptadas: 2, rechazadas: 1 });
  });
});

// el guion real, si se corrió el precálculo: los contadores del reproductor tienen que terminar
// en los del PLC grabados por Python, y las cintas indexadas en su último paso
const real = new URL('../../../salidas/guiones/f1-corto.guion', import.meta.url);
describe.runIf(existsSync(real))('guion real de f1-corto', async () => {
  const b = existsSync(real) ? readFileSync(real) : Buffer.alloc(0);
  const g = existsSync(real) ? await abrirGuion(b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength)) : null;

  it('es v5 y los contadores cierran con las métricas', () => {
    const enc = g!.encabezado;
    expect(enc.version).toBe(VERSION_LINEA);
    const m = enc.metricas!;
    const fin = contadores(enc)(enc.duracion_s);
    expect(fin.entradas).toBe(m.plc_camara);
    expect(fin.aceptadas).toBe(m.plc_aceptadas);
    expect(fin.rechazadas).toBe(m.plc_rechazadas);
  });

  it('las cintas indexadas terminan donde dicen sus inicios', () => {
    for (const c of g!.encabezado.cintas) {
      if (!c.indexado) continue;
      const n = c.indexado.inicios_s.length;
      expect(posicionCinta(c, g!.encabezado.duracion_s + 100)).toBeCloseTo(n * c.indexado.paso_m, 9);
    }
  });

  it('cada pieza tiene claves ordenadas y las cajas llevan destino válido', () => {
    for (const p of g!.piezas) {
      for (let k = p.primera + 1; k < p.primera + p.claves; k++) expect(g!.t[k]).toBeGreaterThan(g!.t[k - 1]);
      expect(['', 'retirada', 'rechazo', 'perdida']).toContain(p.destino ?? '');
    }
  });
});
