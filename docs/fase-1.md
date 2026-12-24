# F1 · Cintas, cajas y balanza

## Objetivo

Armar la parte de la línea que mueve y controla cajas, sin robots: C1 continua con balanza dinámica, sensores de presencia y empujador de rechazo, y C2 y C3 indexadas. Desde esta fase cada corrida es un universo con métricas (entradas, aceptadas, rechazadas, perdidas) grabadas en el guion.

Criterio del anteproyecto: las cajas viajan, se pesan, se acumulan y se cuentan sin atravesarse, y las que están fuera de peso salen a rechazo.

## Punto de partida (F0)

- Cinta por arrastre (`sim/linea/escena/cinta.py`): geom fijo sin fricción, condim 1 y prioridad, con una fuerza que imita la fricción contra una superficie que se mueve. Paso de 1 ms.
- Generador con semilla, simulación con un grupo de cuerpos que se reciclan, guion propio v1 (JSON + claves reducidas) y reproductor three.js con línea de tiempo y HUD.
- La tolva de F0 era un sumidero de prueba. Se reemplaza por la tolva de rechazo real y un retiro al final de C1.

## Alcance

- **Disposición en planta** en U, como dato (ver abajo), con lugar reservado para la cámara 1, el delta (F2), el SCARA (F4) y el paletizador (F5).
- **Formatos:** los tres de la tabla del anteproyecto, configurables en el universo; se prueba con dos (F1 y F2). Cada caja apoyada en su cara más estable.
- **Generador por formato:** mezcla de formatos con proporciones configurables, peso normal por formato y defectos inyectados a una tasa configurable:
  - faltante sin prospecto (−15 % del nominal);
  - faltante sin blíster (−40 %);
  - sobrepeso (+15 %).
- **C1 continua** con encoder: posición de la cinta en función del tiempo.
- **Balanza dinámica:**
  - tramo de C1 sobre una celda de carga simulada (un geom de cinta propio);
  - lectura = suma de las fuerzas normales de contacto ÷ g, promediada mientras la caja está entera y sola sobre el tramo;
  - acepta si el peso queda dentro del nominal del formato ± la tolerancia (por defecto ±3σ).
- **Formato de cada caja:** lo da una cámara 1 simulada mínima ubicada antes de la balanza. Da solo el formato, sin ruido; la pose y los daños llegan en F2.
- **Sensores de presencia por haz:** rayos (`mj_ray`) cruzando la cinta. Se graban los flancos y sirven para contar y para disparar la balanza y el empujador.
- **Empujador de rechazo:** pistón lateral cinemático que saca de C1 la caja rechazada y la tira a la tolva de rechazo. Lo dispara un seguimiento por encoder (registro de desplazamiento desde la balanza) confirmado por un sensor frente al empujador.
- **Tolva de rechazo:** las cajas rechazadas se juntan adentro y la tolva se vacía entera cuando tiene 6 (`vaciar_tolva_con`), como la vaciaría un operario. Pedido del usuario (12/12/2026).
- **Final de C1:**
  - tope donde las cajas se acumulan en cola;
  - sin delta todavía: un retiro desde arriba, a ritmo configurable, saca la primera caja de la cola, como lo va a hacer el delta. El cuerpo vuelve al grupo de cajas.
- **C2 y C3 indexadas:**
  - perfil de velocidad trapezoidal con aceleración y paso configurables;
  - llevan bandejas vacías (C2) y cajas de envío vacías (C3) que entran por un extremo y se retiran por el otro;
  - sin PLC todavía, indexan cada un período fijo.
- **Lógica mínima de la entrada** en `sim/linea/plc/entrada.py`: función de scan con el seguimiento por encoder, la decisión de la balanza y el disparo del empujador. En F3 se convierte en máquina de estados con la tabla de E/S.
- **Guion v2:**
  - posición de cada cinta en función del tiempo (para C2 y C3 indexadas, y para la textura del reproductor);
  - claves de los mecanismos (empujador);
  - eventos: flancos de sensores, pesaje (formato, peso medido, aceptada o rechazada) y contadores;
  - métricas de la corrida en el encabezado.
