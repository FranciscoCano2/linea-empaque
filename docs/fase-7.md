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
4. **Qué universos van en el catálogo.** Los seis de hoy.

Publicar, tocar `arya-web` y hacer público el repo se consultan aparte, en el momento.

## Primera etapa: torre única de bandejas y cinco formatos

Pedida y confirmada por el autor el 24/12/2026: `docs/torre-unica.md` (los formatos y las recetas, en `docs/torre-de-bandejas.md`). Va antes que la búsqueda de parámetros, y `linea-torre` reemplaza a `linea-suelto` en el catálogo. Hecha el 24/12/2026: cumple el criterio en tres corridas de 10 minutos con distintas cajas y en dos con cinco paradas cada una.

## Tareas

- [x] Que la secuencia de cajas no dependa de los rechazos en los universos sueltos. Sin esto, los candidatos no se comparan con las mismas cajas (agente: opus)
- [ ] Búsqueda de parámetros con Optuna sobre varias semillas (agente: opus)
- [ ] Corridas largas de los ganadores y comparación con la configuración actual (agente: sonnet)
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

## Fuera de alcance

- Visión real (F8), carriles por formato y plegado visible del cartón.
