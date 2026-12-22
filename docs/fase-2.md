# F2 · Delta

> **Estado:** consigna confirmada por el autor el 21/12/2026, con el pulmón junto a C1. **Fase cerrada el 22/12/2026:** `docs/informes/2026-12-22-r03-fase-2-delta.md`.

## Objetivo

Sumar el primer robot: un delta cinemático propio que toma cada caja aceptada desde arriba, siguiéndola sobre C1, y arma kits de una F1, una F2 y una F3 sobre las bandejas de C2. El delta reemplaza al retiro desde arriba de F1.

Criterio del anteproyecto: arma kits de 3 sin perder cajas a la velocidad de C1 por defecto.

## Punto de partida (F1)

- Línea completa sin robots, con una sola disposición en planta: `modelos/disposiciones/en-u.json`. Incluye C1 con controladora de peso (espaciadora, balanza y salida al doble de C1), empujador y tolva de rechazo, tope y cola al final de C1, y C2 y C3 indexadas a período fijo.
- Contacto rígido (`solref` de 0,004 s), paso de 1 ms y guion v2. Para las cintas indexadas y el empujador, el guion lleva el perfil y los instantes de arranque.
- Costo del precálculo: `f1-suelto` (10 min simulados) tarda 15,3 min de reloj.
- Al final de C1, un retiro desde arriba hace de delta. Ese retiro se va en esta fase.

## Decisiones confirmadas (21/12/2026)

1. **El delta sigue a las cajas en movimiento** sobre C1 por defecto (seguimiento de la cinta). La cola contra el tope queda como colchón: el delta también toma de ahí cuando el formato que falta está en la cola.
2. **La espaciadora pasa a tener una compuerta real.** Nada queda como "solo visual" ni como simplificación. Cambia la simulación, así que se recalculan los universos de F1 y se vuelve a medir su criterio.
3. **El kit lleva una F1, una F2 y una F3**, una unidad de cada formato, como dice el anteproyecto.
4. **El caudal baja a unas 55 cajas por minuto.** C1 sigue a 0,25 m/s y el delta trabaja con aceleraciones de unos 3 g. Subir el caudal queda para el optimizador de F7. *Cambiado por la decisión 16:* `c1_entrada` a 0,20 m/s, unas 44 cajas por minuto, porque no tiene sentido que lleguen más rápido de lo que el delta toma.
5. **C2 avanza cuando el kit está completo, no a período fijo.** Con período fijo se llevaría bandejas incompletas. En F2 lo avisa directamente el planificador del delta; en F3 esa señal pasa por el PLC.

## Decisiones confirmadas con la consigna (21/12/2026)

1. **Pulmón junto a C1.** Las cajas llegan en orden al azar, así que la cola puede llenarse con un formato que el kit no necesita. Entonces las cajas del formato que falta quedan atrás, fuera del alcance del delta, y la línea se traba. Se propone una mesa de espera fija con unos 5 lugares, dentro de la zona del delta: y de 0,15 a 0,35 m (entre C1 y C2), x de 2,20 a 2,75 m. Ahí el delta deja la caja que sobra y la retoma cuando el kit la necesita. Es habitual en celdas de armado de kits.
2. **Pose para tomar: cámara 1 más seguimiento por encoder, tramo a tramo.** Se mide el error contra la pose real en el punto de toma. Si pasa de 2 mm (por los cambios de velocidad entre tramos), se consulta agregar una cámara sobre C1 antes de la zona del delta.
3. **La compuerta** va al final de `c1_entrada`, a x = 0,50 m, y retiene la cola. Libera una caja cuando se cumplen dos condiciones:
   - la anterior ya dejó libre un sensor puesto después de la compuerta;
   - pasó un período mínimo configurable desde la última liberación.

   Ese período limita el caudal a lo que el delta puede tomar.

## Decisiones tomadas durante la fase

1. **Lógica de la compuerta** (`sim/linea/plc/compuerta.py`). Hay dos haces: sa, 20 mm antes de la cara, y s0, 20 mm después de la paleta (5 mm desde la decisión 16).
   - Una caja queda liberada cuando su frente corta s0.
   - La compuerta cierra solo con los dos haces libres, así nunca baja sobre una caja.
   - Empieza a abrir un poco antes de que se cumpla el período. Ese adelanto es media subida de la paleta más el tramo de la cara a s0 a la velocidad de la cinta (unos 145 ms), así la caja retenida corta s0 justo al cumplirse el período.
   - Sin ese adelanto aparecían 2 liberaciones dobles en `f2-corto`: la caja retenida llegaba tarde a s0 y la siguiente pasaba antes de que la paleta bajara. Con el adelanto no hay ninguna.
   - Una liberación es doble si llega antes del período menos 50 ms.
2. **Período mínimo por universo.**
   - `f1-suelto` y `f1-corto` usan 0: la compuerta queda abierta todo el tiempo. Ese flujo trae huecos de 30 a 70 mm, donde la paleta no entra. Con 0,40 s retenía 199 cajas, todas como liberación doble.
   - `f2-suelto` y `f2-corto` usan 0,9 s.
     - En la prueba en papel, con 558 cajas, retuvo 50, nunca más de 2 seguidas y sin dobles.
     - Con 1,0 s llegaba a retener 11 seguidas.
3. **La cámara 1 pasa de x = 0,40 a 0,60 m**, sobre la espaciadora, después de la compuerta.
   - La cola retenida llega hasta x = 0,40. El borde trasero de una F3 quedaba en el haz de la cámara y lo hacía titilar: 833 lecturas para 56 cajas y rechazos cruzados.
   - Después de la compuerta, cada caja pasa sola y a ritmo de la espaciadora.
