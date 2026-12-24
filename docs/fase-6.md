# F6 · Modo pack simple (cierre de la v0.1)

> **Estado:** a falta de los fps en el celular para cerrarla (`docs/informes/2026-12-24-r07-fase-6-modo-pack.md`). Consigna confirmada por el autor el 23/12/2026, con las seis decisiones como están; el 24/12 la corrida pasó de 10 a 13 minutos.

## Objetivo

Que la misma línea trabaje también en modo pack: junta 6 cajas iguales, las termocontrae, revisa el pack y desde ahí sigue igual que hoy, con un pack en el lugar de cada caja. Con esto se cierra la línea mínima (v0.1).

Criterio del anteproyecto: en los dos modos completa un palet sin trabarse, rechaza todas las cajas fuera de peso y respeta la orientación que elige el optimizador.

## Punto de partida

- **El modo suelto está completo**, de la balanza al cambio de palet, con cajas acostadas (`linea-suelto`) y de canto (`linea-canto`).
- **Ya existe la operación clave del túnel:** la cerradora convierte la caja de envío y lo que lleva adentro en un solo cuerpo rígido. El pack termocontraído es lo mismo con 6 cajas.
- **El peso y la visión simulada no cambian.** Cada caja se pesa suelta, antes de agruparse; el pack no se pesa.

### Lo que condiciona la fase

Cuentas hechas con las medidas actuales:

- **Un pack de las cajas de hoy no entra en la línea.** Seis F3 en 2 × 3 ocupan 300 × 280 mm. Las bandejas tienen 320 × 200 para los tres formatos juntos y las ventosas del SCARA están cada 105 mm.
- **El ritmo baja unas 6 veces.** La entrada da unas 50 cajas por minuto: 79 packs y 26 kits en 10 minutos, contra 116 kits de `linea-suelto`. Un palet como el de hoy lleva 72 kits: no se completaría.
- **Hace falta lugar.** Agrupadora, túnel, cámara 2 y su rechazo van entre la balanza y C1. Hoy ahí está solo la salida, de 480 mm.
- **Acostado gana siempre.** Con packs de hasta 100 × 138 × 40 mm entran 4 kits acostados y ninguno de canto. El volteador no se usa en este modo.

## Decisiones confirmadas con la consigna (23/12/2026)

1. **Un universo nuevo, `linea-pack`, con cajas chicas:** 50 × 46 mm y 20, 30 y 40 mm de alto. El pack ocupa 100 × 138 mm, lo mismo que una F3 de hoy. Así el delta, el SCARA y las bandejas quedan como están.
   - **La alternativa** es agrandar bandejas, pinza y caja de envío para packs de las cajas actuales. Se ve más, pero obliga a rehacer la geometría de C2, los elevadores y C3.
2. **Pack de 2 × 3 en una sola capa.** La disposición es un dato del universo: se prueba también 1 × 6 y 3 × 2 en tests. Apilar cajas en altura queda para después.
3. **Entrada por lotes de un formato:** entran 6 aceptadas de F1, 6 de F2 y 6 de F3. Si una se rechaza, el lote sigue hasta juntar 6.
   - **La alternativa** son 3 carriles, uno por formato. Suma un desvío y dos cintas; conviene para F7, si el ritmo lo pide.
4. **La caja de envío lleva 2 kits y el palet, 9 cajas en una capa.** Son 18 kits, unas 340 cajas chicas. **Cambio del 24/12/2026:** la corrida dura 13 minutos y no 10, para que alcance con lo que queda en camino (ver "La corrida de 10 minutos").
5. **El túnel es una espera de 3 s** que convierte las 6 cajas en un cuerpo. El film se ve como una envoltura translúcida; sin deformación.
6. **La cámara 2 es simulada**, como la 1: cuenta las cajas y da la pose. Se inyectan packs incompletos y con el film roto, y un empujador los saca.

## Fuera de alcance

- Visión real y film que se deforma: después de la v0.1.
- Packs de canto y acomodos mixtos.
- Búsqueda de parámetros y catálogo final (F7).

## Tareas

Se hacen en la sesión principal; el agente indica con qué modelo delegar si conviene.