- **Reproductor:**
  - dibuja la escena nueva (tres cintas, balanza, sensores, empujador, tolva de rechazo, tope, bandejas y cajas de envío) y mueve cada cinta según su posición grabada;
  - el HUD suma contadores (entradas, aceptadas, rechazadas) y el último peso.
- **Universos:**
  - `f1-suelto.json`: dos formatos, 5 % de defectos, 10 min;
  - uno corto para tests.

Fuera de alcance: robots, cámara con imagen (pose, daños), máquinas de estado y tabla de E/S (F3), HMI con histograma y selector de universo (F3), alimentador de cajas de envío (F4), modo pack, volteador.

## Decisiones confirmadas (12/12/2026)

1. **Formatos de prueba:** F1 y F2, mitad y mitad. Si el kit va a llevar F1 a F3, la mezcla se cambia en el universo.
2. **De dónde sale el formato para la balanza:** cámara 1 simulada mínima que da solo el formato. La alternativa es clasificar por peso; se descarta porque una F2 sin blíster (27 g) cae cerca de una F1.
3. **Final de C1 sin delta:** retiro desde arriba, a ritmo fijo, de la primera caja de la cola.
4. **Valores de los defectos:** −15 %, −40 % y +15 % del nominal, con tasa total del 5 %. Son valores de partida editables en cada universo.

## Disposición en planta: en U (confirmada el 12/12/2026)

C1 avanza en +x, C2 vuelve en −x y C3 avanza otra vez en +x. La cara de arriba de las tres cintas queda a 0,80 m. Medidas en metros; la celda ocupa unos 3,3 × 3,1 m.

La disposición es un dato y no está fija en el XML: un archivo `modelos/disposiciones/en-u.json` con la posición de las cintas, las estaciones y las zonas de los robots, y la escena se arma desde ahí con MjSpec. Cada universo dice qué disposición usa. En la v0.1 hay una sola, la U; la disposición en línea (todo en +x, unos 6 × 2 m) queda para después de la v0.1.

Regla de la disposición: cada robot tiene dentro de su espacio de trabajo el final de la cinta que lo alimenta, con el tope y la cola.

| Elemento | x | y | Notas |
| --- | --- | --- | --- |
| C1 continua (+x) | 0 a 2,80 | −0,10 a 0,10 | 0,20 m de ancho (entra F3 de 140 mm a lo ancho) |
| Cámara 1 (mínima) | 0,40 | sobre C1 | pórtico |
| Tramos de C1 | entrada 0 a 0,50; espaciadora 0,50 a 0,68; balanza 0,68 a 0,82; salida 0,82 a 1,30; C1 1,30 a 2,80 | −0,10 a 0,10 | cada tramo con su motor (ver abajo) |
| Sensor S1 | 0,68 | cruza la entrada de la balanza | abre la ventana de pesaje |
| Sensor S2 y empujador | 1,00 y 1,12 | sobre la salida, empuja hacia −y | paleta de 140 mm; carrera de 0,20 m en 120 ms, 10 ms afuera y 120 ms de vuelta |
| Tolva de rechazo | 0,98 a 1,38 | −0,13 a −0,45 | piso a 0,40 m; paredes hasta 1,00 m, más altas que la cinta, para frenar las cajas que salen despedidas |
| Zona del delta (F2) | centro 2,48 | centro 0,27 | Ø 0,9 m: cubre C1 de 2,12 a 2,80 (tope a 0,42 m del centro) y C2 de 2,13 a 2,83 |
| Tope y cola | cola hasta 2,80 | sobre C1 | retiro desde arriba en la primera caja; guías laterales de 15 mm de alto, a 180 mm entre sí, en todo el tramo de 1,30 a 2,80 |
| C2 indexada (−x) | 3,10 a 0 | 0,40 a 0,70 | bandejas de kit; el tramo de 3,10 a 2,83 es la espera de la bandeja vacía siguiente |
| Zona del SCARA (F4) | centro 0,25 | centro 0,90 | alcance 0,5 m: final de C2 a 0,43 m; cubre el inicio de C3 |
| C3 indexada (+x) | 0 a 2,60 | 1,00 a 1,45 | cajas de envío |
| Paletizador (F5) | 2,80 | 1,55 | final de C3 a 0,44 m |
| Palet (F5) | 2,00 a 3,20 | 1,65 a 2,65 | 1200 × 1000 mm |

