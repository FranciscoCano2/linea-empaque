import { describe, expect, it } from 'vitest';
import type { Encabezado, FormaPack } from './guion';
import { contadores } from './movimientos';
import { cajaEnPack, filmEntero, filmRoto, leerPacks, maximoPorForma } from './packs';
import { hitos } from './resumen';

const forma: FormaPack = { tipo: 'pack', medias: [0.05, 0.069, 0.01], fila: 2, filas: 3, color: [1, 1, 1, 1] };
const enc = {
  formas: { F1: forma },
  packs: [
    { t: 10, id: 500000, formato: 'F1', cajas: [[0, 5], [1, 2], [2, 4], [3, 1], [4, 3], [5, 0]], film: true, revision: [11, ''] },
    { t: 20, id: 500001, formato: 'F1', cajas: [[6, 5], [7, 2], [8, 4], [9, 1], [10, 3]], film: true, revision: [21, 'incompleto'] },
    { t: 30, id: 500002, formato: 'F1', cajas: [[12, 5], [13, 2], [14, 4], [15, 1], [16, 3], [17, 0]], film: false, revision: [31, 'con el film roto'] },
    { t: 40, id: 500003, formato: 'F1', cajas: [[18, 0]], film: true }, // el guion termina antes de que lo revisen
  ],
} as unknown as Encabezado;

describe('packs', () => {
  it('las cajas llenan el pack sin pisarse', () => {
    const cajas = [0, 1, 2, 3, 4, 5].map((n) => cajaEnPack(forma, n));
    expect(cajas[0].centro).toEqual([expect.closeTo(-0.025), expect.closeTo(-0.046), 0]);
    expect(cajas[5].centro).toEqual([expect.closeTo(0.025), expect.closeTo(0.046), 0]);
    for (const [k, a] of cajas.entries()) {
      for (const c of [0, 1]) expect(Math.abs(a.centro[c]) + a.medias[c]).toBeLessThanOrEqual(forma.medias[c]);
      for (const b of cajas.slice(k + 1)) {
        expect([0, 1].some((c) => Math.abs(a.centro[c] - b.centro[c]) >= a.medias[c] + b.medias[c])).toBe(true);
      }
    }
  });

  it('el film cubre el pack entero, y roto queda un pedazo en cada caja', () => {
    filmEntero(forma).medias.forEach((m, c) => expect(m).toBeGreaterThan(forma.medias[c]));
    for (let n = 0; n < 6; n++) {
      const { centro, medias } = filmRoto(forma, n);
      expect(medias[0]).toBeLessThan(0.025);
      expect(Math.abs(centro[0]) + medias[0]).toBeCloseTo(0.0258); // llega justo al borde de su caja
    }
  });

  it('separa los packs enteros de las cajas que quedaron sueltas', () => {
    const p = leerPacks(enc);
    expect(p.lugares.get(500001)).toEqual([5, 2, 4, 1, 3]);
    expect(p.lugares.has(500002)).toBe(false);
    expect(p.sueltas.size).toBe(6);
    expect(p.sueltas.get(17)).toMatchObject({ desde: 30, lugar: 0 });
  });

  it('calcula cuántas piezas de cada forma hay a la vez', () => {
    const p = (forma: string, aparece_s: number, desaparece_s: number) => ({ forma, aparece_s, desaparece_s });
    expect([...maximoPorForma([p('F1', 0, 5), p('F1', 3, 9), p('F1', 9, 12), p('F2', 4, 6)])]).toEqual([['F1', 2], ['F2', 1]]);
  });

  it('cuenta los que pasan la revisión y marca los rechazados con su motivo', () => {
    const en = contadores(enc);
    expect([5, 11, 25, 50].map((t) => [en(t).packs, en(t).packsRechazados])).toEqual([[0, 0], [1, 0], [1, 1], [1, 2]]);
    expect(hitos(enc)).toEqual([{ t: 21, tipo: 'pack', detalle: 'incompleto' }, { t: 31, tipo: 'pack', detalle: 'con el film roto' }]);
    expect(contadores({ ...enc, packs: undefined })(50).packs).toBeUndefined();
  });
});
