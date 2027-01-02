// La HMI: la escena arriba y una mesa de control abajo, con el mando de la reproducción, el
// registrador de estaciones y el histograma de pesos. La mesa empieza comprimida en una barra (plegable.ts). Los guiones sin la sección `plc` se ven sin
// el registrador, y los que no pesan, sin el histograma.

import { enlace, idioma, recordar, tr } from '../idioma';
import type { Encabezado, TorreGuion } from '../reproductor/guion';
import { contadores, enTorre } from '../reproductor/movimientos';
import { pasoEn } from '../reproductor/plc';
import type { Reloj } from '../reproductor/reloj';
import { cuentas as cuentasRompecabezas } from '../reproductor/rompecabezas';
import { hitos, hitoVecino, kitsUltimoMinuto, type TipoHito } from '../reproductor/resumen';
import { Acomodo } from './acomodo';
import { Ayuda } from './ayuda';
import { Bandejas } from './bandejas';
import { delGuion } from './del-guion';
import { Pesos } from './pesos';
import { Plegable } from './plegable';
import { Registrador } from './registrador';
import { crear, escribir, minutos } from './util';

const NOMBRE_HITO: Record<TipoHito, string> = {
  rechazo: tr('Box rejected', 'Caja rechazada'),
  danada: tr('Box rejected by the camera', 'Caja rechazada por la cámara'),
  interrumpido: tr('Weighing interrupted by the stop', 'Pesaje interrumpido por la parada'),
  pack: tr('Pack rejected', 'Pack rechazado'),
  cierre: tr('Case closed', 'Caja de envío cerrada'),
  palet: tr('Pallet complete', 'Palet completo'),
  bandejas: tr('Tower running low on trays', 'Quedan pocas bandejas en la torre'),
  parada: tr('Emergency stop', 'Parada de emergencia'),
  marcha: tr('Running again', 'Vuelve la marcha'),
};
const PASOS = [
  ['parada', tr('Everything stops', 'Frena todo')],
  ['liberada', tr('The button is released', 'Se suelta el pulsador')],
  ['rearmada', tr('The line is reset', 'Se rearma')],
  ['arrancando', tr('Running again', 'Vuelve la marcha')],
] as const;
const VELOCIDADES = [0.25, 0.5, 1, 2, 4];

interface Universo {
  nombre: string;
  titulo: string;
  descripcion: string;
  en: { titulo: string; descripcion: string };
  duracion_s: number;
}

export class Mesa {
  /** Donde va el dibujo de la línea. */
  readonly escena = crear('div', 'escena');
  /** Lo que hace el botón de la torre; lo pone quien arma la escena. */
  alVerTorre: (si: boolean) => void = () => undefined;
  readonly registrador?: Registrador;
  private readonly pesos?: Pesos;
  private readonly bandejas?: Bandejas;
  private readonly numeros: { el: HTMLElement; valor: (t: number) => number }[] = [];
  private readonly torre?: { par: HTMLElement; texto: HTMLElement };
  private readonly marcha: HTMLButtonElement;
  private readonly barra: HTMLInputElement;
  private readonly tiempo: HTMLElement;
  private readonly aviso: HTMLElement;
  private readonly diagnostico: HTMLElement;
  private readonly ayuda: Ayuda;
  private readonly mesa: HTMLElement;
  private readonly plegable: Plegable;
  private paso = 'marcha';
  private cuadros = 0;
  private desde = performance.now();
  fpsMedidos = 0;

