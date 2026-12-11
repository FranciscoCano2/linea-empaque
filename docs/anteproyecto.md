# Anteproyecto: línea de empaque de medicamentos con delta, visión y paletizado

Dec 11, 2026 · @Francisco

## Resumen y objetivo

Se simula una celda completa de fin de línea farmacéutica: cada caja se pesa y se inspecciona con visión artificial, opcionalmente se agrupa en packs termocontraídos, un robot delta arma kits, un robot los encajona y otro robot paletiza las cajas llenas. Todo corre en el navegador, como demo en vivo del portfolio en arya.

- **Para qué:** proyecto estrella del portfolio. Junta robótica, visión con IA, control industrial y software web, que son los cuatro perfiles que buscás.
- **Qué ve el visitante:** la línea en 3D, la imagen de la cámara con las detecciones, el estado de cada estación y contadores de producción. Al entrar elige el modo (cajas sueltas o packs) y los formatos; después puede cambiar la velocidad o meter cajas dañadas o fuera de peso.
- **Restricción:** sin GPU en el servidor y gasto cero. El cálculo pesado corre en el navegador del visitante.
- **Cajas:** lisas y sin marca, definidas solo por medidas y peso. Nada de marcas reales de medicamentos ni de robots.

## Secuencia del proceso

El modo se elige al abrir la simulación. En modo suelto, cada caja se pesa, se inspecciona y va al delta. En modo pack, además se agrupan 6 cajas iguales, se termocontraen y una segunda cámara revisa el pack. Si el optimizador decide que la caja o el pack van parados, un volteador los pone de canto antes del delta.

&#91;embedded content: entrada e inspección · dos modos, balanza y volteo\]

Desde el delta, los dos modos siguen igual: la línea acumula en tres niveles (kit, caja de envío, palet) y cada cinta indexada avanza solo cuando su conjunto está completo. En modo pack, la unidad que se mueve es el pack.

&#91;embedded content: secuencia de la línea · 3 robots, 3 cintas, 4 decisiones\]

Las cajas fuera de tolerancia de peso o dañadas, y los packs incompletos o con el film roto, van a rechazo. Mientras un conjunto no se completa, el robot de esa etapa queda esperando la pieza que falta.

## Equipos: cintas y robots

La celda usa tres tipos de robot (delta, SCARA y articulado de paletizado), cada uno en la tarea para la que se usa en la industria. Son modelos propios y genéricos, armados con primitivas, con cinemática inversa analítica. Las estaciones marcadas «modo pack» solo trabajan en ese modo.

| Equipo | Función | Modelo y cinemática | Disparo |
| --- | --- | --- | --- |
| C1 · Entrada | Trae cajas sueltas apoyadas en su cara más estable | Velocidad continua con encoder | Siempre en marcha |
| Balanza dinámica | Pesa cada caja suelta en movimiento | Tramo de cinta sobre celda de carga | Paso de cada caja |
| Cámara 1 | Da formato, pose, cara de apoyo y daños | RGB-D cenital | Paso de cada caja |
| Empujador de rechazo | Saca la caja fuera de peso o dañada | Pistón lateral a tolva | Balanza o cámara 1 la rechazan |
| Agrupadora (modo pack) | Junta 6 cajas iguales en la disposición elegida (2 × 3, 1 × 6, 3 × 2…) | Acumulación con topes, por formato | Llega una caja aceptada |
| Túnel termocontraíble (modo pack) | Envuelve el grupo en film | Al salir, el grupo pasa a ser un solo cuerpo rígido | Grupo de 6 completo |
| Cámara 2 (modo pack) | Verifica pack completo, film sano y pose | RGB cenital, con su propio empujador de rechazo | Paso de cada pack |
| Volteador | Pone de canto la caja o el pack | Paleta que gira 90° contra un tope, con canal guía | El optimizador eligió orientación vertical |
| R1 · Delta | Toma cada unidad y la deja en su lugar del kit | 3 GDL + giro, ventosa según el modo; cadenas cerradas | Detección dentro de su zona de trabajo |
| C2 · Cinta de kits | Lleva bandejas, una por kit | Indexada | Kit completo |
| R2 · SCARA encajonador | Baja el kit entero dentro de la caja de envío | 4 GDL, ventosa múltiple | Bandeja en posición |
| C3 · Cinta de cajas | Trae una caja vacía y saca la llena | Indexada, con alimentador de cajas | Caja completa |
| R3 · Paletizador | Apila las cajas en el palet | 4 GDL con paralelogramo | Caja al final de C3 |
| Estación de palet | Recibe el palet y lo cambia | Palet de 1200 × 1000 mm | Palet completo |

