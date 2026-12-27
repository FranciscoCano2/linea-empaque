import { describe, expect, it } from 'vitest';
import { armarGif, lzw } from './gif';
import { armarMp4 } from './mp4';

/** Descompresor LZW de GIF, para comprobar la ida y vuelta. */
function deslzw(bytes: number[]): number[] {
  let pos = 0, largo = 9;
  const leer = () => {
    let v = 0;
    for (let i = 0; i < largo; i++, pos++) v |= ((bytes[pos >> 3] >> (pos & 7)) & 1) << i;
    return v;
  };
  let tabla: number[][] = [];
  let previo: number[] | undefined;
  const salida: number[] = [];
  for (;;) {
    const c = leer();
    if (c === 257) return salida;
    if (c === 256) {
      tabla = Array.from({ length: 258 }, (_, i) => [i]);
      largo = 9;
      previo = undefined;
      continue;
    }
    const s: number[] = tabla[c] ?? [...previo!, previo![0]];
    if (previo && tabla.length < 4096) tabla.push([...previo, s[0]]);
    if (tabla.length === 1 << largo && largo < 12) largo++;
    for (const v of s) salida.push(v);
    previo = s;
  }
}

describe('GIF', () => {
  it('la compresión se deshace igual, también cuando se llena la tabla', () => {
    let x = 7;
    const ruido = Uint8Array.from({ length: 60000 }, (_, i) => (i % 5000 < 1000 ? 3 : (x = (x * 1103515245 + 12345) & 0x7fffffff) >> 16) & 255);
    expect(deslzw(lzw(ruido))).toEqual([...ruido]);
    expect(deslzw(lzw(Uint8Array.of(9)))).toEqual([9]);
  });

  it('guarda de cada cuadro solo el recuadro que cambió', () => {
    const cuadro = (x: number) => {
      const c = new Uint8ClampedArray(4 * 40 * 20).fill(200);
      c.set([250, 10, 10, 255], 4 * (5 * 40 + x));
      return c;
    };
    const gif = armarGif([cuadro(3), cuadro(6), cuadro(6)], 40, 20, 7);
    const recuadros: number[][] = [];
    for (let i = 13 + 768 + 19; gif[i] !== 0x3b; ) {
      i += 8; // el control del cuadro
      const d = new DataView(gif.buffer, i + 1, 8);
      recuadros.push([0, 2, 4, 6].map((k) => d.getUint16(k, true)));
      i += 11;
      while (gif[i]) i += gif[i] + 1;
      i++;
    }
    expect(recuadros).toEqual([[0, 0, 40, 20], [3, 5, 4, 1], [0, 0, 1, 1]]);
  });
});

describe('MP4', () => {
  it('el índice apunta al primer cuadro', () => {
    const cuadros = [Uint8Array.of(1, 2, 3), Uint8Array.of(4, 5)].map((datos, k) => ({ datos, clave: k === 0 }));
    const mp4 = armarMp4(cuadros, Uint8Array.of(1, 100, 0, 31), 1280, 720, 30);
    const texto = String.fromCharCode(...mp4);
    const v = new DataView(mp4.buffer);
    const cajas: string[] = [];
    for (let i = 0; i < mp4.length; i += v.getUint32(i)) cajas.push(texto.slice(i + 4, i + 8));
    expect(cajas).toEqual(['ftyp', 'moov', 'mdat']);
    const inicio = v.getUint32(texto.indexOf('stco') + 12);
    expect([...mp4.subarray(inicio)]).toEqual([1, 2, 3, 4, 5]);
  });
});