  constructor(private readonly app: HTMLElement, private readonly reloj: Reloj, private readonly enc: Encabezado, private readonly bytes: number) {
    app.append(this.escena);
    if (enc.packs) app.dataset.modo = 'pack';
    if (enc.torre) app.dataset.modo = 'torre';
    if (enc.danadas) app.dataset.danadas = '';
    app.insertAdjacentHTML(
      'beforeend',
      `<div class="universo">
         <h1></h1><button type="button" class="enlace" aria-expanded="false" hidden>${tr('Change', 'Cambiar')}</button>
         <ul hidden></ul>
       </div>
       <dl class="cuentas"></dl>
       <div class="aviso" hidden role="status"><strong>${tr('Emergency stop', 'Parada de emergencia')}</strong><ol></ol></div>
       <div class="diagnostico"><output hidden></output><button type="button" class="enlace" aria-expanded="false">${tr('Diagnostics', 'Diagnóstico')}</button></div>
       <section class="mesa" aria-label="${tr('Control desk', 'Mesa de control')}">
         <div class="mando">
           <button type="button" class="tecla marcha"></button>
           <button type="button" class="tecla salto" data-hacia="-1" aria-label="${tr('Go to the previous event', 'Ir al suceso anterior')}" title="${tr('Previous event', 'Suceso anterior')}"><svg viewBox="0 0 16 16"><path d="M3 2v12M13 2 5 8l8 6z"/></svg></button>
           <button type="button" class="tecla salto" data-hacia="1" aria-label="${tr('Go to the next event', 'Ir al suceso siguiente')}" title="${tr('Next event', 'Suceso siguiente')}"><svg viewBox="0 0 16 16"><path d="M13 2v12M3 2l8 6-8 6z"/></svg></button>
           <div class="barra"><div class="marcas" aria-hidden="true"></div><input type="range" name="tiempo" min="0" max="${reloj.duracion}" step="0.01" value="0" aria-label="${tr('Time', 'Tiempo')}" /></div>
           <span class="tiempo"></span>
           <select class="tecla" name="velocidad" aria-label="${tr('Speed', 'Velocidad')}">${VELOCIDADES.map((v) => `<option value="${v}"${v === reloj.velocidad ? ' selected' : ''}>×${String(v).replace('.', tr('.', ','))}</option>`).join('')}</select>
         </div>
         <nav class="solapas" aria-label="${tr('Panels', 'Paneles')}"></nav>
       </section>`,
    );
    this.marcha = this.$('.marcha');
    this.barra = this.$('.barra input');
    this.tiempo = this.$('.tiempo');
    this.aviso = this.$('.aviso');
    this.diagnostico = this.$('.diagnostico output');
    const mesa = (this.mesa = this.$('.mesa'));
    if (enc.plc) mesa.append((this.registrador = new Registrador(enc.plc, reloj.duracion)).raiz);
    if (enc.pesajes && enc.config) mesa.append((this.pesos = new Pesos(enc)).raiz);
    if (enc.acomodo && enc.config) mesa.append(new Acomodo(enc.acomodo, enc.config, enc.final?.kits_por_caja).raiz);
    if (enc.rompecabezas) mesa.append((this.bandejas = new Bandejas(enc, enc.rompecabezas)).raiz);
    this.$('.aviso ol').append(...PASOS.map(([, texto]) => crear('li', '', texto)));
    if (enc.pesajes) this.armarCuentas();
    if (enc.torre) {
      this.torre = this.armarTorre(enc.torre);
      this.armarVista();
    }
    const teclas = this.armarMando();
    this.armarSolapas();
    this.armarDiagnostico();
    this.plegable = new Plegable(app, mesa, teclas, () => this.registrador?.medir());
    this.$('.mando').append(this.plegable.botones);
    this.ayuda = new Ayuda(app, () => this.prestar());
    // el enlace al código lo pide la licencia (AGPL-3.0, sección 13)
    const codigo = crear('a', 'enlace', tr('Code', 'Código'));
    codigo.href = 'https://github.com/FranciscoCano2/packaging-line';
    codigo.target = '_blank';
    codigo.rel = 'noopener';
    codigo.title = tr('Source code on GitHub, AGPL-3.0 licence', 'Código fuente en GitHub, con licencia AGPL-3.0');
    this.$('.universo ul').before(this.ayuda.boton, codigo, this.otroIdioma());
    this.armarUniversos().catch(() => undefined); // sin catálogo queda el nombre del guion
  }

