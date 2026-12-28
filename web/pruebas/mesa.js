// Recorre los estados de la mesa de control: comprimida, expandida, en otra ventana y unida otra vez.
// Con el servidor de desarrollo abierto y las ventanas emergentes permitidas, en la consola:
//   (await import('/pruebas/mesa.js')).recorrer()

export async function recorrer() {
  const espera = (ms) => new Promise((r) => setTimeout(r, ms));
  const { reloj, mesa } = window.linea;
  const app = document.querySelector('#app');
  const enLaLinea = () => document.querySelector('#app > .mesa') !== null;
  const fallas = [];
  const pedir = (que, ok) => ok || fallas.push(que);
  const boton = async (sel, d = document) => {
    d.querySelector(sel).click();
    await espera(400);
  };
  reloj.reproduciendo = true;

  if (app.dataset.mesa !== 'comprimida') await boton('.plegar');
  const barra = document.querySelector('.mesa').clientHeight;
  pedir('comprimida, no muestra paneles', document.querySelector('.estaciones').offsetHeight === 0);
  await boton('.plegar');
  pedir('expandida, muestra los paneles', document.querySelector('.estaciones').offsetHeight > 0 && document.querySelector('.mesa').clientHeight > barra);

  await boton('.separar');
  const w = mesa.ventana;
  if (!w) return { fallas: [...fallas, 'el navegador no abrió la ventana'] };
  await espera(600);
  const d = w.document;
  pedir('la mesa se mudó', d.querySelector('.mesa') !== null && !enLaLinea());
  pedir('con los estilos', w.getComputedStyle(d.querySelector('.mesa')).display === 'grid');
  const antes = d.querySelector('.tiempo').textContent;
  await espera(1300);
  pedir('el tiempo corre en la otra ventana', d.querySelector('.tiempo').textContent !== antes);
  d.body.dispatchEvent(new KeyboardEvent('keydown', { code: 'Space', bubbles: true }));
  pedir('la barra espaciadora pausa desde la otra ventana', !reloj.reproduciendo);
  await boton('.separar', d);
  pedir('vuelve con el botón', enLaLinea() && w.closed && app.dataset.mesa === 'expandida');

  await boton('.separar');
  mesa.ventana?.close();
  await espera(400);
  pedir('vuelve al cerrar la ventana', enLaLinea() && !mesa.ventana);
  await boton('.plegar');
  pedir('se vuelve a comprimir', app.dataset.mesa === 'comprimida' && document.querySelector('.mesa').clientHeight === barra);
  reloj.reproduciendo = true;
  return { fallas };
}
