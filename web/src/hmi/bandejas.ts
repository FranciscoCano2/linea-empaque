// Las cuatro bandejas que llena el delta, vistas desde arriba y en vivo, con cuántos dibujos distintos van.
// Los colores son los de las cajas en la escena, y cada caja lleva además el nombre de su tamaño.

import { REGION, tr } from '../idioma';
import type { Encabezado, RompecabezasGuion } from '../reproductor/guion';
import { bandejas, cuentas, type Armada, type Puesta } from '../reproductor/rompecabezas';
import { crear, escribir } from './util';

const SE_VE = 1.1; // s que queda a la vista la que ya salió
const U = 12; // unidades del dibujo por módulo
const PORCENTAJE = new Intl.NumberFormat(REGION, { style: 'percent' });

/** La bandeja que se muestra en un puesto: la que se está llenando o, por un momento, la que acaba de salir. */
export function aLaVista(lista: Armada[], t: number): Armada {
  return lista.find((a) => t < a.sale + SE_VE) ?? lista[lista.length - 1];
}

export class Bandejas {
  readonly raiz = crear('figure', 'en-armado');
  private readonly puestos: { armadas: Armada[]; svg: SVGSVGElement; par: HTMLElement; visto: string }[];
  private readonly cuenta;
  private readonly resumen = crear('p');
  private readonly color: Record<string, string> = {};

  constructor(enc: Encabezado, private readonly g: RompecabezasGuion) {
    for (const f of Object.keys(enc.config?.formatos ?? {})) {
      const forma = enc.formas[f];
      if (forma && 'color' in forma) this.color[f] = `rgb(${forma.color.slice(0, 3).map((v) => Math.round(255 * v)).join(' ')})`;
    }
    this.cuenta = cuentas(g);
    const titulo = crear('figcaption', '', tr('Trays being filled', 'Bandejas en armado'));
    titulo.append(crear('small', '', g.armados ? `${g.armados.toLocaleString(REGION)} ${tr('ways to fill one', 'formas de llenar una')}` : tr('each box in the first free spot', 'cada caja, al primer lugar libre')));
    const lista = crear('ul');
    const [L, A] = g.modulos;
    this.puestos = bandejas(g).map((armadas, k) => {
      const par = crear('li');
      par.innerHTML = `<svg viewBox="-3 -3 ${L * U + 6} ${A * U + 6}" role="img"></svg>`;
      par.append(crear('span', '', `${tr('Bay', 'Puesto')} ${k + 1}`));
      lista.append(par);
      return { armadas, par, svg: par.querySelector('svg')!, visto: '' };
    });
    this.raiz.append(titulo, lista, this.resumen);
  }

  private caja(c: Puesta): string {
    const luz = (this.g.luz_m / this.g.modulo_m) * U;
    // C2 avanza hacia la derecha, como se la ve en la escena: el ancho de la bandeja va hacia arriba
    const [x, y, w, h] = [c.x * U + luz / 2, (this.g.modulos[1] - c.y - c.ancho) * U + luz / 2, c.largo * U - luz, c.ancho * U - luz];
    return `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="1" fill="${this.color[c.formato] ?? '#7f898d'}"/>` +
      `<text x="${x + w / 2}" y="${y + h / 2 + 3}">${c.formato}</text>`;
  }

  /** Llamar una vez por cuadro. */
  actualizar(t: number): void {
    const [L, A] = this.g.modulos;
    for (const p of this.puestos) {
      const a = aLaVista(p.armadas, t);
      const cajas = a.cajas.filter((c) => c.t <= t);
      const firma = `${p.armadas.indexOf(a)}/${cajas.length}/${t >= a.sale}`;
      if (firma === p.visto) continue;
      p.visto = firma;
      p.par.classList.toggle('sale', t >= a.sale);
      p.svg.innerHTML = `<rect class="fondo" x="-2" y="-2" width="${L * U + 4}" height="${A * U + 4}" rx="2"/>` + cajas.map((c) => this.caja(c)).join('');
      p.svg.setAttribute('aria-label', cajas.length ? `${tr('Holds', 'Lleva')} ${cajas.map((c) => c.formato).join(', ')}` : tr('Empty', 'Vacía'));
    }
    const c = this.cuenta(t);
    const { salieron: n } = c;
    escribir(this.resumen, tr(resumenIngles, resumen)(n, c.llenas, PORCENTAJE.format(c.ocupacion)));
  }
}

/** Cuántas salieron, cuántas llenas y qué parte ocupan. */
export function resumen(n: number, llenas: number, ocupan: string): string {
  if (!n) return 'Todavía no salió ninguna.';
  if (llenas === n) return n === 1 ? 'La que salió, llena.' : `Las ${n} que salieron, llenas.`;
  return `Salieron ${n} y ${llenas === 1 ? 'una llena' : `${llenas || 'ninguna'} ${llenas ? 'llenas' : 'llena'}`}; ocupan el ${ocupan}.`;
}

export function resumenIngles(n: number, llenas: number, ocupan: string): string {
  if (!n) return 'None finished yet.';
  if (llenas === n) return n === 1 ? 'One finished, and it was full.' : `${n} finished, all of them full.`;
  return `${n} finished, ${llenas || 'none'} of them full; ${ocupan} of the space used.`;
}
