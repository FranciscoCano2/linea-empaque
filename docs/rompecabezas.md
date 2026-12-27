# Bandejas como rompecabezas

> **Estado:** idea del autor, confirmada el 25/12/2026 con las tres decisiones como están, y hecha. Los números de las primeras secciones son de la cuenta previa, sin física; los medidos en la línea simulada están en «Resultados».

## La idea

Antes, cada bandeja llevaba 3 cajas en fila y el armado era siempre el mismo. Acá cada bandeja lleva **de 5 a 7 cajas que la llenan entera**, y el dibujo cambia según qué cajas van llegando.

![Doce bandejas seguidas](dibujos/rompecabezas.svg)

## Los tamaños

La parte útil de la bandeja actual, 240 × 180 mm, se divide en módulos de 30 mm: 8 × 6. Cada caja ocupa módulos enteros y mide 6 mm menos, que es la luz con la vecina.

| Caja | Módulos | Medidas (mm) |
| --- | --- | --- |
| R1 | 2 × 2 | 54 × 54 × 26 |
| R2 | 2 × 3 | 54 × 84 × 26 |
| R3 | 2 × 4 | 54 × 114 × 26 |
| R4 | 2 × 5 | 54 × 144 × 26 |
| R5 | 3 × 3 | 84 × 84 × 26 |
| R6 | 3 × 4 | 84 × 114 × 26 |

**Todas tienen el mismo alto.** Así cualquier bandeja es una capa plana y se puede apilar sobre cualquier otra en la caja de envío.

## Cómo decide

1. Antes de arrancar se calculan **todos** los armados que llenan la bandeja. Con los seis tamaños son 1.683, con 50 combinaciones de cajas distintas.
2. Para cada bandeja a medio llenar se sabe cuántas cajas más habría que esperar, en promedio, para completarla.
3. Con cada caja, el delta mira las que tiene a mano y las cuatro bandejas abiertas. Elige la caja, la bandeja, el lugar y el giro que más acercan a terminar, y apura los tamaños que se están juntando en la cinta.
4. Nunca deja una caja donde la bandeja ya no se pueda completar.

## Universos propuestos

| Universo | Tamaños | Cómo llegan | Qué muestra |
| --- | --- | --- | --- |
| **Rompecabezas** | los 6 | al azar | muchos dibujos distintos, todos llenos |
| **Rachas** | 5 (sin R4) | de a 2 a 4 iguales seguidas | se adapta a un orden incómodo |
| **Sin planificar** | los 6, las mismas cajas que el primero | al azar | qué pasa si cada caja va al primer lugar libre |

Cuenta con 8 secuencias de 490 cajas aceptadas, más o menos lo que entra en 10 minutos, con 6 cajas al alcance del delta y 4 bandejas abiertas:

| | Rompecabezas | Rachas | Sin planificar |
| --- | --- | --- | --- |
| Bandejas que salen llenas | **100 %** | **100 %** | 2 % |
| Superficie ocupada | 100 % | 100 % | 86 % |
| Cajas por bandeja, promedio | 6,4 | 5,7 | — |
| Dibujos distintos por corrida | 51 a 56 | 25 a 32 | — |
| Cajas mandadas al retorno | 0 % | 3,6 % | — |

En las dos primeras columnas la bandeja sale solo cuando está completa. En la última sale cuando ya no le entra ninguna de las cajas a mano.

## Qué cambia en la línea

- **Bandeja, torre, puestos, C1 y C2:** iguales.
- **Delta:** los mismos brazos. En las esquinas de la bandeja queda a 3,4° de su límite; hoy, a 4,2°. Cambia el planificador.
- **SCARA:** las tres ventosas en fila no sirven para dibujos variables. Lleva una **placa con 48 ventosas chicas, una en el centro de cada módulo**: siempre caen sobre una caja y nunca sobre una junta. Cada caja queda tomada por 4 o más.
- **Caja de envío:** lleva 4 bandejas, dos por capa y dos capas, unas 26 cajas. Pasa de 336 × 280 a unos 388 × 260 mm. Hay que ajustar la formadora, la cerradora y la grilla del palet, que sigue en 9 por capa.
- **Entrada:** la caja más larga sobre la balanza pasa de 80 a 84 mm. La R4 entra cruzada y le quedan 18 mm por lado entre las guías de C1.
- **HMI:** el dibujo de las cuatro bandejas en vivo y cuántos distintos se armaron.

## Qué hay que saber