4. **Dibujo de los tramos.** Cada tramo tiene su rodillo en cada punta y su motor debajo. Son geoms solo visuales, que no chocan. Los tramos rápidos de la controladora (espaciadora, balanza, salida) tienen la banda azul oscura.
5. **Base del delta a z = 1,88 m, no 1,80, y ventosa de 80 mm** (confirmado por el autor el 21/12/2026).
   - El barrido de IK de la consigna ponía la zona de trabajo (z de 0,80 a 1,05 m) en el centro de la plataforma. Pero lo que tiene que llegar a esas alturas es la punta de la ventosa: la caja más alta, sobre la bandeja, tiene la cara de arriba a 0,855 m.
   - La ventosa con el eje del giro mide 80 mm, así que la plataforma trabaja 80 mm más arriba.
   - Con la base a 1,80 m los brazos llegarían a −35° y el codo a |cos| 0,69. Con 1,88 m quedan exactamente los números del barrido confirmado: brazos de −22° a 81°, rótulas hasta 30° y |cos codo| 0,53. Es un solo número en `en-u.json`.
6. **Pórtico del delta:** cuatro postes en x de 1,86 a 3,10 m e y de −0,28 a 0,82 m, de 2,06 m de alto. Quedan fuera de C1, C2 y C3 y a más de 0,8 m del eje, donde los brazos no llegan. Es solo visual.
7. **Límites articulares:** brazos de −30° a 90° y rótulas hasta 40° fuera del plano del brazo. Al cargar la disposición se verifica que el delta alcance el borde y el eje de la zona, arriba y abajo, sin pasarlos.
8. **Piezas móviles del delta en MuJoCo:** son cuerpos mocap que no chocan (brazos, dos barras por antebrazo y plataforma con la ventosa). El simulador los ubica con la FK. El reproductor los va a dibujar con su propia FK, así que no van en la escena fija del guion.
9. **Trayectorias** (`sim/linea/cinematica/trayectoria.py`). Cada traslado va de un marco a otro; un marco es la caja que avanza con C1, o algo quieto como la bandeja, el pulmón o la cola.
   - El TCP sube derecho siguiendo al marco de origen. Una quíntica horizontal general (posición, velocidad y aceleración en las dos puntas) lo lleva al punto donde va a estar el destino, con su velocidad. Después baja derecho siguiendo al destino.
   - Lo vertical se solapa con lo horizontal y de ahí sale el arco. El giro de la ventosa es otra quíntica, mientras dura lo horizontal.
   - La duración es la mínima, con resolución de 0,5 ms, que respeta 3 m/s y 30 m/s² sumando todos los ejes. Lo vertical usa el 60 % de los límites: dio el ciclo más corto en un barrido de 0,3 a 0,7.
   - Despegue: 45 mm por defecto, más que la caja más alta, para tomar de la cola o dejar entre cajas. El planificador lo baja a 15 mm donde no hay vecinas cerca.
   - Altura de cruce: 0,92 m con caja colgada y 0,88 m vacío.
   - **Ciclo medido:** de toma a toma son unos 1,09 s. Ese tiempo es tomar una caja en movimiento sobre C1 (60 ms de vacío), dejarla en la bandeja (40 ms para soltar) y volver a la siguiente.
   - **Riesgo:** a unas 52 aceptadas por minuto hacen falta 1,15 s por caja en promedio, o sea el delta ocupado cerca del 95 %, sin contar los viajes al pulmón. Se va a ver con el planificador; si no da abasto, se consulta subir el período de la compuerta o los límites del delta.
10. **Cara de la compuerta de baja fricción** (0,15, como el plástico UHMW de las compuertas reales).
   - La paleta ya tenía 0,3, pero no se aplicaba. MuJoCo usa la fricción mayor del par, o sea la de la caja (0,6). Ahora la paleta tiene prioridad y manda la suya.
   - Con 0,6, al subir la paleta arrastraba la cara de la caja retenida y la giraba.
     - En `f2-corto` una F3 quedó girada 17°. Girada tapaba S1 más tiempo, así que el pesaje arrancó tarde con la caja saliendo de la balanza.
     - Pesó 63 g en lugar de 80 y fue rechazada. Después S2 no la confirmó y siguió hasta C1 sin que la empujaran.
   - Con 0,15 ninguna caja gira más de 1,9° al pasar la compuerta, y no hay rechazos ni cajas sin confirmar por esa causa. Con 0,3 todavía giraba una 5°.
11. **Rastreo de las cajas** (`sim/linea/plc/rastreo.py`).
   - La cámara 1 informa la pose (centro y giro) en el flanco de su haz, con ruido: 0,3 mm por eje y 0,2° de giro, con semilla propia derivada de la del universo. La cámara 2 tiene el mismo ruido.
   - Desde ahí, cada tramo mueve la pose con su encoder (0,1 mm por pulso), según el tramo que tiene debajo del centro.
   - En C1 ninguna pasa del tope ni de la caja de adelante: así se estima la cola.
   - Una rechazada se deja de rastrear cuando sale el empujador para ella. Si S2 no la confirma, se la sigue rastreando.
   - **Error medido** en `f2-corto` con la cola corta, sobre cajas que avanzan libres por la zona del delta (x de 2,12 a 2,60 m):
     - A lo largo de la controladora el error es menor que 0,5 mm.
     - Al pasar de la salida (0,5 m/s) a C1 (0,25 m/s), la caja resbala y queda adelante de lo estimado. Son 15,3 mm en F1, 18,4 en F2 y 20,7 en F3, siempre iguales para cada formato (± 0,5 mm).
     - Corregido ese corrimiento por formato, el error queda en 0,9 mm como máximo y el del giro en 0,4°.
     - En la cola, con las cajas quietas, el error es de 0,1 mm.
12. **Cámara 2 sobre C1, en x = 1,70 m** (confirmado por el autor el 21/12/2026, en lugar de compensar el paso por formato).
   - Mide de nuevo la pose de la pista más adelantada que todavía no pasó por ella. Solo la corrige si lo medido está a menos de 35 mm de lo estimado; si no, lo cuenta como anomalía. También cuenta si el formato no coincide.
   - Desde ahí hasta el delta la caja no cambia de cinta. Así no depende de una calibración, que habría que rehacer cada vez que F7 cambie velocidades o entre un formato nuevo.
   - **Error medido** en `f2-corto` con la cola corta, sin anomalías:
     - Cajas que avanzan libres por la zona del delta (x de 2,12 a 2,60 m): 1,0 mm como máximo y 0,4° de giro.
     - Cajas quietas en la cola: 1,7 mm como máximo. Pero el giro llega a 3,4°, porque las cajas giran al chocar contra el tope o contra la de adelante, después de la cámara 2.
     - Cajas frenando contra la cola: hasta 6,5 mm.
   - Por eso el planificador toma las cajas en movimiento antes de que lleguen a la cola, y de la cola solo cuando están quietas. El giro en la cola queda abierto para el planificador.
