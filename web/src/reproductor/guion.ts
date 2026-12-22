// Lectura del guion, versiones 1 (F0), 2 (F1), 3 (con el delta) y 4 (línea completa). El formato está descripto en
// sim/linea/guion/formato.py; v2 suma datos al encabezado; v3, el
// delta y sus claves, y v4, el SCARA y el paletizador.
//
//   bytes 0-7    "GUION\0" + versión (u16)
//   bytes 8-11   largo L del encabezado JSON (u32)
//   12 .. 12+L   encabezado JSON
//   después      claves de 24 bytes: t (f32) · x, y, z (f32) · qw, qx, qy, qz (i16 / 32767)
//   al final     v3: claves del delta de 20 bytes: paso (u32) · θ0, θ1, θ2, giro (f32)
//                v4: y las de cada robot, iguales: paso (u32) · sus cuatro ejes (f32)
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

/** Motor que arranca y para con rampa (las zonas de C1 y el retorno). */
export interface Arranques {
  rampa_m_s2: number;
  inicial: number; // 1 si empieza en marcha, a velocidad constante
  movimientos: [number, number][]; // [t, 1 arranca o 0 para]
}

export interface CintaGuion {
  geom: string;
  velocidad_m_s: number; // continua, o de marcha si tiene arranques; 0 si es indexada
  arranques?: Arranques;
  direccion: [number, number, number];
  indexado?: Indexado;
}

/** Los soportes (bandejas, cajas de envío, planchas y palets) numeran desde acá, aparte de las cajas. */
export const ID_SOPORTES = 1_000_000;

export interface Forma {
  tipo: 'caja' | 'caja_abierta' | 'caja_cerrada';
  medias: [number, number, number];
  pared?: number; // caja_abierta: espesor de fondo y paredes
  color: [number, number, number, number];
}

/** Varias cajas de colores que se mueven juntas (un palet, la bandeja del cargador). */
export interface FormaCompuesta {
  tipo: 'compuesta';
  partes: { medias: [number, number, number]; pos: [number, number, number]; color: [number, number, number, number] }[];
}