- [x] Prueba corta: 6 cajas chicas contra los topes de la agrupadora, para ver si quedan alineadas. Quedan (ver abajo) (agente: opus)
- [x] Generador por lotes, con reposición de rechazos (`Lotes`, en `sim/linea/escena/generador.py`) (agente: sonnet)
- [x] Agrupadora: escena, estación del PLC y señales (`sim/linea/plc/agrupadora.py`, ver abajo) (agente: opus)
- [x] Túnel: el grupo pasa a ser un cuerpo rígido. El film se dibuja en el reproductor (agente: sonnet)
- [x] Cámara 2 simulada, con packs defectuosos y su rechazo (`sim/linea/plc/revision.py`, ver abajo) (agente: sonnet)
- [x] Universo `linea-pack`, con su disposición y la tolva de packs. Dura 13 minutos: en 10 no completaba el palet (ver abajo) (agente: opus)
- [x] Reproductor y HMI: packs con su film, estaciones nuevas, contadores y marcas de packs, ayuda y catálogo (`web/src/reproductor/packs.ts`) (agente: sonnet)
- [x] `scripts/criterio_f6.py` (agente: sonnet)

## Prueba de la agrupadora (23/12/2026)

`sim/experimentos/f6_agrupadora.py` arma un pack por vez, con las cintas y los contactos de la línea. **Funciona:** ninguna caja queda a más de 0,11 mm de su lugar.

1. Las cajas llegan en fila por un carril angosto, entre dos guías, y se frenan contra un tope.
2. Con dos juntas, el carril para y un empujador lateral las pasa a la cinta del grupo, que está quieta. Cada empuje corre las filas anteriores.
3. Con tres empujes, la cinta del grupo avanza 0,15 s contra el tope y arrima las tres filas. El tope baja y el pack sale.

| Ensayo | Error de lugar máximo |
| --- | --- |
| Sin el arrime final | **2,2 mm:** queda luz entre las dos cajas de una fila |
| Con arrime, fricción de 0,4 a 0,9 | 0,08 mm |
| Con arrime, cajas que llegan torcidas hasta 4° | 0,06 mm |
| Con arrime y empuje en 0,25 s (en vez de 0,35) | 0,11 mm; el pack queda 0,4 mm corrido |
| Otras disposiciones: 3 × 2, 1 × 6 y 6 × 1 | 0,06 mm |

**Ritmo:** arma bien los packs con una caja cada 0,7 s; con 0,6 s a veces se traba. La línea va a usar una por segundo.

### Ubicación

Todo lo nuevo va antes de C1 (x = 1300 mm), que queda donde está. La entrada se corre 960 mm hacia atrás y 120 mm de costado, para que el grupo quede centrado en C1. Está en `modelos/disposiciones/en-u-pack.json`.

| Tramo | x (mm) | y (mm) |
| --- | --- | --- |
| Entrada, compuerta, balanza y salida con su rechazo | −960 a 340 | −120 |
| Carril, con su tope al final | 340 a 640 | −120 |
| Cinta del grupo, con el tope en 640 | 480 a 660 | 0 |
| Túnel | 660 a 880 | 0 |
| Revisión: cámara y rechazo de packs | 880 a 1300 | 0 |

La tolva de packs usa el lugar que hoy tiene la de cajas, y la de cajas se corre con la entrada.

### Entrada por lotes

El lote siguiente no empieza hasta que la balanza aceptó las 6 cajas del anterior. Si no, una caja repuesta llegaría detrás de otro formato y el pack quedaría incompleto. La espera cuesta entre 1 y 2 s por lote. Medido en la línea: con la entrada a 0,2 m/s sale un pack cada 8 s, y a 0,3 m/s, uno cada 7,2 s. Queda en 0,3 m/s: los 54 packs del palet entran en unos 7 minutos.

Así, además, la secuencia depende solo de los pesos y no de cuándo se decide cada rechazo.

## La agrupadora en la línea (24/12/2026)

Es el mecanismo del banco, con cuatro cambios para que sea una máquina posible:

- **Dos topes separados.** El del carril es fijo y el del grupo sube. En el banco era uno solo que bajaba, y habría tenido que atravesar la cinta. Así, además, la fila siguiente se junta mientras el pack anterior sale.
- **Fotocélulas que miran desde arriba.** A los costados del carril no hay lugar: de un lado está el empujador y del otro, la cinta del grupo.
- **Cada caja aceptada se sigue por encoder hasta su fila.** Si una se pierde o llega una de más, la estación queda en falla antes de completar el pack con una caja de otro formato. Lo encontró un test.
- **La compuerta le pide permiso a la agrupadora**, y el túnel, a C1. Si C1 se llena, quedan un pack en el túnel, otro juntado y una fila en el carril, y no entran más cajas.

