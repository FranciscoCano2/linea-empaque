# Torre de bandejas y cinco formatos

> **Estado:** reemplazada el 24/12/2026 por las pilas entre las cintas (`docs/pilas-de-bandejas.md`). Siguen valiendo los cinco formatos, las recetas y las decisiones 1, 3 y 5. El código y la planta de la torre quedaron en el commit 6484882. Las cuentas de esta propuesta son sin física; lo simulado está al final.

## El problema

El delta arma un solo kit por vez. Si a la bandeja le falta una F2 y no llega ninguna, las demás cajas se juntan en C1 y no hay dónde ponerlas, salvo cinco lugares de pulmón. La línea espera aunque haya cajas para otros kits.

## La torre

![La torre, de costado y de arriba](dibujos/torre-de-bandejas.svg)

- **Cuatro bases sobre C2**, a unos 70 mm de la cinta, todas al alcance del delta. Cada caja va a la bandeja que la necesite, en cualquier orden.
- **Cada base sube y baja.** La bandeja completa baja a la cinta cuando pasa un hueco. Después sube una vacía.
- **C2 no se bloquea.** Los kits completos pasan por debajo de las otras bases.
- **El pulmón deja de hacer falta.** Las bandejas a medio llenar cumplen esa función.
- Las bandejas vacías siguen volviendo por debajo de C2, con los dos elevadores de hoy.

## Los cinco formatos

| Formato | Avance × ancho × alto (mm) | Peso estimado (g) |
| --- | --- | --- |
| Chica A | 45 × 75 × 18 | 13 |
| Chica B | 55 × 90 × 18 | 18 |
| Mediana | 65 × 100 × 26 | 28 |
| Grande A | 72 × 110 × 34 | 40 |
| Grande B | 80 × 120 × 34 | 48 |

Hoy son tres: 60 × 100 × 20, 80 × 120 × 30 y 100 × 140 × 40 mm.

**Cada kit lleva 3 cajas: una chica, la mediana y una grande.** Son cuatro recetas. Como una chica más una grande miden siempre 52 mm, igual que dos medianas, dos kits encimados y girados quedan parejos con cualquier combinación.

## Cuántas bases

Cuenta de 10 minutos con 24 secuencias al azar, sin física, 1,09 s por toma y 6 s para cambiar una bandeja completa por una vacía. "Desvíos" son las cajas que hay que mandar al retorno.

| Bandejas abiertas | Cajas por minuto si entran 38 | Si entran 52 | Desvíos con 52 |
| --- | --- | --- | --- |
| Como hoy: 1, más 5 lugares de pulmón | 31 | 31 | 42 |
| 2 bases | 31 | 34 | más de 1.000 |
| 3 bases | 37,5 | 46 | 284 |
| **4 bases** | **37,6** | **51** | **10** |

La cuenta de "como hoy" cambia la bandeja en 1,3 s, lo que tarda C2. Con los tres formatos actuales da 106 kits; `linea-suelto` hace 116.

**La otra torre posible** es un mueble vertical que saca un cajón por vez. Guarda más bandejas, pero el delta espera cada cambio: con 52 cajas por minuto resuelve unas 42, aun suponiendo un cambio rápido.

## Qué cambia en la línea

- **Delta:** brazos de 450 y 950 mm (hoy 400 y 900). Llega a 610 mm; las cuatro bases piden 580. El pórtico crece un poco.
- **Bandeja:** 270 × 200 mm (hoy 320 × 200). C2 avanza de a 280 mm.
- **Elevadores:** tardan 3,2 s por bandeja. Ponen un techo de unos 18 kits por minuto; hoy son unos 12.
- **SCARA, caja de envío, formadora, cerradora y palet:** mismas máquinas, con medidas nuevas.
- **PLC y HMI:** planificador con varias bandejas abiertas, una estación nueva para la torre, y la receta y el avance de cada base a la vista.

## Decisiones confirmadas (24/12/2026)

