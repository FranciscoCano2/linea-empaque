// Lo que calculó el optimizador de acomodo: cuántos kits entran en la caja de envío con las cajas
// acostadas, de canto o paradas, y cuál eligió. No cambia durante la corrida.

import type { AcomodoGuion, Encabezado, Orientacion } from '../reproductor/guion';
import { crear } from './util';

const NOMBRE: Record<Orientacion, string> = { acostada: 'Acostadas', canto: 'De canto', parada: 'Paradas' };
const NOMBRE_PACK: Record<Orientacion, string> = { acostada: 'Acostados', canto: 'De canto', parada: 'Parados' };
const LADO = 34; // px, del dibujo de cada orientación

/** Ancho y alto de la caja vista de costado, con la cinta hacia la derecha. */
export function perfil([avance, ancho, alto]: readonly [number, number, number], o: Orientacion): [number, number] {
  return o === 'acostada' ? [avance, alto] : [alto, o === 'canto' ? avance : ancho];
}

/** Cómo se llega a esa cantidad: "2 capas de 3". */
export function cuenta(c: AcomodoGuion['candidatos'][number]): string {
  if (!c.kits) return 'no entra ninguno';
  return `${c.capas} ${c.capas === 1 ? 'capa' : 'capas'} de ${c.filas * c.intercalados}`;
}

export class Acomodo {
  readonly raiz = crear('figure', 'acomodo');

  constructor(a: AcomodoGuion, config: NonNullable<Encabezado['config']>, kitsPorCaja?: number) {
    const nombre = config.pack ? NOMBRE_PACK : NOMBRE;
    const { fila, filas } = config.pack ?? { fila: 1, filas: 1 };
    const titulo = crear('figcaption', '', config.pack ? 'Cómo van los packs' : 'Cómo van las cajas');
    titulo.append(crear('small', '', 'kits que entran en la caja de envío'));
    const lista = crear('ul');
    // la caja (o el pack) más grande de la corrida, a escala
    const cajas = Object.values(config.formatos).map(({ medidas_mm: m }) => [m.avance * fila, m.ancho * filas, m.alto] as const);
    const mayor = cajas.reduce((x, y) => (y[0] * y[1] * y[2] > x[0] * x[1] * x[2] ? y : x));
    const escala = LADO / Math.max(...mayor);
    for (const c of a.candidatos) {
      const [w, h] = perfil(mayor, c.orientacion).map((v) => v * escala);
      const li = crear('li');
      if (c.orientacion === a.elegida) li.setAttribute('aria-current', 'true');
      li.innerHTML =
        `<svg viewBox="0 0 ${LADO} ${LADO + 2}" width="${LADO}" height="${LADO + 2}" aria-hidden="true">` +
        `<rect x="${(LADO - w) / 2}" y="${LADO - h}" width="${w}" height="${h}"/><path d="M0 ${LADO + 1}h${LADO}"/></svg>`;
      const texto = crear('span', '', nombre[c.orientacion]);
      texto.append(crear('small', '', c.orientacion === a.elegida ? `${cuenta(c)}, elegida` : cuenta(c)));
      li.append(texto, crear('b', '', String(c.kits)));
      lista.append(li);
    }
    this.raiz.append(titulo, lista);
    if (a.descartada) this.raiz.append(crear('p', '', `${nombre[a.descartada]} entran más, pero la línea no ${config.pack ? 'los' : 'las'} puede poner así.`));
    const entran = a.candidatos.find((c) => c.orientacion === a.elegida)?.kits ?? 0;
    if (kitsPorCaja && kitsPorCaja < entran) this.raiz.append(crear('p', '', `En esta corrida van ${kitsPorCaja} por caja, para llenar antes el palet.`));
  }
}
