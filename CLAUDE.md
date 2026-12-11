# linea-empaque

Simulación de una línea de fin de empaque farmacéutico que corre en el navegador: pesaje e inspección de cajas, modo opcional de packs termocontraídos, robot delta que arma kits, SCARA que encajona y paletizador. Es la demo estrella del portfolio y se publica como sitio estático en arya, en `/linea`.

- Anteproyecto completo: `docs/anteproyecto.md` (copia del doc vivo: https://claude.ai/artifact/JR6BLfpYjZKfipaCBUjEDE). Si hay diferencias, manda el doc vivo.
- Fase actual: **F0 · prueba de viabilidad** → `docs/fase-0.md`.
- Objetivo inmediato: la **línea mínima (v0.1)** descripta en el anteproyecto, no el sistema completo.

## Reglas de trabajo

### Planificación y asignación de agentes

Todo plan asigna a cada tarea, de forma explícita, el agente o modelo **suficiente** para hacerla: el más chico y barato que alcance, no el más capaz.

| Tipo de tarea | Agente |
| --- | --- |
| Buscar en el código, leer docs, cambios mecánicos (renombrar, mover, formatear, HUD simple) | Haiku / Explore |
| Implementación normal: componentes, escenas, lógica de estaciones, tests | Sonnet |
| Arquitectura, cinemática no trivial, depuración difícil, decisiones con varias alternativas | Opus |

Cada tarea del plan se escribe con su agente: `- [ ] Tarea (agente: sonnet)`. Si una tarea resulta más difícil de lo previsto, se reasigna y se anota el motivo.

### Tests y auditorías: al final de cada etapa

Para ahorrar tiempo y tokens, **los tests y las auditorías se hacen al cierre de cada fase**, no después de cada tarea.

- Durante la fase solo se verifica lo mínimo para seguir: que compile y que la página cargue.
- Al cerrar la fase, en este orden:
  1. Correr la suite de tests completa y agregar los que falten para lo hecho en la fase.
  2. Auditoría de código por un subagente que no escribió ese código: errores, deuda, desvíos del anteproyecto.
  3. Comprobar el criterio de cierre de la fase.
  4. Escribir el informe de la fase en `docs/informes/` y marcar la fase como cerrada acá.
- Si la auditoría encuentra problemas, se corrigen antes de pasar a la fase siguiente.
- El procedimiento completo está en la skill del proyecto `cierre-de-fase` (`.claude/skills/cierre-de-fase/SKILL.md`; hasta moverla ahí, la copia está en `skills/cierre-de-fase/SKILL.md`): usarla siempre para cerrar una fase.

### Herramientas

- **Plugin parallax-threejs:** depuración de three.js, Playwright y Chrome DevTools para abrir la simulación, medir fps y sacar capturas; regresión visual entre fases.
- **Plugin code-review:** auditoría de código al cierre de fase.
- **Skill frontend-design:** para la HMI y la pantalla de configuración. La interfaz no debe verse genérica ni "hecha con IA".
- **Skill dataviz:** para el histograma de pesos, los contadores y cualquier gráfico de la HMI.

### Alcance

- Una fase por vez. No adelantar trabajo de fases siguientes.
- Lo que no entra en la línea mínima (ver la tabla del anteproyecto) no se hace hasta que la v0.1 esté cerrada.
- Ante una decisión de diseño no prevista en el anteproyecto: proponer y preguntar antes de implementar.

### Informes

Nombre: `AAAA-MM-DD-rNN-tema.md`. Secciones: pregunta, contexto, qué se probó (con versiones exactas), resultados, recomendación, fuentes y qué queda abierto.

## Restricciones del proyecto

- Todo corre en el navegador del visitante. El servidor (arya) no tiene GPU y solo sirve archivos estáticos con Caddy.
- Gasto cero: solo herramientas y datos gratuitos.
- Cajas lisas, sin marcas. Formatos definidos solo por medidas y peso. Sin marcas reales de medicamentos ni de robots.
- Robots propios y genéricos, armados con primitivas, con IK analítica.
- El delta toma siempre desde arriba.

## Stack

- TypeScript + Vite. HTML y CSS propios para la HMI, sin framework de UI pesado.
- Física: `@mujoco/mujoco` (bindings JS oficiales, todavía en desarrollo). **Fijar la versión exacta** en `package.json`. Respaldo si falla: three.js + Rapier.
- Render: three.js.
- Visión (más adelante): Python offline para dataset y entrenamiento, ONNX Runtime Web en un Web Worker.

## Estructura del repo

```
linea-empaque/
├── CLAUDE.md
├── docs/            # anteproyecto, consignas de fase, informes, tabla de E/S
├── modelos/         # MJCF: escena, cintas, robots, cajas
├── web/
│   ├── src/sim/         # carga de MuJoCo, paso fijo, ventosas
│   ├── src/cinematica/  # IK/FK por robot, trayectorias + tests
│   ├── src/plc/         # máquinas de estado, E/S, receta
│   ├── src/vision/      # worker ONNX y visión simulada
│   ├── src/render/      # three.js, cámaras
│   └── src/hmi/         # configuración, panel, contadores
├── vision/          # Python: dataset sintético, entrenamiento, export ONNX
└── scripts/         # build y despliegue en arya
```

## Convenciones

- Español rioplatense en docs, comentarios, nombres de archivos e identificadores del dominio.
- Commits chicos, con mensaje en español.
- Unidades del SI en todo el código (m, kg, s, rad). Las medidas en mm solo en la configuración que ve el usuario.

## Estado de fases

- [ ] F0 · Prueba de viabilidad
- [ ] F1 · Cintas, cajas y balanza
- [ ] F2 · Delta
- [ ] F3 · PLC virtual y HMI básica
- [ ] F4 · SCARA y caja de envío
- [ ] F5 · Paletizador, optimizador y volteador
- [ ] F6 · Visión real y modo pack
- [ ] F7 · Publicación
