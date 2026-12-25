# Bandejas como rompecabezas

> **Estado:** idea del autor, confirmada el 25/12/2026 con las tres decisiones como están. Los números de las primeras secciones son de una cuenta sin física.

## La idea

Hoy cada bandeja lleva 3 cajas en fila y el armado es siempre el mismo. Acá cada bandeja lleva **de 5 a 7 cajas que la llenan entera**, y el dibujo cambia según qué cajas van llegando.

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
