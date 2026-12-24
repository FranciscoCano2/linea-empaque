# F6 · Modo pack simple y cierre de la v0.1

## Pregunta

¿La misma línea puede juntar 6 cajas iguales, envolverlas, revisar el pack y seguir hasta el palet, según el criterio de `docs/fase-6.md`?

**Respuesta corta:** sí. En 13 minutos, `linea-pack` completa un palet y lo cambia, sin fallas. Rechaza las 30 cajas fuera de peso y los 8 packs defectuosos, y ninguno bueno. Los universos anteriores se mueven igual que en F5. El reproductor va a 60 fps en el celular del autor. **F6 queda cerrada, y con ella la línea mínima, la v0.1** (24/12/2026).

## Contexto

F6 suma tres estaciones entre la balanza y C1, y un universo nuevo:

- **Entrada por lotes.** Entran 6 cajas aceptadas de cada formato por vez. Las rechazadas se reponen dentro del lote.
- **Agrupadora.** Un empujador junta las cajas de a filas, contra dos topes, hasta armar el pack de 2 × 3.
- **Túnel.** Tras 3 s de sellado, las 6 cajas pasan a ser un solo cuerpo, con la suma de sus pesos.
- **Revisión.** Una cámara simulada mira cada pack. Un empujador saca los incompletos y los que tienen el film roto, y otro lote los repone.
- **Reproductor y HMI.** Se ven los packs con su film, las cajas sueltas cuando se rompe, los contadores y las marcas de packs, y un paso nuevo en la ayuda.

**Un cambio sobre la consigna:** la corrida dura 13 minutos y no 10 (decisión del autor, 24/12/2026). En 10 minutos el palet quedaba en 6 de 9 cajas: siempre hay 5 kits en C2 y 3 cajas cerradas en C3, y la cuenta inicial no los incluía.

## Qué se probó

- **Simulación:** Python 3.10.11, `mujoco` 3.17.0, numpy 2.2.6, pytest 9.2.0 (`sim/requirements.lock`).
- **Reproductor:** Node 26.15.1, three 0.187.0, Vite 8.4.2, TypeScript 7.0.2, vitest 5.1.2.
- **Pantalla y fps:** Chrome, por el MCP de Chrome DevTools, a 1600 × 900. Tres tramos de 12 s.
- **Equipo:** la misma PC que en las fases anteriores (Ryzen 5 7235HS, RTX 4050).

### Tests

- `pytest`: 219 de 219 (F0 20, F1 25, F2 31, F3 40, F4 25, F5 46, F6 32). Dos de F3 fallaron en la primera pasada: esperaban la lista vieja de estaciones. Se corrigieron y se repitieron solo esos dos.
- `npm test`: 50 de 50. Tipos y build, sin errores.
- **`sim/tests/test_f6.py` (nuevo):** agrupadora con cuatro disposiciones, lotes con rechazos en el medio, packs incompletos y con el film roto, reposición, fallas de cada estación y paradas de emergencia con un grupo a medio juntar y con un pack por llegar a la cámara.

### Corridas con el código final

- `linea-pack`, 13 minutos, dos veces: con `scripts/precalcular.py` y con los criterios de F3, F4 y F6 sobre la misma simulación. El de F6 incluye lo que pide F5 del paletizador.
- Los ocho universos anteriores con referencia, recalculados.

## Resultados

### Criterio de cierre

| Criterio | Resultado medido | ¿Cumple? |
| --- | --- | --- |
| Completa un palet y lo cambia | 9 cajas de envío; cambio a los 735,4 s | Sí |
| Sin trabarse | Sin fallas ni anomalías; lo más que pasó sin un pack, 10,2 s, y sin un kit, 49,0 s | Sí |
| Todas las cajas fuera de peso van a rechazo | 30 de 30; 0 buenas rechazadas, de 655 pesadas. Otras 7 estaban justo en el límite y no se juzgan | Sí |
| Todos los packs defectuosos van a rechazo | 8 de 8 en su tolva; 0 de 95 buenos rechazados | Sí |
| Cada pack, 6 cajas del mismo formato a menos de 2 mm | 103 packs, 0 mal armados; 0,16 mm como máximo (a los defectuosos les falta lo que se les sacó) | Sí |
| Respeta la orientación del optimizador | Acostada: 4 kits contra 0. 95 de 95 packs llegan bien puestos a C1 | Sí |
| Criterios de F3 | Todos | Sí |
| Criterios de F4 | Todos los que aplican; el ritmo se pide solo en `linea-suelto` | Sí |
| Criterios de F5 | Los del paletizador y los de vuelco: 0 choques, 80,5 mm de luz (40,0 con la caja), 0,64 mm de error en el palet, 0 vuelcos de 754 | Sí |
| Universos anteriores, idénticos a la referencia | Los ocho, con los mismos movimientos. En el archivo cambia solo el texto que describe una señal | Sí |
| Guion idéntico al repetir | `5bc7c2a71adca8c4` | Sí |
| Guion < 0,5 MB por minuto | 0,033 MB (427 kB en total) | Sí |
| La HMI coincide con el guion | 0 diferencias en 1.200 comparaciones, con los packs dibujados | Sí |
| 60 fps en Chrome de escritorio | 95 a 96 fps (p99 18,7 ms) | Sí |
| 30 fps o más en el celular del autor | 60 fps con `linea-pack`, leídos por el autor el 24/12/2026, por la red local | Sí |

