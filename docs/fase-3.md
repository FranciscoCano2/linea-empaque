# F3 · PLC virtual y HMI en el reproductor

> **Estado:** cerrada el 23/12/2026; informe en `docs/informes/2026-12-22-r04-fase-3-plc-hmi.md`. Consigna confirmada por el autor el 22/12/2026. Eligió que cubra la línea completa (SCARA, cajas de envío y palet incluidos), no solo hasta el delta.

## Objetivo

Que la línea se lea como una celda real: cada estación con su estado, sus señales en una tabla de E/S y una parada de emergencia con su reinicio. Y que el reproductor lo muestre en una HMI clara, en la PC y en el celular.

Criterio del anteproyecto: C2 indexa solo con el kit completo y la HMI refleja cada estado sincronizada con la animación.

## Punto de partida

- **La lógica ya funciona, repartida.** `sim/linea/plc/` tiene la entrada, la compuerta, las zonas de C1, el retorno, el planificador del delta, los elevadores, la formadora, el SCARA y el paletizador. Todo corre en cada paso de 1 ms, llamado desde el bucle de `escena/linea.py`.
- **Solo el final de la línea tiene estados.** Los elevadores, la formadora y los dos robots son secuencias (`Secuencia`), y al guion llegan solo los estados de los robots. Lo demás se deduce de los movimientos.
- **No hay parada.** Nada puede detener la línea, y los perfiles de las cintas, los robots y los empujadores dependen del tiempo absoluto.
- **El HUD es mínimo:** fps, tiempo, contadores, último peso, pausa, velocidad y barra de tiempo. El universo se elige escribiéndolo en la dirección.
- **Guion v5:** `linea-suelto` pesa 0,055 MB por minuto, contra un límite de 0,5.

## Decisiones confirmadas con la consigna (22/12/2026)

1. **Cinco estados, iguales para todas las estaciones.** El anteproyecto pide cuatro; se suma "parada", para la emergencia.

   | Estado | Significa | Color |
   | --- | --- | --- |
   | Trabajando | algo de la estación se está moviendo o procesando | verde |
   | Espera | le falta algo de aguas arriba (material, un kit, una caja) | gris |
   | Bloqueada | terminó y no puede seguir por lo que hay aguas abajo | ámbar |
   | Falla | algo no salió como debía | rojo |
   | Parada | la emergencia está activa | rojo, con otro símbolo |

   Cada cambio lleva además un motivo corto ("falta F3", "salida ocupada"). El estado se muestra siempre con texto o símbolo, no solo con color.

2. **Diez estaciones:** entrada, C1 con el retorno, delta, C2 con los elevadores, SCARA, formadora, C3, cerradora, paletizador y cambio de palet. El volteador, la agrupadora y el túnel se suman en F5 y F6.

3. **Los estados se agregan sin cambiar los movimientos.** El ciclo de scan sigue siendo de 1 ms, el paso de la simulación. En los universos actuales, las claves de cajas y robots tienen que salir idénticas a las de hoy: es la prueba de que ordenar el PLC no rompió nada.

4. **Parada de emergencia: todo frena junto, sobre su trayectoria, en 0,5 s.** Equivale a una parada controlada: los motores frenan en rampa y recién después se corta la potencia.
   - Las ventosas mantienen el vacío, así no se cae ninguna caja. Si la parada llega cuando un robot está por apoyar una caja, la apoya en su lugar durante el frenado.
   - La compuerta y los empujadores quedan donde están.
   - Las cajas siguen en la simulación física: si algo resbala al frenar, se ve.
   - **Cómo:** el PLC y los perfiles usan un "tiempo de máquina" que se detiene en rampa, mientras el tiempo real sigue. La alternativa, que cada estación frene y replanifique por su cuenta, obliga a reescribir todas las trayectorias.

5. **Reinicio en tres pasos, como en una celda real:** se suelta el pulsador, se rearma y se da marcha. Rearmar no pone nada en movimiento. La línea sigue desde donde quedó, sin vaciarse.

6. **La caja que estaba pesándose durante la parada se rechaza.** Ese pesaje no es confiable. Se cuenta aparte, como "pesaje interrumpido", y no como defecto.

