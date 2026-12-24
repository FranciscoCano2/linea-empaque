# F5 · Paletizador, optimizador de acomodo y volteador

## Pregunta

¿El paletizador tiene el mismo nivel que el SCARA, y la línea decide sola si conviene poner las cajas acostadas o de canto, según el criterio de `docs/fase-5.md`?

**Respuesta corta:** sí. Se cumplen todos los criterios: en 10 minutos, las dos líneas completan un palet y lo cambian, el paletizador no toca nada y ninguna caja vuelca. El reproductor sigue a 60 fps en el celular del autor. **F5 queda cerrada** (23/12/2026).

## Contexto

La línea ya completaba un palet, pero el paletizador solo tenía la herramienta en la simulación y sus límites estaban puestos sobre el punto de trabajo. La orientación de las cajas era siempre la misma. F5 cambió eso:

- **Paletizador con límites por eje y brazo entero en la simulación.** Los límites se contrastaron con tres hojas de datos.
- **Optimizador de acomodo.** Al cargar el universo prueba las tres orientaciones en grilla y elige la que mete más kits en la caja de envío. El resultado va en el guion y se ve en la HMI.
- **Volteador.** Una L de dedos que gira 90° y pone cada caja de canto entre la balanza y C1, con su estación en el PLC, su confirmación y su falla.
- **Universo `linea-canto`.** Formatos de 32 mm de grosor y una caja de envío más alta: entran 6 kits de canto contra 4 acostados.

`linea-suelto` sigue siendo la prueba con cajas acostadas, y sus movimientos no cambiaron.

## Qué se probó

- **Simulación:** Python 3.10.11, `mujoco` 3.17.0, numpy 2.2.6, pytest 9.2.0 (`sim/requirements.lock`).
- **Reproductor:** Node 26.15.1, three 0.187.0, Vite 8.4.2, TypeScript 7.0.2, vitest 5.1.2.
- **Pantalla y fps:** Chrome, por el MCP de Chrome DevTools, a 1600 × 900. Tres tramos de 12 s por línea.
- **Equipo:** la misma PC que en las fases anteriores (Ryzen 5 7235HS, RTX 4050).

### Tests

- `pytest`: 187 de 187 (F0 20, F1 25, F2 31, F3 40, F4 25, F5 46), con el código final.
- `npm test`: 45 de 45. Tipos y build, sin errores.
- **`sim/tests/test_f5.py` (nuevo):** optimizador contra casos resueltos a mano, límites del paletizador, un palet entero sin choques en cada línea y un choque provocado para ver que se detecta, volteador con sus fallas, parada con una caja a medio girar, cajas giradas en C1 y bandejas en los elevadores.

### Corridas con el código final

- `linea-suelto` y `linea-canto`, 10 minutos, dos veces cada una: con `scripts/precalcular.py` y con los criterios de F3, F4 y F5 sobre la misma simulación.
- Los otros seis universos con referencia, recalculados. La referencia nueva (`sim/tests/datos/movimientos-f5.json`) suma `linea-canto`; las demás huellas son las mismas.

## Resultados

### Criterio de cierre

| Criterio | `linea-suelto` (acostada) | `linea-canto` (de canto) | ¿Cumple? |
| --- | --- | --- | --- |
| Completa un palet y lo cambia | 24 cajas de envío, 18 por palet, 1 cambio | 10 cajas de envío, 9 por palet, 1 cambio | Sí |
| El optimizador elige y la línea lo respeta | Acostada: 4 kits contra 0. 361 de 361 cajas llegan bien a C1 | De canto: 6 kits contra 4. 272 de 272 | Sí |
| 0 choques del paletizador | 0 contactos | 0 contactos | Sí |
| A 10 mm o más de la estructura y los otros robots | 80,5 mm; la caja que lleva, 40,0 mm | 92,3 mm; la caja que lleva, 40,0 mm | Sí |
| Ningún eje pasa sus límites | Ver la tabla de abajo | Ver la tabla de abajo | Sí |
| Cada caja de envío a menos de 5 mm y 1° de su lugar | 0,76 mm y 0,00° en 24 | 0,65 mm y 0,00° en 10 | Sí |
| Ninguna caja vuelca | 0 de 391; máximo 8,8° | 0 de 273; máximo 5,5° | Sí |
| Ninguna bandeja se inclina más de 1° (agregado en la auditoría) | 0,01° | 0,01° | Sí |
| 0 perdidas, 0 tomas fallidas, ninguna falla | 0, 0 y ninguna | 0, 0 y ninguna | Sí |
| Criterios de F3 | Todos | Todos | Sí |
| Criterios de F4 | Todos; 11,6 kits por minuto | Todos los que aplican (ver "Ritmo") | Sí |
| La HMI coincide con el guion | 0 diferencias en 1.000 comparaciones | 0 en 1.000 | Sí |
| Guion idéntico al repetir | `ef4496b62578793f` | `7738b883520faffe` | Sí |
| Guion < 0,5 MB por minuto | 0,065 MB | 0,059 MB | Sí |
| 60 fps en Chrome de escritorio | 144 fps, el tope del monitor (p99 8,7 ms) | 144 fps (p99 8,8 ms) | Sí |