Al sellar, las 6 cajas desaparecen y aparece un pack en el mismo lugar, con la suma de sus pesos. Desde ahí la línea no distingue un pack de una caja.

| Medido en la línea | Resultado |
| --- | --- |
| Error de lugar de cada caja en su pack | 0,13 mm como máximo (límite, 2) |
| Con una parada de emergencia en medio de un empuje | 0,07 mm |
| Entre donde el encoder espera cada caja y donde llega | 34 mm como máximo (tolerancia, 100) |

## La revisión de packs (24/12/2026)

En el código es la **cámara de packs**: `camara2` ya es la que mide la pose sobre C1.

**Los defectos son físicos**, no una marca:

- **Incompleto:** alguien saca una caja del grupo ya juntado y no la repone. La agrupadora no se entera. El pack sale con 5 cajas, su peso y el centro de masa corrido.
- **Film roto:** el film no sujeta nada. Las 6 cajas siguen sueltas y así llegan a la revisión.

**Cómo los rechaza:**

1. La cámara informa el formato, cuántas cajas ve y si el film está entero.
2. Si algo no coincide con lo que mandó el túnel, la cinta se detiene con el pack centrado frente al empujador. Con la cinta en marcha, las cajas sueltas se desarmarían contra la paleta.
3. El empujador lo saca a la tolva de packs. Después, dos haces confirman que no quedó nada, uno por fila; si no, la estación queda en falla.
4. El túnel no entrega otro pack hasta que la revisión está libre.

**La reposición:** un pack rechazado se repone con un lote entero, siempre el tercero después de él. Ese lote no empieza hasta que la revisión decidió. Así, la secuencia de cajas tampoco depende acá de cuándo se decide cada rechazo.

Los defectos salen de una semilla propia (`pack.defectos` del universo): cambiarlos no cambia los pesos de las cajas.

## La corrida de 10 minutos (24/12/2026)

Lo que anda:

- Sin fallas ni trabas. Salieron 78 packs; los 6 defectuosos terminaron en su tolva y ninguno bueno se rechazó.
- La peor caja quedó a 0,16 mm de su lugar en el pack (límite: 2 mm).
- El guion pesa 327 kB, 0,033 MB por minuto.

**El palet queda en 6 de 9 cajas.** La cuenta de la decisión 4 no incluía lo que queda en camino. C2 y C3 avanzan de a un paso, cuando entra algo nuevo, así que siempre quedan 5 kits en C2 y 3 cajas cerradas en C3. Pasa igual en `linea-suelto` y `linea-canto`, pero ahí cada kit tarda entre 5 y 7 s y no se nota. Acá tarda 23,7 s.

Para dejar 9 cajas sobre el palet hacen falta 9 × 2 + 3 × 2 + 5 = 29 kits. Son unos 12 minutos y medio. Con la corrida de 13 minutos, el palet se cambia a los 735 s.

## Cierre de la fase (al final, todo junto)

1. **Tests:** agrupadora con cada disposición; lote con un rechazo en el medio; pack incompleto y con film roto; parada con un grupo a medio juntar.
2. **Auditoría** por un subagente que no escribió el código (opus).
3. **Criterio de cierre**, sobre `linea-pack` (13 minutos) y los universos de F5:
   - `linea-pack` completa un palet y lo cambia, sin trabarse.
   - Todas las cajas fuera de peso y todos los packs defectuosos van a rechazo; ninguno bueno se rechaza.
   - Cada pack tiene 6 cajas del mismo formato, a menos de 2 mm de su lugar.
   - La línea respeta la orientación que elige el optimizador.
   - Se siguen cumpliendo los criterios de F3, F4 y F5 que apliquen, y los universos anteriores salen idénticos a la referencia.
   - El guion se repite byte a byte y pesa menos de 0,5 MB por minuto.
   - 60 fps en Chrome de escritorio y 30 o más en el celular del autor.
4. **Informe:** `docs/informes/AAAA-MM-DD-rNN-fase-6-modo-pack.md`, con el cierre de la v0.1.

## Riesgos

- **Juntar cajas empujándolas contra topes puede torcerlas.** Es lo primero que se prueba.
- **La línea se alarga.** Hay que ver si la entrada se corre hacia atrás, como con el volteador, o si la agrupadora va en un tramo propio.
- **La secuencia de cajas depende de los rechazos** (pendiente de F2). Con lotes se nota más: conviene resolverlo acá y no en F7.
