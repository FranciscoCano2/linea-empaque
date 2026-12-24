# F1 · Cintas, cajas y balanza

## Pregunta

¿La línea de entrada (C1 con espaciadora, balanza dinámica, empujador de rechazo y cola contra el tope, más C2 y C3 indexadas) se simula fuera de línea de forma reproducible, cumple el criterio de cierre de `docs/fase-1.md` en 10 minutos de `f1-suelto` y se reproduce fluida en el navegador?

## Contexto

F0 confirmó el esquema: simulación con MuJoCo en Python, guion propio y un navegador que solo reproduce (`docs/informes/2026-12-12-r01-fase-0-viabilidad-precalculo.md`). F1 armó la línea real de la disposición en U (`modelos/disposiciones/en-u.json`), el PLC de entrada (`sim/linea/plc/entrada.py`), el guion v2 (cintas indexadas y empujador como perfil más instantes de arranque) y el reproductor de esa escena. La consigna con todas las decisiones está en `docs/fase-1.md`; las 10 tareas estaban hechas y en commits al empezar el cierre.

Universos:

- `f1-corto`: 60 s, para los tests y para probar cambios rápido.
- `f1-suelto`: 10 min, el del criterio, con mezcla F1/F2 al 50 %, huecos de 30 a 70 mm y 5 % de defectos de peso.

El cierre se hizo en otra PC que la de F0. La placa de video es una NVIDIA RTX 4050 Laptop, con Direct3D 11.

## Qué se probó

Versiones exactas:

- **Simulación:** Python 3.10.11 (instalado con winget, entorno virtual `sim/.venv`; F0 usó 3.10.10), `mujoco` 3.17.0, numpy 2.2.6, pytest 9.2.0 (`sim/requirements.lock`).
- **Reproductor:** Node 26.15.1, three 0.187.0, Vite 8.4.2, TypeScript 7.0.2, vitest 5.1.2.
- **Medición de fps:** Chrome 159 sin interfaz, por el MCP de Chrome DevTools del plugin parallax-threejs.

### 1. Tests

- **`sim/tests/test_f1.py` (nuevo, 25 tests):**
  - universo y generador: determinismo, independencia de la duración, huecos, mezcla y defectos;
  - perfil indexado trapecio y triángulo, y perfil del empujador;
  - PLC con señales sintéticas: acepta; rechaza y dispara; no dispara sin S2; caja sin formato; ventana de pesaje invadida va a rechazo;
  - `validar_campo`: balanza, ciclo del empujador y despeje de la paleta;
  - simulación de 20 s de `f1-corto` con 30 % de defectos: error de pesaje, clasificación por peso real, rechazadas en la tolva, contadores, cola y retiro, indexado y cajas que no se hunden;
  - guion v2: ida y vuelta, contenido y determinismo.
- **`web/src/reproductor/movimientos.test.ts` (nuevo):**
  - mismos valores de perfil que en Python;
  - contadores;
  - si existe el guion real de `f1-corto`, que el lector lo lea entero: versión 2, contadores finales iguales a los del PLC, posición final de la cinta indexada, claves ordenadas y destinos válidos.
- **Errores que salieron en la primera corrida:** los dos fallos fueron del test, no del código:
  - el test no contaba dos rechazadas que al final de los 20 s todavía estaban en camino a la tolva;
  - las rechazadas inclinadas al salir de la cinta parecían "hundirse".

### 2. Precálculo, determinismo y peso

- **`scripts/criterio_f1.py` (nuevo):** corre el universo con un observador de contactos y escribe el guion. Mide además:
  - **Solape por zona:** línea, empujador, paredes de la tolva y caída dentro de la tolva.
  - **Cola:** la cadena de cajas apoyadas desde el tope, la velocidad de las asentadas y, aparte, la que sigue a cada llegada.
  - **Clasificación:** contra el peso real.
  - **Flancos de sensores:** contra las cajas que pasaron.
  - **Guion:** tamaño y sha256.
