# Anteproyecto: línea de empaque de medicamentos con delta, visión y paletizado

Dec 11, 2026 · @Francisco

## Resumen y objetivo

Se simula una celda completa de fin de línea farmacéutica: cada caja se pesa y se inspecciona con visión artificial, opcionalmente se agrupa en packs termocontraídos, un robot delta arma kits, un robot los encajona y otro robot paletiza las cajas llenas. La línea se simula y se optimiza fuera de línea, y el navegador del visitante reproduce el mejor resultado como demo del portfolio en arya.

- **Para qué:** proyecto estrella del portfolio. Junta robótica, visión con IA, control industrial y software web, que son los cuatro perfiles que buscás.
- **Qué ve el visitante:** la línea en 3D, la imagen de la cámara con las detecciones, el estado de cada estación y contadores de producción. Elige un universo del catálogo (modo, formatos, una falla) y lo recorre con una línea de tiempo: reproducir, pausar, cambiar la velocidad de reproducción y saltar.
- **Restricción:** sin GPU en el servidor y gasto cero. El cálculo pesado corre fuera de línea; el navegador solo reproduce y dibuja.
- **Cajas:** lisas y sin marca, definidas solo por medidas y peso. Nada de marcas reales de medicamentos ni de robots.

## Secuencia del proceso

El modo es parte de cada universo. En modo suelto, cada caja se pesa, se inspecciona y va al delta. En modo pack, además se agrupan 6 cajas iguales, se termocontraen y una segunda cámara revisa el pack. Si el optimizador decide que la caja o el pack van parados, un volteador los pone de canto antes del delta.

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

Son valores de partida, editables en la definición de cada universo. Un kit lleva una unidad de cada formato: una caja suelta o un pack, según el modo. Cuántos kits entran en la caja de envío y cuántas capas lleva el palet lo calcula el optimizador de acomodo (ver Control).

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

**Inferencia (fuera de línea)**

- ONNX Runtime en Python, en CPU, sobre las imágenes que se renderizan fuera de línea.
- Las detecciones se graban en el guion; el navegador dibuja la vista de cámara con three.js y las superpone.
- **Modo de respaldo:** visión simulada con la pose real más ruido, para desarrollar la línea antes de tener el modelo.

**Extra de trazabilidad (fase opcional):** cada caja lleva impreso un DataMatrix con formato, lote, vencimiento y serie. La cámara lo lee y la HMI arma el registro de qué series fueron a qué pack, caja de envío y palet.

## Control, PLC virtual y HMI

La lógica de la celda es un PLC virtual: cada estación es una máquina de estados con señales tipo E/S, y un ciclo de scan fijo las evalúa. Así el código se lee como un programa de planta y no como un juego.

**Configuración de cada universo**

- **Modo:** cajas sueltas o packs termocontraídos de 6.
- **Formatos:** medidas, peso nominal y σ de cada formato; composición del kit.
- **Optimizador de acomodo:** prueba las orientaciones posibles de la caja o el pack (acostada, de canto, parada) y elige la que mete más unidades en la caja de envío y arma capas estables en el palet. Si elige vertical, activa el volteador; si no, lo saltea.
- **Tolerancia de peso:** cuántas σ se aceptan.
- **Semillas:** las que generan siempre la misma secuencia de cajas, con sus faltantes, sobrepesos y daños.
- **Falla inyectada (opcional):** ventosa sin vacío o cinta trabada en un instante fijo.

**Funcionamiento**

- **Estaciones:** entrada (balanza, cámara 1, rechazo), agrupadora y túnel (modo pack), volteador, R1 (picking), C2 (indexado de kits), R2 (encajonado), C3 (indexado de cajas), R3 (paletizado), palet (cambio). Cada una con sus estados: espera, trabajando, bloqueada aguas abajo, falla.
- **Señales:** celda de carga de la balanza, sensores de presencia por haz, fin de carrera de indexado, vacío en ventosa, encoder de C1. Se documentan en una tabla de E/S como en un proyecto real.
- **Modos:** automático, paso a paso y parada de emergencia, con reinicio de celda.
- **Planificador del delta:** elige qué caja tomar según qué formato falta en el kit actual y cuánto tiempo le queda en la zona de trabajo.

**HMI (en el reproductor)**

- Vista 3D de la línea con cámara libre y vistas fijas por estación.
- Imágenes de las cámaras con las detecciones dibujadas encima e histograma de pesos de la balanza.
- Semáforo por estación, contadores (cajas, kits, cajas de envío, palets, rechazos) y ritmo por minuto.
- Controles: selector de universo, reproducir, pausar, velocidad de reproducción y saltos en la línea de tiempo. Las fallas (ventosa sin vacío, cinta trabada) son universos propios, para ver la reacción del PLC.

