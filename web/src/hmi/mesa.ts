// Propuesta de HMI (F3), se abre con ?hmi=nueva: la escena arriba y una mesa de control abajo. El
// centro es el registrador: una franja por estación que corre en el tiempo, con lo que pasó a la
// izquierda de la línea de "ahora" y lo que viene a la derecha.

import type { Encabezado } from '../reproductor/guion';
import { contadores, ultimoHasta } from '../reproductor/movimientos';
import { activa, estados, pasoEn, type Estado } from '../reproductor/plc';
import type { Reloj } from '../reproductor/reloj';
import { histograma, hitos, hitoVecino, kitsUltimoMinuto, type TipoHito } from '../reproductor/resumen';

const NOMBRE_ESTADO: Record<Estado, string> = { trabajando: 'Trabajando', espera: 'Espera', bloqueada: 'Bloqueada', falla: 'Falla', parada: 'Parada' };
const NOMBRE_HITO: Record<TipoHito, string> = { rechazo: 'Caja rechazada', cierre: 'Caja de envío cerrada', palet: 'Palet completo', parada: 'Parada de emergencia', marcha: 'Vuelve la marcha' };
const PASOS = [
  ['parada', 'Frena todo'],
  ['liberada', 'Se suelta el pulsador'],
  ['rearmada', 'Se rearma'],
  ['arrancando', 'Vuelve la marcha'],
] as const;
const ESCALA = 20; // px, alto de la escala del registrador
const VELOCIDADES = [0.25, 0.5, 1, 2, 4];

interface Universo {
  nombre: string;
  titulo: string;
  descripcion: string;
  duracion_s: number;
}

const reloj_ = (s: number): string => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
const crear = <K extends keyof HTMLElementTagNameMap>(tag: K, clase = '', texto = ''): HTMLElementTagNameMap[K] => {
  const e = document.createElement(tag);
  if (clase) e.className = clase;
  e.textContent = texto;
  return e;
};

export class Mesa {
  readonly escena = crear('div', 'escena');
  private readonly raiz: HTMLElement;
  private readonly lienzo = crear('canvas', 'registro');
  private readonly filas: { fila: HTMLButtonElement; estado: HTMLElement; motivo: HTMLElement }[] = [];
  private readonly senales: { fila: HTMLElement; estacion: string; flancos: number[] }[] = [];
  private readonly numeros: { el: HTMLElement; valor: (t: number) => number }[] = [];
  private readonly enc: Encabezado;
  private readonly estadosEn;
  private readonly histogramaEn;
  private abierta: string | null = null;
  private colores: Record<string, string> = {};
  private vistos = '';
  private pesajes = -1;
  private pasoVisto = '';
  private cuadros = 0;
  private desde = performance.now();
  private readonly $: (sel: string) => HTMLElement;

