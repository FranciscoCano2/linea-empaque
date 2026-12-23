# F4 · SCARA y caja de envío

> **Estado:** fase cerrada el 23/12/2026 (`docs/informes/2026-12-23-r05-fase-4-scara-caja-envio.md`). Consigna confirmada por el autor el mismo día. También decidió que el plegado visible del cartón queda para después de la v0.1.

## Objetivo

Que el encajonado deje de ser una versión simple: cada caja se apoya en su lugar sin caer, el brazo entero del SCARA existe para la simulación y no solo para el dibujo, y sus movimientos respetan límites de robot real.

Criterio del anteproyecto: llena cajas según la receta y C3 saca la llena y trae una vacía.

## Punto de partida

La estación ya funciona (`docs/linea-completa.md`). En `linea-suelto`, 10 minutos, no pierde cajas ni falla tomas. Lo que falta, medido el 23/12/2026 sobre 45 s de `linea-corto`:

- **En las capas pares las cajas caen.** Las tres ventosas tienen largo fijo y las cajas de abajo tienen alturas distintas. La F1 apoya, la F2 cae 10,5 mm y la F3, 20,5 mm; llegan a 0,45 y 0,65 m/s. No se corren ni se inclinan, pero una línea real no las suelta así.
- **El brazo solo se dibuja.** En MuJoCo está únicamente la herramienta. Si un eslabón chocara con una caja o con la formadora, nada lo detectaría.
- **Los límites no son de las articulaciones.** Están puestos sobre el punto de trabajo (radio, ángulo, altura y giro). Los picos que resultan:

  | Eje | Velocidad máxima | Aceleración máxima |
  | --- | --- | --- |
  | Hombro (θ1) | 351 °/s | 18,8 rad/s² |
  | Codo (θ2) | 84 °/s | 5,3 rad/s² |
  | Altura (h) | 0,80 m/s | 7,8 m/s² |
  | Giro (θ4) | 385 °/s | 20,7 rad/s² |

  La herramienta llega a 2,32 m/s.
- **La cinemática no tiene tests en la suite.** La ida y vuelta de IK y FK, y la comparación con el reproductor, se midieron una vez y aparte.

## Decisiones confirmadas con la consigna (23/12/2026)

1. **Un cilindro corto por ventosa, con 25 mm de carrera.** El SCARA baja hasta que apoya la primera caja; las otras dos ventosas siguen bajando a 0,14 m/s hasta que su caja toca, y recién ahí se corta el vacío. La carrera cubre los 20 mm que hay de diferencia con los formatos actuales.
   - La consigna decía 0,2 m/s, pero el criterio pide que ninguna caja apoye a más de 0,15 m/s: se bajó a 0,14.
   - Suma unos 0,2 s por kit en las capas pares. El ciclo queda en unos 3,8 s (la consigna decía 3,3 s, pero la mediana ya era de 3,7 s antes de F4). El delta entrega un kit cada 5,3 s en promedio, así que hay margen.
   - **La alternativa** es una ventosa con resorte. Es más simple, pero empuja las cajas más altas contra las de abajo y no le avisa nada al PLC.