**Controladora de peso con espaciadora (confirmada el 12/12/2026).** Entre la entrada de C1 y el resto de C1 hay tres tramos cortos con motor propio, como en una controladora de peso industrial: espaciadora, balanza y salida. Los tres van más rápido que C1 (por defecto, el doble), así que el hueco entre cajas crece justo antes de pesar sin bajar el ritmo de la línea.

- El generador sortea el **hueco** entre cajas sobre la entrada de C1, no el paso de centro a centro.
- Sobre los tramos rápidos, hueco = factor × (largo de adelante + hueco en C1) − largo de adelante; con factor 2, largo de adelante + 2 × hueco en C1.
- Largo de la balanza = largo de la caja más larga, girada como puede llegar (F2 a 2°: 84 mm) + velocidad × ventana de pesaje.
- La ventana de pesaje empieza cuando el borde trasero libera S1 (la caja está entera sobre la balanza) y tiene que terminar antes de que entre la caja siguiente: el hueco sobre los tramos rápidos tiene que ser de al menos velocidad × ventana. Con F1 detrás y la espaciadora al doble, ese hueco es de 60 mm + 2 × el de C1, así que alcanza con cualquier hueco en C1.
- **Medido (12/12/2026, `sim/experimentos/f1_balanza.py`, 38 cajas):** la lectura simulada se asienta en unos 20 ms. Promediando 100 ms desde que se libera S1, el error máximo es de 0,013 g, 15 veces menos que el criterio de 0,2 g. Con 50 ms ya da 0,012 g, pero se deja 100 ms como margen: una celda de carga real necesita filtrar.
- **Balanza fijada en 140 mm** (84 mm + 0,5 m/s × 0,1 s), con ventana de 100 ms. Medido: cada caja está entera y sola sobre la balanza entre 112 y 159 ms.
- El empujador va sobre la salida, a la velocidad de la balanza, donde los huecos todavía son grandes: con huecos de 30 mm en C1 la paleta del empujador tocaría la caja siguiente. Es una decisión auxiliar, avisada.
- La velocidad de la espaciadora es otro parámetro del universo, para el optimizador de F7.

## Tareas

- [x] Proponer la disposición en planta (plano con medidas y lugar de cada estación futura) y confirmarla con el usuario (agente: opus) → en U, hecha en la sesión principal
- [x] Universo v2: formatos, mezcla, defectos, tolerancia, cintas (continua o indexada) y estaciones; validación al cargar (agente: sonnet)
- [x] Generador por formato con defectos inyectados, con secuencia independiente de la duración (agente: sonnet)
- [x] Cinta indexada: perfil trapezoidal sobre el modelo por arrastre. Medir cuánto resbalan bandejas y cajas de envío al acelerar y, si resbalan, comparar con tacos fijos a la cinta (agente: opus)
  - Medido (12/12/2026, 25 s de `f1-corto`): las bandejas de C2 quedan a 0,036 mm como máximo de su puesto (84 indexados) y las cajas de envío de C3 a menos de 0,001 mm. No resbalan, así que no hacen falta tacos.
  - Por qué: con el arrastre, el soporte sigue a la cinta con un retraso de a/k (2 m/s² ÷ 200 1/s = 1 cm/s) que se compensa al frenar. Solo resbalaría si la aceleración pasara de μ·g = 5,9 m/s², y los perfiles usan 2 y 1,5 m/s².
  - En F1 el soporte del último puesto se retira al empezar cada indexado y entra uno nuevo en el primero al terminar.
