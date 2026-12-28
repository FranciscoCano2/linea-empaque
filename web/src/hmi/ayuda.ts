// Ayuda: un recorrido por la pantalla que marca cada parte, dice para qué sirve y propone algo para
// probar. La pantalla sigue funcionando mientras tanto: se puede tocar lo que se está explicando.

import { crear, escribir } from './util';

interface Paso {
  titulo: string;
  /** Lo que se marca; el paso se saltea si el guion no lo tiene. */
  donde: string;
  /** Si lo marcado está siempre, lo que tiene que haber para que el paso tenga sentido. */
  requiere?: string;
  /** Panel que hay que tener abierto en el celular. */
  panel?: string;
  /** HTML fijo, escrito acá. */
  texto: string;
  probar?: string;
}

const PASOS: Paso[] = [
  {
    titulo: 'La línea',
    donde: '.escena',
    texto:
      '<p>Es una línea de fin de empaque: las cajas se pesan, un robot delta las acomoda en bandejas, otro robot pasa esas tandas a cajas de envío y el último apila esas cajas en un palet.</p>',
    probar: 'Arrastrá para girar la vista. Acercate con la rueda del mouse o con dos dedos.',
  },
  {
    titulo: 'El modo pack',
    donde: '.escena',
    requiere: '[data-modo="pack"] .escena',
    texto:
      '<p>Después de la balanza, un empujador junta seis cajas iguales y un túnel las envuelve en film. Desde ahí, la línea trabaja con el pack como si fuera una sola caja.</p>' +
      '<p>Una cámara revisa cada pack. Si le falta una caja o tiene el film roto, otro empujador lo saca a una tolva.</p>',
    probar: 'En la barra de abajo, las marcas magenta más altas son packs rechazados. Saltá a una con los botones de suceso, expandí la mesa y seguí la fila “Revisión”: dice el motivo.',
  },
  {
    titulo: 'Los puestos y la torre de bandejas',
    donde: '.escena',
    requiere: '[data-modo="torre"] .escena',
    texto:
      '<p>El delta llena cuatro bandejas a la vez, en el orden que le convenga. Cuando una se completa, un empujador la pasa a la cinta y una horquilla sube la de repuesto.</p>' +
      '<p>Todas las bandejas salen de una sola torre, de a una, por la cinta de abajo. Las que vacía el SCARA se apilan en la otra punta y vuelven a la torre cuando quedan pocas.</p>',
    probar: 'Tocá “Ver la torre”: está entre las dos cintas y por debajo, y ese botón deja translúcido lo que la tapa. Los rombos ámbar de la barra avisan cuando quedan pocas; saltá a uno con los botones de suceso, expandí la mesa y seguí la fila “Torre de bandejas”.',
  },
  {
    titulo: 'La mesa de control',
    donde: '.ventanas',
    texto:
      '<p>Es la barra de abajo. Al expandirla se ve qué hace cada parte de la línea, los pesos y cómo van las cajas.</p>' +
      '<p>En la PC también se puede pasar a otra ventana, para llevarla a otra pantalla y dejar esta entera para la línea. Vuelve con “Volver a unir” o al cerrar esa ventana.</p>',
    probar: 'Tocá “Expandir”, y después “Comprimir”.',
  },
  {
    titulo: 'Las bandejas en armado',
    donde: '.en-armado',
    panel: 'en-armado',
    texto:
      '<p>Son las cuatro bandejas que llena el delta, vistas desde arriba. Cada color es un tamaño de caja, igual que en la línea.</p>' +
      '<p>Con las cajas que tiene a mano, el programa decide cuál tomar, en qué bandeja va, dónde y si la gira. Por eso el dibujo cambia según el orden en que llegan.</p>',
    probar: 'Poné la velocidad en ×4 y mirá cómo cambian los dibujos. Después elegí “Sin planificar”, con las mismas cajas, y compará los huecos que quedan.',
  },
  {
    titulo: 'Elegir qué ver',
    donde: '.universo',
    requiere: '.universo ul li',
    texto: '<p>Cada opción de la lista es una corrida distinta: la línea completa, otras formas de llegar o de acomodar las cajas, el modo pack o una parada de emergencia.</p>',
    probar: 'Tocá “Cambiar” para ver la lista. Al elegir otra corrida, esta ayuda se cierra.',
  },
  {
    titulo: 'Contadores',
    donde: '.cuentas',
    requiere: '.cuentas dd',
    texto: '<p>Lo producido desde el comienzo hasta el instante que estás viendo. Si volvés atrás en el tiempo, también bajan.</p>',
  },
  {
    titulo: 'Reproducción',
    donde: '.mando',
    texto:
      '<p>Pausá, cambiá la velocidad o arrastrá la barra para ir a cualquier momento. La barra espaciadora también pausa.</p>' +
      '<p>Las marcas de la barra son sucesos: magenta, caja o pack rechazado; gris, caja de envío cerrada o palet completo; rombo ámbar, quedan pocas bandejas en la torre; círculo rojo, parada de emergencia.</p>',
    probar: 'Saltá de un suceso a otro con los dos botones de al lado.',
  },
  {
    titulo: 'Estaciones',
    donde: '.estaciones',
    panel: 'estaciones',
    texto:
      '<p>Cada fila es una parte de la línea, con su estado y el motivo:</p><dl>' +
      '<div data-estado="trabajando"><dt class="estado">Trabajando</dt><dd>está haciendo su tarea</dd></div>' +
      '<div data-estado="espera"><dt class="estado">Espera</dt><dd>le falta algo que viene de antes</dd></div>' +
      '<div data-estado="bloqueada"><dt class="estado">Bloqueada</dt><dd>terminó, pero adelante no hay lugar</dd></div>' +
      '<div data-estado="falla"><dt class="estado">Falla</dt><dd>algo no salió como debía</dd></div>' +
      '<div data-estado="parada"><dt class="estado">Parada</dt><dd>hay una emergencia</dd></div></dl>',
    probar: 'Tocá una estación para ver las señales de sus sensores y actuadores.',
  },
  {
    titulo: 'La franja de tiempo',
    donde: '.papel',
    panel: 'estaciones',
    texto:
      '<p>Muestra cómo fue cambiando cada estación. La línea vertical es el instante actual: a la izquierda está lo que ya pasó y a la derecha, más claro, lo que viene.</p>' +
      '<p>Sirve para encontrar dónde se frena la línea: buscá una estación bloqueada y mirá qué hace la siguiente.</p>',
  },
  {
    titulo: 'Peso de las cajas',
    donde: '.pesos',
    panel: 'pesos',
    texto:
      '<p>Cuántas cajas hubo de cada peso, comparado con el que deberían tener. Las líneas punteadas son los límites: lo que queda afuera se rechaza.</p>',
    probar: 'Pasá el mouse por una barra, o tocala, para ver la cantidad exacta.',
  },
  {
    titulo: 'Cómo van las cajas',
    donde: '.acomodo',
    panel: 'acomodo',
    texto:
      '<p>Antes de simular, un programa prueba las cajas (o los packs) en tres posiciones, acostadas, de canto y paradas, y calcula cuántos kits entran en la caja de envío en cada caso. Un kit es lo que el delta arma en una bandeja.</p>' +
      '<p>La línea se arma para la que elige. Si van de canto, un volteador las gira 90° después de la balanza.</p>',
  },
  {
    titulo: 'Qué se puede cambiar',
    donde: '.escena',
    texto:
      '<p>Acá podés cambiar la corrida, el momento, la velocidad de reproducción y el punto de vista.</p>' +
      '<p>La velocidad de las cintas, los tamaños de caja y los movimientos de los robots no se cambian desde esta pantalla: cada corrida se simula antes, con física, y el navegador solo la reproduce.</p>',
  },
];