- **Corridas de `f1-suelto`:** tres, con el código final. Las dos primeras se corrieron solas, una detrás de otra, para medir el reloj.
- **Control de F0:** `f0-prueba` se volvió a generar en esta PC.

### 3. Reproductor

- **Medición de fps:** `f1-suelto` desde t = 318 s a ×1, con 38 a 41 cajas en escena, a 1600 × 900.
- **Celular emulado:** 412 × 915 con dpr 2,625 y la CPU frenada ×6.
- **Consola:** revisada.
- **Capturas:** en `docs/informes/capturas/fase-1/`.

### 4. Auditoría

La hizo un subagente (Opus) que no escribió el código. Resultado: 0 críticos, 1 alto, 4 medios y 8 bajos; ver la tabla de abajo.

### 5. Cambios al cierre, decididos por el autor

La primera medición de `f1-suelto`, con el código de las 10 tareas, no cumplía dos criterios:

- **Solape:** hasta 31 mm. La caja expulsada a 4,3 m/s se clavaba en la pared de la tolva, la paleta entraba 28 mm en la caja y había 15 mm entre caja y cinta al empujar. Con el contacto por defecto de MuJoCo (`solref` 0,02 s) y paso de 1 ms, los golpes rápidos se hunden.
- **Cola:** el retiro sacaba la primera caja apenas había 10 quietas, así que la cola oscilaba entre 9 y 11 y nunca llegaba a quedarse quieta con 10.

Lo que se cambió (19 y 21/12/2026, a propuesta y con la decisión del autor; anotado en `docs/fase-1.md`):

1. **Contacto más rígido:** `solref` de 0,004 s en todos los geoms (`SOLREF_CONTACTO` en `sim/linea/escena/linea.py`). En `f1-corto` se probaron 0,02, 0,005 y 0,003 s antes de elegir.
2. **Empujador más lento:** 120 ms de salida y 120 ms de vuelta, en lugar de 70 y 70 (ciclo de 250 ms; pico de 2,5 m/s en lugar de 4,3). Con el hueco mínimo, la caja siguiente llega a la paleta 220 ms después del disparo, cuando la paleta ya se retiró a 11 mm del borde de la caja más ancha. `validar_campo` comprueba ese despeje, con un test.
3. **Retiro con 11:** el retiro solo saca una caja si hay más de `cola_objetivo` quietas, así quedan siempre 10 contra el tope.
4. **Tolerancias en el camino del rechazo:** < 5 mm en el golpe del empujador y contra las paredes de la tolva, y < 8 mm en la caída libre dentro de la tolva. A 2,5–2,8 m/s, el paso de 1 ms no da para menos sin duplicar el precálculo, y dentro de la tolva no se ve. Sobre las cintas y en la cola se mantiene < 1 mm.
5. **Temblor:** se mide sobre las cajas asentadas, fuera de los 0,3 s que siguen a cada llegada a la cola. Una medición de 220 s mostró que toda la velocidad de la cola aparece justo después de que una caja nueva la golpea; sin llegadas, las cajas están quietas. El golpe se informa aparte.

## Resultados

### Criterio de cierre (`f1-suelto`, 10 min simulados, código final)

