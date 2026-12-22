// El reproductor contra Python: la FK del delta y la lectura del guion v5. Los datos los escribe
// sim/tests/test_f2.py, que también comprueba que estén al día.

import { describe, expect, it } from 'vitest';
import datos from './datos/delta.json';
import { angulosEn, posesDelta } from './delta';
import { abrirGuion, type DeltaGuion } from './guion';

const buffer = Uint8Array.from(atob(datos.guion_b64), (c) => c.charCodeAt(0)).buffer;

describe('FK del delta', () => {
  it('da las mismas poses que delta.py', () => {
    const out = new Float64Array(70);
    for (const { q, poses } of datos.casos) {
      posesDelta(datos.medidas as unknown as DeltaGuion, q, out);
      poses.flat().forEach((v, i) => expect(Math.abs(out[i] - v)).toBeLessThan(1e-12));
    }
  });
});

describe('guion v5', () => {
  it('se descomprime y da las mismas claves que Python', async () => {
    const g = await abrirGuion(buffer.slice(0));
    expect(g.bytes).toBe(buffer.byteLength);
    datos.claves.forEach(([t, x, y, z, qw, qx, qy, qz], k) => {
      expect(g.t[k]).toBe(t);
      expect([...g.pos.subarray(3 * k, 3 * k + 3)]).toEqual([x, y, z]);
      const n = Math.hypot(qw, qx, qy, qz);
      [qx, qy, qz, qw].forEach((v, c) => expect(g.quat[4 * k + c]).toBeCloseTo(v / n, 6));
    });
    datos.ejes.forEach(([paso, ...q], k) => {
      expect(g.delta!.t[k]).toBeCloseTo(paso * 0.001, 9);
      expect([...g.delta!.q.subarray(4 * k, 4 * k + 4)]).toEqual(q);
    });
    const q = [0, 0, 0, 0];
    angulosEn(g, 0.0035, q); // entre las dos primeras claves (0 y 7 ms)
    expect(q[0]).toBeCloseTo((datos.ejes[0][1] + datos.ejes[1][1]) / 2, 9);
  });

  it('un archivo cortado no se lee', async () => {
    await expect(abrirGuion(buffer.slice(0, buffer.byteLength - 8))).rejects.toThrow();
  });
});
