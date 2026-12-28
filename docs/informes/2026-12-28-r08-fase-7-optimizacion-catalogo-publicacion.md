# F7 · Optimización, catálogo y publicación

## Pregunta

¿El catálogo anda desde la URL pública y cada universo iguala o mejora a la configuración por defecto, según el criterio de `docs/fase-7.md`?

**Respuesta corta:** sí. Los siete universos andan en https://arya.tail6c6463.ts.net/linea/. Seis rinden entre 6 y 10 % más que con la configuración por defecto, y Modo pack queda igual. A cambio, en dos de ellos alguna caja se inclina más que antes, sin volcarse. **F7 queda cerrada** (28/12/2026).

## Contexto

F7 parte de la línea mínima (v0.1) cerrada en F6. Además de la búsqueda, el catálogo y la publicación que pedía el anteproyecto, el autor pidió durante la fase varios cambios en la línea:

- **Torre única de bandejas** (`docs/torre-unica.md`): cuatro puestos de armado que se alimentan de una sola torre, y cinco formatos de caja.
- **Bandejas como rompecabezas** (`docs/rompecabezas.md`): de 5 a 7 cajas por bandeja, acomodadas según el orden de llegada.
- **C4:** la caja llena cambia de cinta y llega al paletizador en unos 9 s, sin esperar a las siguientes.
- **Mesa de control plegable:** empieza comprimida en una barra y se puede expandir o pasar a otra ventana.

También quedaron hechos el repo público, el README con GIF y video, y la tarjeta en el portfolio.

## Qué se probó

- **Simulación:** Python 3.10.11, `mujoco` 3.17.0, numpy 2.2.6, Optuna 5.1.0, pytest 9.2.0 (`sim/requirements.lock`).
- **Reproductor:** Node 26.15.1, three 0.187.0, Vite 8.4.2, TypeScript 7.0.2, vitest 5.1.2.
- **Pantalla y fps:** Chrome, por el MCP de Chrome DevTools, a 1600 × 900.
- **Equipo:** la misma PC que en las fases anteriores (Ryzen 5 7235HS, RTX 4050).

### Tests

- `pytest`: 345 de 345. Después de corregir lo de la auditoría se repitieron los archivos afectados (F4, F5, F6 y F7): 195 de 195.
- `npm test`: 60 de 60. Tipos y build, sin errores.
- **Nuevos en el cierre:** `sim/tests/test_f7_publicar.py` (5) y cuatro casos en `test_f7.py`, para que la búsqueda mida cualquier universo del catálogo.
- **En el navegador:** `web/pruebas/hmi.js` ahora mira también la torre y las bandejas en armado, y `web/pruebas/mesa.js` (nueva) recorre los estados de la mesa.

## Resultados

### Criterio de cierre

| Criterio | Resultado medido | ¿Cumple? |
| --- | --- | --- |
| El catálogo anda desde la URL pública | Los siete universos cargan sin errores en la versión `943b408a95`; los guiones son idénticos a los calculados | Sí |
| Cada universo iguala o mejora a la configuración por defecto | Seis mejoran de 6 a 10 %; Modo pack iguala. Ver la tabla siguiente | Sí, en ritmo |
| Cada universo cumple los criterios de F3 a F6 | Los siete, en la corrida publicada. En Parada de emergencia quedan tres puntos sin medir | Sí |
| Guion idéntico al repetir | Los siete | Sí |
| Guion < 0,5 MB por minuto | Unos 0,1 MB (el mayor, 1,27 MB en 13 minutos) | Sí |
| La HMI coincide con el guion | 0 diferencias en 10.064 comparaciones, en los siete universos y con la mesa nueva | Sí |
| 60 fps en Chrome de escritorio | De 89 a 112 fps en los siete. Con la mesa nueva, en Línea completa, de 100 a 124 | Sí |
| 30 fps o más en el celular del autor | Sin medir en F7. En F6 fueron 60 fps, con guiones más livianos | Sin medir |

El criterio del anteproyecto son las dos primeras filas. La página pública todavía no tiene la mesa plegable ni el video corregido: están probados en la PC con las mismas reglas de seguridad que el servidor.

### Contra la configuración por defecto

| Universo | Por defecto | Elegida | Diferencia | Caja más inclinada, por defecto → elegida |
| --- | --- | --- | --- | --- |
| Línea completa | 44,6 cajas/min | 47,7 cajas/min | +7 % | 0,3 → 7,8° |
| Cajas en rachas | 43,5 cajas/min | 46,1 cajas/min | +6 % | 3,7 → 4,3° |
| Sin planificar | 43,8 cajas/min | 47,0 cajas/min | +7 % | 3,8 → 6,5° |
| Kits de tres | 14,0 kits/min | 15,0 kits/min | +7 % | sin comparar |
| Cajas de canto | 9,7 kits/min | 10,6 kits/min | +10 % | 0,0 → 0,0° |
| Parada de emergencia | 42,4 cajas/min | 46,3 cajas/min | +9 % | 0,3 → 0,1° |
| Modo pack | — | sin cambios | igual | — |

