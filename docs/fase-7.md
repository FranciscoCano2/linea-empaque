# F7 · Optimización, catálogo y publicación

> **Estado:** fase cerrada el 28/12/2026 (`docs/informes/2026-12-28-r08-fase-7-optimizacion-catalogo-publicacion.md`). Consigna confirmada por el autor el 24/12/2026, con las cuatro decisiones como están.

## Objetivo

Que cada universo del catálogo muestre una configuración buscada y no puesta a mano, y que la demo se vea desde una URL pública.

Criterio del anteproyecto: el catálogo anda desde la URL pública y cada universo iguala o mejora a la configuración por defecto.

## Decisiones confirmadas con la consigna (24/12/2026)

1. **Qué se optimiza.** Kits por minuto, con la condición de que no haya fallas y se cumplan los criterios de F3 a F6.
   - Una corrida de 10 minutos tarda unos 20 en calcularse. Se busca con corridas cortas y se confirman en largo solo los mejores.
2. **Qué parámetros se mueven.** Velocidades de cinta, separación de la entrada y mezcla de formatos. La geometría queda fija.
3. **Dónde se publica.** El anteproyecto dice arya, en `/linea`, y deja abierta la opción de un nombre propio.
4. **Qué universos van en el catálogo.** Los seis de entonces. El 25/12/2026 el autor confirmó los siete finales: ver "El catálogo final".

Publicar, tocar `arya-web` y hacer público el repo se consultan aparte, en el momento.

## Primera etapa: torre única de bandejas y cinco formatos

Pedida y confirmada por el autor el 24/12/2026: `docs/torre-unica.md` (los formatos y las recetas, en `docs/torre-de-bandejas.md`). Va antes que la búsqueda de parámetros, y `linea-torre` reemplaza a `linea-suelto` en el catálogo. Hecha el 24/12/2026: cumple el criterio en tres corridas de 10 minutos con distintas cajas y en dos con cinco paradas cada una.

## Segunda etapa: bandejas como rompecabezas

Pedida por el autor y confirmada el 25/12/2026: `docs/rompecabezas.md`. Son tres universos nuevos de 13 minutos, con bandejas de 5 a 7 cajas que se arman según el orden de llegada: `linea-rompecabezas`, `linea-rachas` y `linea-sin-planificar`. El primero pasa a ser «Línea completa», el que se abre al entrar, y `linea-torre` queda como «Kits de tres». Los resultados están en ese documento.

## Tareas

- [x] Que la secuencia de cajas no dependa de los rechazos en los universos sueltos. Sin esto, los candidatos no se comparan con las mismas cajas (agente: opus)
- [x] Búsqueda de parámetros con Optuna sobre varias semillas (agente: opus)
- [x] Corridas largas de los ganadores y comparación con la configuración actual (agente: sonnet)
- [x] Universos rompecabezas: algoritmo, placa del SCARA, criterio y panel de bandejas (agente: opus)
- [x] Decidir qué universos de la planta anterior quedan y rehacer los que queden (agente: opus)
- [x] Catálogo final y textos (agente: sonnet)
- [x] Script de build y despliegue de archivos estáticos (agente: sonnet)
- [x] README con GIF y video corto (se hizo en la sesión principal)
- [x] Tarjeta en el portfolio (se hizo en la sesión principal)

## La secuencia de cajas (24/12/2026)

Antes, cada tanda reponía los rechazos que la balanza ya había confirmado al empezarla. Si una configuración los confirmaba un poco antes o después, cambiaban la cantidad y el orden de todas las cajas siguientes.

Ahora, en los universos por tandas (clase `Tandas`):

1. **La secuencia base es fija.** La caja número k es siempre la misma, haya o no rechazos.
2. **Cada rechazada tiene su reposición propia.** Es del mismo formato, y su peso y su posición salen de una semilla que depende solo de la caja que repone.
3. **La reposición entra delante de una tanda,** y solo por cajas que entraron 8 lugares antes o más. Si la balanza todavía no decidió alguna de esas, la tanda espera.

Lo único que puede cambiar la secuencia es que una caja justo en el límite de peso se acepte en una configuración y se rechace en otra. En ese caso aparece o falta su reposición, y las demás cajas siguen iguales.

**Comprobado en la línea simulada.** `linea-suelto`, tres minutos, con cuatro configuraciones. Las cajas que comparten son todas iguales, con 7 rechazadas en cada una:

