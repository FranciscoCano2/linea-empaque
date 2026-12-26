# F5 · Paletizador, optimizador de acomodo y volteador

> **Estado:** fase cerrada el 23/12/2026 (`docs/informes/2026-12-23-r06-fase-5-paletizador-acomodo.md`). Consigna confirmada por el autor el mismo día, con las cinco decisiones como están.

## Objetivo

Que el paletizador tenga el mismo nivel que el SCARA, y que la línea decida sola cómo conviene poner las cajas: el optimizador elige la orientación y, si es de canto, un volteador las para antes del delta.

Criterio del anteproyecto: completa un palet sin colisiones y lo cambia, con la unidad acostada y de canto.

## Punto de partida

- **El paletizado ya funciona** en versión simple (`docs/linea-completa.md`): columnas sin trabar, 18 cajas por palet y cambio de palet. En `linea-suelto` completa uno a los 482 s.
- **El paletizador está como estaba el SCARA antes de F4:** límites sobre el punto de trabajo y eslabones solo dibujados. En 10 minutos, sus ejes llegan a 92, 76, 75 y 92 °/s y ninguno recorre más de 88°.
- **No hay optimizador ni volteador.** `sim/linea/optimizador/` está vacío.

### Lo que condiciona la fase

Cuentas hechas con las medidas actuales, con las ventosas del SCARA cada 105 mm:

- **De canto no entran en la caja de envío.** Tiene 76 mm útiles de alto y la F3 de canto mide 100. Hoy el optimizador elegiría siempre acostada y el volteador no se usaría nunca.
- **Una caja más alta no alcanza para que gane el canto.** Con 106 mm útiles entran 6 kits acostados y 4 de canto. El grosor desparejo (20, 30 y 40 mm) lo perjudica.
- **La F1 de canto no se puede tomar.** Apoya sobre 20 mm y la ventosa del delta tiene 40 de diámetro.
- **De canto pueden volcar.** Por cuenta, la F1 vuelca a 3,3 m/s² y la F3, a 3,9. C1 acelera a 2,5 y C2, a 2,0. Además están los empujadores del retorno, que hoy les pegan acostadas.

## Decisiones confirmadas con la consigna (23/12/2026)

1. **Un universo nuevo para el canto, `linea-canto`, con sus propios formatos y su caja de envío.** Los actuales no cambian y siguen siendo la prueba con la unidad acostada.
   - Punto de partida: tres formatos de 32 mm de grosor y hasta 90 × 140 mm, y una caja con 93 mm útiles de alto. Por cuenta entran 6 kits de canto contra 4 acostados, con 3 mm entre cajas (después se llevó a 8: ver "Luz entre kits").
   - Lleva una ventosa más chica en el delta y en el SCARA, de 30 mm.
   - **La alternativa** es cambiar los formatos de toda la línea. Obliga a rehacer las referencias de F1 y F2 y los criterios ya cerrados.
2. **El volteador va entre la salida de la balanza y la primera zona de C1.** Así cada caja pasa una sola vez: las que vuelven por el retorno entran más adelante, ya paradas.
3. **El optimizador decide antes de simular.** Prueba las tres orientaciones con acomodo en grilla y elige la que mete más kits por caja de envío; si empatan, la más baja. El resultado queda en el guion y se ve en la HMI.
4. **"Parada" (sobre el lado más chico) se calcula pero no se simula.** El volteador es de 90° y solo pone de canto. Si gana, el optimizador lo informa y usa la mejor de las otras dos.
5. **El paletizador recibe el mismo trato que el SCARA:** límites por eje contrastados con hojas de datos, eslabones que chocan y distancia mínima a la estructura.

## Fuera de alcance

- Capas cruzadas, acomodos mixtos y estabilidad de capas: después de la v0.1.
- Reponer planchas y palets, y retirar el palet lleno.
- Modo pack (F6).

## Tareas

Se hacen en la sesión principal; el agente indica con qué modelo delegar si conviene.

- [x] Prueba corta: cajas de canto en C1, el retorno y C2, para ver si vuelcan. Aguantan, con rampas más suaves (ver abajo) (agente: opus)
- [x] Límites del paletizador contrastados con hojas de datos y aplicados por eje (ver abajo) (agente: sonnet)
- [x] Eslabones del paletizador en la simulación. La distancia mínima se mide en `criterio_f5.py` (agente: opus)
- [x] Optimizador de acomodo en grilla, con tests (`sim/linea/optimizador/acomodo.py`) (agente: opus)
- [x] Volteador de 90°: escena, estación del PLC, señales y guion (ver abajo) (agente: opus)
- [x] Universo `linea-canto`: formatos, caja de envío y acomodo de canto en el delta, el SCARA y el palet (agente: opus)
- [x] HMI: orientación elegida y estación del volteador (agente: sonnet)
- [x] `scripts/criterio_f5.py` (agente: sonnet)

## Prueba de las cajas de canto (23/12/2026)

`sim/experimentos/f5_canto.py` pone cajas de canto de 32 mm de grosor (60, 80 y 90 mm de alto) en cada mecanismo, con sus movimientos reales, y mide cuánto se inclinan. **Son viables, pero hay que suavizar tres cosas en `linea-canto`:**