| Criterio | Resultado medido | ¿Cumple? |
| --- | --- | --- |
| Ninguna caja perdida | 1256 entradas: 1174 retiradas al final de C1, 58 a la tolva y 24 en la línea al terminar; 0 perdidas y 0 disparos perdidos | Sí |
| Solape < 1 mm en cintas y cola | 0,87 mm como máximo (caja contra caja); caja contra cinta 0,20 mm; bandejas contra C2 0,08 mm | Sí |
| Solape < 5 mm en empujador y paredes de la tolva | 3,29 mm paleta contra caja; 3,76 mm caja contra pared | Sí (con tolerancia) |
| Solape < 8 mm en la caída dentro de la tolva | 6,79 mm caja contra piso; 5,69 mm caja contra caja | Sí (con tolerancia) |
| Ninguna caja inestable | Ninguna caja salió de la línea ni de la tolva; las 1256 terminan en un destino válido | Sí |
| Balanza: error de lectura < 0,2 g | 0,0074 g como máximo en 1251 pesajes (antes del contacto rígido era 0,028 g) | Sí |
| Fuera de tolerancia → tolva; ninguna dentro de tolerancia a tolva | 54 de 54 fuera de tolerancia en la tolva y 0 dentro de tolerancia en la tolva. Además, 10 cajas a menos de 0,2 g del límite, informadas aparte, y 4 rechazadas por el PLC con peso medido fuera y peso real cerca del límite | Sí |
| Cola de ≥ 10 contra el tope sin temblar (< 1 mm/s) | Llega a 10 a los 11,4 s y desde entonces no baja de 10 (mediana 10, máximo 13). Asentadas: 0,043 mm/s de media (25 662 muestras). Tras cada llegada: 3,6 mm/s de media, informado aparte (18 404 muestras) | Sí |
| C2 y C3 indexan con error < 0,5 mm y sin resbalar más de 0,5 mm | 0,036 mm como máximo | Sí |
| Contadores coherentes | 1256 = 1193 aceptadas + 58 rechazadas + 5 sin pesar (todavía antes de la balanza al terminar). Aceptadas: 1193 = 1174 retiradas + 19 todavía en la línea (las 24 en línea incluyen las 5 sin pesar). 0 pesajes sin id, 0 rechazadas que siguieron, 0 aceptadas en la tolva. Flancos: cámara 1253/1253, S1 1251/1251, S2 1250/1250 | Sí |
| Guion idéntico byte a byte | Tres corridas iguales, sha256 `31c30d09d4c47129cf83b8887d98896073707dbb96bc306a2422633dc8bbd9ee` | Sí |
| Guion < 0,5 MB por minuto | 3977,4 kB en 10 min = 0,398 MB/min | Sí |
| 60 fps en Chrome de escritorio | 144 fps (frame p50 6,9 ms, p99 7,1 ms) con 38 a 41 cajas. Con la CPU ocupada por dos precálculos: 105 fps, p99 16,5 ms | Sí |
| 30 fps o más en el celular del autor | No se midió en el celular. Emulado (412 × 915, dpr 2,625, CPU ×6 más lenta): 51 fps, p50 19,3 ms, p99 36,3 ms. El autor decidió el 21/12/2026 cerrar con la medición emulada | Sí (emulado) |

### Otros resultados

- **Determinismo entre máquinas:** `f0-prueba` regenerado en esta PC (otra CPU y Python 3.10.11) da el mismo sha que en F0 (`76fd31b69e21593a…`). F0 lo dejaba abierto.
- **Costo del precálculo de `f1-suelto`:** 926 y 917 s de reloj solo (15,4 y 15,3 min), apenas por encima del umbral de 15 min de "Queda abierto". Con el contacto blando eran 26 min (con dos corridas en paralelo). En `f1-corto`, el contacto rígido bajó el reloj de 180 a 82 s por minuto simulado.
- **Consola del reproductor:** sin errores ni avisos, salvo un 404 de `favicon.ico`.
- **Tests:** `pytest` 45/45 (175 s); `npm test` 20/20, incluida la lectura del guion real de `f1-corto`; `tsc --noEmit` sin errores.

### Capturas

- Escritorio, 1600 × 900, `f1-suelto` a los 333 s, con el código final: `capturas/fase-1/escritorio-1600x900.png`

  ![Escritorio](capturas/fase-1/escritorio-1600x900.png)
- Celular emulado, 412 × 915: `capturas/fase-1/movil-emulado-412x915.png`. Se sacó con el guion anterior, con el empujador de 70 ms; la escena se ve igual.

## Auditoría

