// Graba el video y el GIF de la documentación desde los guiones, cuadro por cuadro: no pierde cuadros
// aunque la máquina dibuje lento. No es parte de la demo (el build no lo incluye).
// Uso: docs/publicar.md, «El video y el GIF».

import '@fontsource/barlow-semi-condensed/latin-400.css';
import '@fontsource/barlow-semi-condensed/latin-600.css';
import * as THREE from 'three';
import { REGION, tr } from '../idioma';
import { Escena } from '../render/escena';
import { abrirGuion } from '../reproductor/guion';
import { armarGif } from './gif';
import { armarMp4, type CuadroH264 } from './mp4';
import { GIF, TOMAS, type Toma, type Vista } from './tomas';

const ANCHO = 1280;
const ALTO = 720;
const FPS = 30;
const FUNDIDO_S = 0.35;

const contenedor = document.getElementById('escena')!;
contenedor.style.width = `${ANCHO}px`;
contenedor.style.height = `${ALTO}px`;
const lienzo = document.getElementById('cuadro') as HTMLCanvasElement;
lienzo.width = ANCHO;
lienzo.height = ALTO;
const ctx = lienzo.getContext('2d', { willReadFrequently: true })!;
const estado = document.getElementById('estado')!;

const escenas = new Map<string, Escena>();
async function escenaDe(guion: string): Promise<Escena> {
  let e = escenas.get(guion);
  if (!e) {
    const r = await fetch(`./${guion}.guion`);
    if (!r.ok) throw new Error(`no se pudo cargar ${guion} (${r.status})`);
    e = new Escena(contenedor, await abrirGuion(await r.arrayBuffer()));
    // al doble y reducido, los bordes salen más limpios
    e.renderer.setPixelRatio(2);
    e.renderer.setSize(ANCHO, ALTO);
    e.camara.aspect = ANCHO / ALTO;
    escenas.set(guion, e);
    conTorre.set(e, false);
  }
  return e;
}

const conTorre = new WeakMap<Escena, boolean>();

const suave = (x: number) => x * x * (3 - 2 * x);
const a = new THREE.Vector3();
const b = new THREE.Vector3();

function ubicar(e: Escena, desde: Vista, hasta: Vista, x: number): void {
  const k = suave(x);
  e.camara.position.copy(a.fromArray(desde.ojo)).lerp(b.fromArray(hasta.ojo), k);
  e.camara.fov = desde.angulo + (hasta.angulo - desde.angulo) * k;
  e.camara.updateProjectionMatrix();
  e.camara.lookAt(a.fromArray(desde.mira).lerp(b.fromArray(hasta.mira), k));
}

/** Un cuadro de la toma, en el segundo `s` de video desde que empieza. */
async function dibujar(toma: Toma, s: number, conTexto = true): Promise<void> {
  const e = await escenaDe(toma.guion);
  if (conTorre.get(e) !== !!toma.torre) {
    e.verTorre(!!toma.torre);
    conTorre.set(e, !!toma.torre);
  }
  ubicar(e, toma.desde, toma.hasta ?? toma.desde, s / toma.dura_s);
  e.dibujar(toma.t + s * toma.velocidad);
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(e.renderer.domElement, 0, 0, ANCHO, ALTO);
  if (conTexto) rotular(toma, s);
}

function rotular(toma: Toma, s: number): void {
  const entra = Math.min(1, s / FUNDIDO_S, (toma.dura_s - s) / FUNDIDO_S);
  ctx.save();
  ctx.globalAlpha = Math.max(0, entra);
  ctx.font = "600 34px 'Barlow Semi Condensed'";
  const ancho = Math.max(ctx.measureText(toma.titulo).width, medir(toma.detalle)) + 48;
  const alto = 92;
  const y = ALTO - alto - 36;
  ctx.fillStyle = 'rgb(43 50 54 / 0.88)';
  ctx.fillRect(36, y, ancho, alto);
  ctx.fillStyle = '#4fb39e';
  ctx.fillRect(36, y, 6, alto);
  ctx.fillStyle = '#ffffff';
  ctx.fillText(toma.titulo, 60, y + 40);
  ctx.font = "400 23px 'Barlow Semi Condensed'";
  ctx.fillStyle = '#d9dddd';
  ctx.fillText(toma.detalle, 60, y + 73);
  if (toma.velocidad !== 1) {
    const rotulo = `${tr('Sped up', 'Acelerado')} ×${toma.velocidad.toLocaleString(REGION)}`;
    const w = ctx.measureText(rotulo).width + 28;
    ctx.fillStyle = 'rgb(43 50 54 / 0.88)';
    ctx.fillRect(ANCHO - 36 - w, ALTO - 36 - 40, w, 40);
    ctx.fillStyle = '#d9dddd';
    ctx.fillText(rotulo, ANCHO - 36 - w + 14, ALTO - 36 - 13);
  }
  ctx.restore();
}

