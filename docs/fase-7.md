# F7 · Optimización, catálogo y publicación

> **Estado:** consigna confirmada por el autor el 24/12/2026, con las cuatro decisiones como están.

## Objetivo

Que cada universo del catálogo muestre una configuración buscada y no puesta a mano, y que la demo se vea desde una URL pública.

Criterio del anteproyecto: el catálogo anda desde la URL pública y cada universo iguala o mejora a la configuración por defecto.

## Decisiones confirmadas con la consigna (24/12/2026)

1. **Qué se optimiza.** Kits por minuto, con la condición de que no haya fallas y se cumplan los criterios de F3 a F6.
   - Una corrida de 10 minutos tarda unos 20 en calcularse. Se busca con corridas cortas y se confirman en largo solo los mejores.
2. **Qué parámetros se mueven.** Velocidades de cinta, separación de la entrada y mezcla de formatos. La geometría queda fija.
3. **Dónde se publica.** El anteproyecto dice arya, en `/linea`, y deja abierta la opción de un nombre propio.
4. **Qué universos van en el catálogo.** Los seis de hoy. Después se sumaron `linea-torre` y los tres de rompecabezas; el catálogo final está por definirse.

Publicar, tocar `arya-web` y hacer público el repo se consultan aparte, en el momento.

## Primera etapa: torre única de bandejas y cinco formatos

Pedida y confirmada por el autor el 24/12/2026: `docs/torre-unica.md` (los formatos y las recetas, en `docs/torre-de-bandejas.md`). Va antes que la búsqueda de parámetros, y `linea-torre` reemplaza a `linea-suelto` en el catálogo. Hecha el 24/12/2026: cumple el criterio en tres corridas de 10 minutos con distintas cajas y en dos con cinco paradas cada una.

## Segunda etapa: bandejas como rompecabezas

Pedida por el autor y confirmada el 25/12/2026: `docs/rompecabezas.md`. Son tres universos nuevos de 13 minutos, con bandejas de 5 a 7 cajas que se arman según el orden de llegada: `linea-rompecabezas`, `linea-rachas` y `linea-sin-planificar`. El primero pasa a ser «Línea completa», el que se abre al entrar, y `linea-torre` queda como «Kits de tres». Los resultados están en ese documento.

## Tareas

- [x] Que la secuencia de cajas no dependa de los rechazos en los universos sueltos. Sin esto, los candidatos no se comparan con las mismas cajas (agente: opus)
- [x] Búsqueda de parámetros con Optuna sobre varias semillas (agente: opus)
- [x] Corridas largas de los ganadores y comparación con la configuración actual (agente: sonnet)
- [x] Universos rompecabezas: algoritmo, placa del SCARA, criterio y panel de bandejas (agente: opus)
- [ ] Decidir qué universos de la planta anterior quedan y rehacer los que queden (agente: opus)
- [ ] Catálogo final y textos (agente: sonnet)
- [ ] Script de build y despliegue de archivos estáticos (agente: sonnet)
- [ ] README con GIF, video corto y tarjeta en el portfolio (agente: haiku)

## La secuencia de cajas (24/12/2026)

Antes, cada tanda reponía los rechazos que la balanza ya había confirmado al empezarla. Si una configuración los confirmaba un poco antes o después, cambiaban la cantidad y el orden de todas las cajas siguientes.

Ahora, en los universos por tandas (clase `Tandas`):

1. **La secuencia base es fija.** La caja número k es siempre la misma, haya o no rechazos.
2. **Cada rechazada tiene su reposición propia.** Es del mismo formato, y su peso y su posición salen de una semilla que depende solo de la caja que repone.
3. **La reposición entra delante de una tanda,** y solo por cajas que entraron 8 lugares antes o más. Si la balanza todavía no decidió alguna de esas, la tanda espera.

Lo único que puede cambiar la secuencia es que una caja justo en el límite de peso se acepte en una configuración y se rechace en otra. En ese caso aparece o falta su reposición, y las demás cajas siguen iguales.

**Comprobado en la línea simulada.** `linea-suelto`, tres minutos, con cuatro configuraciones. Las cajas que comparten son todas iguales, con 7 rechazadas en cada una:

