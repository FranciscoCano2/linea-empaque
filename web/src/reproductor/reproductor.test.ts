import { existsSync, readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { leerGuion, VERSION, type Encabezado } from './guion';
import { piezasActivas, poseEn } from './interpolacion';
import { Reloj } from './reloj';

type Clave = [t: number, x: number, y: number, z: number, qw: number, qx: number, qy: number, qz: number];

/** Arma un guion v1 en memoria, igual que sim/linea/guion/formato.py. */
function armarGuion(piezas: { aparece: number; desaparece: number; claves: Clave[] }[]): ArrayBuffer {
  const enc: Encabezado = {
    version: VERSION,
    universo: 'prueba',
    mujoco: '3.17.0',
    duracion_s: 10,
    escena: [],
    cintas: [],
    formas: { F1: { tipo: 'caja', medias: [0.03, 0.05, 0.01], color: [1, 1, 1, 1] } },
    max_en_escena: piezas.length,
    piezas: piezas.map((p, id) => ({ id, forma: 'F1', peso_kg: 0.025, aparece_s: p.aparece, desaparece_s: p.desaparece, claves: p.claves.length })),
  };
  let js = new TextEncoder().encode(JSON.stringify(enc));
  const relleno = (4 - (js.length % 4)) % 4;
  js = new Uint8Array([...js, ...new Array(relleno).fill(0x20)]);
  const todas = piezas.flatMap((p) => p.claves);
  const buf = new ArrayBuffer(12 + js.length + 24 * todas.length);
  const dv = new DataView(buf);
  'GUION\0'.split('').forEach((c, i) => dv.setUint8(i, c.charCodeAt(0)));
  dv.setUint16(6, VERSION, true);
  dv.setUint32(8, js.length, true);
  new Uint8Array(buf, 12, js.length).set(js);
  todas.forEach((k, i) => {
    const o = 12 + js.length + 24 * i;
    for (let c = 0; c < 4; c++) dv.setFloat32(o + 4 * c, k[c], true);
    for (let c = 0; c < 4; c++) dv.setInt16(o + 16 + 2 * c, Math.round(k[4 + c] * 32767), true);
  });
  return buf;
}

const s45 = Math.sin(Math.PI / 8);
const c45 = Math.cos(Math.PI / 8);

const guion = leerGuion(
  armarGuion([
    // pieza 0: avanza 1 m en 4 s y gira 90° alrededor de z
    { aparece: 0, desaparece: 4, claves: [[0, 0, 0, 0.81, 1, 0, 0, 0], [4, 1, 0, 0.81, Math.SQRT1_2, 0, 0, Math.SQRT1_2]] },
    // pieza 1: aparece más tarde, quieta
    { aparece: 2, desaparece: 6, claves: [[2, 0.5, 0, 0.81, 1, 0, 0, 0], [6, 0.5, 0, 0.81, 1, 0, 0, 0]] },
  ]),
);

describe('leerGuion', () => {
  it('decodifica encabezado y claves', () => {
    expect(guion.encabezado.universo).toBe('prueba');
    expect(guion.t.length).toBe(4);
    expect(guion.piezas.map((p) => p.primera)).toEqual([0, 2]);
    expect(guion.pos[3]).toBeCloseTo(1, 6);
    // giro guardado como w, x, y, z y leído como x, y, z, w
    expect(guion.quat[4 + 3]).toBeCloseTo(Math.SQRT1_2, 4);
    expect(guion.quat[4 + 2]).toBeCloseTo(Math.SQRT1_2, 4);
    expect(guion.vidaMaxima).toBe(4);
  });

  it('rechaza lo que no es un guion o está cortado', () => {
    expect(() => leerGuion(new ArrayBuffer(16))).toThrow('no es un guion');
    const buf = armarGuion([{ aparece: 0, desaparece: 1, claves: [[0, 0, 0, 0, 1, 0, 0, 0]] }]);
    expect(() => leerGuion(buf.slice(0, buf.byteLength - 4))).toThrow();
  });
});

describe('interpolación', () => {
  const pos = new Float32Array(3);
  const quat = new Float32Array(4);

  it('es lineal en posición y slerp en giro', () => {
    poseEn(guion, guion.piezas[0], 2, pos, quat);
    expect(pos[0]).toBeCloseTo(0.5, 6);
    expect(pos[2]).toBeCloseTo(0.81, 6);
    // a mitad de camino: 45° alrededor de z
    expect(quat[2]).toBeCloseTo(s45, 4);
    expect(quat[3]).toBeCloseTo(c45, 4);
  });

  it('se queda en la primera o la última clave fuera de rango', () => {
    poseEn(guion, guion.piezas[0], -1, pos, quat);
    expect(pos[0]).toBeCloseTo(0, 6);
    poseEn(guion, guion.piezas[0], 9, pos, quat);
    expect(pos[0]).toBeCloseTo(1, 6);
  });

  it('elige las piezas vivas en cada instante', () => {
    const ids = (t: number) => [...piezasActivas(guion, t)].map((p) => p.id);
    expect(ids(1)).toEqual([0]);
    expect(ids(3)).toEqual([0, 1]);
    expect(ids(4)).toEqual([1]); // desaparece_s es abierto
    expect(ids(7)).toEqual([]);
  });

  it('las que siguen en escena al terminar se ven con la barra al final', () => {
    const g = leerGuion(armarGuion([{ aparece: 1, desaparece: 10, claves: [[1, 0, 0, 0, 1, 0, 0, 0], [10, 1, 0, 0, 1, 0, 0, 0]] }]));
    expect([...piezasActivas(g, 10)].length).toBe(1);
  });
});

describe('Reloj', () => {
  it('a ×1 un segundo de reloj es un segundo simulado', () => {
    const r = new Reloj(60);
    for (let i = 0; i < 60; i++) r.avanzar(1 / 60);
    expect(r.t).toBeCloseTo(1, 9);
  });

  it('respeta la velocidad, la pausa y el salto', () => {
    const r = new Reloj(60);
    r.velocidad = 4;
    r.avanzar(0.05);
    expect(r.t).toBeCloseTo(0.2, 9);
    r.reproduciendo = false;
    r.avanzar(0.05);
    expect(r.t).toBeCloseTo(0.2, 9);
    r.saltar(100);
    expect(r.t).toBe(60);
  });
});

// el guion real, si se corrió el precálculo: comprueba que Python y TypeScript leen lo mismo
const real = new URL('../../../salidas/guiones/f0-prueba.guion', import.meta.url);
describe.runIf(existsSync(real))('guion real de f0-prueba', () => {
  it('se lee entero y cada pieza tiene claves ordenadas en el tiempo', () => {
    const b = readFileSync(real);
    const g = leerGuion(b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength));
    expect(g.piezas.length).toBeGreaterThan(100);
    for (const p of g.piezas) {
      for (let k = p.primera + 1; k < p.primera + p.claves; k++) expect(g.t[k]).toBeGreaterThan(g.t[k - 1]);
      expect(g.t[p.primera]).toBeCloseTo(p.aparece_s, 4);
    }
    // hasta 25 cajas a la vez en escena
    let max = 0;
    for (let t = 0; t < g.encabezado.duracion_s; t += 0.5) max = Math.max(max, [...piezasActivas(g, t)].length);
    expect(max).toBeLessThanOrEqual(g.encabezado.max_en_escena);
    expect(max).toBeGreaterThanOrEqual(20);
  });
});
