import { describe, expect, it } from 'vitest';
import { ubicar } from './ayuda';

const cuadro = { width: 340, height: 220 };

describe('lugar del cuadro de ayuda', () => {
  const casos: [string, { left: number; top: number; width: number; height: number }, number, number][] = [
    ['contadores en la PC', { left: 960, top: 16, width: 460, height: 60 }, 1440, 900],
    ['mando en la PC', { left: 20, top: 520, width: 1400, height: 34 }, 1440, 900],
    ['estaciones en la PC', { left: 20, top: 560, width: 1060, height: 320 }, 1440, 900],
    ['pesos en la PC', { left: 1100, top: 560, width: 320, height: 220 }, 1440, 900],
    ['mesa a la derecha, en el celular acostado', { left: 476, top: 100, width: 356, height: 280 }, 844, 390],
  ];
  it.each(casos)('%s: no tapa lo marcado ni se sale', (_, m, ancho, alto) => {
    const { left, top } = ubicar(m, cuadro, ancho, alto);
    expect(left).toBeGreaterThanOrEqual(0);
    expect(top).toBeGreaterThanOrEqual(0);
    expect(left + cuadro.width).toBeLessThanOrEqual(ancho);
    expect(top + cuadro.height).toBeLessThanOrEqual(alto);
    const seTocan = left < m.left + m.width && left + cuadro.width > m.left && top < m.top + m.height && top + cuadro.height > m.top;
    expect(seTocan).toBe(false);
  });

  it('si lo marcado ocupa todo, queda adentro de la pantalla', () => {
    const { left, top } = ubicar({ left: 0, top: 0, width: 1440, height: 900 }, cuadro, 1440, 900);
    expect([left, top]).toEqual([12, 900 - 220 - 12]);
  });
});
