import './estilo.css';
import { Controles } from './hmi/controles';
import { Escena } from './render/escena';
import { abrirGuion } from './reproductor/guion';
import { contadores } from './reproductor/movimientos';
import { Reloj } from './reproductor/reloj';

// ?guion=<nombre> elige el guion; por defecto, la línea completa
const POR_DEFECTO = 'linea-suelto';
const pedido = new URLSearchParams(location.search).get('guion') ?? POR_DEFECTO;
const nombre = /^[a-z0-9-]{1,64}$/.test(pedido) ? pedido : POR_DEFECTO;

async function iniciar(): Promise<void> {
  const app = document.getElementById('app')!;
  const resp = await fetch(`./${encodeURIComponent(nombre)}.guion`);
  if (!resp.ok) throw new Error(`no se pudo cargar el guion ${nombre} (${resp.status})`);
  const guion = await abrirGuion(await resp.arrayBuffer());

  const escena = new Escena(app, guion);
  const reloj = new Reloj(guion.encabezado.duracion_s);
  const controles = new Controles(
    app,
    reloj,
    guion.encabezado.universo,
    guion.bytes,
    guion.encabezado.pesajes ? contadores(guion.encabezado) : undefined,
  );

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