| Mecanismo | Hoy | Qué pasa de canto | Valor para `linea-canto` |
| --- | --- | --- | --- |
| Rampas de C1 y del retorno | 2,5 m/s² | Aguantan; a 3,0 vuelca la F3 | 1,5 m/s² |
| Empujadores del retorno | 0,35 s | Aguantan; con 0,30 vuelca la F2 | 0,45 s |
| Paso de la salida (0,5 m/s) a C1 (0,25 m/s) | salto de 0,25 m/s | **Vuelca la F3** | el volteador entrega a la velocidad de C1 |
| Indexado de C2 | 2,0 m/s² | Aguantan; a 3,5 también | igual que hoy |

Con esos valores la inclinación máxima es de 6,2°, con fricción de 0,4 a 0,9 y grosores de 26 a 32 mm.

**El arrastre de las cintas se aplica en el centro de masa de la caja, no en la base.** Acostadas no se nota, pero de canto le quita el momento que la voltea: así, ninguna volcaría nunca. En `linea-canto` se aplica en la base. Los demás universos quedan como están, para no cambiar las referencias ya cerradas.

## Límites del paletizador (23/12/2026)

Contrastados con tres hojas de datos de paletizadores comerciales de tamaño parecido (el nuestro alcanza 1,85 m contando la muñeca):

| Eje | Usa hoy | Límite nuestro | ABB IRB 460 | Yaskawa MPL100II | Yaskawa PL80 |
| --- | --- | --- | --- | --- | --- |
| Torreta φ | 92 °/s | **120 °/s** | 145 | 125 | 180 |
| Brazo α | 76 °/s | **85 °/s** | 110 | 88 | 180 |
| Antebrazo β | 75 °/s | **110 °/s** | 120 | 125 | 180 |
| Muñeca θ4 | 92 °/s | **250 °/s** | 400 | 265 | 500 |

- **Recorridos:** 330, 125, 140 y 600°, los del IRB 460. Usamos 88, 86, 80 y 88°. El brazo va de 5 a 130° desde la horizontal y el antebrazo, de −120 a 20°.
- **Aceleraciones:** 8, 8, 8 y 15 rad/s². Las hojas de datos no las publican: son una estimación. Usamos hasta 5,2.
- **Efecto:** ningún movimiento de hoy se alarga. Con los límites y con los eslabones chocando, el guion de `linea-corto` sale idéntico byte a byte.