  /** El enlace a esta misma página en el otro idioma, escrito en ese idioma. */
  private otroIdioma(): HTMLAnchorElement {
    const otro = tr('es', 'en');
    const a = crear('a', 'enlace idioma');
    a.append(crear('span', '', tr('Español', 'English')), crear('span', 'corto', otro.toUpperCase())); // en el celular, el corto
    a.ariaLabel = tr('Español', 'English');
    a.href = enlace(this.enc.universo, otro);
    a.lang = a.hreflang = otro;
    a.addEventListener('click', () => {
      const { t, velocidad, reproduciendo } = this.reloj;
      recordar(otro, { guion: this.enc.universo, t, velocidad, reproduciendo });
    });
    return a;
  }

  /** La ventana donde está la mesa, si no es la de la línea. */
  get ventana(): Window | null {
    return this.plegable.ventana;
  }

  /** Para la ayuda: la mesa vuelve a esta ventana, y cada paso abre el panel que explica. Al terminar queda como estaba. */
  private prestar(): { ver: (panel: string) => void; devolver: () => void } {
    this.plegable.unir();
    const { estado } = this.plegable;
    const panel = this.mesa.dataset.ver;
    return {
      ver: (cual) => {
        if (this.plegable.estado === 'comprimida') this.plegable.poner('expandida', false);
        this.ver(cual);
      },
      devolver: () => {
        if (this.plegable.estado !== estado) this.plegable.poner(estado, false);
        if (panel) this.ver(panel);
      },
    };
  }

  private $<T extends HTMLElement>(sel: string): T {
    return this.app.querySelector<T>(sel)!;
  }

  private armarCuentas(): void {
    const c = contadores(this.enc);
    const cuentas: [string, (t: number) => number, string?][] = [
      [tr('boxes weighed', 'cajas pesadas'), (t) => c(t).aceptadas + c(t).rechazadas],
      [tr('rejected', 'rechazadas'), (t) => c(t).rechazadas],
    ];
    if (this.enc.danadas) cuentas.push([tr('of them damaged', 'de ellas, dañadas'), (t) => c(t).danadas ?? 0]);
    if (this.enc.plc?.pesajes_interrumpidos.length) cuentas.push([tr('weighings interrupted', 'pesajes interrumpidos'), (t) => c(t).interrumpidas ?? 0, 'extra']);
    if (this.enc.packs) cuentas.push(['packs', (t) => c(t).packs ?? 0], [tr('packs rejected', 'packs rechazados'), (t) => c(t).packsRechazados ?? 0]);
    if (this.enc.rompecabezas) {
      const r = cuentasRompecabezas(this.enc.rompecabezas);
      cuentas.push([tr('trays', 'bandejas'), (t) => r(t).salieron]);
      // con las dañadas no entran las dos cuentas al lado del título
      if (!this.enc.danadas) cuentas.push([tr('different layouts', 'dibujos distintos'), (t) => r(t).dibujos]);
    } else if (this.enc.delta) cuentas.push(['kits', (t) => c(t).kits ?? 0], [tr('kits in the last minute', 'kits en el último minuto'), kitsUltimoMinuto(this.enc), 'extra']);
    if (this.enc.final) cuentas.push([tr('cases closed', 'cajas de envío'), (t) => c(t).cajasEnvio ?? 0], [tr('pallets', 'palets'), (t) => c(t).palets ?? 0]);
    for (const [texto, valor, clase] of cuentas) this.agregarCuenta(texto, valor, clase);
  }

  private agregarCuenta(texto: string, valor: (t: number) => number, clase?: string): { par: HTMLElement; texto: HTMLElement } {
    const el = crear('dd');
    const par = crear('div', clase);
    const dt = crear('dt', '', texto);
    par.append(el, dt);
    this.$('.cuentas').append(par);
    this.numeros.push({ el, valor });
    return { par, texto: dt };
  }

  /** Lo que queda en la torre de bandejas. No es una cuenta que crece: baja, avisa y se repone. */
  private armarTorre(torre: TorreGuion): { par: HTMLElement; texto: HTMLElement } {
    return this.agregarCuenta('', (t) => enTorre(torre, t).quedan, 'torre');
  }

