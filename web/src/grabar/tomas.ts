// Qué muestran el video y el GIF: el guion, el momento, la cámara y el texto de cada toma.

import { tr } from '../idioma';

export interface Vista {
  ojo: [number, number, number]; // m, en el mundo del guion
  mira: [number, number, number];
  angulo: number; // apertura vertical, en grados
}

export interface Toma {
  guion: string;
  t: number; // s de la línea en que empieza
  velocidad: number;
  dura_s: number; // de video
  desde: Vista;
  hasta?: Vista;
  titulo: string;
  detalle: string;
  torre?: boolean; // con lo que tapa la torre translúcido, como en «Ver la torre»
}

const LINEA = 'linea-rompecabezas';
const GENERAL: Vista = { ojo: [-0.6, 5.6, 3.9], mira: [1.5, 0.85, 0.6], angulo: 36 };

export const TOMAS: Toma[] = [
  { guion: LINEA, t: 300, velocidad: 2, dura_s: 6, desde: { ...GENERAL, ojo: [-1.6, 5.4, 3.9] }, hasta: GENERAL, titulo: tr('A complete end-of-line packaging cell', 'Una línea de fin de empaque completa'), detalle: tr('From loose box to pallet, simulated with MuJoCo physics', 'De la caja suelta al palet, simulada con física en MuJoCo') },
  { guion: LINEA, t: 50, velocidad: 1, dura_s: 6, desde: { ojo: [0.35, -1.25, 1.65], mira: [0.95, 0, 0.78], angulo: 38 }, hasta: { ojo: [0.8, -1.25, 1.65], mira: [1.05, -0.05, 0.78], angulo: 38 }, titulo: tr('Weighs every box without stopping it', 'Pesa cada caja sin frenarla'), detalle: tr('Boxes out of tolerance are rejected', 'Las que están fuera de peso van al rechazo') },
  { guion: LINEA, t: 296, velocidad: 2, dura_s: 8, desde: { ojo: [2.3, 1.25, 1.85], mira: [2.36, 0.2, 0.72], angulo: 40 }, titulo: tr('The delta fills four trays at once', 'El delta arma cuatro bandejas a la vez'), detalle: tr('Each one is a puzzle, solved with whatever boxes arrive', 'Cada una es un rompecabezas que se resuelve con las cajas que van llegando') },
  { guion: LINEA, t: 300, velocidad: 2, dura_s: 5, torre: true, desde: { ojo: [1.0, -1.3, 1.45], mira: [1.95, 0.27, 0.62], angulo: 40 }, titulo: tr('A tower supplies the empty trays', 'Una torre repone las bandejas vacías'), detalle: tr('One at a time, to the bay that needs it', 'Entrega de a una al puesto que la necesita') },
  { guion: LINEA, t: 306, velocidad: 1.5, dura_s: 6, desde: { ojo: [-1.0, 0.2, 2.1], mira: [0.2, 0.95, 0.8], angulo: 40 }, titulo: tr('The SCARA packs the whole tray load', 'El SCARA encajona la bandeja entera'), detalle: tr('A 48-cup vacuum plate lifts all the boxes together', 'Una placa de 48 ventosas levanta todas las cajas juntas') },
  { guion: LINEA, t: 317, velocidad: 1.5, dura_s: 8, desde: { ojo: [0.4, 3.0, 2.2], mira: [0.95, 1.2, 0.7], angulo: 38 }, hasta: { ojo: [1.2, 4.1, 2.6], mira: [2.4, 1.5, 0.5], angulo: 38 }, titulo: tr('The case closer and the palletizer', 'La cerradora y el paletizador'), detalle: tr('The full case changes conveyor and is stacked about 9 seconds later', 'La caja llena cambia de cinta y se apila unos 9 segundos después') },
  { guion: LINEA, t: 600, velocidad: 4, dura_s: 6, desde: GENERAL, titulo: tr('Optimized ahead of time, the browser only plays it back', 'Se optimiza antes, el navegador solo reproduce'), detalle: 'arya.tail6c6463.ts.net/linea' },
];

// el GIF no lleva texto ni mueve la cámara: así cambia menos de un cuadro a otro y pesa menos
const quieta = (n: number, dura_s: number, cambios: Partial<Toma> = {}): Toma => ({ ...TOMAS[n], hasta: undefined, dura_s, ...cambios });

export const GIF = {
  ancho: 800,
  alto: 450,
  espera_cs: 7,
  tomas: [
    quieta(0, 3, { desde: GENERAL }),
    quieta(2, 3.5),
    quieta(4, 3.5),
    quieta(5, 3.5, { t: 322, desde: { ojo: [1.2, 4.1, 2.6], mira: [2.4, 1.5, 0.5], angulo: 38 } }),
  ],
};