| Configuración | Cajas que entraron | Distintas a la actual | Kits |
| --- | --- | --- | --- |
| La actual | 133 | — | 38 |
| Entrada a 0,24 m/s (hoy 0,20) | 144 | 0 de 133 | 40 |
| Huecos de 120 a 200 mm (hoy 150 a 230) | 142 | 0 de 133 | 40 |
| C1 y retorno a 0,30 m/s (hoy 0,25) | 131 | 0 de 131 | 37 |

Es una sola semilla y una corrida corta: los kits no alcanzan para elegir. Cada corrida tardó unos 5 minutos, con las cuatro a la vez.

Reponer más tarde no desbalancea los formatos. En 400 sorteos de 10 minutos, la mediana de las cajas aceptadas que sobran de un formato es 11 y el percentil 99, 15, tanto con 8 lugares de atraso como con 3.

**Consecuencia:** cambian las cajas de `f2-suelto`, `f2-corto`, `linea-suelto`, `linea-canto`, `linea-emergencia` y `linea-corto`. Hay que rehacer sus guiones, fijar otra referencia de movimientos y volver a medir sus criterios. Se hace una sola vez, con las configuraciones que elija la búsqueda. `linea-pack` y los de F1 no usan esta entrada.

## Búsqueda de parámetros (25/12/2026)

**Resultado:** la separación media entre cajas baja de 190 a 170 mm (huecos de 130 a 210) y nada más cambia. La línea completa encajona un 7 % más.

| 10 minutos por corrida | Corrida 1 | Corrida 2 | Corrida 3 |
| --- | --- | --- | --- |
| Encajonados con 190 mm (antes) | 140 | 138 | 142 |
| Encajonados con 180 mm | 145 | 144 | 147 |
| **Encajonados con 170 mm (elegida)** | **151** | **148** | **151** |

Las seis corridas nuevas cumplen el criterio completo (`scripts/criterio_torre.py`), sin demora en la entrada. Las tres separaciones llevan las mismas secuencias de cajas.

**Cómo se buscó.** `scripts/buscar_parametros.py` prueba candidatos en corridas de 3 minutos con dos secuencias de cajas, y Optuna 5.1.0 propone los siguientes. Un candidato con cualquier falla pierde contra uno sin fallas. Fueron 24 candidatos en 79 minutos, moviendo la velocidad de la entrada, la separación, la velocidad de C1 y el tiempo de la compuerta. Los mejores se confirman con el criterio completo en 10 minutos.

**Lo que se aprendió:**

- **El techo es el SCARA.** Tarda 3,66 s por kit: como mucho, 16,4 kits por minuto. Subirlo pide cambiar su ciclo, no las velocidades de las cintas.
- **Acelerar C2 o C3 no ayuda,** y acelerar la entrada sin medida empeora: desde 0,31 m/s se pierden cajas en todos los candidatos probados, porque la cola llega al comienzo de la cinta y la caja que entra rebota contra ella.
- **Los que más encajonaban no sirven.** Con 120 y 140 mm salen de 150 a 156 kits, pero la entrada se satura de 63 a 109 s y cada candidato falló un criterio en una de sus dos corridas largas: cajas inclinadas de 20° a 25° en dos de ellos y una caja a 2,10 mm de su lugar en el otro.
- **Dónde se inclinan.** En una corrida se siguió a las cajas: las dos que se inclinaron estaban en la salida de la compuerta, con otra pegada atrás. La búsqueda corta no lo medía; ahora descarta al candidato si una caja se inclina 5° o más. Con 170 mm, la que más se inclina llega a 3,2°.

**Paradas de emergencia:** dos corridas con cinco paradas cada una (260 y 200 s). Ninguna ventosa soltó nada, ninguna estación terminó en falla y el kit que más se corrió quedó a 1,71 mm. No llegan a completar un palet. En la de 200 s ninguna parada encontró a dos robots cargados a la vez, que es algo que pide el criterio; en la de 260 s sí.

**Guion del catálogo:** pesa 962 kB. Sale idéntico al de la corrida 1 del criterio, hecha aparte.

**Planchas:** a este ritmo quedan 2 o 3 de las 40 a los 10 minutos. Un universo más largo o más rápido necesita más.

**Sin búsqueda:** los universos con la planta anterior (`f2-suelto`, `linea-suelto` y los cortos) quedan solo para los tests.

## El catálogo final (25/12/2026)

Confirmado por el autor. Son siete universos:

| Universo | Título | Qué se hizo |
| --- | --- | --- |
| `linea-rompecabezas` | Línea completa | Queda como estaba |
| `linea-rachas` | Cajas en rachas | Queda como estaba |
| `linea-sin-planificar` | Sin planificar | Queda como estaba |
| `linea-torre` | Kits de tres | Queda como estaba |
| `linea-canto` | Cajas de canto | Se rehizo con la torre única |
| `linea-pack` | Modo pack | Queda como estaba: recalculado, se mueve igual que en F6 |
| `linea-emergencia` | Parada de emergencia | Se rehizo: es la línea completa nueva con una parada |

Salen `f2-suelto` y `f1-suelto`, que mostraban una parte de la línea. Sus archivos siguen en el repo, para los tests y los criterios. `sim/tests/test_f7_catalogo.py` comprueba el catálogo.

### Parada de emergencia

Son las mismas cajas y la misma planta que en Línea completa. La parada es a los 45,6 s, con el delta y el SCARA cargados. En los 3 minutos salen 18 bandejas, todas llenas. Cumple todo lo que llega a medir: la corrida no completa un palet y la parada no agarra a ninguna caja en la balanza.

### Cajas de canto

La bandeja de la torre es más corta que la anterior (270 mm contra 320), así que hubo que achicar el kit:

| | Antes | Ahora |
| --- | --- | --- |
| F2 y F3, avance | 80 y 90 mm | 72 y 84 mm |
| Distancia entre las cajas del kit | 120 mm | 116 mm |
| Luz entre cajas de kits vecinos | 8 mm | 6,7 mm |
| Alto de la caja de envío | 97 mm | 91 mm |
| Kits por caja de envío, de canto y acostadas | 6 y 4 | 6 y 4 |

| Medido con `scripts/criterio_torre.py` | Corrida 1, 10 min | Corrida 2, 10 min | Cinco paradas, 200 s |
| --- | --- | --- | --- |
| Kits (por minuto) | 105 (10,5) | 102 (10,2) | 30 (9,0) |
| Cajas de envío cerradas / en el palet | 17 / 14 | 16 / 13 | 4 / 1 |
| Kits por puesto | 4 / 21 / 44 / 36 | 7 / 21 / 42 / 32 | 0 / 7 / 12 / 11 |
| Caja más corrida de su lugar en el kit | 1,40 mm | 1,50 mm | 1,34 mm |
| La misma, ya en la caja de envío | 2,11 mm | 2,14 mm | 1,42 mm |
| Cajas volcadas, choques y fallas | 0 | 0 | 0 |

Las dos de 10 minutos cumplen el criterio completo. La de las paradas no llega en dos puntos: los 10 kits por minuto, porque está detenida 20 de los 200 segundos, y el uso de los cuatro puestos. El puesto 1 es el más lejano y el delta lo usa solo cuando los otros no alcanzan.

### Un error del volteador, desde F5

En la primera corrida con paradas, una caja a medio girar rebotaba a 112 mm/s con la línea detenida. El tope de la bisagra de la L estaba escrito en radianes y MuJoCo lo lee en grados: quedaba en 1,57° en vez de 90°. En todo el giro el tope empujaba a la L, que cedía ante la caja.

Ahora la bisagra no tiene tope, porque el recorrido lo pone el PLC, y lleva la inercia de un motor. En el banco (`sim/experimentos/f7_volteador_parada.py`), con los tres formatos y la parada en distintos momentos del giro:

| | Antes (27 paradas) | Ahora (51 paradas) |
| --- | --- | --- |
| Caja más rápida con la línea detenida | 117 mm/s | 0,01 mm/s |
| Lo que se hunde la caja en la L | 4,1 mm | 0,01 mm |
| Terminan de canto | todas | todas |

La medición de F5 sobre el tiempo de giro tenía el mismo error. Repetida, con 0,6 s la caja más alta se balancea 0,2° como máximo, con fricción de 0,4 a 0,9. El giro baja de 0,8 a 0,6 s y la entrada libera una caja cada 1,7 s en vez de 1,9: por eso la línea pasa de 8,8 kits por minuto a más de 10.

### Los textos (26/12/2026)

En los cuatro universos de rompecabezas, los carteles de las estaciones ya no dicen «kit»: cada bandeja lleva lo que le tocó, y así lo dicen («lleva R5 a la bandeja», «faltan bandejas llenas»). El cambio está en el exportador del guion (`carteles_en_bandejas`), que no toca los movimientos.