13. **Ventosa con soldadura y pulmón** (`sim/linea/escena/ventosa.py`, como dice el anteproyecto).
   - Cada caja tiene una soldadura (`weld`) a la plataforma del delta, apagada. Con vacío pedido, se prende cuando la punta de la ventosa toca la cara de arriba de una caja: dentro de la cara, hasta 3 mm por encima (el fuelle cede) y 2 mm por debajo. Guarda la pose relativa de ese momento. Al cortar el vacío se apaga.
   - La caja pegada sigue siendo un cuerpo libre: tiene gravedad y choca con lo que encuentre. El guion registra la toma, con la pose relativa a la plataforma, y la suelta.
   - **La plataforma no es mocap.** MuJoCo le da velocidad cero a un mocap, y la amortiguación de la soldadura frenaba la caja: 7,9 mm de atraso. Ahora tiene junta libre, sin gravedad y con 50 kg, y el simulador le fija pose y velocidad en cada paso. Brazos y barras siguen siendo mocap.
   - El mando del delta es una función `mando_delta(t, rastreo, vacío)` que ve lo mismo que el PLC y devuelve el TCP, su velocidad, el giro y el vacío pedido. El planificador va a ser esa función.
   - **Pulmón:** mesa fija en x de 2,20 a 2,75 m e y de 0,15 a 0,35 m, con la cara a la altura de las cintas. Tiene 5 lugares cada 110 mm sobre y = 0,25. Al cargar se verifica que esté dentro del alcance del delta y fuera de las cintas.
   - **Prueba armada a mano** en `f2-corto`: toma una F1 en movimiento sobre C1, la deja en el lugar 0 del pulmón, la retoma y la deja en el lugar 2 girada 30°.
     - La caja sigue a la ventosa con 0,07 mm de error como máximo.
     - Queda a 0,07 mm del centro del lugar, apoyada, y girada 29,7° (el giro medido de la caja era −0,3°).
14. **Planificador del delta, C2 a demanda y cámara 3** (`sim/linea/plc/planificador.py`).
   - **Cámara 3**, cenital sobre el final de C1 (x de 2,10 a 2,80 m, 20 Hz): vuelve a medir las cajas cuando quedan quietas en la cola, 0,2 s después de detenerse. El delta toma de la cola solo cajas quietas y medidas.
   - **C2 a demanda:** arranca un indexado con el aviso de kit completo, con el período como mínimo entre arranques. El delta avisa recién cuando la ventosa subió sobre el kit. El guion guarda los arranques.
   - **La bandeja se detiene frente al centro de la zona del delta:** el primer puesto de C2 se corre para que uno quede en x = 2,48 m. Vale para cualquier cinta indexada que pase por la zona.
   - **Kit:** en fila a lo largo de la bandeja, de atrás para adelante F3, F2 y F1, con 15 mm entre cajas y hasta los bordes, giradas como C2. Al salir de la zona se mide cada caja contra su lugar, en el marco de la bandeja. Al final de C2, la bandeja se retira con las cajas que lleva.
   - **Reglas del planificador**, cada vez que el delta queda libre:
     - con el kit completo, sube y avisa;
     - si no, la caja del formato que falta que termine antes: en movimiento sobre C1, en la cola o en el pulmón (con ventaja para el pulmón y para la cola);
     - una caja en movimiento solo si se la toma dentro de la zona y sube antes de llegar a la cola;
     - si no hay ninguna y la cola llega a 0,15 m del borde de la zona, una caja de C1 va al lugar libre más cercano del pulmón, con castigo por formato repetido;
     - si no, espera arriba.
   - **De la cola, solo la última.** Al levantar una caja pegada a otra, el roce le levanta el borde a la vecina, que se inclina y se acuña (24 N de normal; la vecina subió 47 mm). Pasa aunque la fricción cartón-cartón baje a 0,3: la compresión que dejó la cinta queda trabada, porque la soldadura sostiene la caja y la de adelante no se mueve. Por eso el delta toma solo la última de la cola, si la que viene por C1 no la alcanza antes de que suba, y antes de subir la aparta 1,5 mm de la de adelante en 40 ms. Una del medio de la cola tiene atrás la presión de todas las que empuja la cinta.
   - **Ventana de pesaje:** la F3 (100 mm) está entera sobre la balanza (140 mm) solo 80 ms a 0,5 m/s, y la ventana era de 105 ms: pesaba 9 % menos y se rechazaban casi todas. En F1 no se vio porque no había F3. Los universos de F2 pesan en 70 ms, y al cargar un universo se verifica que la ventana entre con la caja más larga.
   - **Medido en `f2-corto`, 60 s:**
     - 36 tomas sin fallas, con 0,94 mm y 0,27° de error de pose como máximo;
     - 9 kits, todos con F1, F2 y F3, a 0,94 mm y 0,27° de su lugar como máximo;
     - ninguna caja perdida.
   - **El delta no da abasto:** llegan 51 aceptadas por minuto y salen unos 9 kits por minuto (27 cajas). El pulmón se llena y la cola pasa del borde de la zona. Con límites más altos el ciclo baja de 1,05 s a 0,68 s (100 m/s² y 5 m/s), pero los kits solo pasan de 9 a 12. La traba es de orden: la cola se vacía solo desde atrás y las cajas del principio quedan atrapadas. El autor eligió zonas de acumulación (decisión 15).