**Fase opcional de integración industrial:** mover la lógica a OpenPLC con un programa IEC 61131-3 en arya y conectar el simulador fuera de línea por Modbus TCP. Muestra que sabés trabajar con PLC reales; queda para después de que la demo funcione sola.

## Simulador y stack

**Decisión (11/12/2026): la línea se simula y se optimiza fuera de línea con MuJoCo en Python, y el navegador solo reproduce el resultado con three.js.** Los bindings de Python de MuJoCo son los maduros y los mantiene Google DeepMind; el mismo modelo MJCF sirve para el dataset de visión. Sacar la física del navegador elimina los dos riesgos principales del planteo anterior: los bindings JS (`@mujoco/mujoco`, que pasó de la serie 3.x a la 4.x durante 2026) y el rendimiento en celular.

| Opción | Dónde corre la física | Realismo robótico | Carga en el navegador | Contras | Veredicto |
| --- | --- | --- | --- | --- | --- |
| MuJoCo (Python) fuera de línea + reproductor three.js | En la PC del autor | Alto: contactos, ventosa, cadenas cerradas del delta | Muy baja: interpolar y dibujar | El visitante elige entre universos precalculados, no configura libre | **Elegida** |
| Simulación cinemática pura fuera de línea | En la PC del autor | Bajo: rechazo y volteo sin contactos | Muy baja | Menos creíble como planta | Respaldo si MuJoCo complica algún tramo |
| MuJoCo WASM + three.js | Navegador | Alto | Media | API JS nueva; rendimiento en celular | Descartada en el reajuste |
| three.js + [Rapier](https://github.com/dimforge/rapier.js) | Navegador | Medio: robots solo cinemáticos | Baja | Se ve más juego que planta | Descartada |
| Unity 6 con export WebGL | Navegador | Medio (PhysX) | Alta, anda mal en celular | Menos creíble como robótica | Descartada (ya tenés S.E.E.VR en Unity) |
| ROS 2 + Gazebo + MoveIt | No, solo video | Alto, estándar de la industria | No aplica | Pesado, sin demo en vivo | Fase futura: versión ROS 2 del mismo proyecto |
| Isaac Sim | No | Muy alto | No aplica | Requiere GPU RTX | Descartada |

**Stack**

- **Simulación, PLC y optimización (fuera de línea):** Python con `mujoco` en versión fija; PLC virtual como máquinas de estado en Python; optimizador con búsqueda exhaustiva para el acomodo y Optuna para los parámetros de la línea. Tests con pytest.
- **Reproductor y HMI (navegador):** TypeScript + Vite + three.js. Sin framework de UI pesado: HMI con HTML y CSS propios, como el resto del portfolio.
- **Visión:** Python con los bindings de MuJoCo para el dataset, Ultralytics para entrenar (licencia AGPL, compatible con un repo público) y ONNX Runtime para inferir fuera de línea.
- **Cinemática:** IK analítica propia para delta, SCARA y paletizador, en Python, con trayectorias trapezoidales o de 5.º orden y tests de FK/IK en ida y vuelta. El reproductor solo aplica la FK a los ángulos grabados.
- **Publicación:** sitio estático servido por Caddy en arya, en `/linea`, con los guiones como archivos estáticos. No hace falta backend.

## Precálculo: universos, optimización y guion

Cada resultado que ve el visitante sale de un universo: una configuración fija (modo, formatos, receta, tolerancia, tasa de defectos y, si la hay, una falla) más una semilla que genera siempre la misma secuencia de cajas. El precálculo corre en la PC del autor y los guiones resultantes se suben a arya.

- **Universos:** se definen en archivos de texto en `universos/`. El catálogo publicado tiene pocos y variados: cajas sueltas y pack, distintos formatos, alguna falla.
- **Números aleatorios comunes:** todos los candidatos se prueban con las mismas secuencias de cajas, así la diferencia sale de los parámetros y no de la suerte. Cada candidato se evalúa sobre unas 5 semillas para no ajustarse a una sola; la animación muestra una corrida representativa.
- **Métrica:** se maximizan los kits por minuto, con tres restricciones (ninguna caja perdida, ninguna traba, palet completo). Desempata el tiempo ocioso de los robots.
- **Qué se optimiza, de lo simple a lo complejo:**
    1. Acomodo en la caja de envío y en el palet, por búsqueda exhaustiva en grilla.
    2. Velocidad de C1 y tiempos de indexado.
    3. Política del planificador del delta (qué caja tomar).
    4. Tiempos de las trayectorias.

    Del 2 al 4, búsqueda aleatoria y después refinamiento con Optuna.
- **Guion:** lo que se graba del mejor resultado. Robots: ángulos articulares. Cajas en cinta: tramos (entra en t₀ y avanza a velocidad v hasta t₁). Tramos libres (rechazo, volteo): pose muestreada. PLC: estados, señales, contadores y pesos.
- **Tamaño:** grabar la pose de cada cuerpo a 30 Hz daría unos 75 MB cada 10 minutos; el guion por eventos apunta al orden de 1 MB. El formato (propio o animación glTF) se decide en F0.

## Arquitectura de software y estructura del repo

La demo es un sitio estático: el navegador solo reproduce guiones precalculados con three.js y dibuja la HMI. La simulación, el PLC, la optimización y la visión corren fuera de línea en Python, y arya solo sirve los archivos con Caddy.

&#91;embedded content: arquitectura · precálculo fuera de línea, arya y reproductor\]

Fuera de línea, el PLC virtual lee los sensores de la simulación y las detecciones de visión, y manda órdenes a la cinemática, que mueve los ejes en MuJoCo. Todo eso queda grabado en el guion; la HMI del navegador lo muestra sincronizado con la animación y no le escribe a nada.

**Repo:** `linea-empaque` en GitHub (privado por ahora; pasarlo a público queda por decidir)

```
linea-empaque/
├── CLAUDE.md            # contexto y reglas para Claude Code
├── docs/                # este anteproyecto, tabla de E/S, decisiones, informes
├── modelos/             # MJCF: escena, cintas, delta, scara, paletizador, cajas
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

En `arya-web` solo se agrega la ruta `/linea` al Caddyfile y una tarjeta en el portfolio.

## Línea mínima (versión 0.1)

Antes del sistema completo se arma una línea mínima que ya tiene todas las piezas, cada una en su versión más simple. Sirve para validar el simulador, la lógica del PLC y los dos modos de punta a punta; después cada pieza se mejora por separado.

| Pieza | En la línea mínima | Queda para después |
| --- | --- | --- |
| Escena | C1, C2 y C3 cortas, una sola celda, sin decorado | Nave, iluminación, vistas por estación |
| Formatos | 3 formatos configurables; se prueba con 2 | — |
| Balanza | Peso con distribución normal por formato, faltantes y sobrepesos inyectados, tolerancia en σ, empujador a rechazo, histograma simple | Curva de pesaje dinámico y deriva de la celda |
| Visión | Simulada: pose y estado salen del simulador con ruido; la vista de cámara se dibuja con las cajas | Modelo entrenado, con inferencia fuera de línea |
| Modo pack | Agrupadora con disposición configurable (2 × 3, 1 × 6, 3 × 2…), entrada por lotes o por 3 carriles, túnel como espera que convierte las 6 cajas en un cuerpo, cámara 2 simulada | Film visible y deformación |
| Optimizador y volteador | Prueba las orientaciones con acomodo en grilla y elige la que más entra; volteador de 90° contra tope | Acomodos mixtos y estabilidad de capas |
| Robots | Delta, SCARA y paletizador cinemáticos con IK analítica; la ventosa "pega" la unidad al tocarla; el delta siempre toma desde arriba | Dinámica, límites de velocidad reales, colisiones finas |
| Paletizado | Columnas sin trabar | Capas cruzadas |
| Precálculo | Universos con semilla fija, métrica por corrida, guion por eventos | Búsqueda de parámetros de la línea y catálogo final (F7) |
| PLC y HMI | Máquinas de estado fuera de línea; en el reproductor: selector de universo, línea de tiempo, contadores, estados por estación, histograma de pesos | Fallas como universos propios, paso a paso, métricas de ritmo |

**Cierre de la línea mínima:** en los dos modos completa un palet sin trabarse, rechaza todas las cajas fuera de peso que se inyectan y respeta la orientación que elige el optimizador. Cada universo da el mismo guion al repetirlo, y el reproductor anda en Chrome de escritorio y en un celular de gama media.

## Fases de implementación para Claude Code

Cada fase deja algo que funciona y se puede mostrar. Conviene pasarle a Claude Code una fase por vez, con este documento como contexto y el criterio de cierre como prueba. La línea mínima (v0.1) se cierra en F6; F7 y F8 la mejoran.

1. **F0 · Viabilidad del precálculo (1 o 2 sesiones).** MuJoCo en Python con una cinta de 2 m y un generador de cajas con semilla, paso fijo, exportador del guion y reproductor three.js con línea de tiempo.
   - Cierre: el mismo universo dos veces da un guion idéntico byte a byte; menos de 0,5 MB por minuto simulado; 60 fps en Chrome de escritorio con 20 cajas y 30 o más en un celular de gama media; las cajas no atraviesan la cinta ni tiemblan. Si MuJoCo complica algún tramo, se evalúa la simulación cinemática pura.
2. **F1 · Cintas, cajas y balanza.** C1, C2 y C3 con movimiento continuo e indexado, generador de cajas por formato, balanza dinámica, sensores de presencia y empujador de rechazo. Desde acá cada corrida es un universo con métricas.
   - Cierre: las cajas viajan, se pesan, se acumulan y se cuentan sin atravesarse, y las que están fuera de peso salen a rechazo.
3. **F2 · Delta.** Robot cinemático: IK y FK analíticas con tests (los brazos pasivos de la cadena cerrada salen de la FK), trayectorias, ventosa que "pega" la unidad y seguimiento de la cinta con visión simulada.
   - Cierre: arma kits de 3 sin perder cajas a la velocidad de C1 por defecto.
4. **F3 · PLC virtual y HMI en el reproductor.** Máquinas de estado por estación en Python, tabla de E/S, parada de emergencia, contadores y semáforos grabados en el guion; HMI con selector de universo, línea de tiempo e histograma de pesos.
   - Cierre: C2 indexa solo con el kit completo y la HMI refleja cada estado sincronizada con la animación.
5. **F4 · SCARA y caja de envío.** R2 con IK, ventosa múltiple, C3 indexada y alimentador de cajas.
   - Cierre: llena cajas según la receta y C3 saca la llena y trae una vacía.
6. **F5 · Paletizador, optimizador de acomodo y volteador.** R3 con paralelogramo, columnas sin trabar y cambio de palet; acomodo por búsqueda en grilla; volteador de 90°.
   - Cierre: completa un palet sin colisiones y lo cambia, con la unidad acostada y de canto.
7. **F6 · Modo pack simple.** Agrupadora con disposición configurable, entrada por lotes o por 3 carriles, túnel como espera y cámara 2 simulada.
   - Cierre de la v0.1: en los dos modos completa un palet sin trabarse, rechaza todas las cajas fuera de peso y respeta la orientación que elige el optimizador.
8. **F7 · Optimización, catálogo y publicación.** Búsqueda de parámetros de la línea sobre varias semillas, catálogo de universos, build estático en arya en `/linea`, enlace desde el portfolio, README con GIF y video corto.
   - Cierre: el catálogo anda desde la URL pública y cada universo iguala o mejora a la configuración por defecto.
9. **F8 · Visión real.** Generador de dataset en Python, entrenamiento, export a ONNX e inferencia fuera de línea sobre imágenes renderizadas; las detecciones reemplazan a la visión simulada en el guion.
   - Cierre: la visión real reemplaza a la simulada y el rechazo funciona con cajas y packs dañados.
10. **Opcionales.** DataMatrix con trazabilidad, capas cruzadas, paso a paso, OpenPLC por Modbus y versión en ROS 2.

## Riesgos y decisiones abiertas

**Riesgos**

| Riesgo | Mitigación |
| --- | --- |
| La API de MuJoCo cambia entre versiones | Fijar versión exacta en Python; los guiones ya generados no dependen de la versión |
| El guion pesa demasiado para servirlo estático | Guion por eventos (ángulos articulares, tramos de cinta), cuantización y compresión de Caddy; F0 mide el tamaño |
| El agarre con ventosa es inestable en la física | Unir la caja a la ventosa con una restricción que se activa al tocar, en lugar de simular el vacío |
| El óptimo se ajusta a una sola secuencia de cajas | Evaluar cada candidato con varias semillas y mostrar una corrida representativa |
| El catálogo de universos se siente poco interactivo | Universos variados (modo, formatos, fallas), línea de tiempo con saltos y vistas por estación |
| El modelo entrenado solo con sintéticos falla con cajas superpuestas | Aleatorización fuerte y limitar la superposición en el generador de cajas |
| El alcance crece y el proyecto no se termina | Publicar después de F3 con visión simulada; el resto suma por versiones |

**Decisiones a confirmar**

- [ ] ¿SCARA para el encajonado o un brazo articulado de 6 ejes?
- [ ] ¿Formatos de partida F1 a F3 y kit de una unidad de cada formato?
- [ ] ¿Pasar el repo a público (necesario si se usa Ultralytics por la AGPL)? Hoy está privado en GitHub.
- [ ] ¿Ruta `/linea` en arya, o un nombre de proyecto propio?

**Resuelto**

- Simulación, PLC, optimización y visión corren fuera de línea en Python con MuJoCo; el navegador solo reproduce guiones precalculados (11/12/2026).
- El precálculo corre en la PC del autor y los guiones se suben a arya.
- Se optimizan el acomodo, la velocidad de C1 y el indexado, el planificador del delta y los tiempos de trayectoria.
- Entrada en modo pack: configurable, por lotes de un formato o con desvío a 3 carriles.
- Disposición del pack: configurable (2 × 3, 1 × 6, 3 × 2, 6 × 1, etc.).
- El delta toma siempre desde arriba, también la unidad parada.