Los guiones ya calculados se reescribieron con esa misma función, sin volver a simular. El control es Parada de emergencia, recalculada entera. La ayuda explica qué es un kit y qué marca el rombo ámbar.

## C4: la caja llena no espera a las que vienen (26/12/2026)

Pedida y confirmada por el autor. Antes, C3 avanzaba solo con cada caja llena, y una caja cerrada esperaba a las siguientes para llegar al paletizador. Ahora cambia de cinta apenas se llena: C3 queda corta (formadora y carga) y C4 la lleva por la cerradora hasta el robot, con dos lugares de espera. El diseño está en `docs/linea-completa.md`.

Se recalcularon los siete universos:

| Universo | De cerrada a apilada (mediana) | Apiladas, de las cerradas | Paletizador en espera |
| --- | --- | --- | --- |
| Línea completa | 102,4 → 8,7 s | 20 → 22 de 23 | 83 → 81 % |
| Cajas en rachas | 90,2 → 8,8 s | 21 → 24 de 24 | 82 → 79 % |
| Sin planificar | 89,0 → 8,7 s | 22 → 25 de 26 | 81 → 78 % |
| Kits de tres | 48,0 → 8,6 s | 34 → 36 de 37 | 62 → 58 % |
| Cajas de canto | 105,9 → 8,8 s | 14 → 16 de 17 | 84 → 82 % |
| Modo pack | 147,9 → 8,8 s | 10 → 13 de 13 | 91 → 89 % |
| Parada de emergencia | no llegaba ninguna → 8,9 s | 0 → 3 de 4 | 93 → 83 % |

- **La caja ya no espera; el robot, sí.** Apila en unos 7 s y recibe una caja cada 15 a 45 s, según el universo. Eso lo fija el ritmo de la línea aguas arriba: para que trabaje más hay que encajonar más rápido.
- **La que falta en algunos** es la última: se cerró segundos antes del final de la corrida.
- **Las bandejas no cambian,** salvo en Sin planificar, que termina con 105 en vez de 106.
- **Los dos lugares de espera no se llenan** en estos universos: en ninguno se frenó C3. Se probaron aparte, con el paletizador detenido a propósito.

### El choque en las juntas de C4

Con la primera versión de C4, tres universos no cumplieron el criterio: Línea completa, Cajas de canto y Kits de tres. Había cajas giradas de 1,23° a 1,64° dentro de la caja de envío, con un máximo de 1°. Las bandejas salían iguales a las de antes.

Las cintas estaban a la misma altura. A veces el borde de la caja de envío chocaba con el canto de la que sigue: la caja entera giraba de golpe (0,70° en el caso que se siguió) y lo de adentro quedaba atrás. Es lo mismo que pasaba en las cintas de las bandejas (`docs/torre-unica.md`).

La solución es que cada zona vaya apenas más baja que la anterior. En un banco (`sim/experimentos/f7_junta_c4.py`), con las dos medidas de caja, cargadas parejo y descentradas:

| Bajada en cada junta | Chocan al cruzar | Lo que más gira | Detenidas a caballo que siguen vibrando |
| --- | --- | --- | --- |
| 0 (la primera versión) | 16 de 1.440 | 3,77° | 0 de 300 |
| **0,05 mm (elegida)** | **0 de 1.440** | **0,00°** | **0 de 300** |
| 0,1 mm | 0 de 1.440 | 0,00° | 3 de 300 |
| 0,15 mm | 0 de 1.440 | 0,00° | 12 de 300 |
| 0,2 mm | 0 de 1.440 | 0,00° | 18 de 300 |

La planta no se carga si la bajada no es esa.

Con el arreglo se recalcularon y midieron otra vez los siete universos. **Los siete cumplen el criterio** y los guiones salen idénticos al repetir. La tabla de tiempos de arriba no cambió.

| Universo | Lo que más gira una caja (< 1°) | Lo que más se corre (< 3 mm) | Corrimiento de la caja de envío al parar en C4 (< 1,5 mm) |
| --- | --- | --- | --- |
| Línea completa | 1,38 → 0,71° | 2,65 → 2,02 mm | 1,11 mm |
| Cajas en rachas | 0,93° | 1,88 mm | 1,11 mm |
| Sin planificar | 0,67° | 2,01 mm | 1,03 mm |
| Kits de tres | 1,64 → 0,77° | 3,74 → 2,37 mm | 1,05 mm |
| Cajas de canto | 1,23 → 0,72° | 3,08 → 2,10 mm | 1,42 mm |
| Parada de emergencia | 0,61° | 1,35 mm | 1,10 mm |