15. **C1 acumula sin presión** (`sim/linea/plc/acumulacion.py`, elegido por el autor).
   - **C1 en 12 zonas de 125 mm** (disposición: `"zonas"` en la cinta). Cada zona es un tramo con su motor, su encoder y un sensor de haz 30 mm antes de su final. Los motores arrancan y frenan con rampa de 2,5 m/s², menos que mu·g, así que la caja sigue a la cinta. El sensor s3, al final de la salida, cuenta las que entran a C1.
   - **Cuentas y motores (PLC de las zonas):** una caja pasa de una zona a la siguiente cuando su borde trasero libera el sensor; sale de la zona cuando el delta la toma (el planificador avisa, y el flanco del sensor que tapaba se ignora). Una zona anda si su sensor está libre o si la de adelante está vacía; la última, solo con su sensor libre. Una caja que llega al final de su zona con la de adelante ocupada se detiene a unos 17 mm del final: las quietas quedan separadas por 25 mm o más. La zona de una caja tomada cuenta como vacía 0,15 s después, con la caja ya arriba de las que llegan.
   - **Permiso de la compuerta:** abre solo si, con las cajas de C1, las liberadas que todavía no entraron y la que va a liberar, quedan 3 zonas vacías, y si ninguna de las 2 primeras zonas tiene una caja parada. Una primera versión pedía zonas vacías seguidas desde la entrada; contaba como obstáculo a las cajas en marcha, la compuerta se trababa, las cajas se juntaban contra la paleta y pasaban de a dos.
   - **Rastreo:** cada pista sigue el encoder de la zona que tiene debajo, y está quieta mientras ese encoder no avanza. La cámara 3 mide las quietas de su campo después del asiento.
   - **Planificador:** sin la regla de la última de la cola ni el retroceso. Corre la lógica de las zonas hacia adelante (`Acumulacion.prever`, 1D, 2,5 s) con las posiciones del rastreo, y toma de C1 solo una caja que sigue a velocidad constante, en marcha o quieta, hasta 0,05 s después de levantarla. Lleva al pulmón cuando nada de lo que falta está al alcance y las 5 zonas al alcance del delta están ocupadas.
   - **Medido en `f2-corto`, 40 s:** 24 tomas sin fallas (0,94 mm y 0,32° de error de pose como máximo); 7 kits completos, a 0,94 mm y 0,27° de su lugar; ninguna caja perdida, ninguna liberación doble y las cuentas de las zonas sin errores.
   - **Traba por formato:** en los 60 s completos, a los 38 s el pulmón está lleno de F1 y F2, las 5 zonas al alcance también, y la F3 que falta viene atrás. El delta queda ocioso 20 s, la compuerta retiene, las cajas se juntan contra la paleta y se pierden 6 en la entrada. Con la mezcla al azar y los rechazos, siempre puede sobrar un formato y faltar otro: con buffers finitos hace falta una salida para el excedente. Queda a decidir por el autor.
16. **Cinta de retorno** (`sim/linea/plc/retorno.py`, elegida por el autor el 21/12/2026) y entrada más lenta.
   - **Disposición:** el retorno corre en −x a y = −0,23 m, de x = 2,82 a 1,51 m, con guía solo del lado −y y un motor con rampa de 2,5 m/s².
     - El empujador de desvío está del lado +y de la última zona de C1 y pasa la caja al retorno. El de reingreso, al final del retorno, la devuelve a la zona de índice 2 de C1, antes de la cámara 2.
     - Los dos son paletas de 120 mm con carrera de 240 mm, 350 ms de ida y ciclo de 0,71 s. Las guías tienen aberturas frente a cada uno.
     - Entre las cintas, una chapa fija (puente) cubre la luz de 30 mm. Sin ella, la caja empujada se trababa en el hueco y salía despedida.
     - El pulmón pasa a x de 2,10 a 2,65 m, para dejar lugar al desvío, y el pórtico a y desde −0,45 m.
   - **Desvío:** cuando nada de lo que falta está al alcance y las zonas al alcance están llenas, el planificador manda al retorno la caja quieta de la última zona si no hace falta para el kit. Así no ocupa al delta.
     - Si no se puede desviar, lleva una al pulmón, con 2 cajas por formato como máximo.
     - El retorno frena antes del empujón, y la zona descuenta la caja recién cuando la paleta volvió, para que la de atrás no avance contra la paleta.
     - El PLC sigue cada caja del retorno por encoder, con el formato que ya conocía; el retorno no tiene sensores.
   - **Reingreso:** el retorno frena la primera caja de modo que su frente en C1 quede 12 mm antes del sensor de la zona de reingreso. Así cae entera entre dos sensores; la F3, de 100 mm, también entra.
     - En una primera versión caía a 1,47 m y tapaba el sensor de la zona 1: la zona quedaba frenada y una cuenta, colgada.
     - Con una caja esperando, la compuerta no libera. El reingreso tiene prioridad. Así el retorno no se traba por la compuerta, pero sí por formato (ver abajo).
     - Cuando las zonas 0 a 3 están vacías y no hay cajas en camino desde la compuerta, el PLC frena esas zonas. Con las zonas quietas sale el empujador, y las zonas vuelven a andar cuando la paleta volvió.
     - La pista nueva queda decidida. La cámara 2 la asocia solo por el avance, porque de costado la caja queda donde la frena la fricción, de 30 a 50 mm más allá del final de la paleta.
   - **Compuerta, cierre en el hueco:** después de retener un rato, la cola queda pegada contra la paleta y sa no se libera nunca. Así salían liberaciones dobles, y dos cajas pegadas en una zona pasaban por su sensor con un solo flanco.
     - s0 pasa a 5 mm después de la paleta. Durante 20 ms desde que s0 se libera, la compuerta cierra aunque sa esté tapado.
     - La espaciadora corre más rápido y abre el hueco: con una F1 pegada, la de atrás queda unos 17 mm antes de la cara.
   - **Alimentación que espera:** si el lugar de alta en `c1_entrada` está ocupado, la caja espera y las de atrás se corren con ella, como si la línea de aguas arriba se detuviera. Se cuentan las esperas y el tiempo.
   - **Velocidad de entrada** (pedido del autor: que no lleguen más rápido de lo que se toman). Medido en `f2-corto`, 90 s, con el retorno:

     | `c1_entrada` | Kits | Esperas de la alimentación | Delta ocioso |
     | --- | --- | --- | --- |
     | 0,15 m/s | 10 | 0 | 40,6 s |
     | 0,18 m/s | 12 | 3 (6,5 s) | 31,1 s |
     | 0,20 m/s | 14 | 5 (12,0 s) | 27,5 s |

     Queda en 0,20 m/s. Con menos cajas en la cola, el delta tiene menos de dónde elegir y está más tiempo ocioso esperando el formato que falta. El límite es la mezcla de formatos, no el caudal.
   - **Con 0,20 m/s, 90 s:** 14 kits a 1,41 mm de su lugar como máximo; 51 tomas sin fallas; 8 desvíos y 6 reingresos; ninguna caja perdida, ninguna liberación doble y ninguna lectura de cámara 2 sin pista. El delta tarda unos 5,9 s por kit (capacidad medida: 3,8 s).
   - **Corrida larga de `f2-suelto` (22/12/2026): se traba a los 267 s**, con 36 kits hechos. La corrida se cortó sola a los 368 s, así que el criterio de los 10 min no se cumple.
     - Hasta la traba, el resto anda bien: 145 tomas sin fallas, los 36 kits con F1, F2 y F3 a 1,61 mm y 0,54° de su lugar como máximo, ninguna caja perdida y 4 cajas en el pulmón como mucho.
     - Salen unos 8 kits por minuto y el delta está ocioso un tercio del tiempo (91,6 s de 267).
     - Al kit le falta la F3 y no hay ninguna adentro: 9 cajas F1 y F2 en C1, 7 F2 en el retorno y 4 en el pulmón, unas 20 en total.
     - Con el retorno lleno no se puede desviar, y con C1 llena no se puede reingresar ni abrir la compuerta. No se destraba sola.
     - No es un caso raro. Con la mezcla al azar, el excedente de un formato crece sin límite: en 10 min y 420 cajas, el máximo tiene una mediana de 39 (percentil 95: 67), y pasa de 20 en el 98 % de 3.000 sorteos. Un retorno finito demora la traba, no la evita.
     - Con las mismas proporciones pero en tandas balanceadas de 30 cajas (10 de cada formato, en orden al azar), el máximo tiene una mediana de 10 y un percentil 95 de 13.
     - El autor eligió la entrada balanceada por tandas (decisión 18).