export interface Mecanismo {
  nombre: string;
  tipo: 'caja' | 'cilindro';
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

/** Geom de una pieza móvil del delta, en el marco de la pieza. */
export interface GeomDelta {
  nombre: string;
  tipo: 'caja' | 'cilindro' | 'capsula';
  medias: [number, number, number]; // cilindro y cápsula: radio, medio largo, 0 (eje z local)
  pos: [number, number, number];
  quat: [number, number, number, number]; // w, x, y, z
  color: [number, number, number, number];
}

/** [t, tipo, id de la caja, dónde] */
export type EventoDelta = [number, 'toma' | 'suelta', number, 'c1' | 'pulmon' | 'bandeja'];

export interface DeltaGuion {
  claves: number;
  paso_s: number;
  base: [number, number, number];
  giro_base: number;
  radio_base: number;
  radio_plataforma: number;
  brazo: number;
  antebrazo: number;
  separacion: number;
  largo_ventosa: number;
  piezas: Record<'brazo' | 'barra' | 'plataforma', GeomDelta[]>;
  eventos: EventoDelta[];
}

/** SCARA o paletizador. `medidas`: las de cinematica/brazos.py. */
export interface RobotGuion {
  nombre: string;
  tipo: 'scara' | 'paletizador';
  medidas: { base: [number, number, number]; l1: number; l2: number; z_brazos?: number; muneca?: number };
  paso_s: number;
  claves: number;
  piezas: Record<string, GeomDelta[]>;
  estados: [number, string][]; // [t, estado al que pasa el PLC]
}

/** Hitos del final de la línea. */
export interface FinalGuion {
  kits_por_caja: number;
  encajonados_s: number[];
  cierres_s: number[];
  paletizadas: [number, number][]; // [t, cuántas van en el palet]
  palets_s: number[];
}

export const MUNDO = 0;
export const VENTOSA = 1;
export const ROBOTS = 2; // marco del primer robot de `robots`; los demás siguen

export interface PiezaGuion {
  // solo las que tomó un robot: [marco, comienzo en s, claves]; con marco VENTOSA la pose es
  // relativa a la plataforma del delta, y desde ROBOTS, a la herramienta de ese robot
  tramos?: [number, number, number][];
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
  formas: Record<string, Forma | FormaCompuesta>;
  max_en_escena: number;
  piezas: PiezaGuion[];
  // desde v2
  mecanismos?: Mecanismo[];
  flancos?: Record<string, number[]>;
  pesajes?: Pesaje[];
  metricas?: Record<string, number>;
  // desde v3, si la línea tiene el delta
  delta?: DeltaGuion;
  kits?: [number, number, number[]][]; // [t, bandeja, cajas]
  // desde v4
  robots?: RobotGuion[];
  final?: FinalGuion;
}

export interface Pieza extends PiezaGuion {
  primera: number; // índice de su primera clave
}

/** Claves de un robot: s, y 4 ejes por clave. */
export interface Ejes {
  t: Float64Array;
  q: Float32Array;
}

export interface Guion {
  encabezado: Encabezado;
  piezas: Pieza[]; // ordenadas por aparece_s
  t: Float32Array; // una por clave
  pos: Float32Array; // 3 por clave
  quat: Float32Array; // 4 por clave, en orden x, y, z, w (el de three.js)
  bytes: number;
  delta?: Ejes; // tres brazos y giro
  robots: Ejes[]; // en el orden de encabezado.robots
  vidaMaxima: number; // s, la vida más larga de una pieza: acota la búsqueda de activas
}

const FIRMA = 'GUION\0';
export const VERSION = 1;
export const VERSION_LINEA = 4;
const CLAVE = 24;
const CLAVE_DELTA = 20;

export function leerGuion(buf: ArrayBuffer): Guion {
  const dv = new DataView(buf);
  const firma = String.fromCharCode(...new Uint8Array(buf, 0, 6));
  if (firma !== FIRMA) throw new Error('no es un guion');
  const version = dv.getUint16(6, true);
  if (version < VERSION || version > VERSION_LINEA) throw new Error(`versión de guion ${version} no soportada`);
  const largo = dv.getUint32(8, true);
  const encabezado = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 12, largo))) as Encabezado;

  const inicio = 12 + largo;
  const nd = encabezado.delta?.claves ?? 0;
  const nr = (encabezado.robots ?? []).reduce((s, r) => s + r.claves, 0);
  const n = (buf.byteLength - inicio - (nd + nr) * CLAVE_DELTA) / CLAVE;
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

  let o = inicio + n * CLAVE;
  const leerEjes = (claves: number, paso: number): Ejes => {
    const e: Ejes = { t: new Float64Array(claves), q: new Float32Array(4 * claves) };
    for (let k = 0; k < claves; k++, o += CLAVE_DELTA) {
      e.t[k] = dv.getUint32(o, true) * paso;
      for (let c = 0; c < 4; c++) e.q[4 * k + c] = dv.getFloat32(o + 4 + 4 * c, true);
    }
    return e;
  };
  const delta = nd > 0 ? leerEjes(nd, encabezado.delta!.paso_s) : undefined;
  const robots = (encabezado.robots ?? []).map((r) => leerEjes(r.claves, r.paso_s));

  let primera = 0;
  const piezas: Pieza[] = encabezado.piezas.map((p) => {
    if (p.tramos && p.tramos.reduce((s, x) => s + x[2], 0) !== p.claves) throw new Error(`pieza ${p.id}: los tramos no cierran`);
    if (p.tramos?.some(([m]) => (m === VENTOSA && !delta) || m >= ROBOTS + robots.length)) throw new Error(`pieza ${p.id}: va pegada a un robot que el guion no trae`);
    const pieza = { ...p, primera };
    primera += p.claves;
    return pieza;
  });
  piezas.sort((a, b) => a.aparece_s - b.aparece_s || a.id - b.id);
  const vidaMaxima = piezas.reduce((m, p) => Math.max(m, p.desaparece_s - p.aparece_s), 0);
  return { encabezado, piezas, t, pos, quat, delta, robots, bytes: buf.byteLength, vidaMaxima };
}
