import './estilo.css';
import { Controles } from './hmi/controles';
import { Escena } from './render/escena';
import { leerGuion } from './reproductor/guion';
import { Reloj } from './reproductor/reloj';

// ?guion=<nombre> elige el guion; por defecto, el universo de prueba de F0
const pedido = new URLSearchParams(location.search).get('guion') ?? 'f0-prueba';
const nombre = /^[a-z0-9-]{1,64}$/.test(pedido) ? pedido : 'f0-prueba';

async function iniciar(): Promise<void> {
  const app = document.getElementById('app')!;
  const resp = await fetch(`./${encodeURIComponent(nombre)}.guion`);
  if (!resp.ok) throw new Error(`no se pudo cargar el guion ${nombre} (${resp.status})`);
  const guion = leerGuion(await resp.arrayBuffer());

  const escena = new Escena(app, guion);
  const reloj = new Reloj(guion.encabezado.duracion_s);
  const controles = new Controles(app, reloj, guion.encabezado.universo, guion.bytes);

  // para medir desde Playwright / DevTools
  Object.assign(window, { linea: { reloj, controles, escena, guion } });

  let antes = performance.now();
  const cuadro = (ahora: number) => {
    reloj.avanzar((ahora - antes) / 1000);
    antes = ahora;
    escena.dibujar(reloj.t);
    controles.actualizar(ahora, escena.visibles);
    requestAnimationFrame(cuadro);
  };
  requestAnimationFrame(cuadro);
}

iniciar().catch((e: unknown) => {
  const p = document.createElement('p');
  p.className = 'error';
  p.textContent = String(e);
  document.body.appendChild(p);
  console.error(e);
});