17. **Precálculo más rápido, con el mismo resultado** (22/12/2026). Con la PC libre, en 20 s simulados, `f2-suelto` pasa de 2,02 a 0,72 s de reloj por segundo simulado (2,8 veces más rápido) y `f1-suelto`, de 1,11 a 0,86 (1,3 veces).
   - **Qué cambió:** el estado de la trayectoria y las cuentas del delta con números simples en lugar de arreglos chicos; la búsqueda de duración descarta mirando primero los picos; la previsión de las zonas se corre solo si hay una caja útil; cada haz tira su rayo solo si algo móvil puede tocarlo; y el arrastre de las cintas agrupa los contactos sin ordenar.
   - **Comprobación:** posiciones, velocidades, fuerzas y piezas del delta iguales bit a bit en cada paso, en 90 s de `f2-suelto` y 20 s de `f1-corto`. Además, 330 s de `f2-suelto` con el mismo estado cada 0,5 s, traba incluida.
   - **Cuidado con el último bit:** en `Cintas.aplicar`, cambiar el orden de una suma ya cambia el guion.
   - **Contra la meta:** las mediciones de 20 a 60 s dan entre 0,72 y 0,90 para `f2-suelto` y entre 0,86 y 1,00 para `f1-suelto`, según la carga de la PC. Son unos 7 a 9 min y 9 a 10 min para los 10 simulados, sin contar la exportación del guion: `f2-suelto` entraría en los 15 y `f1-suelto` queda al límite de los 10. Se mide con las corridas enteras al cerrar la fase.
     - **La estimación se quedó corta:** la primera corrida entera de `f2-suelto`, con la exportación, tardó 18,8 min (1.127,7 s), con el reproductor abierto en dos navegadores y otras tareas a la vez. Con más cajas en la línea, cada segundo simulado cuesta más que en los primeros 20 a 60 s. Hay que repetirla con la PC libre: hoy la meta de 15 min no está demostrada.
18. **Entrada balanceada por tandas** (elegida por el autor el 22/12/2026). Las cajas llegan en tandas de 30, con 10 de cada formato en orden al azar (`"tanda": 30` en el generador de `f2-suelto` y `f2-corto`).
   - Cada caja se sortea entre las que le quedan a su tanda, con los mismos siete números por caja: la secuencia sigue sin depender de la duración. Sin `tanda`, como en F1, la secuencia es la de antes.
   - Con los rechazos de la balanza, el excedente máximo en 10 min queda entre 9 y 16 cajas en seis semillas. La línea guarda unas 20. La semilla de `f2-suelto` es la más exigente (16).
   - **10 min completos, con tres semillas, sin trabas:**

     | Semilla | Kits | Error máximo | Mayor espera entre kits | Desvíos / reingresos | Máximo en el retorno | Delta ocioso |
     | --- | --- | --- | --- | --- | --- | --- |
     | 20261212 (`f2-suelto`) | 113 | 1,43 mm y 0,56° | 25,4 s | 43 / 41 | 6 | 119,7 s |
     | 1 | 110 | 1,40 mm y 0,64° | 15,0 s | 52 / 51 | 4 | 123,0 s |
     | 2 | 119 | 1,14 mm y 0,65° | 15,9 s | 38 / 36 | 4 | 94,8 s |

     En las tres: todos los kits completos, ninguna caja perdida, ninguna toma fallida, ninguna liberación doble y 4 cajas en el pulmón como máximo.
   - **La compuerta sigue reteniendo:** en `f2-suelto`, 40 de 371 cierres duran más de 2 s (176 s en total; el más largo, 9,9 s) y 65 cajas demoran su entrada. Con las cajas ya frenadas no se pierde ninguna, pero el criterio de "no más de 3 seguidas" hay que medirlo con `scripts/criterio_f2.py` y puede no cumplirse.
   - **Queda un riesgo:** los rechazos desbalancean de a poco, y nada los compensa. En corridas mucho más largas que 10 min el excedente puede volver a crecer.