- **Modo pack** se mide con su propio criterio (`scripts/criterio_f6.py`). Cumplía los 15 puntos de entonces; desde el 28/12/2026 el criterio incluye los del SCARA y C4, y cumple los 30.
- **Sin planificar** se mide sobre 289 de 587 cajas: las otras 298 apoyan sobre bandejas con huecos y después se corren hasta 3,35 mm y se inclinan hasta unos 25° (cuenta aproximada).
- **Parada de emergencia** deja tres puntos sin medir porque dura 3 minutos: el reparto entre los cuatro puestos, el palet completo y la caja que se estaba pesando.
- **Cajas de canto** es el que menos margen tiene al parar en C4: 1,42 mm de 1,5.
- En los seis, la caja llena llega al robot en 7,1 s y nada de C4 en adelante frenó a C3.

## Contra la configuración por defecto (28/12/2026)

Hasta el cierre se había comparado solo Kits de tres. Los otros universos se midieron después, porque lo encontró la auditoría:

| Universo | Por defecto | Elegida | Diferencia | Caja más inclinada, por defecto → elegida |
| --- | --- | --- | --- | --- |
| Línea completa | 44,6 cajas/min | 47,7 cajas/min | +7 % | 0,3 → 7,8° |
| Cajas en rachas | 43,5 cajas/min | 46,1 cajas/min | +6 % | 3,7 → 4,3° |
| Sin planificar | 43,8 cajas/min | 47,0 cajas/min | +7 % | 3,8 → 6,5° |
| Kits de tres | 14,0 kits/min | 15,0 kits/min | +7 % | sin comparar |
| Cajas de canto | 9,7 kits/min | 10,6 kits/min | +10 % | 0,0 → 0,0° |
| Parada de emergencia | 42,4 cajas/min | 46,3 cajas/min | +9 % | 0,3 → 0,1° |
| Modo pack | — | sin cambios | igual | — |

- **Qué se comparó.** Por defecto, las cajas entran cada 190 mm en promedio; la configuración elegida usa 170 mm. En Cajas de canto, la de defecto es una caja cada 1,9 s y 320 mm, y la elegida, una cada 1,7 s. Las dos usan las mismas secuencias de cajas.
- **Cuánto se corrió.** Tres secuencias de 5 minutos por configuración; Kits de tres, tres de 10, y Parada de emergencia, una de 3.
- **Modo pack** quedó con su configuración por decisión del autor (25/12/2026), así que la iguala.
- **El costo:** en Línea completa y Sin planificar alguna caja se inclina de 6 a 8°. Pasa los 5° que pide la búsqueda, pero no los 20° del criterio, y ninguna se vuelca.

## La mesa de control, plegable (28/12/2026)

A pedido del autor, la mesa de control empieza **comprimida en una barra** al pie de la pantalla, con la reproducción a mano, y la línea ocupa el resto. Desde esa barra se puede:

- **Expandir o comprimir.** Al elegir otra corrida, la mesa queda como estaba.
- **Pasar a otra ventana,** para llevarla a otra pantalla. Son los mismos paneles y siguen el mismo reloj, aun con la ventana de la línea tapada. Vuelve con "Volver a unir" o al cerrar esa ventana. Si el navegador bloquea las ventanas emergentes, la barra lo avisa.
- **En el celular** solo se expande y se comprime. Comprimida reemplaza a la vieja solapa "Solo la línea".

La ayuda suma un paso sobre la barra. Expande la mesa cuando explica un panel y, al cerrarse, la deja como estaba; si estaba en otra ventana, la trae de vuelta. La prueba está en `web/pruebas/mesa.js`.

## Publicación

**En línea desde el 26/12/2026** en https://arya.tail6c6463.ts.net/linea/ (versión actual: `2af0fd2d57`, del 28/12/2026, con la mesa plegable y el video corregido). El armado del sitio y los pasos para subirlo están en `docs/publicar.md`.

Comprobado en la página pública: los archivos son idénticos a los del paquete, los siete universos cargan y se reproducen, la mesa pasa a otra ventana y vuelve, la primera carga tarda unos 2 s y la consola no muestra errores. El resto del portfolio sigue respondiendo. Desde el 26/12/2026 el inicio del portfolio tiene una tarjeta que lleva a la demo, en español y en inglés, y Arya sabe explicarla. Falta medir los fps en un celular.

## Fuera de alcance

- Visión real (F8), carriles por formato y plegado visible del cartón.