  constructor(app: HTMLElement, private readonly reloj: Reloj, enc: Encabezado, private readonly bytes: number) {
    this.enc = enc;
    this.raiz = app;
    app.classList.add('mesa-raiz');
    this.$ = (sel) => app.querySelector<HTMLElement>(sel)!;
    app.append(this.escena);
    app.insertAdjacentHTML(
      'beforeend',
      `<div class="universo">
         <button type="button" class="universo-boton" aria-expanded="false"><span class="universo-titulo"></span><span class="universo-cambiar">Cambiar</span></button>
         <ul class="universo-lista" hidden></ul>
       </div>
       <dl class="cuentas"></dl>
       <div class="aviso" hidden role="status"><strong>Parada de emergencia</strong><ol></ol></div>
       <section class="mesa" aria-label="Mesa de control">
         <div class="mando">
           <button type="button" class="tecla marcha"></button>
           <button type="button" class="tecla salto" data-hacia="-1" aria-label="Ir al suceso anterior" title="Suceso anterior"><svg viewBox="0 0 16 16"><path d="M3 2v12M13 2 5 8l8 6z"/></svg></button>
           <button type="button" class="tecla salto" data-hacia="1" aria-label="Ir al suceso siguiente" title="Suceso siguiente"><svg viewBox="0 0 16 16"><path d="M13 2v12M3 2l8 6-8 6z"/></svg></button>
           <div class="barra"><div class="marcas"></div><input type="range" min="0" max="${reloj.duracion}" step="0.01" aria-label="Tiempo" /></div>
           <output class="tiempo"></output>
           <select class="tecla" aria-label="Velocidad">${VELOCIDADES.map((v) => `<option value="${v}"${v === 1 ? ' selected' : ''}>×${String(v).replace('.', ',')}</option>`).join('')}</select>
         </div>
         <nav class="solapas"><button type="button" data-ver="estaciones" aria-pressed="true">Estaciones</button><button type="button" data-ver="pesos" aria-pressed="false">Pesos</button><button type="button" data-ver="nada" aria-pressed="false">Solo la línea</button></nav>
         <div class="estaciones"><div class="lista"></div><div class="papel"></div></div>
         <figure class="pesos"><figcaption>Peso de las cajas<small>desvíos respecto del peso nominal</small></figcaption><div class="grafico"></div><p class="leyenda"></p></figure>
       </section>`,
    );
    this.estadosEn = estados(enc.plc!);
    this.histogramaEn = histograma(enc);
    this.inicios = enc.plc!.estaciones.map((e) => e.cambios.map((c) => c[0]));
    this.armarEstaciones();
    this.armarCuentas();
    this.armarMando();
    void this.armarUniversos();
    this.$('.aviso ol').append(...PASOS.map(([, texto]) => crear('li', '', texto)));
    const css = getComputedStyle(app);
    for (const c of ['trabajando', 'espera', 'bloqueada', 'falla', 'parada', 'tinta', 'tinta-2', 'papel', 'raya']) this.colores[c] = css.getPropertyValue(`--${c}`).trim();
  }

  private armarEstaciones(): void {
    const lista = this.$('.lista');
    for (const e of this.enc.plc!.estaciones) {
      const fila = crear('button', 'fila');
      fila.type = 'button';
      fila.setAttribute('aria-expanded', 'false');
      const estado = crear('span', 'estado');
      const motivo = crear('span', 'motivo');
      fila.append(crear('span', 'nombre', e.titulo), estado, motivo);
      fila.addEventListener('click', () => this.abrir(this.abierta === e.nombre ? null : e.nombre));
      lista.append(fila);
      this.filas.push({ fila, estado, motivo });
      for (const s of this.enc.plc!.senales.filter((x) => x.estacion === e.nombre)) {
        const f = crear('div', 'fila senal');
        f.hidden = true;
        f.title = s.descripcion;
        f.append(crear('span', 'nombre', s.descripcion));
        lista.append(f);
        this.senales.push({ fila: f, estacion: e.nombre, flancos: s.flancos });
      }
    }
    this.$('.papel').append(this.lienzo);
  }

  /** Muestra las señales de una estación debajo de su fila. */
  abrir(nombre: string | null): void {
    this.abierta = nombre;
    this.enc.plc!.estaciones.forEach((e, k) => this.filas[k].fila.setAttribute('aria-expanded', String(e.nombre === nombre)));
    for (const s of this.senales) s.fila.hidden = s.estacion !== nombre;
  }

  private armarCuentas(): void {
    const c = contadores(this.enc);
    const cuentas: [string, (t: number) => number][] = [
      ['cajas pesadas', (t) => c(t).aceptadas + c(t).rechazadas],
      ['rechazadas', (t) => c(t).rechazadas],
    ];
    if (this.enc.kits) cuentas.push(['kits', (t) => c(t).kits ?? 0], ['kits en el último minuto', kitsUltimoMinuto(this.enc)]);
    if (this.enc.final) cuentas.push(['cajas de envío', (t) => c(t).cajasEnvio ?? 0], ['palets', (t) => c(t).palets ?? 0]);
    for (const [texto, valor] of cuentas) {
      const el = crear('dd');
      const par = crear('div', texto.includes('minuto') ? 'ritmo' : '');
      par.append(el, crear('dt', '', texto));
      this.$('.cuentas').append(par);
      this.numeros.push({ el, valor });
    }
  }

