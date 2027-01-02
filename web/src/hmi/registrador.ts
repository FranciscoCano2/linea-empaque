// El registrador: una fila por estación, con su estado y su motivo, y una franja que corre en el
// tiempo. A la izquierda de "ahora" está lo que pasó; a la derecha, velado, lo que viene. Al tocar
// una estación se abren sus señales en la misma escala de tiempo.

import { tr } from '../idioma';
import type { PlcGuion } from '../reproductor/guion';
import { ultimoHasta } from '../reproductor/movimientos';
import { activa, estados, type Estado } from '../reproductor/plc';
import { delGuion } from './del-guion';
import { crear, escribir } from './util';

const NOMBRE: Record<Estado, string> = {
  trabajando: tr('Working', 'Trabajando'),
  espera: tr('Waiting', 'Espera'),
  bloqueada: tr('Blocked', 'Bloqueada'),
  falla: tr('Fault', 'Falla'),
  parada: tr('Stopped', 'Parada'),
};
/** Alto de la franja, en partes de la fila: el estado se distingue también sin el color. */
const ALTO: Record<Estado, number> = { trabajando: 0.62, espera: 0.1, bloqueada: 0.34, falla: 0.86, parada: 0.86 };
const ESCALA = 20; // px, alto de la escala de tiempo (igual que --escala en el estilo)

interface Fila {
  el: HTMLElement;
  y: number;
  alto: number;
}

export class Registrador {
  readonly raiz = crear('div', 'estaciones');
  private readonly lienzo = crear('canvas');
  private readonly papel = crear('div', 'papel');
  private readonly filas: (Fila & { estado: HTMLElement; motivo: HTMLElement; inicios: number[] })[] = [];
  private readonly senales: (Fila & { estacion: string; flancos: number[]; valor: HTMLElement })[] = [];
  private readonly estadosEn;
  private readonly colores: Record<string, string> = {};
  private abierta: string | null = null;
  private vistos = '';
  private ancho = 0;
  private alto = 0;
  private dibujado = NaN; // el instante que está en el lienzo
  private letra = '';

  constructor(private readonly plc: PlcGuion, private readonly duracion: number) {
    this.estadosEn = estados(plc);
    const lista = crear('div', 'lista');
    for (const e of plc.estaciones) {
      const el = crear('button', 'fila');
      el.type = 'button';
      el.setAttribute('aria-expanded', 'false');
      const estado = crear('span', 'estado');
      const motivo = crear('span', 'motivo');
      el.append(crear('span', 'nombre', delGuion(e.titulo)), estado, motivo);
      el.addEventListener('click', () => this.abrir(this.abierta === e.nombre ? null : e.nombre));
      lista.append(el);
      this.filas.push({ el, y: 0, alto: 0, estado, motivo, inicios: e.cambios.map((c) => c[0]) });
      for (const s of plc.senales.filter((x) => x.estacion === e.nombre)) {
        const f = crear('div', 'fila senal');
        f.hidden = true;
        const descripcion = delGuion(s.descripcion);
        f.title = descripcion;
        const valor = crear('span', 'solo-lector');
        f.append(crear('span', 'nombre', descripcion), valor);
        lista.append(f);
        this.senales.push({ el: f, y: 0, alto: 0, estacion: e.nombre, flancos: s.flancos, valor });
      }
    }
    this.lienzo.setAttribute('aria-hidden', 'true'); // el valor actual está en las filas, con texto
    this.papel.append(this.lienzo);
    this.raiz.append(lista, this.papel);
    new ResizeObserver(() => this.medir()).observe(this.papel);
    void document.fonts.ready.then(() => this.medir());
  }

  abrir(nombre: string | null): void {
    this.abierta = nombre;
    this.plc.estaciones.forEach((e, k) => this.filas[k].el.setAttribute('aria-expanded', String(e.nombre === nombre)));
    for (const s of this.senales) s.el.hidden = s.estacion !== nombre;
    this.medir();
  }

  /** Medidas de las filas: se toman solo cuando algo cambia de tamaño, no en cada cuadro. */
  medir(): void {
    this.ancho = this.papel.clientWidth;
    this.alto = this.papel.clientHeight;
    for (const f of [...this.filas, ...this.senales]) {
      f.y = f.el.offsetTop;
      f.alto = f.el.offsetHeight;
    }
    const css = getComputedStyle(this.raiz);
    for (const c of ['trabajando', 'espera', 'bloqueada', 'falla', 'parada', 'tinta', 'tinta-2', 'papel', 'raya']) this.colores[c] = css.getPropertyValue(`--${c}`).trim();
    this.letra = `12px ${css.fontFamily}`;
    this.dibujado = NaN;
  }

