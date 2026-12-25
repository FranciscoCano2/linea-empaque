import { describe, expect, it } from 'vitest';
import type { RompecabezasGuion } from './guion';
import { bandejas, cuentas, dibujo } from './rompecabezas';

// bandejas de 2 × 2 módulos en dos puestos
const G: RompecabezasGuion = {
  modulos: [2, 2], modulo_m: 0.03, luz_m: 0.006, regla: 'planificado', puestos: 2,
  cajas: [
    [1, 0, 'A', 0, 0, 2, 1],
    [2, 1, 'B', 0, 0, 2, 2],
    [3, 0, 'A', 0, 1, 2, 1],
    [6, 0, 'A', 0, 1, 2, 1],
    [7, 0, 'A', 0, 0, 2, 1],
    [9, 1, 'A', 0, 0, 1, 2],
  ],
  salidas: [[2.5, 1], [3.5, 0], [8, 0], [10, 1]],
};

describe('bandejas rompecabezas', () => {
  it('reparte las cajas entre las bandejas de cada puesto', () => {
    const b = bandejas(G);
    expect(b.map((p) => p.map((a) => a.cajas.length))).toEqual([[2, 2, 0], [1, 1, 0]]);
    expect(b[0][2].sale).toBe(Infinity);
  });

  it('el mismo dibujo armado en otro orden cuenta una vez', () => {
    const [p] = bandejas(G);
    expect(dibujo(p[0])).toBe(dibujo(p[1]));
  });

  it('cuenta lo que salió hasta cada instante', () => {
    const c = cuentas(G);
    expect(c(1)).toEqual({ salieron: 0, llenas: 0, dibujos: 0, ocupacion: 0 });
    expect(c(8)).toEqual({ salieron: 3, llenas: 3, dibujos: 2, ocupacion: 1 });
    expect(c(20)).toEqual({ salieron: 4, llenas: 3, dibujos: 3, ocupacion: 0.875 });
  });
});
