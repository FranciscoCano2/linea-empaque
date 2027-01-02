// Lectura del guion, versiones 1 (F0) y 5 (las líneas). El formato está descripto en sim/linea/guion/formato.py.
//
//   bytes 0-7    "GUION\0" + versión (u16)
//   bytes 8-11   largo L del encabezado JSON (u32)
//   v1           encabezado JSON y claves de 24 bytes: t (f32) · x, y, z (f32) · qw, qx, qy, qz (i16 / 32767)
//   v5           todo lo que sigue, comprimido con zlib: el encabezado y las claves por columnas (las de las
//                piezas y las de los ejes de cada robot), en diferencias enteras y por planos de bytes
//
// Las claves quedan en arreglos separados (t, posiciones, giros) para interpolar rápido.

import type { Estado } from './plc';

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
  tramos?: [number, number, number][]; // [t, m/s al empezar, m/s²], hasta el que sigue (las cintas de bandejas)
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

/** Modo pack: `fila` cajas a lo largo y `filas` a lo ancho, envueltas en film. */
export interface FormaPack {
  tipo: 'pack';
  medias: [number, number, number];
  color: [number, number, number, number];
  fila: number;
  filas: number;
}

/** Un pack que salió del túnel. Con el film roto, sus cajas siguen sueltas y ninguna pieza lleva su id. */
export interface PackGuion {
  t: number;
  id: number;
  formato: string;
  cajas: [number, number][]; // [id, lugar]
  film: boolean; // entero
  revision?: [number, string]; // [t, por qué se rechaza; vacío si está bien]
}

/** Varias cajas de colores que se mueven juntas (un palet, la bandeja del cargador). */
export interface FormaCompuesta {
  tipo: 'compuesta';
  partes: { medias: [number, number, number]; pos: [number, number, number]; quat?: [number, number, number, number]; color: [number, number, number, number] }[]; // quat: w, x, y, z
}

/** Un cuerpo convexo dado por sus vértices (una caja con una esquina aplastada). */
export interface FormaConvexa {
  tipo: 'convexa';
  vertices: [number, number, number][];
  color: [number, number, number, number];
}

export interface Mecanismo {
  nombre: string;
  tipo: 'caja' | 'cilindro';
  medias: [number, number, number];
  pos: [number, number, number]; // en reposo
  quat: [number, number, number, number]; // w, x, y, z
  color: [number, number, number, number];
  eje: [number, number, number]; // hacia dónde sale, en el mundo; o alrededor de qué gira
  pivote?: [number, number, number]; // si está, gira alrededor del eje que pasa por acá
  perfil: PerfilIdaYVuelta | PerfilDosPosiciones | PerfilPosiciones;
  disparos_s?: number[]; // ida_y_vuelta: cuándo arranca cada salida
  // dos_posiciones: [t, destino (0 o 1)] de cada movimiento; posiciones: [t, destino en m, s que tarda]
  movimientos?: [number, number, number?][];
}

/** Sale con smoothstep, espera afuera y vuelve igual (el empujador). */
export interface PerfilIdaYVuelta {
  tipo: 'ida_y_vuelta';
  carrera_m: number;
  t_salida_s: number;
  t_espera_s: number;
}

/** Dos posiciones, 0 y carrera, con smoothstep en t_mov_s entre una y otra (la compuerta). La
 * carrera va en rad si el mecanismo gira (la L del volteador). */
export interface PerfilDosPosiciones {
  tipo: 'dos_posiciones';
  carrera_m?: number;
  carrera_rad?: number;
  t_mov_s: number;
  t_vuelta_s?: number; // si tarda distinto al volver a 0
  inicial: number; // 0 o 1
}

/** Va de una posición a otra cualquiera, con smoothstep (las horquillas de las bandejas). */
export interface PerfilPosiciones {
  tipo: 'posiciones';
  inicial: number; // m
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
  ventosas?: VentosasGuion; // desde F4; antes venían dibujadas en la herramienta
}

