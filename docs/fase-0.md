# F0 · Prueba de viabilidad

## Objetivo

Confirmar que `@mujoco/mujoco` + three.js sirven para la demo antes de invertir en el resto. La fase responde una sola pregunta: ¿una escena con una cinta y cajas corre fluida en el navegador, en escritorio y en un celular de gama media?

## Alcance

- Proyecto Vite + TypeScript en `web/`.
- Carga de MuJoCo WASM y de una escena MJCF desde `modelos/`.
- Escena mínima: piso, una cinta de 2 m y un generador de cajas de un formato (60 × 20 × 100 mm).
- Render con three.js sincronizado con las poses de MuJoCo.
- Contador de fps y de tiempo por paso de simulación en pantalla.

Fuera de alcance: robots, balanza, PLC, HMI, visión.

## Tareas

- [ ] Crear el proyecto Vite + TS en `web/` y la estructura de carpetas del `CLAUDE.md` (agente: haiku)
- [ ] Instalar `@mujoco/mujoco` con versión fija, servir el `.wasm` desde Vite y cargar el módulo. Usar la build de un solo hilo para no depender de cabeceras COOP/COEP; anotar si la multihilo aporta (agente: sonnet)
- [ ] Decidir cómo modelar la cinta en MuJoCo: comparar al menos dos opciones (por ejemplo, velocidad aplicada a los cuerpos que apoyan sobre la cinta frente a una superficie cinemática) y elegir la más estable (agente: opus)
- [ ] Escribir `modelos/escena-f0.xml` con piso, cinta y caja, e implementar el generador de cajas (agente: sonnet)
- [ ] Bucle de simulación con paso fijo, desacoplado del render (agente: sonnet)
- [ ] Render three.js: crear las mallas desde el modelo y copiar posiciones y cuaterniones en cada cuadro (agente: sonnet)
- [ ] HUD con fps, ms por paso y cantidad de cajas (agente: haiku)

## Cierre de la fase (al final, todo junto)

1. **Tests:** carga del modelo, paso de simulación determinista con la misma semilla, conversión de poses MuJoCo → three.js.
2. **Auditoría:** revisión del código por un subagente que no lo escribió.
3. **Criterio de cierre:**
   - 60 fps en Chrome de escritorio con 20 cajas sobre la cinta.
   - 30 fps o más en un celular de gama media.
   - Las cajas viajan sin atravesar la cinta ni temblar.
4. **Informe:** `docs/informes/AAAA-MM-DD-r01-viabilidad-mujoco-wasm.md`, con versiones exactas y la recomendación: seguir con MuJoCo o pasar a Rapier.

Si el criterio no se cumple, no se sigue a F1: se propone el cambio a three.js + Rapier y se espera confirmación.