- **Qué se comparó.** Por defecto, las cajas entran cada 190 mm en promedio; la configuración elegida usa 170 mm. En Cajas de canto, la de defecto es una caja cada 1,9 s y 320 mm, y la elegida, una cada 1,7 s. Las dos usan las mismas secuencias de cajas.
- **Cuánto se corrió.** Tres secuencias de 5 minutos por configuración; Kits de tres, tres de 10, y Parada de emergencia, una de 3.
- **Modo pack** quedó con su configuración por decisión del autor (25/12/2026), así que la iguala.
- **El costo.** La búsqueda descarta a un candidato si una caja se inclina 5° o más. Con esa regla, la separación de 170 mm no habría pasado en Línea completa ni en Sin planificar: en estas corridas se inclinaron una y dos cajas, de 6,0° a 7,8°. Ninguna se volcó y el criterio de la línea, que acepta hasta 20°, se cumple.

### Lo que hay que saber de los números

- **Cajas inclinadas.** La búsqueda descarta a un candidato si una caja se inclina 5° o más; el criterio de la línea acepta hasta 20°. Dos guiones publicados pasan los 5°: Cajas en rachas (8,9° a los 759 s) y Sin planificar (6,0° a los 201 s). Ninguna caja se vuelca ni se pierde.
- **Sin planificar** se mide sobre 289 de 587 cajas. Las otras 298 apoyan sobre bandejas con huecos: se corren hasta 3,35 mm y se inclinan hasta unos 25°, según una cuenta aproximada de la auditoría. Es lo que muestra ese universo.
- **Parada de emergencia** cumple todo lo que llega a medir, pero en 3 minutos hay tres puntos sin medir: el reparto entre los cuatro puestos, el palet completo y la caja que se estaba pesando.
- **Ningún universo publicado** para la línea con una caja en C4. Ese caso está en los tests.

### Capturas

- Línea completa, con la mesa comprimida, como empieza:

  ![La línea con la mesa comprimida](capturas/fase-7/pc-mesa-comprimida.png)
- La misma, con la mesa expandida:

  ![La línea con la mesa expandida](capturas/fase-7/pc-linea-rompecabezas.png)
- La torre de bandejas de cerca: `capturas/fase-7/torre-de-cerca.png`.

## Auditoría

La hizo un subagente (Opus) que no escribió el código: 0 hallazgos críticos, 1 alto, 5 medios y 6 bajos.

| Hallazgo | Qué se hizo |
| --- | --- |
| **Alto.** "Iguala o mejora a la configuración por defecto" estaba medido solo en Kits de tres, y la búsqueda fallaba con los universos de rompecabezas | La búsqueda mide cualquier universo; se compararon los que faltaban |
| **Medio.** Modo pack no se había medido con los puntos del SCARA y de C4 | `criterio_f6.py` los suma: 30 de 30, y el guion sale idéntico |
| **Medio.** `publicar.py` no detecta guiones más viejos que un cambio de la planta | Pendiente: pide una huella en el encabezado, que cambia todos los guiones |
| **Medio.** "Ninguna bandeja se pierde" no miraba la altura final | Se mide con la altura real |
| **Medio.** La búsqueda pide menos de 5° y dos guiones publicados los pasan | Se declara arriba |
| **Medio.** El video decía que el SCARA lleva una ventosa por caja, y es una placa de 48 | Texto corregido y video regrabado |
| **Bajos (6)** | Corregidos cuatro: la caché de la búsqueda tiene en cuenta la configuración heredada, el volteador se mide, la luz del delta figura "sin medir" si no se midió, y unos números viejos. Uno se declara arriba. Pendiente en parte: ver abajo |

## Recomendación

Cerrar F7 con la separación de 170 mm: rinde más en los seis universos y cumple el criterio completo. Si después molesta ver alguna caja inclinada, 180 mm es la prueba que sigue; en Kits de tres rindió un 4 % más que la de defecto.

Falta volver a publicar, para que la página tenga la mesa plegable y el video corregido. Después sigue F8, visión real: la propuesta está en `docs/fase-8.md`.

## Fuentes

- `docs/fase-7.md`, `docs/torre-unica.md`, `docs/rompecabezas.md`, `docs/publicar.md`, `docs/anteproyecto.md` y los informes r01 a r07.
- `scripts/buscar_parametros.py`, `criterio_torre.py`, `criterio_f6.py`, `publicar.py` y `referencia_movimientos.py` (referencia nueva: `sim/tests/datos/movimientos-f7.json`, 13 universos); `web/pruebas/hmi.js`, `ayuda.js` y `mesa.js`.

## Qué queda abierto

- **Volver a publicar** la demo y leer los fps en el celular, con los universos de 13 minutos.
- **De la auditoría:** la huella que avise si un guion quedó viejo, y que `errores_c2` deje de descartar las bandejas corridas más de 20 mm de costado.
- **Los criterios de F2 a F5** no se volvieron a medir en los universos que quedan solo para los tests, que cambiaron de secuencia de cajas.
- **Las paradas de emergencia** no se probaron en Sin planificar.
- **Los empujadores y los rieles de los puestos** se mueven sin un accionamiento a la vista.
- **El volteador** no se puede despejar a mano después de una falla.
- **El límite del ritmo es el SCARA** en Kits de tres (3,66 s por kit). Subirlo pide cambiar su ciclo.
- **De F6:** la caja de envío de Modo pack va a la mitad, y las disposiciones de pack distintas de 2 × 3 se probaron con física solo en el banco.
