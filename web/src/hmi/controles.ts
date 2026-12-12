// HUD y línea de tiempo de F0: fps, tiempo simulado, cajas visibles y tamaño del guion;
// reproducir, pausar, velocidad y saltar.

import type { Reloj } from '../reproductor/reloj';

const VELOCIDADES = [0.25, 0.5, 1, 2, 4];

export class Controles {
  private readonly fps: HTMLElement;
  private readonly tiempo: HTMLElement;
  private readonly cajas: HTMLElement;
  private readonly barra: HTMLInputElement;
  private readonly boton: HTMLButtonElement;
  private cuadros = 0;
  private desde = performance.now();
  private arrastrando = false;
  fpsMedidos = 0;

  constructor(raiz: HTMLElement, private readonly reloj: Reloj, universo: string, bytes: number) {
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
  }
}
