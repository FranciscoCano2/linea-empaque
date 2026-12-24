// Criterio de cierre de F3: en 200 instantes repartidos, lo que muestra la HMI coincide con el guion.
// Con el servidor de desarrollo abierto, en la consola del reproductor:
//   (await import('/pruebas/hmi.js')).comparar()
// Lo esperado se calcula acá recorriendo el encabezado, sin usar el código del reproductor. Los
// saltos van en desorden, así que también prueba ir hacia adelante y hacia atrás.

export function comparar(cuantos = 200) {
  const { reloj, mesa, escena, guion } = window.linea;
  const enc = guion.encabezado;
  const estaba = [reloj.t, reloj.reproduciendo];
  reloj.reproduciendo = false;
  const texto = (sel) => [...document.querySelectorAll(sel)].map((e) => e.textContent);
  const hasta = (lista, t, f = (x) => x) => lista.filter((x) => f(x) <= t).length;
  const instantes = Array.from({ length: cuantos }, (_, k) => (((k * 89) % cuantos) + 0.37) * (enc.duracion_s / cuantos));
  // y los bordes de cada parada
  for (const p of enc.plc?.paradas ?? []) for (const x of p) instantes.push(x - 0.01, x + 0.01);
  const NOMBRE = { trabajando: 'Trabajando', espera: 'Espera', bloqueada: 'Bloqueada', falla: 'Falla', parada: 'Parada' };
  const distintos = [];
  let comparaciones = 0;
  const igual = (t, que, visto, esperado) => {
    comparaciones++;
    if (JSON.stringify(visto) !== JSON.stringify(esperado)) distintos.push({ t, que, visto, esperado });
  };
  for (const t of instantes) {
    reloj.saltar(t);
    escena.dibujar(t);
    mesa.actualizar(performance.now(), escena.visibles);
    const malos = new Set(enc.plc.pesajes_interrumpidos);
    const pes = enc.pesajes.filter((p) => p[0] <= t);
    const validos = pes.filter((p) => !malos.has(p[4]));
    const cuentas = [validos.length, validos.filter((p) => !p[3]).length];
    if (malos.size) cuentas.push(pes.length - validos.length);
    if (enc.packs) {
      const vistos = enc.packs.filter((p) => p.revision && p.revision[0] <= t);
      cuentas.push(vistos.filter((p) => p.revision[1] === '').length, vistos.filter((p) => p.revision[1] !== '').length);
      // lo dibujado: cada pack vivo, con sus cajas y un film entero; cada caja suelta por el film roto, con su pedazo
      const viva = (p) => p.aparece_s <= t && t < p.desaparece_s;
      const enteros = enc.packs.filter((p) => p.film && enc.piezas.some((x) => x.id === p.id && viva(x)));
      const rotas = enc.packs.filter((p) => !p.film && p.t <= t).flatMap((p) => p.cajas).filter(([id]) => enc.piezas.some((x) => x.id === id && viva(x)));
      const cajas = [...escena.cajasPack.values()].reduce((s, im) => s + im.count, 0);
      igual(t, 'packs dibujados', [cajas, escena.film.count], [enteros.reduce((s, p) => s + p.cajas.length, 0), enteros.length + rotas.length]);
    }
    if (enc.delta) cuentas.push(hasta(enc.kits, t, (k) => k[0]), enc.kits.filter((k) => k[0] <= t && k[0] > t - 60).length);
    if (enc.final) cuentas.push(hasta(enc.final.cierres_s, t), hasta(enc.final.palets_s, t));
    igual(t, 'contadores', texto('.cuentas dd'), cuentas.map(String));
    const est = enc.plc.estaciones.map((e) => e.cambios.filter((c) => c[0] <= t).at(-1));
    igual(t, 'estados', texto('button.fila .estado'), est.map((c) => NOMBRE[c[1]]));
    igual(t, 'motivos', texto('button.fila .motivo'), est.map((c) => c[2]));
    const leyenda = `${validos.filter((p) => p[3]).length} aceptadas ${validos.filter((p) => !p[3]).length} rechazadas`;
    igual(t, 'pesos', document.querySelector('.leyenda').textContent.replace(/\d+ sin pesaje.*/, ''), leyenda);
    const parada = enc.plc.paradas.some((p) => p[0] <= t && t < p[3] + enc.plc.rampa_s);
    igual(t, 'aviso', !document.querySelector('.aviso').hidden, parada);
  }
  reloj.saltar(estaba[0]);
  reloj.reproduciendo = estaba[1];
  return { universo: enc.universo, instantes: instantes.length, comparaciones, distintos: distintos.length, primeros: distintos.slice(0, 3) };
}
