// Lectura del guion, versión 1. El formato está descripto en sim/linea/guion/formato.py.
//
//   bytes 0-7    "GUION\0" + versión (u16)
//   bytes 8-11   largo L del encabezado JSON (u32)
//   12 .. 12+L   encabezado JSON
//   después      claves de 24 bytes: t (f32) · x, y, z (f32) · qw, qx, qy, qz (i16 / 32767)
//
// Las claves se pasan a arreglos separados (t, posiciones, giros) para interpolar rápido.

export interface GeomFijo {
  nombre: string;
  tipo: 'plano' | 'caja';
  medias: [number, number, number];
  pos: [number, number, number];
  quat: [number, number, number, number]; // w, x, y, z
  color: [number, number, number, number];
}

export interface CintaGuion {
  geom: string;
  velocidad_m_s: number;
  direccion: [number, number, number];
}

export interface Forma {
  tipo: 'caja';
  medias: [number, number, number];
  color: [number, number, number, number];
}

export interface PiezaGuion {
  id: number;
  forma: string;
  peso_kg: number;
  aparece_s: number;
  desaparece_s: number;
  claves: number;
}

export interface Encabezado {
  version: number;
  universo: string;
  mujoco: string;
  duracion_s: number;
  escena: GeomFijo[];
  cintas: CintaGuion[];
  formas: Record<string, Forma>;
  max_en_escena: number;
  piezas: PiezaGuion[];
}

export interface Pieza extends PiezaGuion {
  primera: number; // índice de su primera clave
}

export interface Guion {
  encabezado: Encabezado;
  piezas: Pieza[]; // ordenadas por aparece_s
  t: Float32Array; // una por clave
  pos: Float32Array; // 3 por clave
  quat: Float32Array; // 4 por clave, en orden x, y, z, w (el de three.js)
  bytes: number;
  vidaMaxima: number; // s, la vida más larga de una pieza: acota la búsqueda de activas
}

const FIRMA = 'GUION\0';
export const VERSION = 1;
const CLAVE = 24;

export function leerGuion(buf: ArrayBuffer): Guion {
  const dv = new DataView(buf);
  const firma = String.fromCharCode(...new Uint8Array(buf, 0, 6));
  if (firma !== FIRMA) throw new Error('no es un guion');
  const version = dv.getUint16(6, true);
  if (version !== VERSION) throw new Error(`versión de guion ${version} no soportada`);
  const largo = dv.getUint32(8, true);
  const encabezado = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 12, largo))) as Encabezado;

  const inicio = 12 + largo;
  const n = (buf.byteLength - inicio) / CLAVE;
  if (!Number.isInteger(n)) throw new Error('el bloque de claves está cortado');
  const total = encabezado.piezas.reduce((s, p) => s + p.claves, 0);
  if (total !== n) throw new Error(`el encabezado dice ${total} claves y hay ${n}`);

  const t = new Float32Array(n);
  const pos = new Float32Array(3 * n);
  const quat = new Float32Array(4 * n);
  for (let k = 0, o = inicio; k < n; k++, o += CLAVE) {
    t[k] = dv.getFloat32(o, true);
    pos[3 * k] = dv.getFloat32(o + 4, true);
    pos[3 * k + 1] = dv.getFloat32(o + 8, true);
    pos[3 * k + 2] = dv.getFloat32(o + 12, true);
    const w = dv.getInt16(o + 16, true) / 32767;
    const x = dv.getInt16(o + 18, true) / 32767;
    const y = dv.getInt16(o + 20, true) / 32767;
    const z = dv.getInt16(o + 22, true) / 32767;
    const norma = Math.hypot(w, x, y, z) || 1;
    quat[4 * k] = x / norma;
    quat[4 * k + 1] = y / norma;
    quat[4 * k + 2] = z / norma;
    quat[4 * k + 3] = w / norma;
  }

  let primera = 0;
  const piezas: Pieza[] = encabezado.piezas.map((p) => {
    const pieza = { ...p, primera };
    primera += p.claves;
    return pieza;
  });
  piezas.sort((a, b) => a.aparece_s - b.aparece_s || a.id - b.id);
  const vidaMaxima = piezas.reduce((m, p) => Math.max(m, p.desaparece_s - p.aparece_s), 0);
  return { encabezado, piezas, t, pos, quat, bytes: buf.byteLength, vidaMaxima };
}