  private armarMando(): void {
    const marcha = this.$('.marcha') as HTMLButtonElement;
    const barra = this.$('.barra input') as HTMLInputElement;
    const lista = hitos(this.enc);
    marcha.addEventListener('click', () => (this.reloj.reproduciendo = !this.reloj.reproduciendo));
    barra.addEventListener('input', () => this.reloj.saltar(Number(barra.value)));
    for (const b of this.raiz.querySelectorAll<HTMLButtonElement>('.salto'))
      b.addEventListener('click', () => {
        const h = hitoVecino(lista, this.reloj.t, b.dataset.hacia === '1' ? 1 : -1);
        if (h) this.reloj.saltar(h.t);
      });
    const vel = this.$('select') as HTMLSelectElement;
    vel.addEventListener('change', () => (this.reloj.velocidad = Number(vel.value)));
    for (const h of lista.filter((x) => x.tipo !== 'marcha')) {
      const m = crear('i', `marca ${h.tipo}`);
      m.style.left = `${(100 * h.t) / this.reloj.duracion}%`;
      m.title = `${NOMBRE_HITO[h.tipo]}, ${reloj_(h.t)}`;
      this.$('.marcas').append(m);
    }
    for (const b of this.raiz.querySelectorAll<HTMLButtonElement>('.solapas button'))
      b.addEventListener('click', () => {
        this.raiz.dataset.ver = b.dataset.ver;
        for (const o of this.raiz.querySelectorAll('.solapas button')) o.setAttribute('aria-pressed', String(o === b));
      });
    this.raiz.dataset.ver = 'estaciones';
  }

  private async armarUniversos(): Promise<void> {
    const boton = this.$('.universo-boton');
    const lista = this.$('.universo-lista');
    this.$('.universo-titulo').textContent = this.enc.universo;
    const universos = (await (await fetch('./catalogo.json')).json()) as Universo[];
    for (const u of universos) {
      const a = crear('a');
      a.href = `?guion=${encodeURIComponent(u.nombre)}&hmi=nueva`;
      a.append(crear('b', '', u.titulo), crear('span', 'dura', `${Math.round(u.duracion_s / 60)} min`), crear('span', 'describe', u.descripcion));
      if (u.nombre === this.enc.universo) {
        a.setAttribute('aria-current', 'page');
        this.$('.universo-titulo').textContent = u.titulo;
      }
      const li = crear('li');
      li.append(a);
      lista.append(li);
    }
    boton.addEventListener('click', () => {
      lista.hidden = !lista.hidden;
      boton.setAttribute('aria-expanded', String(!lista.hidden));
    });
  }