interface Caja {
  left: number;
  top: number;
  width: number;
  height: number;
}

const AIRE = 12;

/** Dónde poner el cuadro sin tapar lo marcado: abajo, arriba o al costado. Si no entra, del lado con más lugar. */
export function ubicar(marca: Caja, cuadro: { width: number; height: number }, ancho: number, alto: number): { left: number; top: number } {
  const entre = (v: number, max: number): number => Math.max(AIRE, Math.min(v, max - AIRE));
  const left = entre(marca.left, ancho - cuadro.width);
  const top = entre(marca.top, alto - cuadro.height);
  const derecha = marca.left + marca.width;
  const abajo = marca.top + marca.height;
  if (abajo + 2 * AIRE + cuadro.height <= alto) return { left, top: abajo + AIRE };
  if (marca.top - 2 * AIRE - cuadro.height >= 0) return { left, top: marca.top - AIRE - cuadro.height };
  if (derecha + 2 * AIRE + cuadro.width <= ancho) return { left: derecha + AIRE, top };
  if (marca.left - 2 * AIRE - cuadro.width >= 0) return { left: marca.left - AIRE - cuadro.width, top };
  return { left, top: marca.top > alto - abajo ? AIRE : entre(abajo - AIRE - cuadro.height, alto - cuadro.height) };
}

export class Ayuda {
  readonly boton = crear('button', 'enlace', 'Ayuda');
  private readonly marca = crear('div', 'ayuda-marca');
  private readonly cuadro = crear('section', 'ayuda');
  private readonly titulo = crear('h2');
  private readonly cuerpo = crear('div', 'ayuda-texto');
  private readonly probar = crear('p', 'ayuda-probar');
  private readonly cuenta = crear('span');
  private readonly anterior = crear('button', 'tecla', 'Anterior');
  private readonly siguiente = crear('button', 'tecla', 'Siguiente');
  private pasos: Paso[] = [];
  private k = -1; // −1: cerrada
  private mesa?: { ver: (panel: string) => void; devolver: () => void };
  private puesta = '';