/** Ventosas del SCARA, cada una con su cilindro. Bajan respecto de la herramienta. */
export interface VentosasGuion {
  velocidad_m_s: number;
  aceleracion_m_s2: number;
  cilindros: {
    pieza: string; // de `piezas`
    pos: [number, number, number]; // adentro, en el marco de la herramienta
    movimientos: [number, number, number][]; // [t de máquina, desde, hasta], en m hacia abajo
  }[];
}

/** La torre de bandejas vacías que abastece a los puestos. */
export interface TorreGuion {
  aviso: number; // con esta cantidad o menos, la alerta
  bandejas: [number, number][]; // [t, cuántas quedan desde ahí]
}

/** Hitos del final de la línea. */
export interface FinalGuion {
  kits_por_caja: number;
  encajonados_s: number[];
  cierres_s: number[];
  paletizadas: [number, number][]; // [t, cuántas van en el palet]
  palets_s: number[];
}

export type Orientacion = 'acostada' | 'canto' | 'parada';

/** Lo que calculó el optimizador de acomodo para llenar la caja de envío (F5). */
export interface AcomodoGuion {
  elegida: Orientacion;
  descartada: Orientacion | null; // metía más kits, pero la línea no la puede hacer
  candidatos: { orientacion: Orientacion; kits: number; filas: number; intercalados: number; capas: number }[];
}

/** Bandejas rompecabezas: cómo se fue llenando cada puesto, en módulos. */
export interface RompecabezasGuion {
  modulos: [number, number]; // a lo largo y a lo ancho de la bandeja
  modulo_m: number;
  luz_m: number; // entre dos cajas
  regla: string; // cómo eligió el lugar de cada caja
  puestos: number;
  cajas: [number, number, string, number, number, number, number][]; // [t, puesto, formato, x, y, largo, ancho]
  salidas: [number, number][]; // [t, puesto]
  armados?: number; // de cuántas formas se puede llenar una, si la regla las usa
}

