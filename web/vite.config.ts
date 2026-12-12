import { defineConfig } from 'vite';

export default defineConfig({
  // base relativa: el build se sirve en arya bajo /linea
  base: './',
  // los guiones precalculados (salidas/guiones/, fuera de git) se sirven junto al reproductor;
  // lo demás de salidas/ (experimentos) no se publica
  publicDir: '../salidas/guiones',
  server: { host: true },
});