Fuentes: [ABB IRB 460](https://library.e.abb.com/public/ed4ca7c8f9744f248ebe07af192a2e59/IRB%20460_Datasheet_US%20Letter.pdf), [Yaskawa MPL100II](https://www.yaskawa.eu.com/robotics/robots/palletizing/productdetail/product/mpl100ii_739), [Yaskawa PL80](https://yaskawa.eu.com/robotics/robots/palletizing/productdetail/product/pl80_16733).

## Volteador (23/12/2026)

Es una L de dedos que gira 90° alrededor de su esquina, a los dos costados de una cinta de banda angosta (50 mm). Va entre la salida de la balanza y C1; para hacerle lugar, la entrada se corre 200 mm hacia atrás.

1. La cinta trae la caja acostada hasta que apoya el frente contra los dedos parados.
2. La cinta frena y la L gira hacia adelante: la caja queda de canto, apoyada en lo que era su frente.
3. Un haz a 45 mm de altura confirma que quedó parada. Si no, la estación queda en falla y la compuerta no libera más cajas.
4. La cinta arranca con rampa y entrega la caja a la velocidad de C1. Cuando la caja libró los dedos, la L vuelve.

> **Corregido en F7 (25/12/2026):** la tabla que sigue se midió con un error. El tope de la bisagra de la L estaba en 1,57° en vez de 90°, así que la L cedía ante la caja. Con la L firme, a 0,6 s la caja no se balancea, y ese es el tiempo que usa hoy `linea-canto` (`docs/fase-7.md`, "El catálogo final").

**El giro no puede ser rápido.** `sim/experimentos/f5_volteador.py` pasa cada formato con tres posiciones de llegada y mide el vaivén al terminar de girar:

| Tiempo de giro | Vaivén máximo (F3, 90 mm de alto) | Ciclo por caja |
| --- | --- | --- |
| 0,5 s | **vuelca siempre** (el límite es 19,6°) | 1,58 s |
| 0,6 s | 9,0° | 1,68 s |
| 0,7 s | 4,5° | 1,78 s |
| **0,8 s** | **0,7°** | **1,88 s** |

Se midió con fricción 0,6; en 0,7 y 0,8 s, también con 0,4 y 0,9, y la tabla da el peor caso. Se eligió 0,8 s, con 0,1 s de espera antes de mover la caja. La compuerta de `linea-canto` libera una caja cada 1,9 s o más: unas 30 por minuto, contra 39 de `linea-suelto`.

La tabla es del banco, hasta que la caja se queda quieta. En la línea, contando el arranque hacia C1, la F3 llega a unos 5°.

El universo se valida al cargarlo. Da error si el optimizador elige canto y la disposición no tiene volteador (o al revés), si la compuerta es más rápida que el ciclo, si la cinta del volteador no va a la velocidad de C1 o si el arrastre no se aplica en la base.

**Un palet de `linea-canto` lleva una sola capa** (9 cajas de envío, 54 kits), para que se complete y se cambie en 10 minutos. `linea-suelto` sigue con dos.

## Luz entre kits (23/12/2026)

La primera corrida de 10 minutos de `linea-canto` se cortó a los 400 s: la simulación se volvió inestable dentro de la caja de envío.

El optimizador intercalaba los kits con 3 mm entre cajas. En las corridas cortas, el delta deja cada caja con hasta 1,1 mm de error y algo de giro, y dos vecinas pueden sumar los 3 mm. A los 309 s, una caja que bajaba el SCARA rozó una ya puesta y la inclinó. Los kits siguientes encontraron cajas corridas, y a los 400 s una bajó encima de otra.

| | Antes | Ahora |
| --- | --- | --- |
| Ventosas del SCARA y lugares en la bandeja | cada 105 mm | cada 120 mm |
| Luz entre cajas de kits vecinos | 3 mm | 8 mm |
| Luz contra las paredes de la caja de envío | 35 mm | 15 mm |
| Kits por caja de envío | 6 | 6 |

- **El optimizador exige 5 mm como mínimo** entre cajas intercaladas y reparte los kits parejos. Si no hay lugar, pone un kit menos.
- **Cada orientación se compara con su propia pinza.** Con 120 mm entre ventosas, el kit acostado no entra en la bandeja, así que se evalúa con las cajas repartidas.

## Entrada desde el retorno (23/12/2026)

Con la luz corregida, la segunda corrida de 10 minutos llegó al final, pero la línea se trabó a los 287 s: 39 kits y ningún palet completo.

**Una caja quedaba girada.** La guía de C1 se corta frente al empujador del reingreso y se reanuda enseguida. Para que las cajas de canto no volcaran, el empujador se había suavizado de 0,35 a 0,45 s; así las deja justo en la línea de la guía (antes las lanzaba unos 20 mm más adentro). Al arrancar C1, la esquina se enganchaba en la punta y la caja giraba 32° o más. `sim/experimentos/f5_reingreso.py` lo reproduce con una caja por vez:

| Carrera y tiempo de salida | Luz contra la guía | Giro al entrar a C1, si vuelve derecha |
| --- | --- | --- |
| 240 mm en 0,45 s | 0 mm | **hasta 42°** |
| 252 mm en 0,45 s | 10 mm | 0° |
| **255 mm en 0,50 s** | **13 mm** | **0°** (hasta 3,5° si vuelve torcida 3°) |

**Y el PLC no sabía seguir con una caja girada.** Una F3 de canto ocupa 32 mm de C1; girada 32°, 102 mm. El planificador la contaba con 32, no le cerraba que el haz de la última zona siguiera cortado y suponía que todas las cajas quietas estaban por arrancar: no tomaba ninguna. Ahora, si una caja está girada más de 5°, usa lo que ocupa de verdad. Acostadas nunca pasaron de 2,4° en 10 minutos, así que los demás universos no cambian.

## Cierre de la fase (al final, todo junto)

1. **Tests:** optimizador contra casos resueltos a mano; límites y choques del paletizador; volteador, con su falla; parada con una caja a medio voltear.
2. **Auditoría** por un subagente que no escribió el código (opus).
3. **Criterio de cierre**, sobre `linea-suelto` (acostada) y `linea-canto`, 10 minutos cada uno:
   - Los dos completan un palet y lo cambian.
   - El optimizador elige acostada en uno y de canto en el otro, y la línea lo respeta.
   - 0 choques del paletizador, y 10 mm o más hasta la estructura y los otros robots.
   - Ningún eje del paletizador pasa sus límites.
   - Cada caja de envío queda a menos de 5 mm y 1° de su lugar en el palet.
   - Ninguna caja vuelca, 0 perdidas, 0 tomas fallidas y ninguna falla.
   - Se siguen cumpliendo los criterios de F3 y F4, y F1 y F2 salen idénticos a la referencia.
   - El guion se repite byte a byte y pesa menos de 0,5 MB por minuto.
   - El precálculo de `linea-corto` tarda como mucho 10 % más que hoy, medido con la PC libre.
   - 60 fps en Chrome de escritorio y 30 o más en el celular del autor.
4. **Informe:** `docs/informes/AAAA-MM-DD-rNN-fase-5-paletizador-acomodo.md`.

## Riesgos

- **Las cajas de canto son inestables.** La prueba corta dice que aguantan con rampas más suaves. Falta verlo en la línea entera, con cajas que llegan torcidas o en fila.
- **3 mm entre cajas de canto es poco:** el error medido al encajonar llega a 1,25 mm. Si se tocan, se afinan los formatos.
- **La fase es grande.** El paletizador va antes que el volteador, así queda terminado aunque el canto se complique.
