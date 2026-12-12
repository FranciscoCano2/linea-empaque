# F0 · Viabilidad del precálculo

## Objetivo

Confirmar que el esquema "simular y optimizar fuera de línea, reproducir en el navegador" sirve para la demo antes de invertir en el resto. La fase responde una sola pregunta: ¿una escena con una cinta y cajas se simula con MuJoCo en Python de forma reproducible, cabe en un guion chico y se reproduce fluida en el navegador, en escritorio y en un celular de gama media?

## Alcance

- Entorno de Python en `sim/` con `mujoco` en versión fija. En la PC hay Python 3.10: verificar que la versión elegida de `mujoco` lo soporte.
- Escena mínima en `modelos/escena-f0.xml`: piso, una cinta de 2 m y un generador de cajas de un formato (F1 · 60 × 20 × 100 mm, apoyada en su cara más estable).
- Un universo de prueba en `universos/`: configuración más semilla, que da siempre la misma secuencia de cajas.
- Bucle de simulación con paso fijo (2 ms salvo que el modelado de la cinta pida otro; anotarlo en el informe).
- Exportador del guion y reproductor three.js en `web/` con línea de tiempo (reproducir, pausar, velocidad, saltar).
- HUD con fps, tiempo simulado, cantidad de cajas y tamaño del guion.

Fuera de alcance: robots, balanza, PLC, HMI, optimizador, visión.

## Tareas

- [x] Crear la estructura del repo (`sim/`, `web/`, `modelos/`, `universos/`, `docs/informes/`), el entorno virtual de Python y el proyecto Vite + TS (agente: haiku)
- [x] Instalar `mujoco` con versión fija en `sim/` y cargar un MJCF de prueba (agente: sonnet) → `mujoco==3.17.0` en Python 3.10.10 (`sim/requirements.txt`)
- [x] Decidir cómo modelar la cinta en MuJoCo: comparar al menos dos opciones (por ejemplo, velocidad aplicada a los cuerpos que apoyan sobre la cinta frente a una superficie cinemática) y elegir la más estable (agente: opus) → arrastre por fuerza sobre una cinta sin fricción (`sim/experimentos/f0_comparar_cinta.py`): con la cinta móvil las cajas en cola tiemblan
- [x] Escribir `modelos/escena-f0.xml` con piso, cinta y caja, y el generador de cajas con semilla (agente: sonnet) → la caja va con los 60 mm en el sentido de avance para que entren 20 en 2 m; al final caen a una tolva
- [x] Bucle de simulación con paso fijo y el universo de prueba (agente: sonnet) → paso de 1 ms: con 2 ms la pila de cajas en la tolva se vuelve inestable (`sim/experimentos/f0_tolva.py`)
- [x] Definir el formato del guion: comparar un formato propio (binario + JSON) con animaciones glTF, midiendo el tamaño con 20 cajas, y elegir (agente: opus) → propio: 0,203 MB/min contra 0,347 MB/min de glTF (`sim/experimentos/f0_comparar_guion.py`)
- [x] Exportador del guion en `sim/linea/guion/` (agente: sonnet)
- [x] Reproductor three.js: carga del guion, interpolación, mallas desde el modelo y línea de tiempo (agente: sonnet)
- [x] HUD con fps, tiempo simulado, cantidad de cajas y tamaño del guion (agente: haiku)

Todas las tareas se hicieron en la sesión principal (ninguna se delegó).

Cómo correrlo: `sim/.venv/Scripts/python scripts/precalcular.py universos/f0-prueba.json` y después `npm --prefix web run dev`.

## Cierre de la fase (al final, todo junto)

1. **Tests:**
   - Carga del modelo.
   - Determinismo: el mismo universo, corrido dos veces, da un guion idéntico byte a byte.
   - Lectura del guion en el reproductor: decodificación e interpolación con un guion chico de prueba.
2. **Auditoría:** revisión del código por un subagente que no lo escribió.
3. **Criterio de cierre:**
   - Guion idéntico byte a byte al repetir el universo.
   - Menos de 0,5 MB de guion por minuto simulado, con 20 cajas sobre la cinta.
   - 60 fps en Chrome de escritorio con 20 cajas.
   - 30 fps o más en un celular de gama media, con el reproductor servido por la red local.
   - Las cajas viajan sin atravesar la cinta ni temblar.
   - A velocidad ×1, un segundo simulado dura un segundo reproducido.
4. **Informe:** `docs/informes/AAAA-MM-DD-r01-fase-0-viabilidad-precalculo.md`, con versiones exactas (Python, `mujoco`, three.js, Vite), el formato de guion elegido y la recomendación: seguir con MuJoCo o pasar a la simulación cinemática pura.

Si el criterio no se cumple, no se sigue a F1: se propone la alternativa (simulación cinemática pura u otro formato de guion) y se espera confirmación.

## Queda abierto

- ~~Qué celular de gama media se usa para medir.~~ Se midió en el celular del autor: 60 fps.

**Cerrada el 12/12/2026.** Informe: `docs/informes/2026-12-12-r01-fase-0-viabilidad-precalculo.md`.