7. **La parada es un universo propio,** `linea-emergencia`: 3 min, arranca con kits en C2 y para en un instante fijo, con el delta y el SCARA llevando cajas. El navegador solo reproduce, así que el visitante no puede apretar el pulsador. Lo que sí puede hacer es saltar a ese momento.

8. **El guion sigue en v5** y suma una sección `plc` opcional: estados, señales y paradas. El formato binario no cambia. Los guiones sin esa sección se siguen viendo, sin el panel de estaciones.

9. **Cambiar de universo recarga la página** con `?guion=`. Es simple, no deja memoria de la escena anterior y cada universo tiene su link.

10. **Histograma único, en desvíos (σ) respecto del peso nominal.** Los tres formatos tienen pesos muy distintos, pero comparten el límite de ± 3σ: así entran en un solo gráfico. Muestra lo pesado hasta el instante que se está viendo.

## Alcance

### PLC (fuera de línea)

- **Estaciones:** clase común con estado, motivo y registro de cambios. Las secuencias actuales la usan; la entrada, C1, el delta, C2, C3 y la cerradora pasan a tenerla.
- **C2 por señales:** el planificador avisa "kit completo" y el PLC de C2 decide el indexado con sus condiciones (bandeja final libre, SCARA arriba, elevadores listos).
- **Tabla de E/S:** las señales se declaran una sola vez en el código (nombre, tipo, estación, descripción). De ahí sale `docs/tabla-es.md`, y un test controla que coincidan.
- **Fallas que se detectan:** toma sin vacío, empuje sin confirmar, bandeja que no llega al tope, caja sin formato y las que resulten de los pendientes de F2. Se prueban con tests; no hay universos con fallas en esta fase.
- **Parada y reinicio,** según las decisiones 4 a 6.
- **Pendientes de la auditoría de F2 que son del PLC:**
  - llevar la decisión de la balanza en el retorno, para que una rechazada nunca vuelva como buena;
  - que una caja que la cámara 2 no reconoce no tape a las siguientes;
  - corregir sola la cuenta de cajas en camino a C1;
  - que el criterio juzgue la clasificación por peso y las anomalías del PLC.

### HMI (en el reproductor)

- **Selector de universo,** con nombre, descripción y duración. Sale de un catálogo que escribe el precálculo; los universos cortos, de prueba, no aparecen.
- **Línea de tiempo con marcas** (rechazos, cajas de envío cerradas, palet completo, parada) y botones para saltar a la anterior y a la siguiente.
- **Panel de estaciones:** el semáforo, el estado y el motivo de cada una. Al tocar una se ven sus señales.
- **Contadores:** cajas, rechazos, kits, cajas de envío y palets, más los kits del último minuto.
- **Histograma de pesos,** con los límites marcados y los rechazos diferenciados.
- **Aviso de parada,** con el paso del reinicio en curso.
- **Celular en vertical:** la línea entera entra en el encuadre inicial y los paneles se pueden plegar, para que no tapen la escena.
- El contador de fps y el tamaño del guion pasan a un panel de diagnóstico, oculto por defecto.
- **Ayuda guiada** (pedida por el autor antes del cierre): un recorrido que marca cada parte de la pantalla, dice para qué sirve y qué se puede cambiar desde ahí. La pantalla sigue funcionando mientras tanto.

### Fuera de alcance

- Fallas inyectadas como universos y modo paso a paso (después de la v0.1).
- Vistas fijas por estación, nave e iluminación (después de la v0.1).
- **Vista de las cámaras.** La línea mínima la pide y ninguna fase la tenía asignada: se propone para F6.
- Volteador, optimizador de acomodo y modo pack (F5 y F6).
- Mejoras mecánicas de la línea completa anotadas en `docs/linea-completa.md` (F4 y F5).
- La secuencia de cajas que depende de los rechazos: se resuelve antes de F7.
- Publicación en arya (F7).

## Tareas

Se hacen en la sesión principal; el agente indica con qué modelo delegar si conviene.

