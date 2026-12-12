# F0 · Viabilidad del precálculo

## Pregunta

¿Una escena con una cinta y cajas se simula con MuJoCo en Python de forma reproducible, cabe en un guion chico y se reproduce fluida en el navegador, en escritorio y en un celular de gama media?

## Contexto

Desde el reajuste del 11/12/2026, la simulación y la optimización corren fuera de línea sobre universos fijos (configuración + semillas) y el navegador solo reproduce un guion. F0 tenía que confirmar ese esquema antes de invertir en el resto (consigna: `docs/fase-0.md`).

Universo de prueba `universos/f0-prueba.json`: una cinta de 2 m a 0,25 m/s, cajas F1 (60 × 100 × 20 mm, 25 g ± 1 g) con los 60 mm en el sentido de avance, entrando con un paso sorteado de 80 a 120 mm. Hay entre 20 y 25 cajas en escena a la vez, unas 150 por minuto; al final de la cinta caen a una tolva y se retiran 1,5 s después.

## Qué se probó

Versiones exactas: Python 3.10.10, `mujoco` 3.17.0, numpy 2.2.6, pytest 9.2.0 (`sim/requirements.txt`); Node 24.13.0, three 0.187.0, Vite 8.4.2, TypeScript 7.0.2, vitest 5.1.2, @types/node 24.19.5 (`web/package.json`, todas exactas). Medición de fps con Chrome 158 (sin interfaz, por el MCP de Chrome DevTools del plugin parallax-threejs) en la PC del autor: GPU integrada AMD Radeon, Direct3D 11.

### 1. Modelado de la cinta (`sim/experimentos/f0_comparar_cinta.py`)

MuJoCo no tiene velocidad de superficie. Se compararon:

- **A · arrastre:** la cinta es un geom fijo sin fricción (condim 1 y prioridad) y a cada caja que la toca se le aplica en el centro de masa una fuerza que imita la fricción de Coulomb contra una superficie que se mueve: `F = −k·m·(v_caja − v_cinta)`, recortada a `mu·N`, más un par que frena el giro.
- **B · cinta móvil:** la cinta es un cuerpo con junta prismática, con velocidad impuesta y posición devuelta en diente de sierra de 5 mm. La fricción de contacto de MuJoCo arrastra las cajas.
- Imponer la velocidad a las cajas se descartó sin medir: atraviesa los topes y no deja que la cinta patine bajo una cola.

| Prueba (paso 2 ms) | A · arrastre | B · cinta móvil |
| --- | --- | --- |
| Transporte: error de velocidad | 0,000 mm/s | 0,000 mm/s |
| Transporte: desvío de altura | 0,0 µm | 0,0 µm |
| Cola de 10 cajas contra un tope: velocidad media | **0,000 mm/s** | **9,3 mm/s** |
| Cola: desvío de altura | 0,004 µm | 100 µm |
| Cola: solape máximo entre cajas | 0,27 mm | 0,92 mm |
| Reloj por segundo simulado | 313 ms | 95 ms |

En B, la cola tiembla y no se arregló con cono elíptico, noslip, paso de 1 ms, contactos más rígidos o amortiguados ni otra fricción. El diente de sierra no influye (amplitudes de 0,5, 5 y 50 mm dan resultados idénticos). Se eligió **A**, implementada vectorizada en `sim/linea/escena/cinta.py`.

### 2. Paso de simulación (`sim/experimentos/f0_tolva.py`)

La tolva no es parte del proceso del anteproyecto (la única tolva de la línea es la de rechazo, en F1): la agregué como sumidero de la prueba, para reciclar cajas y para que el guion tuviera tramos libres (caídas) y no solo tramos de cinta. Fue una decisión no prevista en la consigna que no se consultó antes.

Con paso de 2 ms, la pila de cajas en la tolva se vuelve inestable de vez en cuando: dos cajas apoyadas una sobre otra empiezan a girar cada vez más rápido (13 → 16 rad/s en 15 ms) hasta salir despedidas. En 30 s del universo de prueba: 1 caja con la semilla 20261211, ninguna con la 1 y 1 con la 2; no se arregla con cono elíptico, armadura, amortiguamiento, margen ni condim 4. Con **1 ms**, ninguna en las tres semillas. Es el mismo problema que va a tener la tolva de rechazo real. Capturas: `capturas/fase-0/paso-2ms-t19.90.jpg` (antes) y `paso-2ms-t20.17.jpg` (una caja sale volando de la tolva). Se fijó **1 ms**, y la simulación corta con error si alguna velocidad pasa de 100 m/s o rad/s (un vuelco normal llega a ~40 rad/s).

### 3. Formato del guion (`sim/experimentos/f0_comparar_guion.py`)

Las trayectorias se muestrean a 100 Hz y se reducen a claves con Douglas-Peucker en el tiempo (tolerancia 0,5 mm y 0,5°): un tramo de cinta queda en ~7 claves y una caída a la tolva en ~45 (mediana 57 claves por caja, máximo 85). Con las mismas claves:

| Formato | Crudo | gzip -9 | Por minuto simulado |
| --- | --- | --- | --- |
| Propio: encabezado JSON + claves de 24 bytes | 204,1 kB | 152,8 kB | **0,204 MB** |
| glTF binario (.glb), un nodo por pieza | 348 kB | 161 kB | 0,348 MB |
| Volcado de todas las poses a 30 Hz, sin reducir | 1255 kB | – | 1,255 MB |

Se eligió el **formato propio** (`sim/linea/guion/formato.py`, lector en `web/src/reproductor/guion.ts`): pesa menos sin comprimir, resuelve aparecer y desaparecer sin trucos (glTF necesita animar la escala), deja lugar para los eventos del PLC y permite dibujar todas las cajas de una forma con un solo `InstancedMesh`.

