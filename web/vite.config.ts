import { defineConfig } from 'vite';

export default defineConfig({
  // base relativa: el build se sirve en arya bajo /linea
  base: './',
  // los guiones precalculados (salidas/, fuera de git) se sirven junto al reproductor
  publicDir: '../salidas',
  server: { host: true },
});