**Formatos de caja (lisas, sin marca)**

| Formato | Medidas (mm) | Peso nominal (g) | Tolerancia inicial |
| --- | --- | --- | --- |
| F1 · chica | 60 × 20 × 100 | 25 | ±3σ, σ = 1 g |
| F2 · mediana | 80 × 30 × 120 | 45 | ±3σ, σ = 1,5 g |
| F3 · grande | 100 × 40 × 140 | 80 | ±3σ, σ = 2 g |

Son valores de partida, editables al entrar. Un kit lleva una unidad de cada formato: una caja suelta o un pack, según el modo. Cuántos kits entran en la caja de envío y cuántas capas lleva el palet lo calcula el optimizador de acomodo (ver Control).

## Inspección: visión artificial y pesaje

Cada caja suelta se pesa y se inspecciona al entrar, en los dos modos, y solo sigue si pasa las dos pruebas. En modo pack, una segunda cámara revisa el pack ya termocontraído; el pack no se pesa.

**Balanza dinámica (cajas sueltas)**

- Tramo de C1 sobre una celda de carga simulada, que pesa cada caja en movimiento.
- Acepta si el peso está dentro del nominal del formato ± la tolerancia (por defecto ±3σ, configurable al entrar).
- El generador mete cajas con faltantes (sin blíster o sin prospecto) y con sobrepeso, a una tasa configurable.
- La HMI muestra el histograma de pesos con los límites y el conteo de rechazos por peso.

**Cámara 1 (cajas sueltas, en los dos modos)**

- RGB-D cenital simulada. Como las cajas son lisas, el formato se distingue por las medidas: largo y ancho desde la imagen, altura desde la profundidad.
- Da formato, posición, giro y cara de apoyo, y marca cajas aplastadas o abiertas.

**Cámara 2 (packs, solo en modo pack)**

- Verifica que el pack tenga 6 cajas, que el film esté sano y que la forma sea la esperada, y da la pose para el delta.

**Modelo y entrenamiento**

- Detector chico con cajas orientadas (tipo YOLO-OBB nano) para pose y daños. Las clases son estados (sana, dañada, pack OK, pack defectuoso), no productos.
- Dataset sintético con aleatorización de dominio: luz, cinta, ruido, desenfoque, giro y superposición parcial. Las etiquetas salen del simulador.
- Entrenamiento en una GPU gratuita (Colab o Kaggle) o en CPU con pocas épocas, y export a ONNX.

**Inferencia en el navegador**

- ONNX Runtime Web, con WebGPU si está disponible y WASM si no.
- Corre en un Web Worker, cada N cuadros, para no trabar la simulación.
- **Modo de respaldo:** visión simulada con la pose real más ruido, para desarrollar la línea antes de tener el modelo y para equipos lentos.

**Extra de trazabilidad (fase opcional):** cada caja lleva impreso un DataMatrix con formato, lote, vencimiento y serie. La cámara lo lee y la HMI arma el registro de qué series fueron a qué pack, caja de envío y palet.

## Control, PLC virtual y HMI

La lógica de la celda es un PLC virtual: cada estación es una máquina de estados con señales tipo E/S, y un ciclo de scan fijo las evalúa. Así el código se lee como un programa de planta y no como un juego.

**Configuración al entrar a la simulación**

