// Histograma de pesos, en desvíos (σ) respecto del nominal de cada formato: así los tres formatos
// comparten los límites. Muestra lo pesado hasta el instante que se está viendo.

import { REGION, tr } from '../idioma';
import type { Encabezado } from '../reproductor/guion';
import { ultimoHasta } from '../reproductor/movimientos';
import { histograma, type Histograma } from '../reproductor/resumen';
import { crear } from './util';

const W = 288;
const H = 132;
const BASE = H - 18;
const TOPE = 26;
const UN_DECIMAL = new Intl.NumberFormat(REGION, { maximumFractionDigits: 1 });
const n1 = (z: number): string => (z < 0 ? '−' : '') + UN_DECIMAL.format(Math.abs(z));
const ACEPTADAS = tr('accepted', 'aceptadas');
const RECHAZADAS = tr('rejected', 'rechazadas');
const suma = (v: number[]): number => v.reduce((s, x) => s + x, 0);

export class Pesos {
  readonly raiz = crear('figure', 'pesos');
  private readonly grafico = crear('div', 'grafico');
  private readonly leyenda = crear('p', 'leyenda');
  private readonly detalle = crear('div', 'detalle');
  private readonly calcular;
  private readonly tiempos: number[];
  private visto = NaN;
  private apuntada = 0; // la clase que muestra el detalle
  private h!: Histograma;

  constructor(enc: Encabezado) {
    this.calcular = histograma(enc);
    this.tiempos = (enc.pesajes ?? []).map((p) => p[0]);
    const titulo = crear('figcaption', '', tr('Box weights', 'Peso de las cajas'));
    titulo.append(crear('small', '', tr('deviations from the nominal weight', 'desvíos respecto del peso nominal')));
    this.detalle.hidden = true;
    this.grafico.append(crear('div', 'dibujo'), this.detalle);
    this.raiz.append(titulo, this.grafico, this.leyenda);
    this.grafico.addEventListener('pointermove', (e) => this.apuntar(e.clientX));
    this.grafico.addEventListener('pointerdown', (e) => this.apuntar(e.clientX));
    this.grafico.addEventListener('pointerleave', () => (this.detalle.hidden = true));
  }

  private apuntar(clientX: number): void {
    const r = this.grafico.getBoundingClientRect();
    const n = this.h.aceptadas.length;
    this.apuntada = Math.min(Math.max(Math.floor(((clientX - r.left) / r.width) * n), 0), n - 1);
    this.detalle.hidden = false;
    this.detallar();
  }

  private detallar(): void {
    const { desde, ancho, aceptadas, rechazadas } = this.h;
    const k = this.apuntada;
    const a = desde + k * ancho;
    const [menos, mas] = [n1(a + ancho), n1(a)];
    const donde = k === 0 ? tr(`Below ${menos} σ`, `Menos de ${menos} σ`)
      : k === aceptadas.length - 1 ? tr(`Above ${mas} σ`, `Más de ${mas} σ`)
      : tr(`From ${mas} to ${menos} σ`, `De ${mas} a ${menos} σ`);
    this.detalle.replaceChildren(crear('b', '', donde), `${aceptadas[k]} ${ACEPTADAS}, ${rechazadas[k]} ${RECHAZADAS}`);
    this.detalle.classList.toggle('a-la-izquierda', k >= aceptadas.length / 2);
    this.detalle.style.left = `${(100 * (k + 0.5)) / aceptadas.length}%`;
  }

  actualizar(t: number): void {
    const n = ultimoHasta(this.tiempos, t);
    if (n === this.visto) return;
    this.visto = n;
    const h = (this.h = this.calcular(t));
    if (!this.detalle.hidden) this.detallar();
    const total = h.aceptadas.map((a, k) => a + h.rechazadas[k]);
    const max = Math.max(4, ...total);
    const px = (z: number): number => ((z - h.desde) / (h.ancho * total.length)) * W;
    const y = (v: number): number => BASE - (v / max) * (BASE - TOPE);
    const barra = (k: number, v0: number, v1: number, clase: string): string => {
      if (v1 === v0) return '';
      const ancho = W / total.length - 2;
      const alto = y(v0) - y(v1);
      const r = Math.min(3, alto);
      return `<path class="${clase}" d="M${px(h.desde + k * h.ancho) + 1} ${y(v0)}v${r - alto}q0 ${-r} ${r} ${-r}h${ancho - 2 * r}q${r} 0 ${r} ${r}v${alto - r}z"/>`;
    };
    const limite = (z: number): string =>
      `<line class="limite" x1="${px(z)}" x2="${px(z)}" y1="14" y2="${BASE}"/><text x="${px(z)}" y="10" text-anchor="middle">${z < 0 ? '−' : '+'}${h.limite} σ</text>`;
    // la barra más alta lleva su cantidad: da la escala sin un eje
    const alta = total.indexOf(Math.max(...total));
    const cuantas = total[alta] ? `<text x="${px(h.desde + (alta + 0.5) * h.ancho)}" y="${y(total[alta]) - 4}" text-anchor="middle">${total[alta]}</text>` : '';
    const [ok, no] = [suma(h.aceptadas), suma(h.rechazadas)];
    const resumen = tr(
      `Weight histogram: ${ok} boxes accepted and ${no} rejected; the limits are plus and minus ${h.limite} deviations`,
      `Histograma de pesos: ${ok} cajas aceptadas y ${no} rechazadas; los límites son más y menos ${h.limite} desvíos`,
    );
    this.grafico.firstElementChild!.innerHTML =
      `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${resumen}">` +
      total.map((v, k) => barra(k, 0, h.aceptadas[k], 'aceptadas') + barra(k, h.aceptadas[k], v, 'rechazadas')).join('') +
      `<line class="eje" x1="0" x2="${W}" y1="${BASE}" y2="${BASE}"/>${limite(-h.limite)}${limite(h.limite)}${cuantas}` +
      `<text x="0" y="${H - 4}">${tr('lighter', 'más liviana')}</text><text x="${px(0)}" y="${H - 4}" text-anchor="middle">nominal</text><text x="${W}" y="${H - 4}" text-anchor="end">${tr('heavier', 'más pesada')}</text></svg>`;
    this.leyenda.innerHTML =
      `<span class="llave aceptadas"></span>${ok} ${ACEPTADAS} <span class="llave rechazadas"></span>${no} ${RECHAZADAS}` +
      (h.interrumpidas ? `<br>${h.interrumpidas} ${tr('without a valid weight because of the stop', 'sin pesaje válido por la parada')}` : '') +
      (h.danadas ? `<br>${h.danadas} ${tr('more rejected by the camera: they were damaged', 'más rechazadas por la cámara: estaban dañadas')}` : '');
  }
}
