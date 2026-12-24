# F7 · Optimización, catálogo y publicación

> **Estado:** propuesta del 24/12/2026. No se empieza hasta que el autor la confirme.

## Objetivo

Que cada universo del catálogo muestre una configuración buscada y no puesta a mano, y que la demo se vea desde una URL pública.

Criterio del anteproyecto: el catálogo anda desde la URL pública y cada universo iguala o mejora a la configuración por defecto.

## Decisiones a confirmar

1. **Qué se optimiza.** Propuesta: kits por minuto, con la condición de que no haya fallas y se cumplan los criterios de F3 a F6.
   - Una corrida de 10 minutos tarda unos 20 en calcularse. Se busca con corridas cortas y se confirman en largo solo los mejores.
2. **Qué parámetros se mueven.** Propuesta: velocidades de cinta, separación de la entrada y mezcla de formatos. La geometría queda fija.
3. **Dónde se publica.** El anteproyecto dice arya, en `/linea`, y deja abierta la opción de un nombre propio.
4. **Qué universos van en el catálogo.** Propuesta: los seis de hoy.

Publicar, tocar `arya-web` y hacer público el repo se consultan aparte, en el momento.

## Tareas

- [ ] Que la secuencia de cajas no dependa de los rechazos en los universos sueltos. Sin esto, los candidatos no se comparan con las mismas cajas (agente: opus)
- [ ] Búsqueda de parámetros con Optuna sobre varias semillas (agente: opus)
- [ ] Corridas largas de los ganadores y comparación con la configuración actual (agente: sonnet)
- [ ] Catálogo final y textos (agente: sonnet)
- [ ] Script de build y despliegue de archivos estáticos (agente: sonnet)
- [ ] README con GIF, video corto y tarjeta en el portfolio (agente: haiku)

## Fuera de alcance

- Visión real (F8), carriles por formato y plegado visible del cartón.
