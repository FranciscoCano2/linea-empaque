import { defineConfig } from 'vite';

export default defineConfig({
  // base relativa: el build se sirve en arya bajo /linea
  base: './',
  // los guiones precalculados (salidas/guiones/, fuera de git) se sirven junto al reproductor;
  // lo demás de salidas/ (experimentos) no se publica
  publicDir: '../salidas/guiones',
  build: {
    copyPublicDir: false,   // scripts/publicar.py copia solo los guiones del catálogo
    assetsInlineLimit: 0,   // la CSP de arya no acepta fuentes incrustadas
  },
  server: { host: true },
});