| Criterio | Resultado medido | ¿Cumple? |
| --- | --- | --- |
| F1 y F2, idénticos a la referencia | Los cuatro universos, y también los tres `linea-*` de F4: mismos movimientos | Sí |
| Precálculo de `linea-corto`, como mucho 10 % más que antes de F5 | 0,5 % más (ver "Costo de F5 en el precálculo") | Sí |
| 30 fps o más en el celular del autor | 60 fps con `linea-canto`, leídos por el autor el 23/12/2026, por la red local | Sí |

Lo que usa cada eje del paletizador en 10 minutos, contra su límite (el mayor de las dos líneas):

| Eje | Velocidad | Aceleración | Recorrido |
| --- | --- | --- | --- |
| Torreta φ | 92 de 120 °/s | 4,0 de 8 rad/s² | 88 de 330° |
| Brazo α | 77 de 85 °/s | 4,6 de 8 rad/s² | 86 de 125° |
| Antebrazo β | 75 de 110 °/s | 5,2 de 8 rad/s² | 80 de 140° |
| Muñeca θ4 | 92 de 250 °/s | 4,0 de 15 rad/s² | 88 de 600° |

### Costo de F5 en el precálculo

Seis pares simultáneos de 30 s de `linea-corto`, con el código anterior a F5 y con el final, y la PC sin otra carga: entre 0,1 y 0,9 % más de reloj, con 0,5 % de mediana (0,5 % de CPU). Los 10 minutos de `linea-canto` tardan unos 19 minutos con otras tres corridas a la vez.

### Volteador

Puso de canto 273 cajas sin una falla. Al terminar de girar y arrancar hacia C1, la que más se inclinó fue la F3, 4,0°; vuelca a los 19,6°. El giro dura 0,8 s: con 0,5 s vuelca siempre.

### Ritmo

- **`linea-suelto`:** 116 kits (11,6 por minuto), igual que en F4.
- **`linea-canto`:** 88 kits (8,8 por minuto). El volteador deja pasar una caja cada 1,9 s, unas 30 por minuto, así que el techo es de unos 9,8 kits. Los 10 por minuto de F4 se pedían solo en `linea-suelto`.

### Dos problemas que solo aparecieron en 10 minutos

1. **La simulación se volvía inestable a los 400 s.** Entre kits intercalados quedaban 3 mm y una caja que bajaba el SCARA rozaba a la vecina. Ahora hay 8 mm, y el optimizador exige 5 como mínimo.
2. **La línea se trababa a los 287 s.** El empujador del reingreso dejaba la caja justo contra la punta de la guía de C1, la caja giraba y el PLC no sabía seguir. Se corrigieron las dos cosas: la carrera del empujador y la cuenta del planificador.

El detalle de los dos está en `docs/fase-5.md`.

### Capturas

- `linea-canto` a los 526 s, con el palet completo:

  ![Línea con cajas de canto](capturas/fase-5/pc-linea-canto.png)
- El volteador a mitad de giro:

  ![Volteador girando](capturas/fase-5/volteador-girando.png)
- Seis kits de canto intercalados en la caja de envío:

  ![Kits de canto](capturas/fase-5/kits-de-canto.png)
- `linea-suelto` a los 526 s: `capturas/fase-5/pc-linea-suelto.png`.

## Auditoría

La hizo un subagente (Opus) que no escribió el código: 0 hallazgos críticos, 3 altos, 5 medios y 9 bajos. No revisó los fps, la HMI en pantalla ni las corridas de 10 minutos.