| Configuración | Cajas que entraron | Distintas a la actual | Kits |
| --- | --- | --- | --- |
| La actual | 133 | — | 38 |
| Entrada a 0,24 m/s (hoy 0,20) | 144 | 0 de 133 | 40 |
| Huecos de 120 a 200 mm (hoy 150 a 230) | 142 | 0 de 133 | 40 |
| C1 y retorno a 0,30 m/s (hoy 0,25) | 131 | 0 de 131 | 37 |

Es una sola semilla y una corrida corta: los kits no alcanzan para elegir. Cada corrida tardó unos 5 minutos, con las cuatro a la vez.

Reponer más tarde no desbalancea los formatos. En 400 sorteos de 10 minutos, la mediana de las cajas aceptadas que sobran de un formato es 11 y el percentil 99, 15, tanto con 8 lugares de atraso como con 3.

**Consecuencia:** cambian las cajas de `f2-suelto`, `f2-corto`, `linea-suelto`, `linea-canto`, `linea-emergencia` y `linea-corto`. Hay que rehacer sus guiones, fijar otra referencia de movimientos y volver a medir sus criterios. Se hace una sola vez, con las configuraciones que elija la búsqueda. `linea-pack` y los de F1 no usan esta entrada.

## Búsqueda de parámetros (25/12/2026)

**Resultado:** la separación media entre cajas baja de 190 a 170 mm (huecos de 130 a 210) y nada más cambia. La línea completa encajona un 7 % más.

| 10 minutos por corrida | Corrida 1 | Corrida 2 | Corrida 3 |
| --- | --- | --- | --- |
| Encajonados con 190 mm (antes) | 140 | 138 | 142 |
| Encajonados con 180 mm | 145 | 144 | 147 |
| **Encajonados con 170 mm (elegida)** | **151** | **148** | **151** |

Las seis corridas nuevas cumplen el criterio completo (`scripts/criterio_torre.py`), sin demora en la entrada. Las tres separaciones llevan las mismas secuencias de cajas.

**Cómo se buscó.** `scripts/buscar_parametros.py` prueba candidatos en corridas de 3 minutos con dos secuencias de cajas, y Optuna 5.1.0 propone los siguientes. Un candidato con cualquier falla pierde contra uno sin fallas. Fueron 24 candidatos en 79 minutos, moviendo la velocidad de la entrada, la separación, la velocidad de C1 y el tiempo de la compuerta. Los mejores se confirman con el criterio completo en 10 minutos.

**Lo que se aprendió:**

- **El techo es el SCARA.** Tarda 3,66 s por kit: como mucho, 16,4 kits por minuto. Subirlo pide cambiar su ciclo, no las velocidades de las cintas.
- **Acelerar C2 o C3 no ayuda,** y acelerar la entrada sin medida empeora: desde 0,31 m/s se pierden cajas en todos los candidatos probados, porque la cola llega al comienzo de la cinta y la caja que entra rebota contra ella.
- **Los que más encajonaban no sirven.** Con 120 y 140 mm salen de 150 a 156 kits, pero la entrada se satura de 63 a 109 s y cada candidato falló un criterio en una de sus dos corridas largas: cajas inclinadas de 20° a 25° en dos de ellos y una caja a 2,10 mm de su lugar en el otro.
- **Dónde se inclinan.** En una corrida se siguió a las cajas: las dos que se inclinaron estaban en la salida de la compuerta, con otra pegada atrás. La búsqueda corta no lo medía; ahora descarta al candidato si una caja se inclina 5° o más. Con 170 mm, la que más se inclina llega a 3,2°.

**Paradas de emergencia:** dos corridas con cinco paradas cada una (260 y 200 s). Ninguna ventosa soltó nada, ninguna estación terminó en falla y el kit que más se corrió quedó a 1,71 mm. No llegan a completar un palet. En la de 200 s ninguna parada encontró a dos robots cargados a la vez, que es algo que pide el criterio; en la de 260 s sí.

**Guion del catálogo:** pesa 962 kB. Sale idéntico al de la corrida 1 del criterio, hecha aparte.

**Planchas:** a este ritmo quedan 2 o 3 de las 40 a los 10 minutos. Un universo más largo o más rápido necesita más.

**Queda por hacer:** los universos con la planta anterior (`f2-suelto`, `linea-suelto`, `linea-canto` y los cortos) no pasaron por la búsqueda.

## Fuera de alcance

- Visión real (F8), carriles por formato y plegado visible del cartón.