  /** Una vez por cuadro. El texto se toca solo cuando cambia. */
  actualizar(ahora: number, visibles: number): void {
    const t = this.reloj.t;
    const est = this.estadosEn(t);
    const firma = est.map((e) => e.estado + e.motivo).join('|');
    if (firma !== this.vistos) {
      this.vistos = firma;
      est.forEach((e, k) => {
        const f = this.filas[k];
        f.fila.dataset.estado = e.estado;
        f.estado.textContent = NOMBRE_ESTADO[e.estado];
        f.motivo.textContent = e.motivo;
      });
    }
    for (const n of this.numeros) {
      const v = String(n.valor(t));
      if (n.el.textContent !== v) n.el.textContent = v;
    }
    const texto = `${reloj_(t)} de ${reloj_(this.reloj.duracion)}`;
    const salida = this.$('.tiempo');
    if (salida.textContent !== texto) salida.textContent = texto;
    (this.$('.barra input') as HTMLInputElement).value = String(t);
    const marcha = this.$('.marcha');
    const rotulo = this.reloj.reproduciendo ? 'Pausar' : 'Reproducir';
    if (marcha.textContent !== rotulo) marcha.textContent = rotulo;

    const paso = pasoEn(this.enc.plc, t);
    if (paso !== this.pasoVisto) {
      this.pasoVisto = paso;
      this.$('.aviso').hidden = paso === 'marcha';
      const k = PASOS.findIndex(([p]) => p === (paso === 'frenando' ? 'parada' : paso));
      this.raiz.querySelectorAll('.aviso li').forEach((li, i) => {
        li.classList.toggle('hecho', i < k);
        li.toggleAttribute('aria-current', i === k);
      });
    }
    this.dibujarPesos(t);
    this.dibujarRegistro(t);

    this.cuadros++;
    if (ahora - this.desde >= 500) {
      const fps = (this.cuadros * 1000) / (ahora - this.desde);
      this.raiz.dataset.diagnostico = `${fps.toFixed(0)} fps, ${visibles} cajas, ${(this.bytes / 1000).toFixed(0)} kB`;
      this.cuadros = 0;
      this.desde = ahora;
    }
  }

  private dibujarRegistro(t: number): void {
    const c = this.lienzo;
    const caja = c.parentElement!;
    const w = caja.clientWidth;
    const h = caja.clientHeight;
    if (!w || !h) return;
    const dpr = Math.min(devicePixelRatio, 2);
    if (c.width !== Math.round(w * dpr) || c.height !== Math.round(h * dpr)) {
      c.width = Math.round(w * dpr);
      c.height = Math.round(h * dpr);
    }
    const g = c.getContext('2d')!;
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, w, h);
    const porSegundo = w < 260 ? 7 : 14; // px
    const ahora = Math.round(w * 0.68);
    const t0 = t - ahora / porSegundo;
    const t1 = t + (w - ahora) / porSegundo;
    const x = (s: number): number => ahora + (s - t) * porSegundo;
    // escala: segundos antes y después de ahora
    g.font = `12px ${getComputedStyle(this.raiz).fontFamily}`;
    g.textAlign = 'center';
    for (let s = -Math.floor(ahora / porSegundo / 10) * 10; s <= (w - ahora) / porSegundo; s += 10) {
      const xs = Math.round(ahora + s * porSegundo);
      g.fillStyle = this.colores.raya;
      if (s) g.fillRect(xs, ESCALA, 1, h);
      if (xs < 22 || xs > w - 22) continue;
      g.fillStyle = this.colores['tinta-2'];
      g.fillText(s ? `${s < 0 ? '−' : '+'}${Math.abs(s)} s` : 'ahora', xs, 14);
    }

