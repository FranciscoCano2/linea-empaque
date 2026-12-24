# F4 · SCARA y caja de envío

## Pregunta

¿El encajonado dejó de ser una versión simple: cada caja se apoya en su lugar sin caer, el brazo entero del SCARA existe para la simulación y sus ejes respetan límites de robot real, según el criterio de `docs/fase-4.md`?

**Respuesta corta:** sí. Se cumplen todos los criterios: en 10 minutos ninguna caja cae más de 0,28 mm, el SCARA no toca nada y ningún eje pasa sus límites. El reproductor sigue a 60 fps en el celular del autor. **F4 queda cerrada** (23/12/2026).

## Contexto

La línea completa ya encajonaba, pero en versión simple (`docs/linea-completa.md`). En las capas de arriba, la F2 caía 10,5 mm y la F3, 20,5 mm, a hasta 0,65 m/s. Del SCARA solo estaba la herramienta en la simulación, y sus límites se ponían sobre el punto de trabajo y no sobre los ejes. F4 cambió eso:

- **Un cilindro de 25 mm por ventosa.** El SCARA baja hasta que apoya la primera caja y cada cilindro sigue a 0,14 m/s hasta que la suya toca. El vacío se corta con las tres apoyadas.
- **Señales de apoyo en el PLC,** con su falla: si una ventosa llega a la punta sin apoyar, la estación se detiene y no suelta nada.
- **Límites de velocidad, aceleración y recorrido por eje.** Un movimiento que los pasaría se alarga.
- **Brazo entero en la simulación:** los eslabones, la herramienta y las ventosas chocan con las cajas.
- **La carrera de cada ventosa va en el guion** y se ve en el reproductor.

## Qué se probó

- **Simulación:** Python 3.10.11, `mujoco` 3.17.0, numpy 2.2.6, pytest 9.2.0 (`sim/requirements.lock`).
- **Reproductor:** Node 26.15.1, three 0.187.0, Vite 8.4.2, TypeScript 7.0.2, vitest 5.1.2.
- **Pantalla y fps:** Chrome sin interfaz, por el MCP de Chrome DevTools, a 1600 × 900.
- **Equipo:** la misma PC que en F2 y F3 (Ryzen 5 7235HS, RTX 4050), enchufada, con el plan de energía equilibrado.

### Tests

- `pytest`: 141 de 141 (F0 20, F1 25, F2 31, F3 40, F4 25), con el código final.
- `npm test`: 42 de 42. Tipos y build, sin errores.
- **`sim/tests/test_f4.py` (nuevo):** cinemática de ida y vuelta de los dos brazos, límites por eje (también si una parada frena el movimiento a mitad de camino), secuencia de los cilindros, falta de apoyo y reintento, recetas de 4 y de 2 kits, y parada con los cilindros bajando.
- **`web/src/reproductor/brazos.test.ts` (nuevo):** la cinemática y la carrera de las ventosas del reproductor contra los datos que genera Python.

### Corridas con el código final

- Los siete universos con PLC, recalculados.
- `linea-suelto`, `linea-emergencia` y `linea-corto`, una segunda vez, con `scripts/criterio_f3.py` y `scripts/criterio_f4.py` sobre la misma simulación.

## Resultados

### Criterio de cierre

| Criterio | Resultado medido | ¿Cumple? |
| --- | --- | --- |
| Las cajas cerradas llevan los kits de la receta | `linea-suelto`: 27 cerradas, 0 incompletas. `linea-emergencia`: 7 y 0 | Sí |
| C3 saca cada caja llena y trae una vacía | 27 y 7 avances, 0 mal | Sí |
| Ninguna caja cae más de 1 mm | 0,28 mm como máximo, en 426 cajas (antes, 20,5 mm) | Sí |
| Ninguna apoya a más de 0,15 m/s | 0,140 m/s (antes, 0,65 m/s) | Sí |
| Cada caja en su lugar dentro de la de envío (< 3 mm, < 1°) | 1,25 mm y 0,59° como máximo, en las 426 | Sí |
| Ningún eje pasa sus límites | Ver la tabla de abajo | Sí |
| El SCARA no choca con nada | 0 contactos | Sí |
| El SCARA, a 10 mm o más de lo demás | 24,4 mm (una ventosa y C3); el paletizador, a más de 401 mm | Sí |
| El kit que lleva, también (agregado en la auditoría) | 19,5 mm (la F3 y el techo de la formadora) | Sí |
| 0 perdidas, 0 tomas fallidas, ninguna falla | 0, 0 y ninguna | Sí |
| Al menos 10 kits por minuto en `linea-suelto` | 11,6 | Sí |
| Criterios de F3 | Todos, en `linea-suelto` y `linea-emergencia`; la HMI, 0 diferencias en 2.040 comparaciones | Sí |
| F1 y F2, idénticos a la referencia | Los cuatro universos, byte a byte | Sí |
| Guion idéntico al repetir | `linea-suelto` `0969a8b76821d774`, `linea-emergencia` `9c759c6a3eeec8c4`, `linea-corto` `cbba3c4535974931` (dos corridas cada uno) | Sí |
| Guion < 0,5 MB por minuto | 0,065, 0,066 y 0,071 MB | Sí |
| Precálculo de `linea-corto`, como mucho 10 % más que antes de F4 | 3 % más (ver abajo) | Sí |
| 60 fps en Chrome de escritorio | 60,9 fps con `linea-suelto` (p99 16,7 ms); una página vacía da 61,0 | Sí |
| 30 fps o más en el celular del autor | 60 fps, leídos por el autor el 23/12/2026, por la red local | Sí |

Lo que usa cada eje del SCARA en 10 minutos, contra su límite:

| Eje | Velocidad | Aceleración | Recorrido |
| --- | --- | --- | --- |
| θ1 | 347 de 400 °/s | 18,4 de 25 rad/s² | 188 de 270° |
| θ2 | 84 de 600 °/s | 5,3 de 40 rad/s² | 53 de 290° |
| h | 0,80 de 1,0 m/s | 7,8 de 10 m/s² | 0,17 de 0,20 m |
| θ4 | 385 de 1000 °/s | 20,7 de 60 rad/s² | 210 de 720° |

### Costo de F4 en el precálculo

Seis pares simultáneos de 30 s de `linea-corto`, con el código anterior a F4 y con el final, y la PC sin otra carga: entre 2,2 y 4,1 % más de reloj, con 3,0 % de mediana (3,2 % de CPU). Las cajas con ventosas móviles, los eslabones y las señales de apoyo son lo que se suma.

### Ritmo

El delta hizo 116 kits en `linea-suelto`, contra 106 al cerrar F3. No es una mejora de F4: los movimientos cambian, con ellos los rechazos, y la secuencia de cajas depende de los rechazos (ver "Qué queda abierto").

### Qué no cubren las corridas largas

- La falla por falta de apoyo no aparece en ninguna corrida: la cubren los tests, sobre el PLC.
- La parada con los cilindros bajando la cubre un test, en MuJoCo. En `linea-emergencia` el SCARA lleva un kit, pero todavía no lo está apoyando.
- La receta de 2 kits por caja se prueba en un test y no tiene universo propio.

### Capturas

- Línea completa a los 526 s, con el palet lleno en la salida:

  ![Línea completa](capturas/fase-4/pc-linea-suelto.png)
- Las ventosas al llegar, con las cajas todavía a distinta altura de las de abajo: `capturas/fase-4/cilindros-adentro.png`.
- Las tres cajas apoyadas, cada una con su cilindro a distinta carrera:

  ![Cajas apoyadas](capturas/fase-4/cajas-apoyadas.png)

## Auditoría

La hizo un subagente (Opus) que no escribió el código, con la cinemática del SCARA incluida: 0 hallazgos críticos, 0 altos, 3 medios y 6 bajos. No revisó el navegador, los fps ni el tiempo de precálculo.

| Hallazgo | Corrección |
| --- | --- |
| **Medio.** La fila de velocidad no veía el golpe si la caja tocaba mientras bajaba el brazo | Se mide en el primer contacto de cada caja, esté como esté el cilindro |
| **Medio.** La distancia mínima se medía cada 20 ms y sin el kit que lleva el SCARA | Cada 2 ms, con una fila propia para el kit |
| **Medio.** Los guiones de `linea-suelto` y `linea-emergencia` eran anteriores a F4 | Recalculados |
| **Bajo.** Una parada en el peor instante pasaba el límite de aceleración del hombro por 1 % | Los límites dejan lugar para la aceleración de frenar |
| **Bajo.** Si una caja perdía el apoyo antes del corte, se soltaba igual | El vacío se corta solo con las tres señales juntas; si una se pierde, su cilindro sigue bajando |
| **Bajo.** Podía cortar el vacío con la línea detenida | La secuencia no avanza si no avanza el tiempo de máquina |
| **Bajo.** Falla falsa si la caja apoyaba en la última décima de milímetro | Se espera la señal 0,05 s con el cilindro en la punta |
| **Bajo.** Filas del criterio que podían pasar sin medir | "Sin medir" ya no cuenta como cumplido; las cajas se cuentan en la simulación y no por el PLC |
| **Bajo.** Documentos desactualizados | Corregidos, salvo el anteproyecto (ver abajo) |

## Recomendación

Cerrar F4 y seguir con F5. Conviene empezar por darle al paletizador el mismo trato que al SCARA (límites por eje y eslabones en la simulación), porque el código de los dos ya es común.

## Fuentes

- `docs/fase-4.md`, `docs/tabla-es.md`, `docs/linea-completa.md`, `docs/anteproyecto.md` y los informes r01 a r04.
- `scripts/criterio_f3.py`, `criterio_f4.py` y `referencia_movimientos.py`; `web/pruebas/hmi.js`. El detalle queda en `salidas/criterio/`, fuera de git.
- Límites de los ejes: [Epson LS6-B502S](https://www.epson.eu/en_EU/products/robots/scara-robots/scara-ls6-b502s-rc-90b/p/28438), [ABB IRB 910SC, presentación](https://library.e.abb.com/public/3eb9cb0abf8a45139db9909f1ac0a45d/SCARA_Final%20external_new_0319.pdf) y [especificación](https://library.e.abb.com/public/d6fa6536db534bf6992b34242bcc3a46/3HAC056431%20PS%20IRB%20910SC-en.pdf). Las aceleraciones no se publican: las del robot son una estimación.

## Qué queda abierto

- **El anteproyecto deja los "límites de velocidad reales" para después de la línea mínima** y F4 ya los tiene en el SCARA. Falta anotarlo en el doc vivo, que es el que manda.
- **El paletizador sigue como estaba el SCARA:** límites sobre el punto de trabajo y eslabones solo dibujados. Le toca en F5.
- La distancia a la estructura se mide en el criterio y no en el precálculo: MuJoCo no calcula contactos entre piezas que se mueven por posición y piezas fijas.
- El plegado visible del cartón queda para después de la v0.1, por decisión del autor.
- **La secuencia de cajas depende de los rechazos,** pendiente de F2. Hay que resolverlo antes de F7.
- De F3: `rastreo_cola_sin_caja` sin explicar, las señales de emergencia que la HMI no muestra, y los kits del último minuto y los pesajes interrumpidos, que no se ven en el celular.