- [x] Escena F1 armada con MjSpec desde `modelos/disposiciones/en-u.json`: tres cintas, tramo de balanza, tope, empujador, tolva de rechazo, sensores (agente: sonnet)
- [x] Balanza dinámica: lectura por fuerzas de contacto, ventana de pesaje y error frente a la masa real (agente: opus)
- [x] Sensores por haz, cámara 1 mínima, seguimiento por encoder y empujador (`sim/linea/plc/entrada.py`) (agente: sonnet)
  - El pesaje descarta los primeros 5 ms después de que baja S1: el haz se libera 1 a 4 ms antes de que la caja deje de tocar la espaciadora, y esas lecturas parciales daban un sesgo de −0,14 %. Con el asentamiento, el error medido en 121 pesajes (1 min de `f1-corto`) es de 0,028 g como máximo.
  - El empujador hace una carrera corta (0,20 m): alcanza con pasar el centro de la caja bien más allá del borde de la cinta. Empezó con 70 ms de salida (ciclo de 150 ms, pico de 4,3 m/s).
  - **Cambio al cierre (19/12/2026, decidido por el autor):** con 70 ms, el golpe hundía la paleta 28 mm en la caja y la caja expulsada se clavaba hasta 31 mm en la pared de la tolva. Pasó a 120 ms de salida y 120 de vuelta (ciclo de 250 ms, pico de 2,5 m/s). Con el hueco mínimo, la caja siguiente llega al borde de la paleta 220 ms después del disparo, cuando la paleta ya se retiró a 11 mm de la caja más ancha. `validar_campo` comprueba ese despeje y falla si no alcanza.
  - **Contacto más rígido (19/12/2026, decidido por el autor):** todos los geoms usan `solref` de 0,004 s en lugar del 0,02 s de MuJoCo (`SOLREF_CONTACTO` en `linea.py`). Sobre las cintas y en la cola el solape queda por debajo de 0,2 mm y 1 mm, y el pesaje y el precálculo mejoran (0,007 g de error y 82 s de reloj por minuto de `f1-corto`, contra 0,028 g y 180 s).
  - Con 0,16 m, en `f1-suelto` dos F1 quedaron con el centro justo sobre el borde de la cinta (y = −0,10), siguieron hasta la cola y la trabaron: la presión de la cola sacó 13 cajas por los costados. Se subió la carrera a 0,20 m y se agregaron guías laterales en el último tramo de C1 (decisión auxiliar, avisada).
- [x] Acumulación contra el tope y retiro desde arriba (agente: sonnet): el retiro toma la primera caja de la cola cuando la cola tiene más de `cola_objetivo` cajas quietas (11 o más, así siempre quedan 10 contra el tope; hasta el cierre era con 10 y la cola oscilaba entre 9 y 11), cada `periodo_retiro_s` (0,45 s) como mucho; la sube 12 cm en 0,25 s y la devuelve al grupo.
- [x] Métricas de la corrida y guion v2 (posición de cintas, mecanismos, eventos), con su lector en el reproductor (agente: sonnet)
  - La posición de las cintas indexadas y la carrera del empujador no se graban muestreadas: el guion lleva el perfil y los instantes de arranque (comienzo de cada indexado, cada disparo), y el reproductor calcula con el mismo perfil que la simulación. Pesa casi nada y en F3 sirve igual, cuando los arranques los decida el PLC.
  - `f1-corto`: 377 kB por minuto simulado. La mayor parte son las claves de la cola (avanza a tirones con cada retiro) y de las bandejas (cada aceleración pide unas 7 claves para quedar dentro de 0,5 mm).
