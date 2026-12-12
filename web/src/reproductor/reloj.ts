// Línea de tiempo: el tiempo simulado avanza con el reloj real por la velocidad elegida.

export class Reloj {
  t = 0;
  velocidad = 1;
  reproduciendo = true;

  constructor(public readonly duracion: number) {}

  /** Avanza con `dtReal` segundos de reloj. Al llegar al final, vuelve a empezar. */
  avanzar(dtReal: number): void {
    if (!this.reproduciendo) return;
    // si la pestaña estuvo oculta, no saltar de golpe
    const dt = Math.min(dtReal, 0.1) * this.velocidad;
    this.t += dt;
    if (this.t >= this.duracion) this.t = 0;
  }

  saltar(t: number): void {
    this.t = Math.min(Math.max(t, 0), this.duracion);
  }
}
