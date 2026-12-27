# Línea completa, versión simple

El 22/12/2026 el autor cambió el orden del plan: primero armar todo el sistema de punta a punta en una versión simple que funcione, y después mejorar cada parte. Se puede bajar la velocidad de la cinta o usar menos formatos si hace falta. Este documento cubre lo que se adelantó de F4 (SCARA y caja de envío) y de F5 (paletizador y cambio de palet). F2 se cerró el 22/12/2026 (`docs/informes/2026-12-22-r03-fase-2-delta.md`).

## Qué hace

1. **SCARA** (`sim/linea/cinematica/brazos.py`): 4 GDL, eslabones de 250 mm. Espera un kit en la última bandeja de C2, baja con una ventosa por caja, lo sube entero y lo deja en la caja de envío. El ciclo dura unos 3,8 s (mediana de `linea-corto` con F4), y el delta entrega un kit cada 5,3 s en promedio.
2. **Caja de envío:** 390 × 320 × 80 mm, con 4 kits (12 cajas) en dos capas de dos. Sale de la **formadora**, al comienzo de C3: un carro con ventosas toma la plancha de arriba de una pila de 40 y la lleva a un túnel, donde se arma la caja.
3. **Cerradora:** un túnel sobre el comienzo de C4, justo después del puesto de carga (hasta el 26/12/2026, sobre C3). Tarda 2 s. Al terminar, la caja y lo que lleva adentro pasan a ser un solo cuerpo rígido con el peso de todo, como el pack que sale del túnel termocontraíble en el anteproyecto.
4. **Paletizador:** 4 GDL con paralelogramo, eslabones de 800 y 850 mm. Toma la caja cerrada del final de C4 y arma columnas sin trabar: 9 cajas por capa, 2 capas.
5. **Cambio de palet:** un transportador de cadenas en +x. El palet lleno pasa a la salida y queda ahí, a la vista, con sus 18 cajas; a la vez entra a la estación el palet de abajo de una pila de vacíos.
6. **Retorno de bandejas:** 12 bandejas dan la vuelta sin salir nunca de la escena. Un elevador las baja del lado del SCARA, vuelven por una cinta debajo de C2 y otro elevador las sube del lado del delta.

La lógica está en `sim/linea/plc/encajonado.py`, la escena y la simulación en `sim/linea/escena/final.py`; lo que abastece (bandejas, cajas y palets), en `abastecimiento.py` de cada carpeta. La planta es `en-u-completa.json`, que extiende a `en-u.json`: F1 y F2 siguen con la de siempre. Los universos son `linea-suelto` (10 min) y `linea-corto` (1 min, arranca con kits en C2). Los de F1 y F2 no cambian: las estaciones nuevas aparecen solo con la sección `"encajonado"`.

## Decisiones

1. **La cerradora no estaba en el anteproyecto.** La caja de envío es abierta: con ventosas no se la puede tomar desde arriba, y apilar cajas abiertas las apoya sobre paredes de 4 mm. Cerrarla antes de paletizar es lo que hace una línea real, y además saca de la simulación las 12 cajas de adentro.
2. **Lugares iguales en la bandeja** (cada 105 mm, bandeja de 320 mm). Así un kit girado 180° cae sobre el de abajo caja con caja: la F3 (40 mm) sobre la F1 (20 mm). Cada par de capas queda parejo, de 60 mm.
3. **Las cajas de la capa de arriba caían hasta 20 mm.** El SCARA lleva las tres cajas con la base al mismo nivel y las de abajo tienen alturas distintas: la F1 apoyaba, la F2 caía 10 mm y la F3, 20 mm. Resuelto en F4: cada ventosa baja con su propio cilindro hasta que su caja apoya.
4. **El SCARA va de C2 a C3 por el lado de afuera**, lejos de la cerradora.
5. **C2 y C3 a demanda.** C2 indexa con el kit completo, si la última bandeja está vacía y el SCARA, arriba. C3 indexa con la caja llena, si la siguiente ya está armada y la cerradora está libre.
6. **Movimientos de quieto a quieto** (5.º orden), en coordenadas cilíndricas alrededor de cada robot. Son lo más simple; unir la subida, el giro y la bajada ahorra tiempo de ciclo.
7. **El guion** suma `robots` (medidas, piezas, estados del PLC y claves de los cuatro ejes) y `final` (kits encajonados, cierres, cajas en el palet y palets). Las bandejas, las planchas y los palets son piezas, como las cajas; los elevadores y el carro de la formadora van entre los mecanismos.
8. **Cámara inicial del lado del palet**, desde donde se ven las tres cintas y los tres robots.

