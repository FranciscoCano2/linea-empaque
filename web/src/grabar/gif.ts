// GIF animado: una paleta para todos los cuadros y, en cada uno, solo lo que cambió respecto del
// anterior. Los cuadros son RGBA, como los da getImageData.

const TRANSPARENTE = 255; // el último color queda para «igual que en el cuadro anterior»
const clave = (r: number, g: number, b: number) => ((r >> 3) << 10) | ((g >> 3) << 5) | (b >> 3);

/** Hasta 255 colores por corte de mediana, sobre los colores reducidos a 15 bits. */
export function paletaDe(cuadros: Uint8ClampedArray[]): { colores: number[][]; indice: Uint8Array } {
  const cuenta = new Float64Array(1 << 15);
  const suma = new Float64Array(3 << 15);
  for (const c of cuadros) {
    for (let i = 0; i < c.length; i += 4) {
      const k = clave(c[i], c[i + 1], c[i + 2]);
      cuenta[k]++;
      for (let j = 0; j < 3; j++) suma[3 * k + j] += c[i + j];
    }
  }
  const usados = [...cuenta.keys()].filter((k) => cuenta[k] > 0);
  const canal = (k: number, j: number) => (k >> (10 - 5 * j)) & 31;
  // el peso con raíz: si no, el piso se lleva casi toda la paleta y las cajas pierden el color
  const peso = (k: number) => Math.sqrt(cuenta[k]);
  const medir = (ks: number[]) => {
    let mejor = { ks, eje: 0, valor: -1 };
    for (let j = 0; j < 3; j++) {
      let p = 0, s = 0, s2 = 0;
      for (const k of ks) {
        const w = peso(k), v = canal(k, j);
        p += w; s += w * v; s2 += w * v * v;
      }
      const varianza = s2 - (s * s) / p;
      if (varianza > mejor.valor) mejor = { ks, eje: j, valor: varianza };
    }
    return mejor;
  };
  const grupos = [medir(usados)];
  while (grupos.length < TRANSPARENTE) {
    const cual = grupos.reduce((m, g, i) => (g.valor > grupos[m].valor ? i : m), 0);
    const { ks, eje, valor } = grupos[cual];
    if (valor < 1e-6 || ks.length < 2) break;
    const orden = [...ks].sort((a, b) => canal(a, eje) - canal(b, eje));
    const total = orden.reduce((s, k) => s + peso(k), 0);
    let corte = 0;
    for (let s = 0; corte < orden.length - 1 && s < total / 2; corte++) s += peso(orden[corte]);
    corte = Math.max(1, corte);
    grupos.splice(cual, 1, medir(orden.slice(0, corte)), medir(orden.slice(corte)));
  }
  const indice = new Uint8Array(1 << 15);
  const colores = grupos.map(({ ks }, g) => {
    let n = 0;
    const s = [0, 0, 0];
    for (const k of ks) {
      indice[k] = g;
      n += cuenta[k];
      for (let j = 0; j < 3; j++) s[j] += suma[3 * k + j];
    }
    return s.map((v) => Math.round(v / n));
  });
  return { colores, indice };
}

/** Compresión LZW con códigos de largo variable, como la pide el formato (paleta de 256). */
export function lzw(datos: Uint8Array): number[] {
  const LIMPIAR = 256, FIN = 257;
  const salida: number[] = [];
  let acumulado = 0, bits = 0, largo = 9, siguiente = 258;
  let tabla = new Map<number, number>();
  const emitir = (codigo: number) => {
    acumulado |= codigo << bits;
    bits += largo;
    while (bits >= 8) {
      salida.push(acumulado & 255);
      acumulado >>>= 8;
      bits -= 8;
    }
  };
  emitir(LIMPIAR);
  let previo = datos[0];
  for (let i = 1; i < datos.length; i++) {
    const k = (previo << 8) | datos[i];
    const c = tabla.get(k);
    if (c !== undefined) {
      previo = c;
      continue;
    }
    emitir(previo);
    if (siguiente === 4096) {
      emitir(LIMPIAR);
      tabla = new Map();
      siguiente = 258;
      largo = 9;
    } else {
      if (siguiente === 1 << largo) largo++;
      tabla.set(k, siguiente++);
    }
    previo = datos[i];
  }
  emitir(previo);
  emitir(FIN);
  if (bits) salida.push(acumulado & 255);
  return salida;
}

const corto = (n: number) => [n & 255, (n >> 8) & 255];

/** `espera_cs`: centésimas de segundo por cuadro. Se repite para siempre. */
export function armarGif(cuadros: Uint8ClampedArray[], ancho: number, alto: number, espera_cs: number): Uint8Array {
  const { colores, indice } = paletaDe(cuadros);
  const partes: ArrayLike<number>[] = [];
  const tabla = new Uint8Array(768);
  colores.forEach((c, i) => tabla.set(c, 3 * i));
  partes.push([...'GIF89a'].map((c) => c.charCodeAt(0)), [...corto(ancho), ...corto(alto), 0xf7, 0, 0], tabla);
  partes.push([0x21, 0xff, 11, ...[...'NETSCAPE2.0'].map((c) => c.charCodeAt(0)), 3, 1, 0, 0, 0]);
  const previo = new Uint8Array(ancho * alto).fill(TRANSPARENTE);
  for (const c of cuadros) {
    const pixeles = new Uint8Array(ancho * alto);
    let x0 = ancho, x1 = 0, y0 = alto, y1 = 0;
    for (let p = 0; p < pixeles.length; p++) {
      const k = indice[clave(c[4 * p], c[4 * p + 1], c[4 * p + 2])];
      if (k === previo[p]) {
        pixeles[p] = TRANSPARENTE;
        continue;
      }
      pixeles[p] = previo[p] = k;
      const x = p % ancho, y = (p / ancho) | 0;
      x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y);
    }
    if (x1 < x0) x0 = x1 = y0 = y1 = 0; // nada cambió: un punto transparente mantiene la espera
    const w = x1 - x0 + 1, h = y1 - y0 + 1;
    const recorte = new Uint8Array(w * h);
    for (let y = 0; y < h; y++) recorte.set(pixeles.subarray((y0 + y) * ancho + x0, (y0 + y) * ancho + x0 + w), y * w);
    partes.push([0x21, 0xf9, 4, 0x05, ...corto(espera_cs), TRANSPARENTE, 0], [0x2c, ...corto(x0), ...corto(y0), ...corto(w), ...corto(h), 0, 8]);
    const comprimido = lzw(recorte);
    for (let i = 0; i < comprimido.length; i += 255) {
      const b = comprimido.slice(i, i + 255);
      partes.push([b.length], b);
    }
    partes.push([0]);
  }
  partes.push([0x3b]);
  const r = new Uint8Array(partes.reduce((s, p) => s + p.length, 0));
  let i = 0;
  for (const p of partes) {
    r.set(p, i);
    i += p.length;
  }
  return r;
}