19. **Guion v3** (`sim/linea/guion/formato.py`; lector en `web/src/reproductor/`).
   - **Delta:** un bloque aparte con las claves de los tres brazos y el giro, 20 bytes cada una, con el tiempo en pasos de simulación. Se reducen midiendo el error donde importa: en la plataforma, después de la FK.
     - Se guardan los ángulos en cada paso de 1 ms y no a 100 Hz: a 30 m/s², interpolar lineal entre muestras de 10 ms ya erraría 0,4 mm.
   - **Caja pegada:** sus claves pasan al marco de la plataforma entre la toma y la suelta (`tramos`), y el lector la ubica con la FK. La soldadura es tan rígida que alcanzan 2 claves. La tolerancia de 0,5 mm se reparte: la mitad para el delta y la mitad para la caja.
   - **Motores:** las zonas de C1 y el retorno llevan su rampa y las órdenes de arranque y parada.
   - **Además:** los empujadores de desvío y reingreso con sus disparos, las tomas y sueltas con su lugar (C1, pulmón o bandeja) y los kits con sus cajas, para el HUD.
   - **Medido en `f2-corto`, 60 s**, con el lector contra la simulación cada 37 ms: plataforma a 0,26 mm como máximo, caja pegada a 0,30 mm y cintas con arranques sin diferencia. En las cajas de la línea y en las que caen, el error entre muestras llega a 0,73 mm y 1,97 mm: viene del muestreo a 100 Hz y ya estaba en v2.
   - Pesa 0,30 MB por minuto simulado (límite: 0,5) y sale idéntico byte a byte al repetir. El de `f2-suelto`, de 10 min, pesa 3,8 MB (0,38 por minuto).
   - El lector también abre v1 y v2. Los guiones de F1 en `salidas/` siguen en v2 hasta que se recalculen al cierre; hasta entonces falla el test de la web que pide la versión actual en `f1-corto`.
20. **Delta en el reproductor** (`web/src/reproductor/delta.ts` y `web/src/render/escena.ts`).
   - El navegador interpola los ángulos, aplica la FK y ubica los tres brazos, las seis barras y la plataforma. Las poses coinciden con las de Python (diferencia máxima de 1e-13 en 196 poses).
   - El HUD suma los kits completos y las cajas en el pulmón. El guion por defecto pasa a ser `f2-suelto`.
   - Visto en Chrome: toma, traslado, kit en la bandeja, desvío (73 s) y reingreso (82 s).
   - **Rendimiento:** entre 97 y 114 fps en Chrome de escritorio a 1600 × 900, con 445 llamadas de dibujo por cuadro. Falta el celular. Si no llega a 30 fps, lo primero es unir la geometría fija, que hoy va en una malla por pieza.
21. **Criterio medido con `scripts/criterio_f2.py`** (22/12/2026), sobre los 10 min de `f2-suelto`. De 15 puntos cumplen 11, fallan 3 y queda 1 sin medir.

   | Criterio | Medido | ¿Cumple? |
   | --- | --- | --- |
   | Kits completos y en su lugar | 113 kits, 0 incompletos, 1,43 mm y 0,56° como máximo | sí |
   | Ninguna caja perdida | 321 en kits, 23 rechazadas, 32 en la línea, 1 en el pulmón | sí |
   | El pulmón nunca se llena | 4 de 5 lugares | sí |
   | La cola no pasa del borde de la zona del delta | hay una caja quieta más atrás el 37,2 % del tiempo | **no** |
   | La compuerta no retiene más de 3 seguidas | 250 seguidas, 10 a la vez | **no** |
   | IK y FK de ida y vuelta | 9e-13 mm | sí |
   | Límites articulares | brazos de −1,5° a 67,9°, rótulas hasta 27,3° | sí |
   | TCP hasta 3 m/s y 30 m/s² | 3,000 m/s y 30,014 m/s² | sí, con 0,1 % de tolerancia |
   | La plataforma no atraviesa nada | 0,00 mm | sí |
   | La caja pegada no atraviesa nada | 0,02 mm | sí |
   | Solapes de F1 en la línea (≤ 1 mm) | 8,27 mm, la compuerta contra una F3 | **no** |
   | Pose en la toma | 1,43 mm como máximo en 381 tomas, 0 fallidas | sí |
   | Guion idéntico al repetir | mismo sha256 (`c61c0c46…`) | sí |
   | Guion < 0,5 MB por minuto | 0,381 MB | sí |
   | Precálculo < 15 min | falta medirlo con la PC libre | sin medir |

   - Salen 11,3 kits por minuto y el delta está ocioso el 19,9 % del tiempo. Aparte van el criterio de F1 y los fps en el celular.
   - **El detector de choques está probado:** con la ventosa hundida a propósito 2 y 10 mm en el pulmón y en una caja, midió 2,0 y 10,0 mm.
   - **Error en la compuerta:** el cierre en el hueco (decisión 16) supone que la caja de atrás está a unos 17 mm de la cara. En los tres casos revisados estaba a 1 o 2 mm y avanzando a 0,20 m/s, y la paleta tarda 50 ms en bajar. Le cae encima y empuja la cola hacia atrás. Se ve en 107 de los 372 cierres, con retrocesos de hasta 62 mm (medido sobre el guion, con más de 1 mm).
   - **Bajar la entrada no arregla la retención.** Con `c1_entrada` a 0,17 m/s, en 10 min: 107 kits, 79 cajas retenidas seguidas, 14,3 % del tiempo con la cola pasada y 25,4 % de ocio. Coincide con la decisión 16: el límite es la mezcla de formatos.
   - **Los dos puntos de la cola se escribieron antes de la acumulación en zonas y el retorno.** Con ese diseño, que C1 acumule y la compuerta retenga es lo normal. El autor los cambió (decisión 27).

22. **La cara de la compuerta pasa de 500 a 530 mm** (22/12/2026). Corrige el golpe de la decisión 21.
   - Ahora cierra 30 mm adentro de la espaciadora, que va a 0,50 m/s: la caja que se libera se separa de la de atrás antes de que baje la paleta. Es la solución habitual: dos cintas con distinta velocidad y el tope donde el hueco ya está abierto. Si hiciera falta más margen, el paso siguiente es una cinta de freno.
   - Ensayo con cajas pegadas, en 24 cierres: con la cara a 500 mm, 10 golpes; a 530 y 540 mm, ninguno, con 17 mm libres como mínimo. Con dos semillas más, tampoco.
