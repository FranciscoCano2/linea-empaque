// El SCARA y el paletizador contra Python: la FK, la carrera de las ventosas y la lectura de
// guiones con y sin ventosas. Los datos los escribe sim/tests/test_f4.py, que también comprueba
// que estén al día.

import { describe, expect, it } from 'vitest';
import { carreraVentosa, deHerramientaAMundo, ejesEn, PIEZAS_ROBOT, posesRobot } from './brazos';
import datos from './datos/brazos.json';
import { abrirGuion, type RobotGuion, type VentosasGuion } from './guion';

const abrir = (b64: string) => abrirGuion(Uint8Array.from(atob(b64), (c) => c.charCodeAt(0)).buffer);

describe('FK del SCARA y del paletizador', () => {
  it('da las mismas poses que brazos.py en todas las piezas', () => {
    const out = new Float64Array(7 * 8);
    for (const { tipo, medidas, q, poses } of datos.casos) {
      posesRobot({ tipo, medidas } as unknown as RobotGuion, q, out);
      const orden = PIEZAS_ROBOT[tipo as RobotGuion['tipo']];
      expect([...orden].sort()).toEqual(Object.keys(poses).sort());
      orden.forEach((pieza, k) => {
        const [x, y, z, qw, qx, qy, qz] = (poses as unknown as Record<string, number[]>)[pieza];
        [x, y, z].forEach((v, c) => expect(Math.abs(out[7 * k + c] - v)).toBeLessThan(1e-12));
        // un cuaternión y su opuesto son la misma orientación
        const s = Math.sign(out[7 * k + 6] * qw + out[7 * k + 3] * qx + out[7 * k + 4] * qy + out[7 * k + 5] * qz);
        [qx, qy, qz, qw].forEach((v, c) => expect(Math.abs(s * out[7 * k + 3 + c] - v)).toBeLessThan(1e-12));
      });
    }
  });
});

describe('ventosas del SCARA', () => {
  it('bajan igual que los cilindros de Python', () => {
    const v = datos.ventosas as unknown as VentosasGuion;
    expect(Math.max(...datos.carreras.map(([, x]) => x))).toBeCloseTo(0.025, 6);
    for (const [t, x] of datos.carreras) expect(Math.abs(carreraVentosa(v, 0, t) - x)).toBeLessThan(1e-12);
  });
});

describe('guiones con el SCARA', () => {
  it('leen las ventosas y ubican la caja que lleva', async () => {
    const g = await abrir(datos.guion_b64);
    expect(g.encabezado.robots![0].ventosas!.cilindros).toHaveLength(1);
    const q = [0, 0, 0, 0];
    ejesEn(g, 0, datos.caja.t, q);
    q.forEach((v, k) => expect(v).toBeCloseTo(datos.caja.q[k], 5));
    const pos = [0.01, 0.02, -0.03], quat = [0, 0, 0, 1];
    deHerramientaAMundo(g, 0, datos.caja.t, pos, quat);
    const [c, s] = [Math.cos(datos.caja.giro), Math.sin(datos.caja.giro)];
    const [x, y, z] = datos.caja.pos;
    [x + c * 0.01 - s * 0.02, y + s * 0.01 + c * 0.02, z - 0.03].forEach((v, k) => expect(pos[k]).toBeCloseTo(v, 5));
    expect(quat[2]).toBeCloseTo(Math.sin(datos.caja.giro / 2), 5);
  });

  it('los de F3, sin la sección, se siguen leyendo', async () => {
    const g = await abrir(datos.guion_f3_b64);
    expect(g.encabezado.robots![0].ventosas).toBeUndefined();
    expect(g.robots[0].t).toHaveLength(4);
  });
});