### Bandejas, cajas y palets reales (elegidas por el autor el 22/12/2026)

9. **Las bandejas vuelven por debajo de C2**, con un elevador en cada punta, como en las líneas de pallets de montaje. No ocupa piso. Los dos elevadores trabajan a la par: arriba C2 indexa (una bandeja sale a un elevador y otra entra desde el otro), bajan, la cinta de vuelta indexa 810 mm y suben. C2 se acorta en las dos puntas para dejarles lugar.
10. **Tope en cada elevador.** La cinta del elevador arrima la bandeja contra un tope hasta que la ve un sensor. Sin eso, el error de cada indexado se sumaría vuelta a vuelta y el delta dejaría las cajas corridas.
11. **C2 espera a los elevadores.** El ciclo dura 3,2 s; el intervalo más corto entre kits que se había medido era de 3,26 s, así que el margen es mínimo. Contra la versión anterior, sin elevadores, la semilla oficial hace 5 kits menos en 10 min, la 1 hace uno menos y la 3, los mismos.
12. **Formadora con planchas.** La plancha es el fondo de la caja más una solapa de cada lado (550 × 480 × 4 mm). Dentro del túnel se cambia por la caja armada, como en la cerradora: el plegado no se ve. Si se acaban las planchas, la línea espera.
13. **La formadora se carga de costado** (+y), no por la punta de C3: así la celda no se alarga. El SCARA sube 60 mm más para pasar por arriba de su techo.
14. **Una sola salida de palets.** Si se completa otro palet y la salida sigue ocupada, el paletizador espera (`salida_ocupada`). En 10 min se completa uno. Las cajas del palet que ya salió quedan quietas y dejan de simularse, porque nada más las toca.
15. **Sensores de C1 frente a los empujadores del retorno:** pasan a ser réflex, de un solo lado. Las cajas desviadas atravesaban el emisor.

### C4: la caja llena no espera a las que vienen (pedida por el autor el 26/12/2026)

Hasta acá, C3 llevaba la caja desde la formadora hasta el paletizador y solo avanzaba con cada caja llena. Una caja recién cerrada tenía que esperar a que se llenaran tres más: unos 100 s en la línea completa, con el robot parado al final.

Ahora la caja llena cambia de cinta, como las individuales:

- **C3 termina después del puesto de carga.** Tiene dos puestos, la formadora y la carga, y sigue avanzando de a uno.
- **C4 empieza ahí** y está partida en cuatro zonas de 500 mm, cada una con su motor y su haz. La primera pasa por adentro de la cerradora, las dos del medio son lugares de espera y en la última toma el paletizador.
- **El pase.** C3 y la primera zona de C4 arrancan y frenan juntas, con la misma velocidad y la misma rampa. La caja cruza la luz de 12 mm entre las dos y queda justo en la cerradora.
- **De ahí al robot, sin parar.** Una zona frena la caja solo si la de adelante está ocupada. Con el paletizador ocupado esperan hasta tres cajas, más una en la cerradora, y C3 no se entera.
- **Dónde va cada haz:** 10 mm más allá de un largo de la caja de envío. Cuando el frente lo corta, la caja ya dejó la zona anterior, y al frenar queda apoyada en una sola cinta. Por eso cambia con la caja: está a 100 mm del final de la zona para las de 388 y 390 mm y a 154 mm para la de 336 mm.

- **Cada zona va 0,05 mm más baja que la anterior.** A la misma altura, a veces el borde de la caja choca con el canto de la cinta que sigue y la caja gira. El motivo de esa medida está en `docs/fase-7.md`.

La lógica está en `sim/linea/plc/c4.py` y se prueba en `sim/tests/test_f7_c4.py`. Las mediciones, en `docs/fase-7.md`.

### Guion v5 (22/12/2026)

16. **Mismas claves, guardadas mejor.** Con las estaciones nuevas el guion llegaba a 0,49 MB por minuto, contra un límite de 0,5, y el 94 % eran claves en 32 bits. Ahora cada columna (t, x, y, z, giro, ejes de los robots) se guarda como enteros, en diferencias entre una clave y la siguiente, y el archivo va comprimido con zlib. No se sacó ninguna clave.
17. **Resolución:** 0,01 mm y 0,00001 rad. El redondeo mueve las cajas menos de 0,01 mm, contra los 0,5 mm de tolerancia de las claves; con más resolución crece el archivo y no se gana nada.
18. **La compresión es parte del archivo**, no del servidor: el tamaño no depende de cómo esté configurado Caddy. El navegador lo descomprime con `DecompressionStream` (Chrome 80, Safari 16.4, Firefox 113 o más nuevos). Leer el de 10 min tarda unos 30 ms en la PC; falta medirlo en un celular.
19. **Las versiones 2, 3 y 4 ya no se leen.** Los guiones de `salidas/` se convirtieron a v5; recalcular `linea-corto` da el mismo archivo, byte a byte, que convertirlo. La v1 sigue, para F0.

