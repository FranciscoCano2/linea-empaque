# linea-empaque

Simulación de una línea de fin de empaque farmacéutico: pesaje e inspección de cajas, modo opcional de packs termocontraídos, robot delta que arma kits, SCARA que encajona y paletizador. La línea se simula y se optimiza **fuera de línea** (Python + MuJoCo) sobre universos fijos, y el navegador **solo reproduce** el mejor resultado. Es la demo estrella del portfolio y se publica como sitio estático en arya, en `/linea`.

- Anteproyecto completo: `docs/anteproyecto.md` (copia del doc vivo: https://claude.ai/artifact/JR6BLfpYjZKfipaCBUjEDE). Si hay diferencias, manda el doc vivo.
- Repo: https://github.com/FranciscoCano2/packaging-line (público). Hasta el 1/1/2027 se llamó `linea-empaque`, como la carpeta local.
- Fase actual: **F8 · Visión real**, con YOLO-OBB: `docs/fase-8.md`. F7 cerrada: `docs/informes/2026-12-28-r08-fase-7-optimizacion-catalogo-publicacion.md`. F6 cerrada: `docs/informes/2026-12-24-r07-fase-6-modo-pack.md`. F5 cerrada: `docs/informes/2026-12-23-r06-fase-5-paletizador-acomodo.md`. F4 cerrada: `docs/informes/2026-12-23-r05-fase-4-scara-caja-envio.md`. F3 cerrada: `docs/informes/2026-12-22-r04-fase-3-plc-hmi.md`. F2 cerrada: `docs/informes/2026-12-22-r03-fase-2-delta.md`. F1 cerrada: `docs/informes/2026-12-21-r02-fase-1-cintas-balanza.md`. F0 cerrada: `docs/informes/2026-12-12-r01-fase-0-viabilidad-precalculo.md`.
- **Cambio de plan del autor (22/12/2026):** primero la línea completa en versión simple, de punta a punta, y después mejorar cada parte. Lo adelantado de F4 y F5 está en `docs/linea-completa.md`.
- La **línea mínima (v0.1)** descripta en el anteproyecto quedó cerrada en F6 (24/12/2026). F7 y F8 la mejoran.

## Reglas de trabajo

### Planificación y asignación de agentes

Por defecto las tareas se hacen en la sesión principal: un subagente arranca sin contexto y lo tiene
que reconstruir, así que delegar algo de pocas llamadas a herramientas cuesta más de lo que ahorra.
Delegar solo trabajo grande, independiente y paralelizable (por ejemplo, varias búsquedas amplias a la
vez), con un encargo autocontenido: archivos exactos y qué tiene que devolver. La auditoría de cierre
de fase es la excepción: la hace siempre un subagente que no escribió el código.

Cuando una tarea se delega, usar el modelo más chico que alcance:

| Tipo de tarea | Agente |
| --- | --- |
| Buscar en el código, leer docs, cambios mecánicos (renombrar, mover, formatear, HUD simple) | Haiku / Explore |
| Implementación normal: componentes, escenas, lógica de estaciones, tests | Sonnet |
| Arquitectura, cinemática no trivial, optimización, depuración difícil, decisiones con varias alternativas | Opus |

Las tareas delegadas se escriben con su agente: `- [ ] Tarea (agente: sonnet)`. Si una resulta más difícil de lo previsto, se reasigna y se anota el motivo.

### Tests y auditorías: al final de cada etapa

Para ahorrar tiempo y tokens, **los tests y las auditorías se hacen al cierre de cada fase**, no después de cada tarea.

- Durante la fase solo se verifica lo mínimo para seguir: que el precálculo corra, que el reproductor compile y que la página cargue.
- Al cerrar la fase, en este orden:
  1. Correr la suite de tests completa (`pytest` en `sim/`, `npm test` en `web/`) y agregar los que falten para lo hecho en la fase.
  2. Auditoría de código por un subagente que no escribió ese código: errores, deuda, desvíos del anteproyecto.
  3. Comprobar el criterio de cierre de la fase.
  4. Escribir el informe de la fase en `docs/informes/` y marcar la fase como cerrada acá.
- Si la auditoría encuentra problemas, se corrigen antes de pasar a la fase siguiente.
- El procedimiento completo está en la skill del proyecto `cierre-de-fase` (`.claude/skills/cierre-de-fase/SKILL.md`): usarla siempre para cerrar una fase.

### Herramientas

- **Plugin parallax-threejs:** depuración de three.js, Playwright y Chrome DevTools para abrir el reproductor, medir fps y sacar capturas; regresión visual entre fases.
- **Plugin code-review:** auditoría de código al cierre de fase.
- **Skill frontend-design:** para la HMI y el selector de universos. Instalada por el autor el 22/12/2026.
  No usar fondo crema o blanco roto, palabras en cursiva como acento en los títulos, rótulos de sección
  numerados "01/02/03", rótulos en tipografía monoespaciada ni botones en forma de píldora.
- **Skill dataviz:** para el histograma de pesos, los contadores y cualquier gráfico de la HMI.

### Alcance

- Una fase por vez. No adelantar trabajo de fases siguientes.
- Lo que no entra en la línea mínima (ver la tabla del anteproyecto) no se hace hasta que la v0.1 esté cerrada.
- Ante una decisión de diseño no prevista en el anteproyecto: proponer y preguntar antes de implementar.

### Informes

Nombre: `AAAA-MM-DD-rNN-tema.md`, con `rNN` correlativo dentro de `docs/informes/`. Los informes de cierre de fase usan `tema = fase-N-<asunto>` (por ejemplo, `2026-12-15-r01-fase-0-viabilidad-precalculo.md`). Secciones: pregunta, contexto, qué se probó (con versiones exactas), resultados, recomendación, fuentes y qué queda abierto.

## Restricciones del proyecto

- **El navegador solo reproduce.** Simulación, PLC, optimización y visión corren fuera de línea, en la PC del autor. El navegador lee guiones precalculados, interpola, aplica la FK de los robots y dibuja; no simula física ni infiere.
- El servidor (arya) no tiene GPU y solo sirve archivos estáticos con Caddy: el build del reproductor y los guiones.
- **Universos reproducibles:** cada universo es una configuración fija más semillas. El mismo universo da siempre el mismo guion. Toda comparación entre candidatos usa las mismas secuencias de cajas.
- Gasto cero: solo herramientas y datos gratuitos.
- Licencia AGPL-3.0 para todo el repo (por YOLO). La página pública enlaza al código.
- Cajas lisas, sin marcas. Formatos definidos solo por medidas y peso. Sin marcas reales de medicamentos ni de robots.
- Robots propios y genéricos, armados con primitivas, con IK analítica. En la v0.1 son cinemáticos.
- El delta toma siempre desde arriba.

## Stack

- **Fuera de línea (`sim/`):** Python con `mujoco` (bindings oficiales de Python). **Fijar la versión exacta** en las dependencias. PLC virtual en Python. Optimizador: búsqueda exhaustiva para el acomodo y Optuna para los parámetros de la línea. Tests con pytest. Respaldo si MuJoCo complica algún tramo: simulación cinemática pura.
- **Navegador (`web/`):** TypeScript + Vite + three.js. HTML y CSS propios para la HMI, sin framework de UI pesado.
- **Guion:** formato por eventos (ángulos articulares, tramos de cinta, poses muestreadas en tramos libres, eventos del PLC). Formato concreto: se decide en F0.
- **Visión (después de v0.1):** Python para dataset y entrenamiento, ONNX Runtime para inferir fuera de línea; las detecciones se graban en el guion.

## Estructura del repo

```
linea-empaque/
├── CLAUDE.md
├── docs/                # anteproyecto, consignas de fase, informes, tabla de E/S
├── modelos/             # MJCF: escena, cintas, robots, cajas
├── universos/           # definición de cada universo: configuración + semillas
├── sim/                 # Python, fuera de línea
│   ├── linea/
│   │   ├── escena/      # carga de MuJoCo, paso fijo, cintas, ventosas
│   │   ├── cinematica/  # IK/FK por robot, trayectorias
│   │   ├── plc/         # máquinas de estado, E/S, receta
│   │   ├── optimizador/ # acomodo, búsqueda de parámetros, métricas
│   │   └── guion/       # exportador del guion
│   └── tests/
├── web/                 # navegador: solo reproduce
│   ├── src/reproductor/ # lectura del guion, interpolación, FK de los robots
│   ├── src/render/      # three.js, cámaras
│   └── src/hmi/         # selector de universo, panel, contadores, histograma
├── vision/              # Python: dataset sintético, entrenamiento, inferencia
├── salidas/             # guiones generados (fuera de git)
└── scripts/             # precálculo, build y despliegue en arya
```

## Convenciones

- Español rioplatense en docs, comentarios, nombres de archivos e identificadores del dominio.
- Commits chicos, con mensaje en español.
- **La página abre en inglés** y se puede cambiar a español (`?lang=es`). Todo texto visible va en los dos idiomas: los de la página con `tr(inglés, español)` (`web/src/idioma.ts`), los que escribe el PLC en `web/src/hmi/del-guion.ts` y los de cada universo en `en` de `universos/catalogo.json`.
- `README.md` está en inglés y `README.es.md` en español: se cambian juntos.
- Unidades del SI en todo el código (m, kg, s, rad). Las medidas en mm solo en la configuración que ve el usuario.

## Estado de fases

- [x] F0 · Viabilidad del precálculo
- [x] F1 · Cintas, cajas y balanza
- [x] F2 · Delta
- [x] F3 · PLC virtual y HMI en el reproductor
- [x] F4 · SCARA y caja de envío
- [x] F5 · Paletizador, optimizador de acomodo y volteador
- [x] F6 · Modo pack simple (cierre de la v0.1)
- [x] F7 · Optimización, catálogo y publicación
- [ ] F8 · Visión real