  actualizar(t: number): void {
    const est = this.estadosEn(t);
    const firma = est.map((e) => e.estado + e.motivo).join('|');
    if (firma !== this.vistos) {
      this.vistos = firma;
      est.forEach((e, k) => {
        const f = this.filas[k];
        f.el.dataset.estado = e.estado;
        f.estado.textContent = NOMBRE[e.estado];
        f.motivo.textContent = delGuion(e.motivo);
      });
    }
    if (t === this.dibujado) return;
    for (const s of this.senales) if (s.estacion === this.abierta) escribir(s.valor, activa(s.flancos, t) ? tr(': on', ': activa') : tr(': off', ': inactiva'));
    if (this.ancho > 0) {
      this.dibujado = t;
      this.dibujar(t);
    }
  }

  private dibujar(t: number): void {
    const { lienzo, ancho: w, alto: h, colores } = this;
    const dpr = Math.min((lienzo.ownerDocument.defaultView ?? window).devicePixelRatio, 2); // la mesa puede estar en otra pantalla
    if (lienzo.width !== Math.round(w * dpr) || lienzo.height !== Math.round(h * dpr)) {
      lienzo.width = Math.round(w * dpr);
      lienzo.height = Math.round(h * dpr);
    }
    const g = lienzo.getContext('2d')!;
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, w, h);
    const px = w < 260 ? 7 : 14; // por segundo
    const ahora = Math.round(w * 0.68);
    const t0 = Math.max(t - ahora / px, 0);
    const t1 = Math.min(t + (w - ahora) / px, this.duracion);
    const x = (s: number): number => ahora + (s - t) * px;

    g.font = this.letra;
    g.textAlign = 'center';
    for (let s = -Math.floor(ahora / px / 10) * 10; s <= (w - ahora) / px; s += 10) {
      const xs = Math.round(ahora + s * px);
      g.fillStyle = colores.raya;
      if (s) g.fillRect(xs, ESCALA, 1, h);
      if (xs < 22 || xs > w - 22) continue;
      g.fillStyle = colores['tinta-2'];
      g.fillText(s ? `${s < 0 ? '−' : '+'}${Math.abs(s)} s` : tr('now', 'ahora'), xs, 14);
    }

    this.plc.estaciones.forEach(({ cambios }, k) => {
      const { y, alto, inicios } = this.filas[k];
      for (let i = Math.max(ultimoHasta(inicios, t0), 0); i < cambios.length && inicios[i] < t1; i++) {
        const desde = Math.max(inicios[i], t0);
        const hasta = Math.min(inicios[i + 1] ?? this.duracion, t1);
        const estado = cambios[i][1];
        const grueso = Math.max(2, Math.round(alto * ALTO[estado]));
        const separa = hasta - desde > 0.2 ? 1 : 0; // px entre un tramo y el siguiente
        g.fillStyle = colores[estado];
        g.fillRect(x(desde), y + alto * 0.86 - grueso, Math.max((hasta - desde) * px - separa, 0.5), grueso);
      }
    });

    g.strokeStyle = colores.tinta;
    g.lineWidth = 1.25;
    for (const s of this.senales) {
      if (s.estacion !== this.abierta) continue;
      const nivel = (on: boolean): number => Math.round(s.y + s.alto * (on ? 0.22 : 0.78)) + 0.5;
      let on = activa(s.flancos, t0);
      g.beginPath();
      g.moveTo(x(t0), nivel(on));
      for (let i = ultimoHasta(s.flancos, t0) + 1; i < s.flancos.length && s.flancos[i] < t1; i++) {
        g.lineTo(x(s.flancos[i]), nivel(on));
        on = !on;
        g.lineTo(x(s.flancos[i]), nivel(on));
      }
      g.lineTo(x(t1), nivel(on));
      g.stroke();
    }

    g.fillStyle = colores.papel;
    g.globalAlpha = 0.62;
    g.fillRect(ahora, ESCALA, w - ahora, h);
    g.globalAlpha = 1;
    g.fillStyle = colores.tinta;
    g.fillRect(ahora - 1, ESCALA, 2, h);
  }
}
