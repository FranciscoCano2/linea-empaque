// Lectura del guion, versiones 1 (F0) y 2 (desde F1). El formato está descripto en
// sim/linea/guion/formato.py; v2 suma datos al encabezado y deja igual el bloque de claves.
//
//   bytes 0-7    "GUION\0" + versión (u16)
//   bytes 8-11   largo L del encabezado JSON (u32)
//   12 .. 12+L   encabezado JSON
//   después      claves de 24 bytes: t (f32) · x, y, z (f32) · qw, qx, qy, qz (i16 / 32767)
//
// Las claves se pasan a arreglos separados (t, posiciones, giros) para interpolar rápido.

export interface GeomFijo {
  nombre: string;
  tipo: 'plano' | 'caja' | 'cilindro';
  medias: [number, number, number]; // cilindro: radio, medio largo, 0 (eje z local)
  pos: [number, number, number];
  quat: [number, number, number, number]; // w, x, y, z
  color: [number, number, number, number];
}

export interface Indexado {
  paso_m: number;
  velocidad_m_s: number; // la que alcanza de verdad (pico del trapecio o del triángulo)
  aceleracion_m_s2: number;
  inicios_s: number[];
}

export interface CintaGuion {
  geom: string;
  velocidad_m_s: number; // continua; 0 si es indexada
  direccion: [number, number, number];
  indexado?: Indexado;
}

export interface Forma {
  tipo: 'caja' | 'caja_abierta';
  medias: [number, number, number];
  pared?: number; // caja_abierta: espesor de fondo y paredes
  color: [number, number, number, number];
}

export interface Mecanismo {
  nombre: string;
  tipo: 'caja';
  medias: [number, number, number];
  pos: [number, number, number]; // en reposo
  quat: [number, number, number, number]; // w, x, y, z
  color: [number, number, number, number];
  eje: [number, number, number]; // hacia dónde sale, en el mundo
  perfil: PerfilIdaYVuelta | PerfilDosPosiciones;
  disparos_s?: number[]; // ida_y_vuelta: cuándo arranca cada salida
  movimientos?: [number, number][]; // dos_posiciones: [t, destino (0 o 1)] de cada movimiento
}

/** Sale con smoothstep, espera afuera y vuelve igual (el empujador). */
export interface PerfilIdaYVuelta {
  tipo: 'ida_y_vuelta';
  carrera_m: number;
  t_salida_s: number;
  t_espera_s: number;
}

/** Dos posiciones, 0 y carrera, con smoothstep en t_mov_s entre una y otra (la compuerta). */
export interface PerfilDosPosiciones {
  tipo: 'dos_posiciones';
  carrera_m: number;
  t_mov_s: number;
  inicial: number; // 0 o 1
}

/** [t, formato, peso en g, aceptada (1/0), id de la caja] */
export type Pesaje = [number, string, number, number, number];

export interface PiezaGuion {
  id: number;
  forma: string;
  peso_kg: number;
  defecto?: string;
  destino?: string;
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
  // desde v2
  mecanismos?: Mecanismo[];
  flancos?: Record<string, number[]>;
  pesajes?: Pesaje[];
  metricas?: Record<string, number>;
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
export const VERSION_LINEA = 2;
const CLAVE = 24;

export function leerGuion(buf: ArrayBuffer): Guion {
  const dv = new DataView(buf);
  const firma = String.fromCharCode(...new Uint8Array(buf, 0, 6));
  if (firma !== FIRMA) throw new Error('no es un guion');
  const version = dv.getUint16(6, true);
  if (version !== VERSION && version !== VERSION_LINEA) throw new Error(`versión de guion ${version} no soportada`);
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
