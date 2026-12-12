---
name: cierre-de-fase
description: Cierra una fase del proyecto linea-empaque con tests, prueba visual, auditoría independiente, criterio de cierre e informe. Usar cuando se terminan todas las tareas de una fase o cuando el usuario pide cerrarla.
---

# Cierre de fase

Los tests y las auditorías se hacen solo acá, al final de la fase, todo junto. Los pasos 1, 6 y 8 son pocas llamadas: se hacen en la sesión principal. En los demás, el agente indicado es el más chico que alcanza si se delega.

## 1. Verificar que la fase esté completa

- Leer `CLAUDE.md` y `docs/fase-N.md`.
- Si queda alguna tarea sin hacer, parar y avisar cuáles faltan. No cerrar una fase incompleta.

## 2. Tests (agente: sonnet)

- Correr la suite completa: `pytest` en `sim/`, `npm test` en `web/` y, si la fase tocó visión, `pytest` en `vision/`.
- Agregar los tests que falten para lo hecho en la fase, como mínimo los que pide `docs/fase-N.md`.
- Si un test revela un error del código, anotarlo para el paso 5; no corregir de paso.

## 3. Prueba visual y de rendimiento (agente: sonnet)

- Si el plugin parallax-threejs está instalado, usar sus herramientas (Playwright, Chrome DevTools, threejs-devtools). Si no, Playwright solo.
- Correr el precálculo de los universos de la fase y comprobar que el guion se repite byte a byte y cuánto pesa.
- Levantar el servidor de desarrollo, abrir el reproductor con esos guiones y medir fps con la carga que pide el criterio.
- Guardar capturas en `docs/informes/capturas/fase-N/`.

## 4. Auditoría independiente (agente: sonnet; opus si la fase tuvo cinemática o arquitectura)

- La hace un subagente que no escribió el código de la fase. Si el plugin code-review está instalado, usar `/code-review`.
- Revisar contra `docs/anteproyecto.md` y `CLAUDE.md`: errores, desvíos de alcance (trabajo de otras fases o fuera de la línea mínima), deuda técnica, rendimiento, versiones sin fijar, unidades fuera del SI, marcas reales.
- Cada hallazgo lleva severidad: crítica, alta, media o baja.

## 5. Correcciones (agente según el hallazgo)

- Corregir los hallazgos críticos y altos, y los errores del paso 2.
- Volver a correr solo los tests afectados.
- Los medios y bajos quedan anotados en el informe como pendientes.

## 6. Criterio de cierre

Armar una tabla con lo que pide `docs/fase-N.md`:

| Criterio | Resultado medido | ¿Cumple? |
| --- | --- | --- |

Si algún criterio no se cumple, la fase **no se cierra**: el informe dice qué falta y qué se propone, y se espera la decisión del usuario.

## 7. Informe (agente: sonnet)

- Archivo: `docs/informes/AAAA-MM-DD-rNN-fase-N-tema.md` (rNN correlativo dentro de `docs/informes/`).
- Secciones: pregunta, contexto, qué se probó (con versiones exactas), resultados (con la tabla del paso 6 y las capturas), recomendación, fuentes y qué queda abierto (pendientes de la auditoría).

## 8. Registro

- En `CLAUDE.md`: marcar la fase con `[x]` y actualizar la fase actual.
- Commit: `Cierre de FN: <tema>`.
- Proponer al usuario la consigna de la fase siguiente; no empezarla sin su confirmación.
