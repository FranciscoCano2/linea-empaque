import './estilo.css';
import { Mesa } from './hmi/mesa';
import { idioma, retomar, tr } from './idioma';
import { Escena } from './render/escena';
import { abrirGuion } from './reproductor/guion';
import { Reloj } from './reproductor/reloj';

// ?guion=<nombre> elige el guion; por defecto, la línea completa
const POR_DEFECTO = 'linea-rompecabezas';
const pedido = new URLSearchParams(location.search).get('guion') ?? POR_DEFECTO;
const nombre = /^[a-z0-9-]{1,64}$/.test(pedido) ? pedido : POR_DEFECTO;

// index.html está en inglés
document.documentElement.lang = idioma;
document.title = tr(document.title, 'Línea de empaque');

async function iniciar(): Promise<void> {
  const app = document.getElementById('app')!;
  const resp = await fetch(`./${encodeURIComponent(nombre)}.guion`);
  if (!resp.ok) throw new Error(`${tr('could not load the recording', 'no se pudo cargar el guion')} ${nombre} (${resp.status})`);
  const guion = await abrirGuion(await resp.arrayBuffer());

  const reloj = new Reloj(guion.encabezado.duracion_s);
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) reloj.reproduciendo = false;
  const antesDeCambiar = retomar(nombre);
  if (antesDeCambiar) {
    reloj.saltar(antesDeCambiar.t);
    reloj.velocidad = antesDeCambiar.velocidad;
    reloj.reproduciendo = antesDeCambiar.reproduciendo;
  }
  const mesa = new Mesa(app, reloj, guion.encabezado, guion.bytes);
  const escena = new Escena(mesa.escena, guion);
  mesa.alVerTorre = (si) => escena.verTorre(si);

  // para medir desde Playwright / DevTools
  Object.assign(window, { linea: { reloj, mesa, escena, guion } });

  let antes = performance.now();
  let turno = 0;
  // con la mesa en otra ventana y esta tapada, el navegador deja de dar cuadros acá: los marca la otra
  const pedir = (): void => {
    const mio = ++turno;
    (document.hidden && mesa.ventana ? mesa.ventana : window).requestAnimationFrame(() => mio === turno && cuadro());
  };
  const cuadro = (): void => {
    const ahora = performance.now(); // cada ventana cuenta el tiempo desde que se abrió
    reloj.avanzar((ahora - antes) / 1000);
    antes = ahora;
    if (!document.hidden) escena.dibujar(reloj.t);
    mesa.actualizar(ahora, escena.visibles);
    pedir();
  };
  document.addEventListener('visibilitychange', pedir);
  pedir();
}

iniciar().catch((e: unknown) => {
  const p = document.createElement('p');
  p.className = 'error';
  p.textContent = String(e);
  document.body.appendChild(p);
  console.error(e);
});