2. **Cada ventosa avisa cuándo apoyó.** Son señales nuevas en la tabla de E/S. Si una llega al final de su carrera sin apoyar, la estación pasa a falla y no suelta la caja.
3. **Límites por articulación.** Se controlan en cada movimiento: si uno los pasa, se alarga su duración. La aceleración deja lugar para la de frenar en una parada de emergencia (0,5 s), que se suma a la del movimiento. Valores del robot genérico:

   | Eje | Velocidad | Aceleración | Recorrido |
   | --- | --- | --- | --- |
   | θ1 | 400 °/s | 25 rad/s² | 270° en total |
   | θ2 | 600 °/s | 40 rad/s² | ±145° |
   | h | 1,0 m/s | 10 m/s² | 200 mm |
   | θ4 | 1000 °/s | 60 rad/s² | ±360° |

   Son redondos y propios, con margen sobre lo que se usa hoy. Contrastados el 23/12/2026 con hojas de datos públicas de dos SCARA de 450 a 650 mm de alcance:

   | Eje | Velocidad publicada | Recorrido publicado |
   | --- | --- | --- |
   | θ1 | 415 °/s | ±132° y ±140° |
   | θ2 | 659 °/s (no queda claro a qué tamaño corresponde) | ±150° |
   | h | 1,02 m/s | 180 y 200 mm |
   | θ4 | 2400 °/s | ±360° y ±400° |

   - **El hombro se corrigió:** la consigna proponía 340° y los comerciales giran entre 264° y 280°. Quedó en 270°. El ciclo usa 188°, así que no cambia nada de lo que se ve.
   - Las aceleraciones no se publican; las de la tabla son una estimación.
   - Fuentes: [Epson LS6-B502S](https://www.epson.eu/en_EU/products/robots/scara-robots/scara-ls6-b502s-rc-90b/p/28438), [ABB IRB 910SC, presentación](https://library.e.abb.com/public/3eb9cb0abf8a45139db9909f1ac0a45d/SCARA_Final%20external_new_0319.pdf) y [ABB IRB 910SC, especificación](https://library.e.abb.com/public/d6fa6536db534bf6992b34242bcc3a46/3HAC056431%20PS%20IRB%20910SC-en.pdf).
4. **El brazo entra en la simulación.** Los dos eslabones y la herramienta entera pasan a ser cuerpos que chocan con las cajas. MuJoCo no calcula contactos entre piezas que se mueven por posición y piezas fijas, así que contra la estructura y los otros robots se mide la distancia mínima durante la corrida: tiene que ser de 10 mm o más.
5. **La receta se prueba con más de un caso:** 4 kits por caja, como hoy, y 2 kits (una sola capa). Es un test, no un universo nuevo para el selector.
6. **Los movimientos de los universos `linea-*` van a cambiar.** Los de F1 y F2 no: tienen que salir idénticos a la referencia. Al cerrar la fase se fija una referencia nueva para los de la línea completa.

## Alcance

- **SCARA:** ventosas con carrera propia, límites por articulación y eslabones en la simulación.
- **PLC:** señales de apoyo, falla por no apoyar y su lugar en `docs/tabla-es.md`. La parada de emergencia tiene que frenar también los cilindros.
- **Guion y reproductor:** la carrera de cada ventosa se graba y se ve. El guion sigue en v5; las ventosas van en un campo opcional, para que los guiones anteriores se sigan leyendo.
- **HMI:** nada nuevo, salvo las señales, que aparecen solas en la estación SCARA.
- **Criterio propio:** `scripts/criterio_f4.py`.

### Fuera de alcance

- **Plegado visible del cartón** en la formadora y en la cerradora: después de la v0.1.
- Paletizador, volteador y optimizador de acomodo (F5). El paletizador también tiene límites sobre el punto de trabajo y eslabones solo dibujados: conviene darle ahí el mismo trato.
- Modo pack y vista de cámaras (F6).
- Unir la subida, el giro y la bajada para ganar tiempo de ciclo: se ve en F7, si el SCARA resulta el cuello de botella.
- Reponer planchas y palets, y retirar el palet lleno.

## Tareas

Se hacen en la sesión principal; el agente indica con qué modelo delegar si conviene.

- [x] Contrastar los límites del SCARA con hojas de datos públicas (agente: haiku)
- [x] Límites por articulación en `Recorrido` y su control en cada movimiento (agente: opus)
- [x] Ventosas con carrera propia en la escena, y su secuencia en el PLC (agente: opus)
- [x] Señales de apoyo, falla y parada con los cilindros en marcha (agente: sonnet)
- [x] Eslabones del SCARA en la simulación y medición de la distancia mínima (agente: opus)
- [x] Carrera de las ventosas en el guion y en el reproductor (agente: sonnet)
- [x] `scripts/criterio_f4.py` (agente: sonnet)

## Cierre de la fase (al final, todo junto)

1. **Tests:**
   - IK y FK de ida y vuelta de los dos brazos, y la FK del reproductor contra la de Python;
   - ningún movimiento pasa los límites por articulación, y uno que los pasaría se alarga;
   - cada ventosa suelta solo después de apoyar; sin apoyo, falla y no suelta;
   - recetas de 2 y de 4 kits;
   - parada con los cilindros bajando;
   - guiones anteriores, sin la carrera, se siguen leyendo.
2. **Auditoría** por un subagente que no escribió el código (opus), con la cinemática del SCARA incluida: la de F3 no la revisó.
3. **Criterio de cierre**, sobre `linea-suelto` (10 min) y `linea-emergencia`:
   - Todas las cajas de envío cerradas llevan los kits de la receta, completos.
   - C3 saca cada caja llena y trae una vacía; nunca avanza con la caja a medio llenar.
   - **Ninguna caja cae más de 1 mm** al soltarla ni llega a más de 0,15 m/s.
   - Dentro de la caja de envío, cada caja queda a menos de 3 mm y 1° de su lugar.
   - Ningún eje pasa sus límites de velocidad, aceleración y recorrido.
   - El SCARA no toca nada que no sea lo que lleva: 0 contactos de los eslabones con cajas y 10 mm o más hasta la estructura y los otros robots.
   - 0 cajas perdidas, 0 tomas fallidas y ninguna falla.
   - El ritmo no baja: al menos 10 kits por minuto del delta en `linea-suelto`.
   - Se siguen cumpliendo los criterios de F3, y los universos de F1 y F2 salen idénticos a la referencia.
   - El guion se repite byte a byte y pesa menos de 0,5 MB por minuto.
   - El precálculo de `linea-corto` tarda como mucho 10 % más que hoy, medido con la PC libre.
   - 60 fps en Chrome de escritorio y 30 o más en el celular del autor.
4. **Informe:** `docs/informes/AAAA-MM-DD-rNN-fase-4-scara-caja-envio.md`.

## Riesgos

- **El margen con los elevadores es mínimo.** Su ciclo dura 3,2 s y ya se midieron kits separados por 3,26 s. Si el SCARA tarda más en dejar libre la bandeja, C2 espera y baja el ritmo. La carrera se usa al soltar, no al tomar, así que no debería afectarlo; se mide igual.
- **Medir distancias en cada paso es caro.** Se hace solo en el criterio, cada varios pasos, y no en el precálculo.
- **La ventosa que baja es una pieza más que sostiene la caja.** La unión tiene que seguir firme mientras el cilindro se mueve; si cede, se revisa la rigidez antes de seguir.
