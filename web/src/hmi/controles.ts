// HUD y línea de tiempo: fps, tiempo simulado, cajas visibles y tamaño del guion; desde
// F1, contadores de la entrada y el último peso; desde F2, kits y cajas en el pulmón; con la línea completa, cajas de envío y palets. Reproducir, pausar, velocidad y saltar.

import type { Contadores } from '../reproductor/movimientos';
import type { Reloj } from '../reproductor/reloj';

const GRAMOS = new Intl.NumberFormat('es-AR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

const VELOCIDADES = [0.25, 0.5, 1, 2, 4];

export class Controles {
  private readonly fps: HTMLElement;
  private readonly tiempo: HTMLElement;
  private readonly cajas: HTMLElement;
  private readonly barra: HTMLInputElement;
  private readonly boton: HTMLButtonElement;
  private readonly filas: Record<string, HTMLElement> = {};
  private cuadros = 0;
  private desde = performance.now();
  private arrastrando = false;
  fpsMedidos = 0;

  constructor(
    raiz: HTMLElement,
    private readonly reloj: Reloj,
    universo: string,
    bytes: number,
    private readonly contar?: (t: number) => Contadores,
  ) {
    raiz.insertAdjacentHTML(
      'beforeend',
      `<div class="hud">
        <div class="hud-titulo"></div>
        <dl>
          <dt>fps</dt><dd data-id="fps">–</dd>
          <dt>tiempo</dt><dd data-id="tiempo">–</dd>
          <dt>cajas</dt><dd data-id="cajas">–</dd>
          <dt>guion</dt><dd>${(bytes / 1e3).toFixed(1)} kB</dd>
        </dl>
        ${
          contar
            ? `<dl class="hud-contadores">
          <dt>entradas</dt><dd data-id="entradas">–</dd>
          <dt>aceptadas</dt><dd data-id="aceptadas">–</dd>
          <dt>rechazadas</dt><dd data-id="rechazadas">–</dd>
          <dt>último peso</dt><dd data-id="peso">–</dd>
          ${
            contar(0).kits === undefined
              ? ''
              : `<dt>kits</dt><dd data-id="kits">–</dd>
          <dt>en el pulmón</dt><dd data-id="pulmon">–</dd>`
          }${
            contar(0).palets === undefined
              ? ''
              : `<dt>cajas de envío</dt><dd data-id="envio">–</dd>
          <dt>en el palet</dt><dd data-id="palet">–</dd>
          <dt>palets</dt><dd data-id="palets">–</dd>`
          }
        </dl>`
            : ''
        }
      </div>
      <div class="linea-tiempo">
        <button type="button" data-id="boton">Pausa</button>
        <input type="range" data-id="barra" min="0" max="${reloj.duracion}" step="0.01" value="0" aria-label="Tiempo simulado" />
        <select data-id="velocidad" aria-label="Velocidad de reproducción">
          ${VELOCIDADES.map((v) => `<option value="${v}" ${v === 1 ? 'selected' : ''}>×${v}</option>`).join('')}
        </select>
      </div>`,
    );
    raiz.querySelector('.hud-titulo')!.textContent = universo;
    const $ = <T extends HTMLElement>(id: string) => raiz.querySelector(`[data-id="${id}"]`) as T;
    this.fps = $('fps');
    this.tiempo = $('tiempo');
    this.cajas = $('cajas');
    this.barra = $<HTMLInputElement>('barra');
    this.boton = $<HTMLButtonElement>('boton');
    const velocidad = $<HTMLSelectElement>('velocidad');
    for (const id of ['entradas', 'aceptadas', 'rechazadas', 'peso', 'kits', 'pulmon', 'envio', 'palet', 'palets']) {
      const el = raiz.querySelector<HTMLElement>(`[data-id="${id}"]`);
      if (el) this.filas[id] = el;
    }

    this.boton.addEventListener('click', () => {
      reloj.reproduciendo = !reloj.reproduciendo;
      this.boton.textContent = reloj.reproduciendo ? 'Pausa' : 'Reproducir';
    });
    velocidad.addEventListener('change', () => (reloj.velocidad = Number(velocidad.value)));
    this.barra.addEventListener('input', () => {
      this.arrastrando = true;
      reloj.saltar(Number(this.barra.value));
    });
    this.barra.addEventListener('change', () => (this.arrastrando = false));
  }

  /** Llamar una vez por cuadro. */
  actualizar(ahora: number, visibles: number): void {
    this.cuadros++;
    if (ahora - this.desde >= 500) {
      this.fpsMedidos = (this.cuadros * 1000) / (ahora - this.desde);
      this.fps.textContent = this.fpsMedidos.toFixed(0);
      this.cuadros = 0;
      this.desde = ahora;
    }
    this.tiempo.textContent = `${this.reloj.t.toFixed(2)} / ${this.reloj.duracion.toFixed(0)} s`;
    this.cajas.textContent = String(visibles);
    if (!this.arrastrando) this.barra.value = String(this.reloj.t);
    if (this.contar) {
      const c = this.contar(this.reloj.t);
      this.filas.entradas.textContent = String(c.entradas);
      this.filas.aceptadas.textContent = String(c.aceptadas);
      this.filas.rechazadas.textContent = String(c.rechazadas);
      if (c.kits !== undefined) {
        this.filas.kits.textContent = String(c.kits);
        this.filas.pulmon.textContent = String(c.enPulmon);
      }
      if (c.palets !== undefined) {
        this.filas.envio.textContent = String(c.cajasEnvio);
        this.filas.palet.textContent = String(c.enPalet);
        this.filas.palets.textContent = String(c.palets);
      }
      const u = c.ultimoPeso;
      this.filas.peso.textContent = u ? `${u.formato} · ${GRAMOS.format(u.gramos)} g` : '–';
      this.filas.peso.classList.toggle('rechazo', !!u && !u.aceptada);
    }
  }
}