- [x] Guardar la referencia de movimientos de los seis universos, para comparar (agente: haiku)
- [x] Clase común de estación y declaración de señales (agente: opus)
- [x] Estados de las diez estaciones, con las claves idénticas a la referencia (agente: opus)
- [x] C2 por señales del PLC (agente: sonnet)
- [x] Pendientes de la auditoría de F2 que son del PLC (agente: opus)
- [x] Tiempo de máquina, parada y reinicio; universo `linea-emergencia` (agente: opus)
- [x] Sección `plc` y catálogo de universos en el precálculo (agente: sonnet)
- [x] Lector de `plc` en el reproductor, con el mismo tiempo de máquina que Python (agente: sonnet)
- [x] Instalar la skill `frontend-design` (la instala el autor) y proponer el diseño de la HMI con una captura, antes de armarla entera. Aprobada por el autor; las capturas están en `docs/capturas-f3/`. La skill no llegó a cargarse en la sesión: se siguieron sus pautas desde el repositorio público
- [x] HMI: selector, línea de tiempo, estaciones, contadores, histograma y aviso de parada (agente: sonnet)
- [x] Versión para el celular en vertical (agente: sonnet). También acostado
- [x] Ayuda guiada, con su prueba en `web/pruebas/ayuda.js`
- [x] `docs/tabla-es.md` generada desde el código (agente: haiku)
- [x] `scripts/criterio_f3.py` (agente: sonnet)

## Cierre de la fase (al final, todo junto)

1. **Tests:**
   - transiciones de cada estación, incluida cada falla;
   - C2 no indexa con el kit incompleto, el SCARA abajo o los elevadores ocupados;
   - parada en pleno traslado, en pleno indexado y en pleno pesaje; rearmar no mueve nada;
   - tabla de E/S igual a la declaración;
   - tiempo de máquina del reproductor contra el de Python;
   - estados, contadores e histograma al saltar hacia adelante y hacia atrás;
   - determinismo de `linea-emergencia`.
2. **Auditoría** por un subagente que no escribió el código (opus). Cubre también el PLC del final de la línea, que todavía no se auditó.
3. **Criterio de cierre**, sobre `linea-suelto` y `linea-emergencia`:
   - Cada indexado de C2 tiene antes su aviso de kit completo, con las tres cajas en la bandeja.
   - Ninguna estación se mueve sin estar en "trabajando", salvo durante el frenado de una parada. No cuentan las cintas de marcha continua (balanza, salida, zonas de C1), que giran siempre: en la entrada y en C1 lo que cuenta es si avanzan cajas. Las que se arriman a la cola detrás de la compuerta cerrada tampoco cuentan: la entrada está bloqueada cuando la compuerta retiene y ya no queda ninguna caja camino a C1. Con la máquina ya quieta, una caja puede correrse menos de 1 mm al asentarse.
   - En 200 instantes repartidos, lo que muestra la HMI coincide con el estado, los contadores y los pesos del guion (`web/pruebas/hmi.js`).
   - **Parada:** a los 0,5 s no se mueve ninguna máquina (menos de 0,01 mm: con cajas colgando, la unión de la ventosa cede unos micrones) y, 1 s después, ninguna caja (menos de 1 mm/s). No se cae ni se pierde ninguna caja, y después del reinicio salen kits completos y en su lugar (menos de 2 mm y 1°).
   - En los seis universos actuales, las claves salen idénticas a la referencia y se siguen cumpliendo los criterios de F1 y F2.
   - Ninguna falla registrada en los universos sin fallas y ninguna caja mal clasificada.
   - El guion se repite byte a byte y pesa menos de 0,5 MB por minuto.
   - El precálculo de `linea-corto` tarda como mucho 5 % más que hoy, medido con la PC libre.
   - 60 fps en Chrome de escritorio y 30 o más en el celular del autor, con `linea-suelto` y la HMI completa.
   - En el celular en vertical se ve la línea entera al abrir y se puede usar cada control.
4. **Informe:** `docs/informes/AAAA-MM-DD-rNN-fase-3-plc-hmi.md`.

## Riesgos

- **El tiempo de máquina toca todo el bucle.** Hoy hay un solo tiempo para la física, el PLC y el registro de eventos. Si una parte usa el que no corresponde, el error aparece solo con una parada. Por eso se hace después de fijar la referencia, y sin paradas los dos tiempos tienen que ser iguales.
- **Frenar en 0,5 s suma aceleración al delta.** Con 3 m/s son hasta 6 m/s² más, sobre los 30 del límite. Se mide aparte; si una caja se despega o se corre en la ventosa, se alarga la rampa y se consulta.
- **Más información en pantalla puede bajar los fps en el celular.** Hoy da 60. Los paneles se actualizan solo cuando cambia algo, no en cada cuadro.