**Sobre los fps de escritorio.** En F5 se midieron 144 y ahora 96. No es por F6: el mismo día, `linea-suelto` dio 94 y 95 fps con el reproductor actual, y 84 y 92 con el de F5. No se buscó qué cambió en la PC.

### Ritmo y precálculo

- 103 packs y 31 kits (2,4 por minuto). El delta espera el 83 % del tiempo: el límite es la entrada, que da unas 50 cajas por minuto.
- Los 13 minutos tardan unos 27 en calcularse, con otras tres corridas a la vez.

### Un error que encontró el criterio de F3

La agrupadora y la revisión figuraban en "espera" mientras sus cintas llevaban cajas. Se corrigió lo que muestran, con un test; los tiempos de la línea no cambiaron. Al criterio de F3 también le faltaban las máquinas de estas estaciones y el volteador.

### Capturas

- El palet completo sale, a los 734 s:

  ![Modo pack con el palet completo](capturas/fase-6/pc-linea-pack.png)
- La agrupadora, el túnel, la revisión y los packs en las bandejas:

  ![Packs de cerca](capturas/fase-6/packs-de-cerca.png)
- Un pack con el film roto en el empujador: `capturas/fase-6/rechazo-film-roto.png`. La agrupadora juntando: `capturas/fase-6/agrupadora-juntando.png`.

## Auditoría

La hizo un subagente (Opus) que no escribió el código: 0 hallazgos críticos, 1 alto, 5 medios y 6 bajos. No revisó los fps, la HMI en pantalla ni las corridas de 13 minutos.

| Hallazgo | Qué se hizo |
| --- | --- |
| **Alto.** Las corridas largas en marcha usaban código anterior a la última corrección | Se descartaron y se rehicieron todas con el código final |
| **Medio.** El haz que confirma el rechazo veía solo la última fila del pack: una caja suelta de la primera habría seguido a C1 | Segundo haz, con un test |
| **Medio.** El criterio daba por rechazado un pack con el film roto si caía una sola de sus cajas | Exige las seis, y que ninguna termine en un kit |
| **Medio.** El criterio perdonaba packs sin decidir en cualquier posición | Solo el último, si se selló en los 6 s finales |
| **Medio.** La cámara informaba el formato que suponía el túnel, no el de las cajas | Informa el de las cajas; si hay dos, se rechaza |
| **Medio.** El reproductor reservaba unas 15 veces más cajas de pack que las que usa | Reserva el máximo simultáneo |
| **Bajos (6)** | Corregidos: "sin trabarse" ahora se mide, los pesajes sin identificar cuentan como anomalía, `packs` se graba siempre y un texto de un test. Pendientes: ver abajo |

## Recomendación

Cerrar F6 y la v0.1. Sigue F7: optimización, catálogo y publicación. La propuesta está en `docs/fase-7.md`.

## Fuentes

- `docs/fase-6.md`, `docs/anteproyecto.md`, `docs/tabla-es.md` y los informes r01 a r06.
- `scripts/criterio_f3.py`, `criterio_f4.py`, `criterio_f6.py` y `referencia_movimientos.py` (referencia nueva: `sim/tests/datos/movimientos-f6.json`); `web/pruebas/hmi.js` y `ayuda.js`. Banco: `sim/experimentos/f6_agrupadora.py`.

## Qué queda abierto

- **De la auditoría:**
  - Con una caja de menos, en packs de 1 × 6 y 6 × 1 el centro se calcula corrido hasta 25 mm. `linea-pack` es de 2 × 3 y no lo tiene.
  - Cerca del final, la secuencia de cajas puede cambiar según la duración de la corrida. No afecta la repetición.
  - Las disposiciones 3 × 2, 1 × 6 y 6 × 1 se prueban sin física en la línea; con física, solo en el banco.
- **La caja de envío va a la mitad:** entran 4 kits y lleva 2, para completar el palet antes. Es una decisión de la consigna.
- **El ritmo del modo pack es bajo.** Si F7 lo pide, la alternativa es un carril por formato.
- **En `linea-suelto` y `linea-canto`, la secuencia de cajas depende de los rechazos** (pendiente de F2). En modo pack está resuelto. Conviene hacerlo antes de comparar candidatos en F7.
- **De F5:** el kit de `linea-canto` a 1,93 mm; la salida de falla del volteador; `rastreo_cola_sin_caja` sin explicar; y anotar en el doc vivo que los robots ya tienen límites reales.
