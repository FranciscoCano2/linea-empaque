// Cómo se muestra la mesa de control: comprimida en una barra, expandida debajo de la escena o en otra
// ventana. En la otra ventana son los mismos elementos, mudados: siguen el mismo reloj, sin copiar nada.

import { idioma, tr } from '../idioma';
import { crear } from './util';

export type Estado = 'comprimida' | 'expandida' | 'afuera';

const GUARDADO = 'mesa'; // dura lo que la pestaña: al elegir otra corrida, la mesa queda como estaba

function recordada(): Estado {
  try {
    return sessionStorage.getItem(GUARDADO) === 'expandida' ? 'expandida' : 'comprimida';
  } catch {
    return 'comprimida'; // sin permiso para guardar
  }
}

export class Plegable {
  /** Los dos botones, para el mando. */
  readonly botones = crear('div', 'ventanas');
  estado: Estado = 'comprimida';
  ventana: Window | null = null;
  private readonly plegar = crear('button', 'tecla plegar');
  private readonly separar = crear('button', 'tecla separar');
  /** Lo que queda en lugar de la mesa mientras está en otra ventana. */
  private readonly aviso = crear('div', 'mesa-afuera');
  private readonly bloqueada = crear('p', 'bloqueada', tr(
    'The browser blocked the window. Allow pop-ups for this site and try again.',
    'El navegador no dejó abrir la ventana. Permití las ventanas emergentes de este sitio y probá otra vez.',
  ));

  constructor(
    private readonly app: HTMLElement,
    private readonly mesa: HTMLElement,
    private readonly teclas: (e: KeyboardEvent) => void,
    /** La mesa cambió de lugar o de tamaño. */
    private readonly alCambiar: () => void,
  ) {
    this.plegar.innerHTML = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3 11l5-6 5 6"/></svg><span></span>';
    this.separar.innerHTML = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 3H2v11h11V8M10 2h4v4M14 2L8 8"/></svg><span></span>';
    const volver = crear('button', 'tecla', tr('Reattach', 'Volver a unir'));
    for (const b of [this.plegar, this.separar, volver]) b.type = 'button';
    this.plegar.addEventListener('click', () => this.poner(this.estado === 'expandida' ? 'comprimida' : 'expandida'));
    this.separar.addEventListener('click', () => (this.estado === 'afuera' ? this.unir() : this.sacar()));
    volver.addEventListener('click', () => this.unir());
    this.botones.append(this.plegar, this.separar);
    this.aviso.append(crear('span', '', tr('The control desk is in another window.', 'La mesa de control está en otra ventana.')), volver);
    this.bloqueada.setAttribute('role', 'status');
    mesa.before(this.aviso);
    addEventListener('pagehide', () => this.ventana?.close());
    this.poner(recordada());
  }

  /** `recordar`: que la próxima corrida empiece igual. */
  poner(estado: Estado, recordar = true): void {
    this.estado = this.app.dataset.mesa = this.mesa.dataset.estado = estado;
    this.aviso.hidden = estado !== 'afuera';
    this.bloqueada.remove();
    const abierta = estado !== 'comprimida';
    this.plegar.setAttribute('aria-expanded', String(abierta));
    this.plegar.setAttribute('aria-label', abierta ? tr('Collapse the control desk', 'Comprimir la mesa de control') : tr('Expand the control desk', 'Expandir la mesa de control'));
    this.plegar.lastElementChild!.textContent = abierta ? tr('Collapse', 'Comprimir') : tr('Expand', 'Expandir');
    this.plegar.hidden = estado === 'afuera';
    this.separar.lastElementChild!.textContent = estado === 'afuera' ? tr('Reattach', 'Volver a unir') : tr('New window', 'Otra ventana');
    this.separar.title = estado === 'afuera' ? tr('Return the desk to the line window', 'Devolver la mesa a la ventana de la línea')
      : tr('Move the control desk to another window', 'Pasar la mesa de control a otra ventana');
    if (recordar) {
      try {
        sessionStorage.setItem(GUARDADO, abierta ? 'expandida' : 'comprimida');
      } catch {
        // sin permiso para guardar: la próxima empieza comprimida
      }
    }
    this.alCambiar();
  }

  private sacar(): void {
    const ancho = Math.min(1400, Math.round(screen.availWidth * 0.9));
    // más baja que 520 px pasaría a la forma del celular, con un panel por vez
    const w = window.open('', '', `popup,width=${ancho},height=560,left=${Math.round(screenX + 40)},top=${Math.round(screenY + outerHeight - 600)}`);
    if (!w) {
      this.botones.parentElement!.after(this.bloqueada);
      return;
    }
    const d = w.document;
    d.documentElement.lang = idioma;
    d.title = `${tr('Control desk', 'Mesa de control')} · ${this.app.querySelector('h1')?.textContent ?? ''}`;
    for (const e of document.querySelectorAll<HTMLLinkElement | HTMLStyleElement>('link[rel="stylesheet"], style')) {
      const copia = d.importNode(e, true);
      if (e instanceof HTMLLinkElement) (copia as HTMLLinkElement).href = e.href; // con la dirección entera
      copia.addEventListener('load', this.alCambiar);
      d.head.append(copia);
    }
    const raiz = d.createElement('div');
    raiz.id = 'app'; // los estilos parten de ahí
    raiz.dataset.mesa = 'afuera';
    raiz.append(this.mesa);
    d.body.append(raiz);
    this.ventana = w;
    this.poner('afuera');
    w.addEventListener('resize', this.alCambiar);
    w.addEventListener('keydown', this.teclas);
    w.addEventListener('pagehide', () => this.unir()); // la cerraron
    void d.fonts.ready.then(this.alCambiar);
    w.focus();
  }

  /** Devuelve la mesa a la ventana de la línea. */
  unir(): void {
    const w = this.ventana;
    if (!w) return;
    this.ventana = null;
    this.aviso.after(this.mesa);
    this.poner('expandida');
    if (!w.closed) w.close();
  }

  /** Llamar una vez por cuadro: por si la otra ventana se cerró sin avisar. */
  revisar(): void {
    if (this.ventana?.closed) this.unir();
  }
}