/** Sección `plc` (F3): lo que muestra la HMI y las paradas de emergencia. */
export interface PlcGuion {
  estaciones: { nombre: string; titulo: string; cambios: [number, Estado, string][] }[]; // [t, estado, motivo]
  senales: { nombre: string; clase: 'DI' | 'DO' | 'M'; estacion: string; descripcion: string; flancos: number[] }[];
  paradas: [number, number, number, number][]; // parada, suelta el pulsador, rearme, marcha
  rampa_s: number;
  pesajes_interrumpidos: number[]; // ids de cajas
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
  formas: Record<string, Forma | FormaPack | FormaCompuesta | FormaConvexa>;
  max_en_escena: number;
  piezas: PiezaGuion[];
  // desde acá, solo en las líneas (v5)
  resolucion?: { t_s: number; pos_m: number; eje: number }; // cuánto vale una unidad de cada columna
  mecanismos?: Mecanismo[];
  flancos?: Record<string, number[]>;
  pesajes?: Pesaje[];
  danadas?: [number, string][]; // [id, daño] de las que rechazó la cámara 1, aunque pesaran bien
  metricas?: Record<string, number>;
  // si la línea tiene el delta
  delta?: DeltaGuion;
  kits?: [number, number, number[]][]; // [t, bandeja, cajas]
  // si tiene el final: SCARA, cerradora y paletizador
  robots?: RobotGuion[];
  final?: FinalGuion;
  torre?: TorreGuion;
  packs?: PackGuion[]; // en modo pack
  acomodo?: AcomodoGuion;
  rompecabezas?: RompecabezasGuion;
  plc?: PlcGuion;
  config?: { pack?: { fila: number; filas: number }; formatos: Record<string, { peso_g: number; sigma_g: number; medidas_mm: { avance: number; ancho: number; alto: number } }>; balanza: { tolerancia_sigma: number } }; // la del universo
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
export const VERSION_LINEA = 5;
const CABEZA = 12;
const CLAVE = 24;

/** Lee un guion tal como está en el archivo: si es v5, lo descomprime. */
export async function abrirGuion(buf: ArrayBuffer): Promise<Guion> {
  if (buf.byteLength < CABEZA || new DataView(buf).getUint16(6, true) !== VERSION_LINEA) return leerGuion(buf);
  const cuerpo = new Blob([new Uint8Array(buf, CABEZA)]).stream().pipeThrough(new DecompressionStream('deflate'));
  const crudo = await new Response(cuerpo).arrayBuffer();
  const entero = new Uint8Array(CABEZA + crudo.byteLength);
  entero.set(new Uint8Array(buf, 0, CABEZA));
  entero.set(new Uint8Array(crudo), CABEZA);
  return { ...leerGuion(entero.buffer), bytes: buf.byteLength };
}

/** Lee un guion ya descomprimido (la cabeza de 12 bytes no se comprime). */
export function leerGuion(buf: ArrayBuffer): Guion {
  const dv = new DataView(buf);
  const firma = String.fromCharCode(...new Uint8Array(buf, 0, 6));
  if (firma !== FIRMA) throw new Error('no es un guion');
  const version = dv.getUint16(6, true);
  if (version !== VERSION && version !== VERSION_LINEA) throw new Error(`versión de guion ${version} no soportada`);
  const largo = dv.getUint32(8, true);
  const encabezado = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, CABEZA, largo))) as Encabezado;

  const n = encabezado.piezas.reduce((s, p) => s + p.claves, 0);
  const ejes = version === VERSION ? [] : [encabezado.delta?.claves ?? 0, ...(encabezado.robots ?? []).map((r) => r.claves)];
  const esperado = version === VERSION ? CLAVE * n : 4 * (8 * n + 5 * ejes.reduce((s, k) => s + k, 0));
  let o = CABEZA + largo;
  if (buf.byteLength - o !== esperado) throw new Error(`el encabezado dice ${n} claves y no coincide con los datos`);

  const t = new Float32Array(n);
  const pos = new Float32Array(3 * n);
  const quat = new Float32Array(4 * n); // x, y, z, w
  let delta: Ejes | undefined;
  let robots: Ejes[] = [];
  if (version === VERSION) {
    for (let k = 0; k < n; k++, o += CLAVE) {
      t[k] = dv.getFloat32(o, true);
      for (let c = 0; c < 3; c++) pos[3 * k + c] = dv.getFloat32(o + 4 + 4 * c, true);
      for (let c = 0; c < 4; c++) quat[4 * k + ((c + 3) % 4)] = dv.getInt16(o + 16 + 2 * c, true);
    }
  } else {
    const b = new Uint8Array(buf);
    const res = encabezado.resolucion!;
    // una columna de k valores: diferencias i32 en cuatro planos, del byte bajo al alto
    const columna = (k: number, escala: number, out: Float32Array | Float64Array, paso = 1, desde = 0): void => {
      let v = 0;
      for (let i = 0; i < k; i++) {
        v += b[o + i] | (b[o + k + i] << 8) | (b[o + 2 * k + i] << 16) | (b[o + 3 * k + i] << 24);
        out[paso * i + desde] = v * escala;
      }
      o += 4 * k;
    };
    columna(n, res.t_s, t);
    for (let c = 0; c < 3; c++) columna(n, res.pos_m, pos, 3, c);
    for (let c = 0; c < 4; c++) columna(n, 1, quat, 4, (c + 3) % 4);
    const leerEjes = (claves: number, paso: number): Ejes => {
      const e: Ejes = { t: new Float64Array(claves), q: new Float32Array(4 * claves) };
      columna(claves, paso, e.t);
      for (let c = 0; c < 4; c++) columna(claves, res.eje, e.q, 4, c);
      return e;
    };
    const d = leerEjes(ejes[0], encabezado.delta?.paso_s ?? 1);
    if (ejes[0] > 0) delta = d;
    robots = (encabezado.robots ?? []).map((r) => leerEjes(r.claves, r.paso_s));
  }
  for (let k = 0; k < 4 * n; k += 4) {
    const norma = Math.hypot(quat[k], quat[k + 1], quat[k + 2], quat[k + 3]) || 1;
    for (let c = 0; c < 4; c++) quat[k + c] /= norma;
  }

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