| Guion | Antes | v5 |
| --- | --- | --- |
| `linea-suelto` (10 min) | 4,91 MB | 0,56 MB |
| `f1-suelto` (10 min) | 3,98 MB | 0,50 MB |
| `f2-suelto` (10 min) | 2,25 MB | 0,29 MB |
| `linea-corto` (1 min) | 0,48 MB | 0,06 MB |

## Medido

`linea-suelto`, 10 min simulados, con tres semillas (22/12/2026):

| | Semilla oficial | Semilla 1 | Semilla 3 |
| --- | --- | --- | --- |
| Kits del delta | 112 | 111 | 131 |
| Kits encajonados | 106 | 106 | 125 |
| Cajas de envío formadas | 27 | 27 | 31 |
| Cajas de envío cerradas | 26 | 26 | 31 |
| Cajas paletizadas | 23 | 23 | 27 |
| Palet completo en la salida (18 cajas) | a los 495 s | a los 459 s | a los 425 s |
| Vueltas de los elevadores | 111 | 111 | 130 |
| Espera máxima entre kits | 16,8 s | 28,2 s | 14,9 s |
| Error máximo en la bandeja | 1,19 mm | 1,27 mm | 1,17 mm |

Esas corridas son anteriores a la corrección del reingreso (decisión 26 de `docs/fase-2.md`). Con ella, la semilla oficial da 106 kits del delta y 100 encajonados, 24 cajas de envío cerradas, 21 paletizadas, el palet completo a los 505,9 s y 17,9 s de espera máxima; 0 perdidas y 0 tomas fallidas. Las semillas 1 y 3 se repitieron solo en `f2-suelto`.

- En las tres: 0 cajas perdidas, 0 tomas fallidas de los tres robots y de la formadora, 0 cajas de envío incompletas y 0 bandejas que vuelven con algo encima.
- La línea arranca vacía: la primera caja llega al palet cerca de los 2 min.
- **Bandejas:** contra el tope del elevador quedan siempre a 0,1 mm del mismo lugar, sin giro (10 vueltas de elevador en `linea-corto`). Ciclo de los elevadores: 3,22 a 3,23 s.
- **Guion:** 0,56 MB para 10 min (0,056 MB por minuto; el límite es 0,5). Con el formato anterior eran 4,91 MB.
- **Precálculo:** entre 1089 y 1118 s de reloj, con tres a cinco corridas a la vez. Falta medirlo con la PC libre; el límite de F2 es de 15 min.
- **Repetición:** `linea-corto` precalculado dos veces da el mismo archivo, byte a byte. `f2-corto` da los mismos movimientos que antes de estos cambios.
- **Choques** (entre todo lo que dibuja el guion, cada 0,2 s, en `linea-corto` entero y 100 s de `linea-suelto` que incluyen el cambio de palet): lo mayor es 1,4 mm, de la plancha con el primer rodillo de C3, que solo se dibuja y queda dentro del túnel. Entre cajas, menos de 1 mm.
- **Distancias:** el SCARA pasa a 24,4 mm de C3, que es lo más cerca que llega, y el kit que lleva, a 19,5 mm del techo de la formadora (F4, medido cada 2 ms). La del paletizador se acerca a 0,9 mm de las cajas, en sus ventosas, al tomarlas o dejarlas.
- **Cinemática:** ida y vuelta de IK y FK en 5000 poses por robot, 2e-15 de diferencia; Python y el navegador coinciden en 1e-16.

## Simplificaciones para mejorar después

- El palet lleno se queda en la salida: falta quien lo retire (un autoelevador). Tampoco se reponen las planchas ni los palets vacíos.
- La pila de planchas la mueve el cargador en forma calculada; cada plancha entra a la simulación cuando la toma el carro.
- En el reproductor, las cintas cortas de los elevadores no muestran el avance de la banda.
- El SCARA está entero en MuJoCo desde F4 y el paletizador, desde F5: los dos chocan con las cajas, y contra la estructura se mide la distancia.
- La formadora y la cerradora no muestran cómo pliegan el cartón: queda adentro del túnel. **Queda para después de la v0.1** (autor, 23/12/2026): solapas con bisagras que se pliegan a la vista.
- El volteador está desde F5, en `linea-canto`. Falta el modo pack (F6).
