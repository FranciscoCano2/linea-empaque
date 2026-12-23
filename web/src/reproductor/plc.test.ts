// Los valores del tiempo de máquina salen de sim/linea/plc/emergencia.py; sim/tests/test_f3.py
// controla que sigan al día.

import { describe, expect, it } from 'vitest';
import datos from './datos/tiempo-maquina.json';
import type { PlcGuion } from './guion';
import { activa, estados, pasoEn, tiempoMaquina } from './plc';

const plc: PlcGuion = {
  estaciones: [{ nombre: 'delta', titulo: 'Delta', cambios: [[0, 'espera', 'falta F1'], [2, 'trabajando', 'lleva F1 al kit'], [10, 'parada', 'emergencia']] }],
  senales: [],
  paradas: [[10, 12, 13, 14], [20, 21, 22, 23]],
  rampa_s: 0.5,
  pesajes_interrumpidos: [],
};

describe('tiempo de máquina', () => {
  it('da lo mismo que Python', () => {
    const deMaquina = { ...plc, paradas: datos.paradas as PlcGuion['paradas'], rampa_s: datos.rampa_s };
    expect(datos.casos.length).toBeGreaterThan(100);
    for (const [t, tau, paso] of datos.casos as [number, number, string][]) {
      expect(tiempoMaquina(deMaquina, t)).toBeCloseTo(tau, 8);
      expect(pasoEn(deMaquina, t)).toBe(paso);
    }
  });

  it('sin paradas es el tiempo real', () => {
    expect(tiempoMaquina(undefined, 12.345)).toBe(12.345);
    expect(tiempoMaquina({ ...plc, paradas: [] }, 12.345)).toBe(12.345);
    expect(pasoEn(undefined, 3)).toBe('marcha');
  });
});

describe('estados y señales', () => {
  it('dan lo mismo al saltar hacia adelante y hacia atrás', () => {
    const en = estados(plc);
    expect([11, 0, 2, 1.99].map((t) => en(t)[0].estado)).toEqual(['parada', 'espera', 'trabajando', 'espera']);
    expect(en(5)[0]).toEqual({ estado: 'trabajando', motivo: 'lleva F1 al kit', desde: 2 });
  });

  it('una digital arranca apagada y cambia en cada flanco', () => {
    expect([0, 1, 1.5, 2, 3].map((t) => activa([1, 2], t))).toEqual([false, true, true, false, false]);
    expect(activa([], 5)).toBe(false);
  });
});
