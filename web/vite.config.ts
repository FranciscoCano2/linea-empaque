import { mkdirSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { defineConfig, type Plugin } from 'vite';

/** Solo en desarrollo: guarda en docs/media/ lo que graba grabar.html. Atiende nada más que a esta PC,
 * porque el servidor de desarrollo se ve desde toda la red. */
function guardarGrabado(): Plugin {
  const destino = fileURLToPath(new URL('../docs/media/', import.meta.url));
  return {
    name: 'guardar-grabado',
    apply: 'serve',
    configureServer(servidor) {
      servidor.middlewares.use('/grabado', (pedido, respuesta) => {
        const nombre = /^\/(linea\.(?:mp4|gif))$/.exec(pedido.url ?? '')?.[1];
        const local = ['127.0.0.1', '::1', '::ffff:127.0.0.1'].includes(pedido.socket.remoteAddress ?? '');
        const propio = [`http://${pedido.headers.host}`].includes(pedido.headers.origin ?? '');
        if (!nombre || !local || !propio || pedido.method !== 'POST') {
          respuesta.writeHead(403).end();
          return;
        }
        const partes: Buffer[] = [];
        pedido.on('data', (p: Buffer) => partes.push(p));
        pedido.on('end', () => {
          mkdirSync(destino, { recursive: true });
          writeFileSync(destino + nombre, Buffer.concat(partes));
          respuesta.writeHead(204).end();
        });
      });
    },
  };
}

export default defineConfig({
  // base relativa: el build se sirve en arya bajo /linea
  base: './',
  // los guiones precalculados (salidas/guiones/, fuera de git) se sirven junto al reproductor;
  // lo demás de salidas/ (experimentos) no se publica
  publicDir: '../salidas/guiones',
  plugins: [guardarGrabado()],
  build: {
    copyPublicDir: false,   // scripts/publicar.py copia solo los guiones del catálogo
    assetsInlineLimit: 0,   // la CSP de arya no acepta fuentes incrustadas
  },
  server: { host: true },
});