| Hallazgo | Qué se hizo |
| --- | --- |
| **Alto.** El arrastre en la base tomaba mal la altura de las cintas de los elevadores: las bandejas de `linea-canto` se inclinaban hasta 4,9° | Corregido (0,05° en el mismo ensayo), con un test y un criterio nuevos. Se repitieron los 10 minutos |
| **Alto.** El criterio pedía 10 kits por minuto en `linea-canto`, que no puede llegar | Se pide solo en `linea-suelto`, como dice la consigna de F4 |
| **Alto.** La comparación con la referencia podía decir "idéntico" con guiones viejos | Ahora avisa y falla si un guion es anterior al código; se rehicieron todos |
| **Medio.** El volteador daba por buena una caja que se caía justo después del control | Lo controla también en los primeros 10 mm de la entrega |
| **Medio.** El optimizador pedía 5 mm de luz aunque no intercalara | Corregido |
| **Medio.** Una orientación que no entra en la bandeja anulaba a las otras | Ahora cuenta 0 kits |
| **Medio.** Con grosores muy desparejos puede no dar el máximo | Anotado en el código; no afecta a los universos actuales |
| **Medio.** Si se saca a mano la caja trabada, el volteador no sale de la falla | Pendiente: en la simulación nadie rearma estaciones |
| **Bajos (9)** | Corregidos 5: aviso repetido al rastreo, fila del optimizador que no comparaba nada, dos textos desactualizados y uno sin cortar. Aclarado 1: el vaivén del banco y el de la línea. Pendientes 3 |

## Recomendación

Cerrar F5 y seguir con F6, el modo pack, que cierra la v0.1. La propuesta está en `docs/fase-6.md`. Conviene empezar por la prueba corta de la agrupadora: en F5, los dos problemas que más costaron salieron de cajas que se tocaban con algo.

## Fuentes

- `docs/fase-5.md`, `docs/linea-completa.md`, `docs/tabla-es.md`, `docs/anteproyecto.md` y los informes r01 a r05.
- `scripts/criterio_f3.py`, `criterio_f4.py`, `criterio_f5.py` y `referencia_movimientos.py`; `web/pruebas/hmi.js`. Bancos: `sim/experimentos/f5_canto.py`, `f5_volteador.py` y `f5_reingreso.py`.
- Límites del paletizador: [ABB IRB 460](https://library.e.abb.com/public/ed4ca7c8f9744f248ebe07af192a2e59/IRB%20460_Datasheet_US%20Letter.pdf), [Yaskawa MPL100II](https://www.yaskawa.eu.com/robotics/robots/palletizing/productdetail/product/mpl100ii_739) y [Yaskawa PL80](https://yaskawa.eu.com/robotics/robots/palletizing/productdetail/product/pl80_16733). Las aceleraciones no se publican: son una estimación.

## Qué queda abierto

- **Un kit de `linea-canto` quedó a 1,93 mm de su lugar, con un máximo de 2.** Es un caso aislado: en la bandeja, una sola caja de 264 se aparta más de 1,3 mm de su posición habitual. Si se cambian formatos o velocidades, es lo primero que hay que mirar.
- **De la auditoría:** la salida de falla del volteador al sacar la caja; el haz de entrada no se mira durante los 0,3 s en que vuelve la L (en la línea sobran 219 ms); `criterio_f3.py` no mira si la L gira durante una parada (lo cubre un test); y una línea trabada figura "sin fallas", solo se nota por el ritmo y el palet.
- **Un palet de `linea-canto` lleva una sola capa,** para que se complete en 10 minutos.
- La orientación "parada" se calcula y se informa, pero la línea no puede hacerla.
- **La secuencia de cajas depende de los rechazos,** pendiente de F2. Hay que resolverlo antes de F7.
- De F3: `rastreo_cola_sin_caja` sin explicar, las señales de emergencia que la HMI no muestra, y los kits del último minuto y los pesajes interrumpidos, que no se ven en el celular.
- **El anteproyecto deja los "límites de velocidad reales" para después de la línea mínima** y el SCARA y el paletizador ya los tienen. Falta anotarlo en el doc vivo, que es el que manda.
- El plegado visible del cartón queda para después de la v0.1, por decisión del autor.