  constructor(private readonly app: HTMLElement, private readonly pedirMesa: () => { ver: (panel: string) => void; devolver: () => void }) {
    const cerrar = crear('button', 'enlace', 'Cerrar');
    for (const b of [this.boton, this.anterior, this.siguiente, cerrar]) b.type = 'button';
    this.boton.setAttribute('aria-expanded', 'false');
    this.titulo.tabIndex = -1;
    this.titulo.id = 'ayuda-titulo';
    this.cuadro.setAttribute('role', 'dialog');
    this.cuadro.setAttribute('aria-labelledby', this.titulo.id);
    this.marca.setAttribute('aria-hidden', 'true');
    this.marca.hidden = this.cuadro.hidden = true;
    const pie = crear('div', 'ayuda-pie');
    pie.append(this.cuenta, this.anterior, this.siguiente);
    const cabeza = crear('div', 'ayuda-cabeza');
    cabeza.append(this.titulo, cerrar);
    this.cuadro.append(cabeza, this.cuerpo, this.probar, pie);
    app.append(this.marca, this.cuadro);
    this.boton.addEventListener('click', () => (this.k < 0 ? this.abrir() : this.cerrar()));
    cerrar.addEventListener('click', () => this.cerrar());
    this.anterior.addEventListener('click', () => this.ir(this.k - 1));
    this.siguiente.addEventListener('click', () => (this.k + 1 < this.pasos.length ? this.ir(this.k + 1) : this.cerrar()));
    addEventListener('keydown', (e) => {
      // con la lista de corridas abierta, Escape cierra solo la lista
      if (e.key === 'Escape' && this.k >= 0 && !this.lista()) this.cerrar();
    });
  }

  private abrir(): void {
    this.mesa = this.pedirMesa(); // primero: si estaba en otra ventana, vuelve
    this.pasos = PASOS.filter((p) => this.app.querySelector(p.requiere ?? p.donde));
    this.marca.hidden = this.cuadro.hidden = false;
    this.boton.setAttribute('aria-expanded', 'true');
    this.ir(0);
  }

  private cerrar(): void {
    this.k = -1;
    this.marca.hidden = this.cuadro.hidden = true;
    this.boton.setAttribute('aria-expanded', 'false');
    this.mesa?.devolver();
    this.boton.focus();
  }

  private ir(k: number): void {
    this.k = k;
    const p = this.pasos[k];
    if (p.panel) this.mesa!.ver(p.panel);
    this.titulo.textContent = p.titulo;
    this.cuerpo.innerHTML = p.texto;
    this.probar.textContent = p.probar ?? '';
    this.probar.hidden = !p.probar;
    this.cuenta.textContent = `${k + 1} de ${this.pasos.length}`;
    this.anterior.disabled = k === 0;
    escribir(this.siguiente, k + 1 < this.pasos.length ? 'Siguiente' : 'Terminar');
    this.app.querySelector(p.donde)!.scrollIntoView({ block: 'nearest' });
    this.cuadro.scrollTop = 0;
    this.actualizar();
    this.titulo.focus({ preventScroll: true }); // el lector de pantalla lee el paso nuevo
  }

  /** La lista de corridas, si está abierta. */
  private lista(): Element | null {
    return this.app.querySelector('.universo ul:not([hidden])');
  }

  /** Llamar una vez por cuadro: sigue a lo marcado si la pantalla cambia. Cerrada, no hace nada. */
  actualizar(): void {
    if (this.k < 0) return;
    const { donde } = this.pasos[this.k];
    let r = this.app.querySelector(donde)?.getBoundingClientRect();
    if (!r?.width) r = (this.app.querySelector('.mesa') ?? this.app).getBoundingClientRect(); // comprimieron la mesa durante la ayuda
    const l = donde === '.universo' && this.lista()?.getBoundingClientRect();
    if (l) {
      r.width = Math.max(r.right, l.right) - r.left;
      r.height = l.bottom - r.top;
    }
    const { offsetWidth: width, offsetHeight: height } = this.cuadro;
    const firma = [r.left, r.top, r.width, r.height, width, height, innerWidth, innerHeight].join();
    if (firma === this.puesta) return;
    this.puesta = firma;
    Object.assign(this.marca.style, { left: `${r.left}px`, top: `${r.top}px`, width: `${r.width}px`, height: `${r.height}px` });
    const { left, top } = ubicar(r, { width, height }, innerWidth, innerHeight);
    Object.assign(this.cuadro.style, { left: `${left}px`, top: `${top}px` });
  }
}