23. **Pase entre cintas con barra de punta.** Las bandas dan la vuelta sobre una barra de 10 mm de diámetro y entre las dos quedan 2 mm: se ve que son dos cintas. La caja cruza un hueco de 12 mm apoyada en una y otra. En 7 cajas, la altura varía 0,002 mm.
24. **Traba por formato en `f2-suelto`, a los 345 s** (22/12/2026). C1 quedaba llena de formatos que el kit no necesitaba y el que faltaba estaba en el retorno, sin lugar para reingresar. Se corrigió en tres partes:
   - **Los rechazos se reponen en la tanda siguiente** (`"reponer_rechazos"`), así las cantidades aceptadas de cada formato no se separan. En 4000 sorteos de 10 min, las cajas a guardar bajan de 25 a 14 (percentil 99).
   - **La compuerta reserva 5 zonas de C1 en lugar de 3**, las que necesita el reingreso.
   - **El retorno guarda las cajas juntas** y devuelve solo cuando falta ese formato o ya no hay lugar.
   - Con 4 semillas de 10 min: tres completan (111, 113 y 114 kits, 0 perdidas, 0 tomas fallidas, espera máxima de 23,1 s entre kits). La semilla 3 se cortaba a los 261 s por otro error, el de la decisión 25; corregido, completa 124 kits con 18,9 s de espera máxima.
25. **Pase falso durante el reingreso** (22/12/2026). Mientras la caja que vuelve se acomoda de costado, el haz de su zona se libera un instante. El PLC lo contaba como un pase a la zona siguiente, la caja quedaba sin contar y el rastreo terminaba cruzando dos cajas: el delta tomaba una a 39 mm de su centro. Ahora una zona frenada por el reingreso no cuenta pases (`flancos_en_reingreso` dice cuántos se descartaron: 1 en la semilla 3).
26. **Reingreso a medias** (22/12/2026, auditoría de cierre). El PLC del retorno frena las zonas de C1 y unos 100 ms después dispara el empujador. Si en ese lapso el planificador dejaba de pedir la caja, no disparaba ni soltaba las zonas, y la compuerta quedaba cerrada. Pasó una vez en `linea-suelto`: 6,35 s frenado, a los 264,8 s. Ahora un reingreso empezado se completa siempre. El criterio suma el punto "sin trabas": nunca más de 60 s sin un kit, contando el principio y el final.
27. **El abasto se juzga por el resultado, no por la cola** (22/12/2026, decidido por el autor). Se sacan del criterio "la cola no pasa del borde de la zona del delta" y "la compuerta no retiene más de 3 seguidas": se escribieron cuando C1 era una sola cinta con tope, y con la acumulación por zonas y el retorno es normal que C1 acumule y la compuerta retenga. En su lugar quedan "sin trabas" (decisión 26) y un piso de 10 kits por minuto. La cola y la compuerta se siguen informando.

## Alcance

- **Acelerar el precálculo, antes de sumar el delta.** La auditoría de F1 marcó tres puntos que se recalculan en cada paso: `Tramo.largo` y `direccion`, `_en_cola` y las llamadas a `mj_kinematics`. Meta: `f1-suelto` en menos de 10 min de reloj, y el mismo guion byte a byte.
- **Compuerta en la espaciadora:**
  - una paleta que sube y baja al final de `c1_entrada`, más un sensor de haz después de ella;
  - eventos de apertura y cierre en el guion;
  - el reproductor dibuja cada tramo de la controladora como cinta propia, con su rodillo, su motor y la compuerta.
- **Delta propio, armado con primitivas, en la disposición en planta:**

  | Medida | Valor |
  | --- | --- |
  | Radio de la base (ejes de los motores) | 200 mm |
  | Radio de la plataforma | 50 mm |
  | Brazo | 400 mm |
  | Antebrazo (paralelogramo) | 900 mm |
  | Base | z = 1,88 m (ver la decisión 5 de abajo), centrada en (2,48; 0,27) |
  | Zona de trabajo | cilindro Ø 900 × 250 mm de alto (z de 0,80 a 1,05 m) |
  | Giro | cuarto eje en el centro de la plataforma |
  | Ventosa | Ø 40 mm (entra en la cara de 60 × 100 de la F1) |

  - Barrido de IK del 21/12/2026 sobre toda la zona: los brazos quedan entre −22° y 81°, las rótulas no pasan de 30° y ninguna posición queda cerca de un punto singular.
  - Cubre C1 de 2,12 a 2,80 m (unos 2,7 s de seguimiento por caja), C2 de 2,13 a 2,83 m y el pulmón.
- **Cinemática en Python (`sim/linea/cinematica/delta.py`):**
  - IK y FK analíticas, con límites articulares;
  - la posición de los antebrazos (pasivos) sale de la FK;
  - tests de ida y vuelta.
- **Trayectorias:**
  - de 5.º orden, con arco tomar, subir, trasladar, bajar y dejar, siempre tomando desde arriba;
  - límites de unos 30 m/s² y 3 m/s en la ventosa;
  - en la toma, la trayectoria se engancha a la caja que se mueve con C1;
  - el giro corrige el ángulo de la caja (±2°) para que quede alineada en la bandeja.
- **Ventosa que "pega":**
  - al tocar la caja, la caja pasa a seguir a la ventosa;
  - al soltarla, vuelve a la física sobre la bandeja o sobre el pulmón.
- **Planificador del delta:**
  - elige qué caja tomar según el formato que falta en el kit y el tiempo que le queda dentro de la zona;
  - manda la caja que sobra al pulmón y la retoma de ahí;
  - avisa a C2 cuando el kit está completo.
- **Kit sobre la bandeja de 300 × 200 mm:** las tres cajas en fila a lo largo de la bandeja, acostadas, con 15 mm entre cajas y hasta los bordes (60 + 80 + 100 + 4 × 15 = 300 mm). La bandeja se detiene en x = 2,48 m.
- **Guion v3:**
  - ángulos del delta (3 brazos y giro) con reducción a la tolerancia del guion;
  - eventos de toma y de suelta, con la caja y su posición relativa a la ventosa; mientras va pegada, el reproductor la ubica con la FK;
  - eventos de la compuerta;
  - indexados de C2 a demanda (los instantes de arranque ya están en el formato).