- **Modo:** cajas sueltas o packs termocontraídos de 6.
- **Formatos:** medidas, peso nominal y σ de cada formato; composición del kit.
- **Optimizador de acomodo:** prueba las orientaciones posibles de la caja o el pack (acostada, de canto, parada) y elige la que mete más unidades en la caja de envío y arma capas estables en el palet. Si elige vertical, activa el volteador; si no, lo saltea.
- **Tolerancia de peso:** cuántas σ se aceptan.

**Funcionamiento**

- **Estaciones:** entrada (balanza, cámara 1, rechazo), agrupadora y túnel (modo pack), volteador, R1 (picking), C2 (indexado de kits), R2 (encajonado), C3 (indexado de cajas), R3 (paletizado), palet (cambio). Cada una con sus estados: espera, trabajando, bloqueada aguas abajo, falla.
- **Señales:** celda de carga de la balanza, sensores de presencia por haz, fin de carrera de indexado, vacío en ventosa, encoder de C1. Se documentan en una tabla de E/S como en un proyecto real.
- **Modos:** automático, paso a paso y parada de emergencia, con reinicio de celda.
- **Planificador del delta:** elige qué caja tomar según qué formato falta en el kit actual y cuánto tiempo le queda en la zona de trabajo.

**HMI (en la misma página)**

- Vista 3D de la línea con cámara libre y vistas fijas por estación.
- Imágenes de las cámaras con las detecciones dibujadas encima e histograma de pesos de la balanza.
- Semáforo por estación, contadores (cajas, kits, cajas de envío, palets, rechazos) y ritmo por minuto.
- Controles: velocidad de C1, tasa de cajas dañadas y fuera de peso, inyectar fallas (ventosa sin vacío, cinta trabada) para ver la reacción del PLC.

**Fase opcional de integración industrial:** mover la lógica a OpenPLC con un programa IEC 61131-3 en arya y conectar la simulación por Modbus TCP a través de un puente WebSocket. Muestra que sabés trabajar con PLC reales; queda para después de que la demo funcione sola.

## Simulador y stack