  /** El botón que acerca la vista a la torre, que desde afuera queda tapada por las cintas. */
  private armarVista(): void {
    const boton = crear('button', 'tecla vista', tr('View the tower', 'Ver la torre'));
    boton.type = 'button';
    let cerca = false;
    boton.addEventListener('click', () => {
      cerca = !cerca;
      boton.textContent = cerca ? tr('View the whole line', 'Ver toda la línea') : tr('View the tower', 'Ver la torre');
      this.alVerTorre(cerca);
    });
    this.escena.append(boton);
  }

  /** Devuelve lo que hace el teclado, que vale también en la otra ventana. */
  private armarMando(): (e: KeyboardEvent) => void {
    const { reloj, barra } = this;
    const alternar = (): boolean => (reloj.reproduciendo = !reloj.reproduciendo);
    this.marcha.addEventListener('click', alternar);
    const teclas = (e: KeyboardEvent): void => {
      if (e.code !== 'Space' || (e.target as HTMLElement).closest('button, select, a')) return;
      e.preventDefault();
      alternar();
    };
    addEventListener('keydown', teclas);
    barra.addEventListener('input', () => reloj.saltar(Number(barra.value)));
    const SALTOS: Record<string, number> = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1, PageDown: -10, PageUp: 10 }; // s
    barra.addEventListener('keydown', (e) => {
      const ds = SALTOS[e.key];
      if (!ds) return;
      e.preventDefault();
      reloj.saltar(Math.min(Math.max(reloj.t + ds, 0), reloj.duracion));
    });
    const lista = hitos(this.enc);
    for (const b of this.app.querySelectorAll<HTMLButtonElement>('.salto')) {
      b.addEventListener('click', () => {
        const h = hitoVecino(lista, reloj.t, b.dataset.hacia === '1' ? 1 : -1, reloj.reproduciendo ? reloj.velocidad : undefined);
        if (h) reloj.saltar(h.t);
      });
    }
    const vel = this.$<HTMLSelectElement>('.mando select');
    vel.addEventListener('change', () => (reloj.velocidad = Number(vel.value)));
    for (const h of lista) {
      if (h.tipo === 'marcha') continue; // está a la vista en el registrador
      const m = crear('i', `marca ${h.tipo}`);
      m.style.left = `${(100 * h.t) / reloj.duracion}%`;
      m.title = `${NOMBRE_HITO[h.tipo]}${h.detalle ? tr(`: ${delGuion(h.detalle)}`, `${h.tipo === 'danada' ? ':' : ''} ${h.detalle}`) : ''}, ${minutos(h.t)}`;
      this.$('.marcas').append(m);
    }
    return teclas;
  }

  /** En el celular se ve un panel por vez. */
  private armarSolapas(): void {
    const paneles: [string, string][] = [];
    if (this.registrador) paneles.push(['estaciones', tr('Stations', 'Estaciones')]);
    if (this.pesos) paneles.push(['pesos', tr('Weights', 'Pesos')]);
    if (this.enc.acomodo) paneles.push(['acomodo', tr('Packing', 'Acomodo')]);
    if (this.bandejas) paneles.unshift(['en-armado', tr('Trays', 'Bandejas')]);
    if (!paneles.length) return;
    const nav = this.$('.solapas');
    for (const [clave, texto] of paneles) {
      const b = crear('button', '', texto);
      b.type = 'button';
      b.dataset.ver = clave;
      b.addEventListener('click', () => this.ver(clave));
      nav.append(b);
    }
    this.ver(paneles[0][0]);
  }

  private ver(cual: string): void {
    this.mesa.dataset.ver = cual;
    for (const b of this.mesa.querySelectorAll<HTMLElement>('.solapas button')) b.setAttribute('aria-pressed', String(b.dataset.ver === cual));
  }

  private armarDiagnostico(): void {
    const boton = this.$('.diagnostico button');
    boton.addEventListener('click', () => {
      this.diagnostico.hidden = !this.diagnostico.hidden;
      boton.setAttribute('aria-expanded', String(!this.diagnostico.hidden));
    });
  }

  private async armarUniversos(): Promise<void> {
    const titulo = this.$('.universo h1');
    const resp = await fetch('./catalogo.json');
    const catalogo = resp.ok ? ((await resp.json()) as Universo[]) : [];
    const universos = catalogo.map((u) => (idioma === 'en' ? { ...u, ...u.en } : u));
    // el nombre del archivo, solo si el catálogo no trae el título: si no, se vería un instante al cargar
    titulo.textContent = universos.find((u) => u.nombre === this.enc.universo)?.titulo ?? this.enc.universo;
    if (!universos.length) return;
    const lista = this.$('.universo ul');
    for (const u of universos) {
      const a = crear('a');
      a.href = enlace(u.nombre);
      a.append(crear('b', '', u.titulo), crear('span', '', `${Math.round(u.duracion_s / 60)} min`), crear('p', '', u.descripcion));
      if (u.nombre === this.enc.universo) a.setAttribute('aria-current', 'page');
      const li = crear('li');
      li.append(a);
      lista.append(li);
    }
    const boton = this.$('.universo button');
    boton.hidden = false;
    const mostrar = (si: boolean): void => {
      lista.hidden = !si;
      boton.setAttribute('aria-expanded', String(si));
    };
    boton.addEventListener('click', () => mostrar(!!lista.hidden));
    addEventListener('pointerdown', (e) => {
      if (!(e.target as HTMLElement).closest('.universo')) mostrar(false);
    });
    addEventListener('keydown', (e) => {
      if (e.key !== 'Escape' || lista.hidden) return;
      mostrar(false);
      boton.focus();
    });
  }

  /** Llamar una vez por cuadro. */
  actualizar(ahora: number, visibles: number): void {
    const { reloj } = this;
    const t = reloj.t;
    for (const n of this.numeros) escribir(n.el, String(n.valor(t)));
    if (this.torre) {
      const { pocas } = enTorre(this.enc.torre!, t);
      escribir(this.torre.texto, pocas ? tr('running low on trays', 'quedan pocas bandejas') : tr('trays in the tower', 'bandejas en la torre'));
      this.torre.par.classList.toggle('alerta', pocas);
    }
    escribir(this.tiempo, `${minutos(t)} ${tr('of', 'de')} ${minutos(reloj.duracion)}`);
    escribir(this.marcha, reloj.reproduciendo ? tr('Pause', 'Pausar') : tr('Play', 'Reproducir'));
    if (Math.abs(Number(this.barra.value) - t) > 0.02) this.barra.value = String(t);
    if (this.barra.getAttribute('aria-valuetext') !== minutos(t)) this.barra.setAttribute('aria-valuetext', minutos(t));
    this.avisar(pasoEn(this.enc.plc, t));
    this.plegable.revisar();
    if (this.plegable.estado !== 'comprimida') {
      this.pesos?.actualizar(t);
      this.registrador?.actualizar(t);
      this.bandejas?.actualizar(t);
    }
    this.ayuda.actualizar();

    this.cuadros++;
    if (ahora - this.desde >= 500) {
      this.fpsMedidos = (this.cuadros * 1000) / (ahora - this.desde);
      this.cuadros = 0;
      this.desde = ahora;
      if (!this.diagnostico.hidden) {
        escribir(this.diagnostico, `${this.fpsMedidos.toFixed(0)} fps, ${visibles} ${tr('boxes in the scene, recording of', 'cajas en escena, guion de')} ${(this.bytes / 1000).toFixed(0)} kB`);
      }
    }
  }

  private avisar(paso: string): void {
    if (paso === this.paso) return;
    this.paso = paso;
    this.aviso.hidden = paso === 'marcha';
    const k = PASOS.findIndex(([p]) => p === (paso === 'frenando' ? 'parada' : paso));
    this.aviso.querySelectorAll('li').forEach((li, i) => {
      li.classList.toggle('hecho', i < k);
      if (i === k) li.setAttribute('aria-current', 'step');
      else li.removeAttribute('aria-current');
    });
  }
}