- **Reproductor:**
  - FK del delta en TypeScript, con los mismos resultados que la de Python;
  - escena del delta, del pulmón y de la compuerta;
  - el HUD suma kits completos y cajas en el pulmón.
- **Universos:**
  - `f2-suelto.json`: F1, F2 y F3 un tercio cada una, 5 % de defectos, huecos de 150 a 230 mm (unas 44 cajas por minuto con `c1_entrada` a 0,20 m/s), 10 min;
  - `f2-corto.json` para tests;
  - `f1-suelto` y `f1-corto` se recalculan con la compuerta.

Fuera de alcance:
- máquinas de estado del PLC, tabla de E/S y HMI (F3);
- SCARA y caja de envío (F4); en F2, las bandejas con kit se retiran al final de C2 como en F1;
- paletizador (F5);
- modo pack y volteador (F6);
- cámara con imagen e inferencia (F8): en F2, la pose sale de la simulación con ruido;
- dinámica del robot y colisiones finas (después de la v0.1).

## Tareas

- [x] Acelerar el precálculo: perfilar `f1-suelto`, sacar los cálculos repetidos y comprobar que el guion sale idéntico (agente: opus)
- [x] Compuerta al final de `c1_entrada` con su sensor y su lógica de liberación; dibujar los tramos de la controladora por separado en el reproductor (agente: sonnet)
- [x] Recalcular `f1-suelto` y `f1-corto` con la compuerta y volver a medir el criterio de F1 con `scripts/criterio_f1.py` (agente: sonnet)
- [x] Delta en la disposición (`en-u.json`) y modelo armado con primitivas en la escena (agente: sonnet)
- [ ] IK y FK analíticas del delta con límites articulares y tests de ida y vuelta (agente: opus). Hechas en `sim/linea/cinematica/delta.py` (ida y vuelta < 1e-9 mm en 20 000 puntos); los tests quedan para el cierre
- [x] Trayectorias de 5.º orden en arco, con enganche a la caja en movimiento (agente: opus)
- [x] Pose de cada caja desde la cámara 1 más el seguimiento por encoder, con ruido; medir el error en el punto de toma (agente: sonnet). Con la cámara 2 sobre C1 (decisión 12)
- [x] Ventosa que pega y suelta, y pulmón como mesa fija con lugares (agente: sonnet). Ver la decisión 13
- [x] Planificador del delta: qué caja tomar, cuándo usar el pulmón, aviso de kit completo (agente: opus)
- [x] C2 a demanda: indexa con el aviso de kit completo (agente: sonnet)
- [x] Universos `f2-suelto` y `f2-corto` (agente: sonnet)
- [x] Guion v3 y su lector en el reproductor: ángulos del delta, toma y suelta, compuerta (agente: sonnet). Ver la decisión 19
- [x] Reproductor: FK del delta en TypeScript, escena del delta, pulmón y compuerta, y HUD con kits (agente: sonnet). Ver la decisión 20
- [x] `scripts/criterio_f2.py` para medir el criterio de cierre (agente: sonnet). Ver la decisión 21: ahí no se cumplían tres puntos; lo medido al cierre está en el informe r03
- [x] Corregir el cierre en el hueco de la compuerta, que golpea la caja de atrás (decisión 22)

## Cierre de la fase (al final, todo junto)

1. **Tests:**
   - IK y FK de ida y vuelta en toda la zona y fuera de ella (debe fallar bien);
   - límites articulares;
   - continuidad de las trayectorias hasta la aceleración;
   - enganche a una caja en movimiento;
   - planificador con secuencias armadas a mano (incluida la que trabaría la línea sin el pulmón);
   - compuerta;
   - C2 a demanda;
   - guion de ida y vuelta (hoy v5);
   - determinismo;
   - FK del reproductor contra la de Python.
2. **Auditoría:** revisión del código por un subagente que no lo escribió (opus: hay cinemática).
3. **Criterio de cierre**, sobre `f2-suelto` (10 min simulados):
   - Cada bandeja que sale de la zona del delta lleva una F1, una F2 y una F3 en su lugar (error < 2 mm y < 1°). No sale ninguna bandeja incompleta.
   - Ninguna caja perdida: cada caja termina en un kit, en la tolva de rechazo, en el pulmón o todavía en la línea.
   - El delta da abasto: el pulmón nunca se llena, nunca pasan más de 60 s sin un kit y salen al menos 10 kits por minuto (decisión 27). Se informan cuánto tiempo está ocioso el delta, cuánto pasa la cola del borde de su zona y cuántas cajas seguidas retiene la compuerta.
   - Las IK y FK coinciden en ida y vuelta (< 0,01 mm) y ninguna trayectoria se sale de los límites articulares, de 30 m/s² ni de 3 m/s.
   - Ni la plataforma ni la caja que va pegada atraviesan otra caja, las guías, la bandeja o el pulmón. Las tolerancias de solape de F1 siguen valiendo en la línea.
   - El error de la pose en el punto de toma es < 2 mm.
   - El criterio de F1 se sigue cumpliendo con la compuerta, sobre `f1-suelto` recalculado.
   - El guion sale idéntico byte a byte al repetir el universo y pesa < 0,5 MB por minuto simulado.
   - Precálculo: `f1-suelto` en menos de 10 min de reloj y `f2-suelto` en menos de 15.
   - Reproductor: 60 fps en Chrome de escritorio y 30 o más en el celular del autor, esta vez medido en el celular real.
4. **Informe:** `docs/informes/AAAA-MM-DD-rNN-fase-2-delta.md`.

## Queda abierto

- Con unos 3 g y unos 600 mm por traslado, el ciclo estimado es de 0,9 a 1,1 s por caja: el delta queda ocupado cerca del 90 % con 52 cajas aceptadas por minuto. Si no da abasto, se baja el período mínimo de la compuerta y se consulta.
- El kit tiene tres alturas (20, 30 y 40 mm): la ventosa múltiple del SCARA (F4) tiene que tomar a tres niveles.
- El encuadre de la cámara en el celular en vertical se resuelve en F3, con la HMI.