### 4. Reproductor

three.js con escena fija armada desde el encabezado del guion, un `InstancedMesh` por forma, interpolación lineal en posición y slerp en giro, textura de cinta que avanza con la velocidad grabada, línea de tiempo (reproducir, pausar, ×0,25 a ×4, saltar) y HUD con fps, tiempo, cajas visibles y tamaño del guion.

## Resultados

Tests: 20 en `sim/` (`pytest`) y 9 en `web/` (`npm test`), todos pasan. Uno de los tests encontró un error real: después de `mj_step`, `d.xpos` tiene el estado de antes de integrar, salvo en los pasos en que aparecía una caja (que recalculaban la cinemática); las muestras quedaban atrasadas 1 ms con un salto de 0,25 mm. Se corrigió recalculando la cinemática al principio de cada paso.

| Criterio | Resultado medido | ¿Cumple? |
| --- | --- | --- |
| Guion idéntico byte a byte al repetir el universo | Dos corridas del universo completo: sha256 `76fd31b69e21593a…` en ambas (`cmp` sin diferencias); test `test_guion_determinista` | Sí |
| Menos de 0,5 MB de guion por minuto, con 20 cajas | 0,204 MB/min con 20 a 25 cajas a la vez | Sí |
| 60 fps en Chrome de escritorio con 20 cajas | 120 fps (tope de la pantalla), cuadro p99 8,8 ms, 23 a 25 cajas, 1600 × 900 | Sí |
| 30 fps o más en un celular de gama media, por la red local | 60 fps (tope de la pantalla) en el celular del autor, por Wi-Fi desde `http://192.168.100.250:5173/`, medido por el autor con el HUD. Como referencia, la emulación (412 × 915, CPU 6 veces más lenta) dio 87 fps | Sí |
| Las cajas viajan sin atravesar la cinta ni temblar | Sobre la cinta: hundimiento < 0,5 mm, desvío de altura < 10 µm, velocidad 0,250 m/s; test `test_cajas_viajan_sin_atravesar_ni_temblar` | Sí |
| A ×1, un segundo simulado dura un segundo reproducido | 10 s simulados en 10,008 s de reloj; test del `Reloj` | Sí |

Se cumplen los seis criterios. **F0 queda cerrada.**

Capturas: `capturas/fase-0/escritorio-1600x900.png`, `capturas/fase-0/movil-emulado-412x915.png`.

Costo del precálculo: 45 a 60 s de reloj por minuto simulado (paso de 1 ms, ~25 cajas).

## Auditoría

Hecha por un subagente (Opus) que no escribió el código, sobre el commit `eb30899` más los cambios sin commit. Sin hallazgos críticos ni altos. Corregidos antes del cierre:

| Hallazgo | Gravedad | Corrección |
| --- | --- | --- |
| XSS reflejado: el nombre de `?guion=` llegaba sin escapar al mensaje de error (`insertAdjacentHTML`) | Media | Nombre validado con `^[a-z0-9-]{1,64}$`; error y título del HUD con `textContent` |
| Muestras atrasadas un paso (`xpos` de antes de integrar) | Media | `mj_kinematics` en cada paso; test `test_muestras_en_el_instante_que_dicen` |
| El arrastre usaba `body_subtreemass`, que no se actualiza al cambiar la masa de cada caja | Baja | `body_mass` |
| `f0_tolva.py` ya no corría con 2 ms (la escena pasó a 1 ms) | Baja | Rehecho sobre el universo completo, pasos de 2 y 1 ms, resultados anotados |
| El build publicaba todo `salidas/`, incluidos experimentos | Baja | Los guiones van a `salidas/guiones/` (lo único que se publica); los experimentos, a `salidas/experimentos/` |
| Con la barra al final la escena quedaba vacía | Baja | Las piezas que siguen en escena al terminar se muestran hasta el final; test |
| La reducción podía dejar dos claves en hemisferios opuestos (el reproductor giraría al revés) | Baja | Se parte el tramo; test con un giro de 270° |
| El `.glb` del experimento tenía tiempos repetidos | Baja | Tiempos estrictamente crecientes |
| Dependencias transitivas de Python sin fijar | Baja | `sim/requirements.lock` (`pip freeze`) |

Queda anotado sin corregir: el experimento de la cinta mide una versión de la opción A sin el par de giro y con paso de 2 ms (la conclusión vale igual: lo que la distingue de B es la cola), y no se verificó el determinismo entre máquinas distintas.

## Recomendación

Seguir con MuJoCo, cinta por arrastre, paso de 1 ms y el formato de guion propio. No hace falta pasar a la simulación cinemática pura.

## Fuentes

- Documentación de MuJoCo 3.17: modelo de contacto (fricción por velocidad relativa, `priority`, `condim`) y `MjSpec`.
- Especificación glTF 2.0: animaciones y accesores normalizados para giros.
- Experimentos y tests de este repo, citados en cada sección.

## Qué queda abierto

- Anotar el modelo del celular con que se midió, para repetir la medición en las fases siguientes.
- Determinismo entre máquinas distintas: no se verificó (MuJoCo no lo garantiza entre CPU o compiladores distintos); el guion publicado es el que se generó en la PC del autor.
- Velocidad del precálculo: 45 s por minuto simulado. Para el optimizador de F7 (muchos candidatos × varias semillas) va a hacer falta acelerarlo: menos trabajo en Python por paso, procesos en paralelo por semilla o retirar antes las cajas quietas.
- En vertical en el celular, la cámara deja la cinta chica y cortada: encuadre según el formato de pantalla (para F3, con la HMI).
- La tolva de F0 se reemplaza en F1 por la tolva de rechazo real y un retiro de cajas al final de C1.