- **El ritmo se mide en cajas.** El delta mueve unas 50 por minuto, igual que hoy, así que salen 7 u 8 bandejas por minuto en lugar de 15. El piso de "10 kits por minuto" del criterio tiene que pasar a cajas por minuto.
- **El palet necesita más tiempo.** Con 4 bandejas por caja de envío, en 10 minutos saldrían unas 17 o 18, y el palet lleva 18: queda demasiado justo. Se propone que la corrida dure 13, como `linea-pack`.
- **"Sin planificar" necesita su propio criterio:** deja bandejas incompletas a propósito.
- **Falta comprobar con física** que el delta apoye cada caja con 6 mm de luz sin tocar a las vecinas, y que la placa levante todos los dibujos.
- **El 3,6 % de las rachas** es con 5 tamaños. Con los seis y las mismas rachas sube a 14 %, y por eso ese universo lleva uno menos.

## Decisiones confirmadas (25/12/2026)

1. **Estos tres universos** se suman al catálogo.
2. **"Rompecabezas" pasa a ser la línea completa,** la que se abre primero. La de 3 cajas queda como otro universo.
3. **La búsqueda en los universos de la planta anterior espera.** Conviene decidir primero cuáles quedan en el catálogo.

## Resultados (25/12/2026)

Corridas de 13 minutos con física, medidas con `scripts/criterio_torre.py`. Son anteriores a C4; los valores de los guiones publicados están en `docs/fase-7.md`:

| | Rompecabezas, 3 corridas | Rachas, 2 corridas | Sin planificar, 1 corrida |
| --- | --- | --- | --- |
| Bandejas que salieron | 96 / 94 / 97 | 103 / 99 | 106 |
| Bandejas llenas | **todas** | **todas** | 6 |
| Dibujos distintos | 71 / 79 / 81 | 41 / 47 | 102 |
| Cajas puestas por minuto (mínimo 30) | 47,5 / 46,6 / 48,0 | 45,5 / 43,8 | 45,6 |
| Cajas de envío cerradas | 23 / 23 / 23 | 24 / 24 | 26 |
| Palets completos | 1 en cada una | 1 en cada una | 1 |
| Mayor error al dejar una caja en la bandeja (máximo 2 mm) | 1,44 mm | 1,38 mm | 1,24 mm |
| Mayor error en la caja de envío (máximo 3 mm) | 2,02 mm | 1,96 mm | 1,77 mm |
| Cajas buenas rechazadas | 0 | 0 | 0 |
| Choques de los robots | 0 | 0 | 0, y 2 cajas que rozaron la placa del SCARA al volcarse |

**Las seis cumplen el criterio completo.** En la primera tanda, cuatro habían dado un «no» que era de la medición y no de la línea. El criterio daba por pasada a C1 una caja girada unos 2° entre 3 y 4 ms antes que el sensor (tres corridas), y no distinguía los efectos de los huecos en «Sin planificar» (una). Se corrigió y esas cuatro se repitieron enteras.

**Paradas de emergencia:** una corrida de 4 minutos en Rompecabezas y otra en Rachas, con cinco paradas cada una. En las dos hubo una parada con el delta y el SCARA cargados. Ninguna ventosa soltó nada, las tres cajas que se estaban pesando fueron a la tolva y después siguieron saliendo bandejas llenas. No llegan a completar un palet. En «Sin planificar» no se probaron paradas.

**Guiones del catálogo:** pesan entre 1,13 y 1,27 MB y salen idénticos a los de las corridas del criterio, hechas aparte.

### Lo que se aprendió

- **La entrada marca el ritmo,** no el planificador: al triplicar el peso del tiempo del delta, la diferencia queda dentro del ruido.
- **La cuenta sin física acertó** en lo principal: 100 % de bandejas llenas en los dos universos planificados y casi ninguna en el otro.
- **Una bandeja con huecos trae problemas aguas abajo.** En «Sin planificar», las cajas de la capa de arriba se vuelcan en los huecos de la de abajo. Al volcarse, alguna roza la placa del SCARA, que todavía está subiendo, y otras quedan encajadas y corren a la vecina.

### Cómo se mide «Sin planificar»

Esos efectos salen de los huecos y no del robot, así que el criterio los informa aparte:

- Las cajas de la capa de arriba no cuentan para el lugar, la caída ni la inclinación.
- Las de abajo se miden como las dejó el SCARA, 0,3 s después de soltarlas, y se dice cuánto las corren las que caen después: hasta 3,35 mm en el guion publicado.
- Los roces de una caja que se vuelca con la placa se cuentan en la misma fila, pero no como choque. Cualquier otro contacto del SCARA sigue siendo un choque.

En los universos planificados no cambia nada: se miden todas las cajas y cualquier contacto es un choque.