1. **Kits de 3 cajas, elegidas entre 5 formatos.** La alternativa es que cada kit lleve las 5. En ese caso la bandeja mide unos 445 mm, entran menos bases al alcance del delta y el SCARA necesita 5 ventosas.
2. **Cuatro bases sobre C2,** y no el mueble de cajones.
3. **Una caja de envío puede llevar recetas distintas.** Los kits se encajonan en el orden en que llegan.
4. **Universo nuevo, `linea-torre`.** Cuando esté probado, reemplaza a `linea-suelto` en el catálogo. `linea-canto` y `linea-pack` siguen como están.
5. **Va antes que la búsqueda de parámetros de F7.** Optimizar la línea actual sería trabajo que después no sirve.

## Tareas

- [x] Formatos, bandeja, caja de envío y recetas en `en-u-torre.json` y `linea-torre.json`. Cargan; la línea todavía no corre con ellos (agente: sonnet)
- [x] Banco de las cuatro bases: bajar a un hueco y subir una vacía (agente: opus)
- [x] Delta más largo: alcance y esfuerzo de los brazos. Falta el choque con la torre, que se mide en la escena (agente: opus)
- [ ] Planificador con varias bandejas abiertas y recetas (agente: opus)
- [ ] La torre en la escena, el PLC y las paradas (agente: opus)
- [ ] SCARA, caja de envío y palet con las medidas nuevas (agente: sonnet)
- [ ] Reproductor y HMI (agente: sonnet)
- [ ] Corridas y criterio (agente: sonnet)

## Riesgos

- **Bajar una bandeja cargada sin mover las cajas.** Es lo primero que se prueba, en el banco.
- **Los 6 s de cambio son una estimación.** Con 10 s, cuatro bases resuelven 45 cajas por minuto en vez de 51.
- **La Chica A mide 45 mm de avance** y la ventosa del delta, 40. Conviene usar la de 30 mm de `linea-canto`.

## Lo que se probó (24/12/2026)

### Las bases

Cada base tiene un solo movimiento, subir y bajar. Dos rieles toman la bandeja por unas alas de 10 mm, una a cada costado. Con la base abajo, los rieles quedan 3 mm por debajo de las alas y las bandejas de C2 pasan sin tocarlos.

Una base sin bandeja espera siempre abajo: si estuviera arriba, al bajar chocaría contra las alas de la bandeja que tenga debajo.

La lógica está en `sim/linea/plc/torre.py` y es la que va a usar la línea. Cada base tiene dos sensores: uno ve si los rieles llevan una bandeja y el otro mira el puesto de C2. Si no ven lo esperado, la base queda en falla y C2 no avanza.

**Banco con física** (`sim/experimentos/f7_torre.py`), con las cuatro bases y un delta simplificado que deja una caja cada 1,1 s. Tres corridas de 100 s, más una con una caja cada 0,9 s:

| Medido | Resultado |
| --- | --- |
| Corrimiento de una caja en su bandeja, de la torre al final de C2 | 0,03 mm como máximo |
| Bandeja respecto de su puesto, al final de C2 | 0,42 mm como máximo |
| Carrera | 65 mm en 0,4 s; en 0,25 s tampoco se corren |
| Cambio de una completa por una vacía | mediana de 3,3 a 4,4 s; máximo 11,1 s |

El cambio es más rápido que los 6 s que suponía la propuesta. El banco no incluye los elevadores, que entregan una vacía cada 3,2 s.

**Qué entra a C2.** Alternar vacías y huecos dejaba a alguna base esperando hasta 32 s. Ahora entra lo primero que le falta a la base que hace más que espera, y nada si ya viene en camino.

### El delta

- Las cuatro bases piden 587 mm de radio, con 285 mm entre bases. La zona de trabajo pasa a 600.
- Los brazos llegan a 305 °/s y 66 rad/s², casi lo mismo que hoy (292 y 68), en movimientos entre C1 y cada base.
- El ciclo medio, por cuenta, va de 1,18 s en las bases del medio a 1,38 en la del comienzo de C2.
- **El pórtico sube 190 mm.** En los extremos, los codos quedaban a la altura de la viga del lado de C3. En la planta de hoy también puede pasar en el borde de la zona; no se midió si ocurre en una corrida.

### Medidas que cambiaron respecto de la propuesta

- **285 mm entre bases, no 280:** deja lugar entre las bandejas y los elevadores.
- **Caja de envío:** 336 × 280 × 72 mm, con 4 kits acostados en dos capas.
