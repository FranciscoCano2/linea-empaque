// El idioma de la página: inglés, salvo que se elija español. No cambia mientras la página está abierta:
// al elegir el otro se vuelve a cargar y sigue desde el mismo instante. Cada texto va con sus dos versiones
// donde se usa, con `tr`; los que vienen escritos en el guion se traducen en hmi/del-guion.ts.

export type Idioma = 'en' | 'es';

const GUARDADO = 'idioma';
const RETOMAR = 'retomar';

/** El de la dirección (?lang=es); si no dice, el último elegido en este navegador; si no, inglés. */
export function elegir(busqueda: string, guardado: string | null): Idioma {
  const pedido = new URLSearchParams(busqueda).get('lang') ?? guardado;
  return pedido === 'es' ? 'es' : 'en';
}

function recordado(): string | null {
  try {
    return localStorage.getItem(GUARDADO);
  } catch {
    return null; // sin permiso para guardar
  }
}

export const idioma: Idioma = typeof location === 'undefined' ? 'en' : elegir(location.search, recordado());

export const tr = <T>(en: T, es: T): T => (idioma === 'es' ? es : en);

/** Para escribir los números. */
export const REGION = tr('en-US', 'es-AR');

/** El enlace a una corrida. El inglés no se escribe: es el de siempre. */
export function enlace(guion: string, en: Idioma = idioma): string {
  return `?guion=${encodeURIComponent(guion)}${en === 'es' ? '&lang=es' : ''}`;
}

export interface Instante {
  guion: string;
  t: number;
  velocidad: number;
  reproduciendo: boolean;
}

/** Antes de ir a la página en el otro idioma: lo recuerda, y también por dónde iba la corrida. */
export function recordar(nuevo: Idioma, donde: Instante): void {
  try {
    localStorage.setItem(GUARDADO, nuevo);
    sessionStorage.setItem(RETOMAR, JSON.stringify(donde));
  } catch {
    // sin permiso para guardar: el idioma va en la dirección y la corrida empieza de nuevo
  }
}

/** Por dónde iba la corrida al cambiar de idioma. Vale una sola vez. */
export function retomar(guion: string): Instante | null {
  try {
    const dato = JSON.parse(sessionStorage.getItem(RETOMAR) ?? 'null') as Instante | null;
    sessionStorage.removeItem(RETOMAR);
    return dato?.guion === guion ? dato : null;
  } catch {
    return null;
  }
}