Propuesta: **MuJoCo compilado a WebAssembly, con three.js para el render**. Es un motor de física robótica serio que corre en el navegador. Sus bindings para JavaScript son oficiales, los mantiene Google DeepMind y se instalan desde npm como `@mujoco/mujoco`, aunque todavía figuran como trabajo en curso ([README](https://cdn.jsdelivr.net/npm/@mujoco/mujoco@3.9.0/README.md)). Además, el mismo modelo MJCF se usa desde Python para generar el dataset de visión.

| Opción | Corre en el navegador | Realismo robótico | Peso de la demo | Contras | Veredicto |
| --- | --- | --- | --- | --- | --- |
| MuJoCo WASM + three.js | Sí | Alto: contactos, ventosa, cadenas cerradas del delta | Medio | API JS nueva y poco documentada | **Elegida** |
| three.js + [Rapier](https://github.com/dimforge/rapier.js) | Sí | Medio: robots solo cinemáticos, física solo en las cajas | Bajo | Se ve más juego que planta | Respaldo si MuJoCo WASM falla |
| Unity 6 con export WebGL | Sí | Medio (PhysX) | Alto, anda mal en celular | Menos creíble como robótica | Descartada (ya tenés S.E.E.VR en Unity) |
| ROS 2 + Gazebo + MoveIt | No, solo video | Alto, estándar de la industria | No aplica | Pesado, sin demo en vivo | Fase futura: versión ROS 2 del mismo proyecto |
| Isaac Sim | No | Muy alto | No aplica | Requiere GPU RTX | Descartada |

**Stack**

- **Simulación y frontend:** TypeScript + Vite, `@mujoco/mujoco`, three.js. Sin framework de UI pesado: HMI con HTML y CSS propios, como el resto del portfolio.
- **Visión:** Python con los bindings de MuJoCo para el dataset, Ultralytics para entrenar (licencia AGPL, compatible con un repo público) y ONNX Runtime Web para inferir.
- **Cinemática:** IK analítica propia para delta, SCARA y paletizador, con trayectorias trapezoidales o de 5.º orden. Tests unitarios de FK/IK en ida y vuelta.
- **Publicación:** sitio estático servido por Caddy en arya, en `/linea`. No hace falta backend.

## Arquitectura de software y estructura del repo

La demo es un sitio estático: simulación, control, render e inferencia corren en el navegador, y arya solo sirve los archivos con Caddy. Python queda fuera de línea, para generar el dataset y entrenar.

&#91;embedded content: arquitectura · navegador, pipeline offline y arya\]

El PLC virtual lee los sensores de la simulación y las detecciones de visión, y manda órdenes a la cinemática, que mueve los ejes en MuJoCo. La HMI lee y escribe sobre el PLC, nunca directo sobre la simulación.

**Repo propuesto:** `linea-empaque` (público)

```
linea-empaque/
├── CLAUDE.md            # contexto y reglas para Claude Code
├── docs/                # este anteproyecto, tabla de E/S, decisiones
├── modelos/             # MJCF: escena, cintas, delta, scara, paletizador, cajas
├── web/
│   ├── src/sim/         # carga de MuJoCo, paso fijo, ventosas
│   ├── src/cinematica/  # IK/FK por robot, trayectorias + tests
│   ├── src/plc/         # máquinas de estado, E/S, receta
│   ├── src/vision/      # worker ONNX y visión simulada
│   ├── src/render/      # three.js, cámaras
│   └── src/hmi/         # panel, contadores, controles
├── vision/              # Python: dataset sintético, entrenamiento, export ONNX
└── scripts/             # build y despliegue en arya
```

En `arya-web` solo se agrega la ruta `/linea` al Caddyfile y una tarjeta en el portfolio.

## Línea mínima (versión 0.1)

Antes del sistema completo se arma una línea mínima que ya tiene todas las piezas, cada una en su versión más simple. Sirve para validar el simulador, la lógica del PLC y los dos modos de punta a punta; después cada pieza se mejora por separado.

| Pieza | En la línea mínima | Queda para después |
| --- | --- | --- |
| Escena | C1, C2 y C3 cortas, una sola celda, sin decorado | Nave, iluminación, vistas por estación |
| Formatos | 3 formatos configurables; se prueba con 2 | — |
| Balanza | Peso con distribución normal por formato, faltantes y sobrepesos inyectados, tolerancia en σ, empujador a rechazo, histograma simple | Curva de pesaje dinámico y deriva de la celda |
| Visión | Simulada: pose y estado salen del simulador con ruido; la imagen de cámara se muestra con las cajas dibujadas | Modelo entrenado y ONNX en el navegador |
| Modo pack | Agrupadora con disposición configurable (2 × 3, 1 × 6, 3 × 2…), entrada por lotes o por 3 carriles, túnel como espera que convierte las 6 cajas en un cuerpo, cámara 2 simulada | Film visible y deformación |
| Optimizador y volteador | Prueba las orientaciones con acomodo en grilla y elige la que más entra; volteador de 90° contra tope | Acomodos mixtos y estabilidad de capas |
| Robots | Delta, SCARA y paletizador cinemáticos con IK analítica; la ventosa "pega" la unidad al tocarla; el delta siempre toma desde arriba | Dinámica, límites de velocidad reales, colisiones finas |
| Paletizado | Columnas sin trabar | Capas cruzadas |
| PLC y HMI | Máquinas de estado, pantalla de configuración al entrar, contadores, estados por estación, histograma de pesos | Fallas inyectables, paso a paso, métricas de ritmo |

**Cierre de la línea mínima:** en los dos modos completa un palet sin trabarse, rechaza todas las cajas fuera de peso que se inyectan y respeta la orientación que elige el optimizador. Corre en Chrome de escritorio.

## Fases de implementación para Claude Code

Cada fase deja algo que funciona y se puede mostrar. Conviene pasarle a Claude Code una fase por vez, con este documento como contexto y el criterio de cierre como prueba.

1. **F0 · Prueba de viabilidad (1 sesión).** Vite + TS + `@mujoco/mujoco` + three.js: cargar una escena MJCF con una cinta y una caja, y renderizarla a 60 fps.
   - Cierre: corre en Chrome de escritorio y en un celular de gama media. Si no, se pasa a Rapier antes de seguir.
2. **F1 · Cintas y cajas.** C1, C2 y C3 con movimiento continuo e indexado, generador de cajas por formato, balanza dinámica, sensores de presencia y empujador de rechazo.
   - Cierre: las cajas viajan, se pesan, se acumulan y se cuentan sin atravesarse, y las que están fuera de peso salen a rechazo.
3. **F2 · Delta.** Modelo MJCF de cadena cerrada, IK y FK analíticas con tests, trayectorias, ventosa y seguimiento de la cinta con visión simulada.
   - Cierre: arma kits de 3 sin perder cajas a la velocidad de C1 por defecto.
4. **F3 · PLC virtual y HMI básica.** Máquinas de estado por estación, tabla de E/S, modos y parada de emergencia, contadores y semáforos.
   - Cierre: C2 indexa solo con el kit completo y la HMI refleja cada estado.
5. **F4 · SCARA y caja de envío.** R2 con IK, ventosa múltiple, C3 indexada y alimentador de cajas.
   - Cierre: llena cajas según la receta y C3 saca la llena y trae una vacía.
6. **F5 · Paletizador.** R3 con paralelogramo, patrón de capas cruzadas y cambio de palet. Optimizador de acomodo y volteador.
   - Cierre: completa un palet sin colisiones y lo cambia, con la unidad acostada y de canto.
7. **F6 · Visión real y modo pack.** Agrupadora, túnel termocontraíble y cámara 2; generador de dataset en Python, entrenamiento, export a ONNX, inferencia en un Web Worker y vista de cámara en la HMI.
   - Cierre: la visión real reemplaza a la simulada, el modo pack arma y verifica packs, y el rechazo funciona con cajas y packs dañados.
8. **F7 · Publicación.** Build estático en arya en `/linea`, enlace desde el portfolio, README con GIF y video corto.
   - Cierre: anda desde la URL pública y la página de "demo fuera de línea" cubre las fallas.
9. **Opcionales.** DataMatrix con trazabilidad, verificación con cámara 2, OpenPLC por Modbus y versión en ROS 2.

## Riesgos y decisiones abiertas

**Riesgos**

| Riesgo | Mitigación |
| --- | --- |
| Los bindings JS de MuJoCo están en desarrollo y cambian de API | Fijar versión exacta; F0 lo valida antes de invertir más; respaldo en Rapier |
| Simulación + render + inferencia no entran juntos en un celular | Inferencia en Web Worker cada N cuadros, calidad gráfica reducida, modo de visión simulada |
| El agarre con ventosa es inestable en la física | Unir la caja a la ventosa con una restricción que se activa al tocar, en lugar de simular el vacío |
| El modelo entrenado solo con sintéticos falla con cajas superpuestas | Aleatorización fuerte y limitar la superposición en el generador de cajas |
| El alcance crece y el proyecto no se termina | Publicar después de F3 con visión simulada; el resto suma por versiones |

**Decisiones a confirmar**

- [ ] ¿MuJoCo WASM como simulador, con Rapier de respaldo?
- [ ] ¿SCARA para el encajonado o un brazo articulado de 6 ejes?
- [ ] ¿Formatos de partida F1 a F3 y kit de una unidad de cada formato?
- [ ] ¿Repo público desde el inicio (necesario si se usa Ultralytics por la AGPL)?
- [ ] ¿Ruta `/linea` en arya, o un nombre de proyecto propio?

**Resuelto**

- Entrada en modo pack: configurable, por lotes de un formato o con desvío a 3 carriles.
- Disposición del pack: configurable (2 × 3, 1 × 6, 3 × 2, 6 × 1, etc.).
- El delta toma siempre desde arriba, también la unidad parada.