function medir(texto: string): number {
  ctx.save();
  ctx.font = "400 23px 'Barlow Semi Condensed'";
  const w = ctx.measureText(texto).width;
  ctx.restore();
  return w;
}

async function guardar(nombre: string, datos: Uint8Array): Promise<string> {
  const r = await fetch(`/grabado/${nombre}`, { method: 'POST', body: datos as Uint8Array<ArrayBuffer> });
  if (!r.ok) throw new Error(`no se pudo guardar ${nombre} (${r.status})`);
  return `${nombre}: ${(datos.length / 1e6).toFixed(1)} MB`;
}

async function video(bitrate = 1_500_000): Promise<string> {
  const cuadros: CuadroH264[] = [];
  let avcC: Uint8Array | undefined;
  let falla: unknown;
  const codificador = new VideoEncoder({
    output: (c, m) => {
      const datos = new Uint8Array(c.byteLength);
      c.copyTo(datos);
      cuadros.push({ datos, clave: c.type === 'key' });
      const d = m?.decoderConfig?.description;
      if (d && !avcC) avcC = ArrayBuffer.isView(d) ? new Uint8Array(d.buffer, d.byteOffset, d.byteLength).slice() : new Uint8Array(d as ArrayBuffer).slice();
    },
    error: (e) => (falla = e),
  });
  codificador.configure({ codec: 'avc1.64001f', width: ANCHO, height: ALTO, framerate: FPS, bitrate, latencyMode: 'quality', avc: { format: 'avc' } });
  let n = 0;
  for (const [k, toma] of TOMAS.entries()) {
    const total = Math.round(toma.dura_s * FPS);
    for (let i = 0; i < total; i++, n++) {
      await dibujar(toma, i / FPS);
      const c = new VideoFrame(lienzo, { timestamp: Math.round((n * 1e6) / FPS), duration: Math.round(1e6 / FPS) });
      codificador.encode(c, { keyFrame: i === 0 });
      c.close();
      while (codificador.encodeQueueSize > 8) await new Promise((r) => setTimeout(r, 2));
      if (falla) throw falla;
    }
    estado.textContent = `Video: toma ${k + 1} de ${TOMAS.length}`;
  }
  await codificador.flush();
  if (falla || !avcC) throw falla ?? new Error('el codificador no describió el video');
  return `${await guardar('linea.mp4', armarMp4(cuadros, avcC, ANCHO, ALTO, FPS))}, ${cuadros.length} cuadros`;
}

async function gif(): Promise<string> {
  const { ancho, alto, espera_cs, tomas } = GIF;
  const chico = new OffscreenCanvas(ancho, alto).getContext('2d', { willReadFrequently: true })!;
  chico.imageSmoothingQuality = 'high';
  const cuadros: Uint8ClampedArray[] = [];
  for (const toma of tomas) {
    for (let s = 0; s < toma.dura_s; s += espera_cs / 100) {
      await dibujar(toma, s, false);
      chico.drawImage(lienzo, 0, 0, ancho, alto);
      cuadros.push(chico.getImageData(0, 0, ancho, alto).data);
    }
  }
  return `${await guardar('linea.gif', armarGif(cuadros, ancho, alto, espera_cs))}, ${cuadros.length} cuadros`;
}

await Promise.all([document.fonts.load("600 34px 'Barlow Semi Condensed'"), document.fonts.load("400 23px 'Barlow Semi Condensed'")]);
Object.assign(window, { grabar: { video, gif, dibujar, TOMAS, GIF } });
estado.textContent = 'Listo: grabar.video() y grabar.gif() en la consola.';
