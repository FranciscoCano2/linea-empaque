// Recorre la ayuda entera y controla que el cuadro entre en la pantalla y no tape lo que explica.
//   (await import('/pruebas/ayuda.js')).recorrer()

export async function recorrer() {
  const espera = (ms) => new Promise((r) => setTimeout(r, ms));
  const boton = [...document.querySelectorAll('.universo .enlace')].find((b) => /^(Help|Ayuda)$/.test(b.textContent));
  if (boton.getAttribute('aria-expanded') === 'true') boton.click();
  const pasos = [];
  boton.click();
  for (let fin = false; !fin; ) {
    await espera(250);
    const cuadro = document.querySelector('.ayuda');
    const a = cuadro.getBoundingClientRect();
    const m = document.querySelector('.ayuda-marca').getBoundingClientRect();
    pasos.push({
      titulo: cuadro.querySelector('h2').textContent,
      tapa: a.left < m.right && a.right > m.left && a.top < m.bottom && a.bottom > m.top,
      entra: a.left >= 0 && a.top >= 0 && a.right <= innerWidth && a.bottom <= innerHeight,
      seDesplaza: cuadro.scrollHeight > cuadro.clientHeight,
      marca: `${Math.round(m.width)}×${Math.round(m.height)}`,
    });
    const siguiente = cuadro.querySelectorAll('.tecla')[1];
    fin = /^(Finish|Terminar)$/.test(siguiente.textContent);
    siguiente.click();
  }
  return { pasos, cerrada: document.querySelector('.ayuda').hidden, foco: document.activeElement === boton };
}