    const tope = this.lienzo.getBoundingClientRect().top;
    const linea = (el: HTMLElement): [number, number] => {
      const r = el.getBoundingClientRect();
      return [r.top - tope, r.height];
    };
    const alto: Record<Estado, number> = { trabajando: 0.62, espera: 0.1, bloqueada: 0.34, falla: 0.86, parada: 0.86 };
    this.enc.plc!.estaciones.forEach((e, k) => {
      const [y, a] = linea(this.filas[k].fila);
      const ts = e.cambios;
      let i = Math.max(ultimoHasta(this.inicios[k], t0), 0);
      for (; i < ts.length && ts[i][0] < t1; i++) {
        const desde = Math.max(ts[i][0], t0, 0);
        const hasta = Math.min(i + 1 < ts.length ? ts[i + 1][0] : this.reloj.duracion, t1);
        const estado = ts[i][1];
        const grueso = Math.max(2, Math.round(a * alto[estado]));
        g.fillStyle = this.colores[estado];
        g.fillRect(x(desde), y + a * 0.86 - grueso, Math.max(x(hasta) - x(desde) - (hasta - desde > 0.2 ? 1 : 0), 0.5), grueso);
      }
    });
    g.strokeStyle = this.colores.tinta;
    g.lineWidth = 1.25;
    for (const s of this.senales) {
      if (s.fila.hidden) continue;
      const [y, a] = linea(s.fila);
      const nivel = (on: boolean): number => Math.round(y + a * (on ? 0.22 : 0.78)) + 0.5;
      let on = activa(s.flancos, Math.max(t0, 0));
      g.beginPath();
      g.moveTo(x(Math.max(t0, 0)), nivel(on));
      for (let i = ultimoHasta(s.flancos, Math.max(t0, 0)) + 1; i < s.flancos.length && s.flancos[i] < t1; i++) {
        g.lineTo(x(s.flancos[i]), nivel(on));
        on = !on;
        g.lineTo(x(s.flancos[i]), nivel(on));
      }
      g.lineTo(x(Math.min(t1, this.reloj.duracion)), nivel(on));
      g.stroke();
    }
    // lo que todavía no pasó, velado
    g.fillStyle = this.colores.papel;
    g.globalAlpha = 0.62;
    g.fillRect(ahora, ESCALA, w - ahora, h);
    g.globalAlpha = 1;
    g.fillStyle = this.colores.tinta;
    g.fillRect(ahora - 1, ESCALA, 2, h);
  }

  private dibujarPesos(t: number): void {
    const n = ultimoHasta((this.tiempos ??= (this.enc.pesajes ?? []).map((p) => p[0])), t);
    if (n === this.pesajes) return;
    this.pesajes = n;
    const h = this.histogramaEn(t);
    const max = Math.max(4, ...h.aceptadas.map((a, k) => a + h.rechazadas[k]));
    const W = 288;
    const H = 132;
    const base = H - 18;
    const px = (z: number): number => ((z - h.desde) / (h.ancho * h.aceptadas.length)) * W;
    const barra = (k: number, n0: number, n1: number, clase: string): string => {
      if (n1 === n0) return '';
      const y = (v: number): number => base - (v / max) * (base - 22);
      const x0 = px(h.desde + k * h.ancho) + 1;
      const ancho = W / h.aceptadas.length - 2;
      const alto = y(n0) - y(n1);
      const r = Math.min(3, alto);
      return `<path class="${clase}" d="M${x0} ${y(n0)}v${-(alto - r)}q0 ${-r} ${r} ${-r}h${ancho - 2 * r}q${r} 0 ${r} ${r}v${alto - r}z"><title>${n1 - n0} ${clase}</title></path>`;
    };
    const cuerpo = h.aceptadas.map((a, k) => barra(k, 0, a, 'aceptadas') + barra(k, a, a + h.rechazadas[k], 'rechazadas')).join('');
    const limites = [-h.limite, h.limite]
      .map((z) => `<line class="limite" x1="${px(z)}" x2="${px(z)}" y1="14" y2="${base}"/><text x="${px(z)}" y="10" text-anchor="middle">${z < 0 ? '−' : '+'}${h.limite} σ</text>`)
      .join('');
    this.$('.grafico').innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Histograma de pesos">${cuerpo}<line class="eje" x1="0" x2="${W}" y1="${base}" y2="${base}"/>${limites}<text x="${px(0)}" y="${H - 4}" text-anchor="middle">nominal</text><text x="0" y="${H - 4}">más liviana</text><text x="${W}" y="${H - 4}" text-anchor="end">más pesada</text></svg>`;
    const suma = (v: number[]): number => v.reduce((s, x) => s + x, 0);
    this.$('.leyenda').innerHTML =
      `<span class="llave aceptadas"></span>${suma(h.aceptadas)} aceptadas <span class="llave rechazadas"></span>${suma(h.rechazadas)} rechazadas` +
      (h.interrumpidas ? `<br>${h.interrumpidas} sin pesaje válido por la parada` : '');
  }
  private tiempos?: number[];
  private readonly inicios: number[][];
}
