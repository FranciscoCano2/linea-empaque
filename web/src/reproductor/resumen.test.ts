import { describe, expect, it } from 'vitest';
import type { Encabezado } from './guion';
import { contadores } from './movimientos';
import { histograma, hitos, hitoVecino, kitsUltimoMinuto } from './resumen';

const enc = {
  pesajes: [[1, 'F1', 25, 1, 0], [2, 'F1', 28.6, 0, 1], [3, 'F2', 0, 0, 2], [4, 'F2', 45, 0, 3]],
  kits: [[10, 0, []], [50, 1, []], [75, 2, []]],
  final: { cierres_s: [20], palets_s: [90] },
  config: { formatos: { F1: { peso_g: 25, sigma_g: 1 }, F2: { peso_g: 45, sigma_g: 1.5 } }, balanza: { tolerancia_sigma: 3 } },
  plc: { paradas: [[30, 31, 32, 33]], pesajes_interrumpidos: [3] },
} as unknown as Encabezado;

describe('marcas', () => {
  it('van en orden y se salta de una a otra', () => {
    const h = hitos(enc);
    expect(h.map((x) => x.tipo)).toEqual(['rechazo', 'rechazo', 'interrumpido', 'cierre', 'parada', 'marcha', 'palet']);
    expect(hitoVecino(h, 20, 1)?.t).toBe(30);
    expect(hitoVecino(h, 20, -1)?.t).toBe(4);
    expect(hitoVecino(h, 31, -1)?.t).toBe(30);
    expect(hitoVecino(h, 31, -1, 1.5)?.t).toBe(20); // reproduciendo: la de recién no cuenta
    expect(hitoVecino(h, 90, 1)).toBeNull();
    expect(hitoVecino(h, 0, -1)).toBeNull();
  });
});

describe('alerta de la torre', () => {
  it('se marca una vez, cuando baja al límite', () => {
    const torre = { aviso: 3, bandejas: [[0, 5], [10, 4], [20, 3], [30, 2], [40, 12], [60, 3]] };
    expect(hitos({ torre } as unknown as Encabezado)).toEqual([{ t: 20, tipo: 'bandejas' }, { t: 60, tipo: 'bandejas' }]);
  });
});

describe('kits del último minuto', () => {
  it('cuenta una ventana de 60 s', () => {
    const k = kitsUltimoMinuto(enc);
    expect([5, 10, 69.9, 70, 75, 200].map(k)).toEqual([0, 1, 2, 1, 2, 0]);
  });
});

describe('histograma', () => {
  it('pone cada peso en su clase, en desvíos, y aparta los interrumpidos', () => {
    const h = histograma(enc)(10);
    expect(h.aceptadas[12]).toBe(1); // en el nominal
    expect(h.rechazadas[19]).toBe(1); // 3,6 σ
    expect(h.rechazadas[0]).toBe(1); // lo que se va del gráfico queda en la punta
    expect(h.interrumpidas).toBe(1);
    expect(histograma(enc)(0.5).aceptadas.every((n) => n === 0)).toBe(true);
  });

  it('una clase empieza justo en cada límite', () => {
    const h = histograma(enc)(0);
    for (const l of [-h.limite, h.limite]) expect(((l - h.desde) / h.ancho) % 1).toBe(0);
  });
});

describe('cajas dañadas', () => {
  // la 0 pesaba bien y la 1 no: a las dos las rechazó la cámara
  const con = { ...enc, pesajes: [[1, 'F1', 25, 0, 0], ...enc.pesajes!.slice(1)], danadas: [[0, 'abierta'], [1, 'aplastada']] } as unknown as Encabezado;
  it('tienen su marca, con lo que les vio la cámara', () => {
    expect(hitos(con).slice(0, 3)).toEqual([{ t: 1, tipo: 'danada', detalle: 'abierta' }, { t: 2, tipo: 'danada', detalle: 'aplastada' }, { t: 3, tipo: 'rechazo' }]);
  });
  it('son rechazadas y no entran en el histograma', () => {
    expect(contadores(con)(10)).toMatchObject({ aceptadas: 0, rechazadas: 3, danadas: 2, interrumpidas: 1 });
    expect(contadores(enc)(10).danadas).toBeUndefined();
    const h = histograma(con)(10);
    expect([h.danadas, h.interrumpidas, h.aceptadas.reduce((a, b) => a + b), h.rechazadas.reduce((a, b) => a + b)]).toEqual([2, 1, 0, 1]);
  });
});

describe('pesajes interrumpidos', () => {
  it('se cuentan aparte de los rechazos', () => {
    const en = contadores(enc);
    expect(en(2.5)).toMatchObject({ aceptadas: 1, rechazadas: 1, interrumpidas: 0 });
    expect(en(5)).toMatchObject({ aceptadas: 1, rechazadas: 2, interrumpidas: 1 });
    expect(contadores({ ...enc, plc: undefined })(5).interrumpidas).toBeUndefined();
  });
});
