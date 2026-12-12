import { defineConfig } from 'vite';

// base relativa: el build se sirve en arya bajo /linea.
export default defineConfig({
  base: './',
  server: { host: true },
});