Hecha por un subagente (Opus) que no escribió el código, sobre el estado al empezar el cierre (`20835d0`).

| Hallazgo | Gravedad | Corrección |
| --- | --- | --- |
| Faltaban los tests de F1 que pide la consigna | Alta | `sim/tests/test_f1.py` (25) y `web/src/reproductor/movimientos.test.ts` |
| Las cajas en caída al terminar la corrida quedaban sin destino en el guion | Media | Al final, la caída hereda el destino que ya tenía |
| Las métricas no se podían cruzar contra lo que pasó con cada caja | Media | `sin_pesar`, `rechazadas_retiradas`, `aceptadas_en_tolva` y `pesajes_sin_id` en las métricas, con tests |
| El PLC podía perder cajas o pesajes sin avisar: S1 con la cola de formatos vacía, o S1 que sube con una ventana abierta. Además, el universo no validaba si la balanza y el empujador daban abasto | Media | Contadores `sin_formato` y `ventana_invadida`; una ventana invadida o incompleta va a rechazo; `validar_campo` al armar la corrida; `disparos_perdidos` |
| Los pesajes sin id quedaban afuera de los cruces sin contarse | Media | `pesajes_sin_id` (0 en `f1-suelto`) |

## Recomendación

F1 queda cerrada. Todo el criterio se cumple con el código final. Las tolerancias del camino del rechazo, la forma de medir el temblor y el cierre con los fps emulados del celular quedaron decididos por el autor y anotados. El guion es reproducible también entre máquinas. Antes de empezar el delta en F2, acelerar el precálculo: `f1-suelto` ya está en el umbral de 15 min.

## Fuentes

- Documentación de MuJoCo 3.17: parámetros del solver de contacto (`solref`: constante de tiempo y amortiguamiento; se recomienda una constante de al menos dos pasos) y `MjSpec`.
- `docs/fase-1.md`, `docs/anteproyecto.md` y el informe de F0.
- Experimentos de este cierre: `salidas/experimentos/f1_solref_*.json` (rigidez en `f1-corto`) y `salidas/criterio/*.json` (mediciones de `f1-corto` y `f1-suelto`). Están fuera de git; se rehacen con `scripts/criterio_f1.py`.

## Qué queda abierto

- **Celular del autor:** F1 se cerró con la medición emulada. Medir en el celular real y anotar el modelo (abierto desde F0); con más robots en escena, conviene hacerlo en F2.
- **Precálculo de `f1-suelto` en 15,3 min:** acelerarlo antes de F2. La auditoría marca dónde: cálculos que se repiten en cada paso (`Tramo.largo` y `direccion`, `_en_cola`, `mj_kinematics`).
- **Espaciadora que no se distingue en el reproductor:** se resuelve en F2. Hay que consultar entre la opción solo visual y una compuerta.
- **Encuadre del celular en vertical:** pasa a F3, con la HMI.
- **Pendientes bajos de la auditoría:**
  - el guion lleva g y mm en las métricas y en algunos campos, en lugar de unidades del SI;
  - en el HUD, "entradas" cuenta los flancos de la cámara y la métrica cuenta las altas (difieren en las cajas que todavía no llegaron a la cámara);
  - la tolva se vacía con 6 cajas pero solo después de que la última lleve 1 s adentro, así que puede llegar a tener 7 u 8; no está documentado;
  - una bandeja nace y muere en t = 0 sobre C2;
  - S2 solo intenta confirmar la primera caja sin confirmar (`break`);
  - el reproductor recorre de más por cuadro (vida máxima de 50 a 60 s) y reescribe el HUD en cada cuadro;
  - deuda menor: `armar` y `_bloque` duplicados, `linea.py` importa del módulo de F0, `armar_linea` vuelve a cargar la disposición.
- **Con el servidor de desarrollo:** si el guion pedido no existe, Vite devuelve `index.html` con estado 200 y el reproductor dice "no es un guion" en lugar de "no existe".
