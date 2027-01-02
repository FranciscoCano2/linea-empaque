// Ayuda: un recorrido por la pantalla que marca cada parte, dice para qué sirve y propone algo para
// probar. La pantalla sigue funcionando mientras tanto: se puede tocar lo que se está explicando.

import { tr } from '../idioma';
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
    titulo: tr('The line', 'La línea'),
    donde: '.escena',
    texto: tr(
      '<p>This is an end-of-line packaging cell: boxes are weighed, a delta robot arranges them in trays, another robot moves each tray load into a shipping case, and the last one stacks the cases on a pallet.</p>',
      '<p>Es una línea de fin de empaque: las cajas se pesan, un robot delta las acomoda en bandejas, otro robot pasa esas tandas a cajas de envío y el último apila esas cajas en un palet.</p>',
    ),
    probar: tr(
      'Drag to rotate the view. Zoom with the mouse wheel or with two fingers.',
      'Arrastrá para girar la vista. Acercate con la rueda del mouse o con dos dedos.',
    ),
  },
  {
    titulo: tr('Pack mode', 'El modo pack'),
    donde: '.escena',
    requiere: '[data-modo="pack"] .escena',
    texto: tr(
      '<p>After the scale, a pusher groups six identical boxes and a tunnel wraps them in film. From there on, the line handles the pack as if it were a single box.</p>' +
        '<p>A camera checks every pack. If a box is missing or the film is torn, another pusher removes it into a chute.</p>',
      '<p>Después de la balanza, un empujador junta seis cajas iguales y un túnel las envuelve en film. Desde ahí, la línea trabaja con el pack como si fuera una sola caja.</p>' +
        '<p>Una cámara revisa cada pack. Si le falta una caja o tiene el film roto, otro empujador lo saca a una tolva.</p>',
    ),
    probar: tr(
      'On the bar at the bottom, the taller magenta marks are rejected packs. Jump to one with the event buttons, expand the desk and follow the “Inspection” row: it gives the reason.',
      'En la barra de abajo, las marcas magenta más altas son packs rechazados. Saltá a una con los botones de suceso, expandí la mesa y seguí la fila “Revisión”: dice el motivo.',
    ),
  },
  {
    titulo: tr('Damaged boxes', 'Las cajas dañadas'),
    donde: '.escena',
    requiere: '[data-danadas] .escena',
    texto: tr(
      '<p>Some boxes arrive open or with a crushed corner. They weigh the same as the others, so the scale would let them through.</p>' +
        '<p>The camera before the scale is the one that sees them, and the same pusher that removes boxes with the wrong weight sends them to the chute.</p>',
      '<p>Algunas cajas llegan abiertas o con una esquina aplastada. Pesan lo mismo que las demás, así que la balanza las dejaría pasar.</p>' +
        '<p>Las ve la cámara que está antes de la balanza, y las saca a la tolva el mismo empujador que aparta las que fallan por peso.</p>',
    ),
    probar: tr(
      'Jump from one magenta mark to the next with the event buttons and watch the box under the first camera.',
      'Saltá de una marca magenta a otra con los botones de suceso y mirá la caja que pasa por la primera cámara.',
    ),
  },
  {
    titulo: tr('The bays and the tray tower', 'Los puestos y la torre de bandejas'),
    donde: '.escena',
    requiere: '[data-modo="torre"] .escena',
    texto: tr(
      '<p>The delta fills four trays at once, in whatever order suits it. When one is complete, a pusher moves it to the conveyor and a fork raises the spare.</p>' +
        '<p>All the trays come from a single tower, one at a time, on the lower conveyor. The ones the SCARA empties are stacked at the other end and go back to the tower when it runs low.</p>',
      '<p>El delta llena cuatro bandejas a la vez, en el orden que le convenga. Cuando una se completa, un empujador la pasa a la cinta y una horquilla sube la de repuesto.</p>' +
        '<p>Todas las bandejas salen de una sola torre, de a una, por la cinta de abajo. Las que vacía el SCARA se apilan en la otra punta y vuelven a la torre cuando quedan pocas.</p>',
    ),
    probar: tr(
      'Press “View the tower”: it is below the two conveyors, and the button makes whatever covers it translucent. Amber diamonds on the bar mark when it runs low: jump to one, expand the desk and follow the “Tray tower” row.',
      'Tocá “Ver la torre”: está entre las dos cintas y por debajo, y ese botón deja translúcido lo que la tapa. Los rombos ámbar de la barra avisan cuando quedan pocas; saltá a uno con los botones de suceso, expandí la mesa y seguí la fila “Torre de bandejas”.',
    ),
  },
  {
    titulo: tr('The control desk', 'La mesa de control'),
    donde: '.ventanas',
    texto: tr(
      '<p>It is the bar at the bottom. Expand it to see what each part of the line is doing, the weights and how the boxes are placed.</p>' +
        '<p>On a computer you can also move it to another window, to put it on a second screen and leave this one for the line. It comes back with “Reattach” or when you close that window.</p>',
      '<p>Es la barra de abajo. Al expandirla se ve qué hace cada parte de la línea, los pesos y cómo van las cajas.</p>' +
        '<p>En la PC también se puede pasar a otra ventana, para llevarla a otra pantalla y dejar esta entera para la línea. Vuelve con “Volver a unir” o al cerrar esa ventana.</p>',
    ),
    probar: tr('Press “Expand”, and then “Collapse”.', 'Tocá “Expandir”, y después “Comprimir”.'),
  },
  {
    titulo: tr('The trays being filled', 'Las bandejas en armado'),
    donde: '.en-armado',
    panel: 'en-armado',
    texto: tr(
      '<p>These are the four trays the delta is filling, seen from above. Each color is a box size, the same as on the line.</p>' +
        '<p>With the boxes within reach, the program decides which one to pick, which tray it goes in, where, and whether to rotate it. That is why the layout changes with the order in which they arrive.</p>',
      '<p>Son las cuatro bandejas que llena el delta, vistas desde arriba. Cada color es un tamaño de caja, igual que en la línea.</p>' +
        '<p>Con las cajas que tiene a mano, el programa decide cuál tomar, en qué bandeja va, dónde y si la gira. Por eso el dibujo cambia según el orden en que llegan.</p>',
    ),
    probar: tr(
      'Set the speed to ×4 and watch the layouts change. Then choose “No planning”, with the same boxes, and compare the gaps that are left.',
      'Poné la velocidad en ×4 y mirá cómo cambian los dibujos. Después elegí “Sin planificar”, con las mismas cajas, y compará los huecos que quedan.',
    ),
  },
  {
    titulo: tr('Choosing what to watch', 'Elegir qué ver'),
    donde: '.universo',
    requiere: '.universo ul li',
    texto: tr(
      '<p>Each option in the list is a different run: the full line, other ways for the boxes to arrive or be arranged, pack mode or an emergency stop.</p>',
      '<p>Cada opción de la lista es una corrida distinta: la línea completa, otras formas de llegar o de acomodar las cajas, el modo pack o una parada de emergencia.</p>',
    ),
    probar: tr(
      'Press “Change” to see the list. Choosing another run closes this help.',
      'Tocá “Cambiar” para ver la lista. Al elegir otra corrida, esta ayuda se cierra.',
    ),
  },
  {
    titulo: tr('Counters', 'Contadores'),
    donde: '.cuentas',
    requiere: '.cuentas dd',
    texto: tr(
      '<p>What has been produced from the start up to the moment you are watching. If you go back in time, they go down too.</p>',
      '<p>Lo producido desde el comienzo hasta el instante que estás viendo. Si volvés atrás en el tiempo, también bajan.</p>',
    ),
  },
  {
    titulo: tr('Playback', 'Reproducción'),
    donde: '.mando',
    texto: tr(
      '<p>Pause, change the speed or drag the bar to go to any moment. The space bar also pauses.</p>' +
        '<p>The marks on the bar are events: magenta, box or pack rejected; gray, case closed or pallet complete; amber diamond, the tower is running low on trays; red circle, emergency stop.</p>',
      '<p>Pausá, cambiá la velocidad o arrastrá la barra para ir a cualquier momento. La barra espaciadora también pausa.</p>' +
        '<p>Las marcas de la barra son sucesos: magenta, caja o pack rechazado; gris, caja de envío cerrada o palet completo; rombo ámbar, quedan pocas bandejas en la torre; círculo rojo, parada de emergencia.</p>',
    ),
    probar: tr('Jump from one event to another with the two buttons next to it.', 'Saltá de un suceso a otro con los dos botones de al lado.'),
  },
  {
    titulo: tr('Stations', 'Estaciones'),
    donde: '.estaciones',
    panel: 'estaciones',
    texto: tr(
      '<p>Each row is a part of the line, with its state and the reason:</p><dl>' +
        '<div data-estado="trabajando"><dt class="estado">Working</dt><dd>it is doing its job</dd></div>' +
        '<div data-estado="espera"><dt class="estado">Waiting</dt><dd>it needs something from upstream</dd></div>' +
        '<div data-estado="bloqueada"><dt class="estado">Blocked</dt><dd>it has finished, but there is no room ahead</dd></div>' +
        '<div data-estado="falla"><dt class="estado">Fault</dt><dd>something did not go as it should</dd></div>' +
        '<div data-estado="parada"><dt class="estado">Stopped</dt><dd>there is an emergency</dd></div></dl>',
      '<p>Cada fila es una parte de la línea, con su estado y el motivo:</p><dl>' +
        '<div data-estado="trabajando"><dt class="estado">Trabajando</dt><dd>está haciendo su tarea</dd></div>' +
        '<div data-estado="espera"><dt class="estado">Espera</dt><dd>le falta algo que viene de antes</dd></div>' +
        '<div data-estado="bloqueada"><dt class="estado">Bloqueada</dt><dd>terminó, pero adelante no hay lugar</dd></div>' +
        '<div data-estado="falla"><dt class="estado">Falla</dt><dd>algo no salió como debía</dd></div>' +
        '<div data-estado="parada"><dt class="estado">Parada</dt><dd>hay una emergencia</dd></div></dl>',
    ),
    probar: tr('Press a station to see the signals of its sensors and actuators.', 'Tocá una estación para ver las señales de sus sensores y actuadores.'),
  },
  {
    titulo: tr('The timeline', 'La franja de tiempo'),
    donde: '.papel',
    panel: 'estaciones',
    texto: tr(
      '<p>It shows how each station has been changing. The vertical line is the current moment: what has already happened is on the left, and what is coming is on the right, in a lighter shade.</p>' +
        '<p>Use it to find where the line gets held up: look for a blocked station and see what the next one is doing.</p>',
      '<p>Muestra cómo fue cambiando cada estación. La línea vertical es el instante actual: a la izquierda está lo que ya pasó y a la derecha, más claro, lo que viene.</p>' +
        '<p>Sirve para encontrar dónde se frena la línea: buscá una estación bloqueada y mirá qué hace la siguiente.</p>',
    ),
  },
  {
    titulo: tr('Box weights', 'Peso de las cajas'),
    donde: '.pesos',
    panel: 'pesos',
    texto: tr(
      '<p>How many boxes there were of each weight, compared with what they should weigh. The dashed lines are the limits: anything outside them is rejected.</p>',
      '<p>Cuántas cajas hubo de cada peso, comparado con el que deberían tener. Las líneas punteadas son los límites: lo que queda afuera se rechaza.</p>',
    ),
    probar: tr('Hover over a bar, or tap it, to see the exact count.', 'Pasá el mouse por una barra, o tocala, para ver la cantidad exacta.'),
  },
  {
    titulo: tr('How the boxes are placed', 'Cómo van las cajas'),
    donde: '.acomodo',
    panel: 'acomodo',
    texto: tr(
      '<p>Before simulating, a program tries the boxes (or the packs) in three positions, flat, on edge and upright, and works out how many kits fit in the shipping case each way. A kit is what the delta puts in one tray.</p>' +
        '<p>The line is set up for the one it chooses. If the boxes go on edge, a flipper turns them 90° after the scale.</p>',
      '<p>Antes de simular, un programa prueba las cajas (o los packs) en tres posiciones, acostadas, de canto y paradas, y calcula cuántos kits entran en la caja de envío en cada caso. Un kit es lo que el delta arma en una bandeja.</p>' +
        '<p>La línea se arma para la que elige. Si van de canto, un volteador las gira 90° después de la balanza.</p>',
    ),
  },
  {
    titulo: tr('What you can change', 'Qué se puede cambiar'),
    donde: '.escena',
    texto: tr(
      '<p>Here you can change the run, the moment, the playback speed and the point of view.</p>' +
        '<p>The conveyor speeds, box sizes and robot movements cannot be changed from this screen: each run is simulated beforehand, with physics, and the browser only plays it back.</p>',
      '<p>Acá podés cambiar la corrida, el momento, la velocidad de reproducción y el punto de vista.</p>' +
        '<p>La velocidad de las cintas, los tamaños de caja y los movimientos de los robots no se cambian desde esta pantalla: cada corrida se simula antes, con física, y el navegador solo la reproduce.</p>',
    ),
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
  readonly boton = crear('button', 'enlace', tr('Help', 'Ayuda'));
  private readonly marca = crear('div', 'ayuda-marca');
  private readonly cuadro = crear('section', 'ayuda');
  private readonly titulo = crear('h2');
  private readonly cuerpo = crear('div', 'ayuda-texto');
  private readonly probar = crear('p', 'ayuda-probar');
  private readonly cuenta = crear('span');
  private readonly anterior = crear('button', 'tecla', tr('Previous', 'Anterior'));
  private readonly siguiente = crear('button', 'tecla', tr('Next', 'Siguiente'));
  private pasos: Paso[] = [];
  private k = -1; // −1: cerrada
  private mesa?: { ver: (panel: string) => void; devolver: () => void };
  private puesta = '';

  constructor(private readonly app: HTMLElement, private readonly pedirMesa: () => { ver: (panel: string) => void; devolver: () => void }) {
    const cerrar = crear('button', 'enlace', tr('Close', 'Cerrar'));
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
    this.cuenta.textContent = `${k + 1} ${tr('of', 'de')} ${this.pasos.length}`;
    this.anterior.disabled = k === 0;
    escribir(this.siguiente, k + 1 < this.pasos.length ? tr('Next', 'Siguiente') : tr('Finish', 'Terminar'));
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