- [x] Reproductor: escena F1, cintas con su posición grabada, empujador y contadores en el HUD (agente: sonnet). Las paredes de la tolva son de policarbonato translúcido, para que no tapen el empujador.

## Cierre de la fase (al final, todo junto)

1. **Tests:** generador por formato y defectos; lectura de la balanza; disparo del empujador; cinta indexada; guion v2 de ida y vuelta; determinismo; lector v2 en el reproductor.
2. **Auditoría:** revisión del código por un subagente que no lo escribió.
3. **Criterio de cierre**, sobre `f1-suelto` (10 min simulados):
   - Ninguna caja perdida: cada caja termina retirada al final de C1, en la tolva de rechazo o todavía en la cinta.
   - Ninguna caja atraviesa otra ni la cinta (solape < 1 mm) y ninguna se vuelve inestable.
     - **Tolerancias en el camino del rechazo (decididas por el autor el 21/12/2026):** < 5 mm en el golpe del empujador y contra las paredes de la tolva, y < 8 mm en la caída libre dentro de la tolva (cajas contra el piso o contra otras cajas, a unos 2,8 m/s). Con paso de 1 ms no se puede bajar de eso sin duplicar el precálculo, y dentro de la tolva no se ve.
   - Balanza: error de lectura < 0,2 g en todas las cajas (σ del formato F1: 1 g).
   - Toda caja cuyo peso real queda fuera de tolerancia va a la tolva de rechazo, y ninguna dentro de tolerancia va a rechazo. Se excluyen las cajas a menos de 0,2 g del límite, que se informan aparte.
   - Cola de al menos 10 cajas contra el tope sin temblar (velocidad media < 1 mm/s).
     - **Cómo se mide (decidido por el autor el 21/12/2026):** sobre las cajas asentadas, fuera de los 0,3 s que siguen a la llegada de una caja nueva a la cola. El golpe de cada llegada empuja la cola unos milímetros: no es temblor y se informa aparte.
   - C2 y C3 indexan con un error de posición final < 0,5 mm, y bandejas y cajas de envío no resbalan más de 0,5 mm.
   - Contadores coherentes: entradas = aceptadas + rechazadas + en cinta, y los flancos de los sensores coinciden con las cajas generadas.
   - El guion sale idéntico byte a byte al repetir el universo y pesa < 0,5 MB por minuto simulado.
   - Reproductor: 60 fps en Chrome de escritorio y 30 o más en el celular del autor.
     - **Al cierre (21/12/2026, decidido por el autor):** se aceptó la medición con un celular emulado en Chrome (51 fps con la CPU 6 veces más lenta). La medición en el celular real sigue abierta.
4. **Informe:** `docs/informes/AAAA-MM-DD-rNN-fase-1-cintas-balanza.md`.

## Queda abierto

- El costo del precálculo (45 a 60 s por minuto simulado en F0) va a crecer con más cuerpos. Si `f1-suelto` pasa de 15 min de reloj, conviene acelerarlo antes de F2.
- El encuadre de la cámara en el celular en vertical (de F0) se resuelve en F3, con la HMI.
- El modelo del celular con que se mide no está anotado.
- **La espaciadora no se distingue en el reproductor (observación del 12/12/2026, se corrige en F2).** Los cinco tramos de C1 se dibujan como una sola cinta continua: solo se nota que las cajas cambian de velocidad en un punto, y no se ve qué las separa ni que la cola de atrás queda retenida. En F2, proponer y consultar antes de implementar entre:
  - *Solo visual:* cada tramo como cinta propia, con su rodillo de punta, una separación chica entre tramos, un motor por tramo, un color de banda distinto para los tramos rápidos y una textura con marcas que deje ver la diferencia de velocidad.
  - *Cambio de mecanismo:* una compuerta o escape al final de `c1_entrada` que retiene la cola y libera las cajas de a una. Cambia la simulación, así que hay que recalcular los universos y revisar los criterios de F1.
