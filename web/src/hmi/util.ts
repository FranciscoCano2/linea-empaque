/** Un elemento con su clase y su texto. */
export function crear<K extends keyof HTMLElementTagNameMap>(tag: K, clase = '', texto = ''): HTMLElementTagNameMap[K] {
  const e = document.createElement(tag);
  if (clase) e.className = clase;
  if (texto) e.textContent = texto;
  return e;
}

/** Cambia el texto solo si es otro: así el navegador no rehace nada de más. */
export function escribir(e: HTMLElement, texto: string): void {
  if (e.textContent !== texto) e.textContent = texto;
}

/** m:ss */
export const minutos = (s: number): string => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
