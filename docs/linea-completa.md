# Línea completa, versión simple

El 22/12/2026 el autor cambió el orden del plan: primero armar todo el sistema de punta a punta en una versión simple que funcione, y después mejorar cada parte. Se puede bajar la velocidad de la cinta o usar menos formatos si hace falta. Este documento cubre lo que se adelantó de F4 (SCARA y caja de envío) y de F5 (paletizador y cambio de palet). F2 sigue abierta: su cierre formal (tests, auditoría e informe) queda para después.

## Qué hace

1. **SCARA** (`sim/linea/cinematica/brazos.py`): 4 GDL, eslabones de 250 mm. Espera un kit en la última bandeja de C2, baja con una ventosa por caja, lo sube entero y lo deja en la caja de envío. El ciclo dura unos 3,3 s, y el delta entrega un kit cada 5,3 s en promedio.
2. **Caja de envío:** 390 × 320 × 80 mm, con 4 kits (12 cajas) en dos capas de dos.
3. **Cerradora:** un túnel sobre C3, en el puesto siguiente al de carga. Tarda 2 s. Al terminar, la caja y lo que lleva adentro pasan a ser un solo cuerpo rígido con el peso de todo, como el pack que sale del túnel termocontraíble en el anteproyecto.
4. **Paletizador:** 4 GDL con paralelogramo, eslabones de 800 y 850 mm. Toma la caja cerrada del final de C3 y arma columnas sin trabar: 9 cajas por capa, 2 capas.
5. **Cambio de palet:** el palet lleno sale 1,6 m, se vacía y vuelve.

La lógica está en `sim/linea/plc/encajonado.py`, la escena y la simulación en `sim/linea/escena/final.py`. Los universos son `linea-suelto` (10 min) y `linea-corto` (1 min, arranca con kits en C2). Los de F1 y F2 no cambian: las estaciones nuevas aparecen solo con la sección `"encajonado"`.

## Decisiones

1. **La cerradora no estaba en el anteproyecto.** La caja de envío es abierta: con ventosas no se la puede tomar desde arriba, y apilar cajas abiertas las apoya sobre paredes de 4 mm. Cerrarla antes de paletizar es lo que hace una línea real, y además saca de la simulación las 12 cajas de adentro.
2. **Lugares iguales en la bandeja** (cada 105 mm, bandeja de 320 mm). Así un kit girado 180° cae sobre el de abajo caja con caja: la F3 (40 mm) sobre la F1 (20 mm). Cada par de capas queda parejo, de 60 mm.
3. **Las cajas de la capa de arriba caen hasta 20 mm.** El SCARA lleva las tres cajas con la base al mismo nivel y las de abajo tienen alturas distintas: la F1 apoya, la F2 cae 10 mm y la F3, 20 mm.
4. **El SCARA va de C2 a C3 por el lado de afuera**, lejos de la cerradora.
5. **C2 y C3 a demanda.** C2 indexa con el kit completo, si la última bandeja está vacía y el SCARA, arriba. C3 indexa con la caja llena, si la cerradora terminó y el último puesto está libre.
6. **Movimientos de quieto a quieto** (5.º orden), en coordenadas cilíndricas alrededor de cada robot. Son lo más simple; unir la subida, el giro y la bajada ahorra tiempo de ciclo.
7. **Guion v4:** suma `robots` (medidas, piezas, estados del PLC y claves de los cuatro ejes) y `final` (kits encajonados, cierres, cajas en el palet y palets). El palet va entre los mecanismos.
8. **Cámara inicial del lado del palet**, desde donde se ven las tres cintas y los tres robots.

## Medido

`linea-suelto`, 10 min simulados, con tres semillas (22/12/2026):

| | Semilla oficial | Semilla 1 | Semilla 3 |
| --- | --- | --- | --- |
| Kits del delta | 117 | 112 | 131 |
| Kits encajonados | 111 | 106 | 125 |
| Cajas de envío cerradas | 27 | 26 | 31 |
| Cajas paletizadas | 24 | 23 | 27 |
| Palet completo (18 cajas) | a los 477 s | a los 459 s | a los 425 s |
| Espera máxima entre kits | 13,9 s | 28,2 s | 14,9 s |
| Error máximo en la bandeja | 1,45 mm | 1,20 mm | 1,20 mm |

- En las tres: 0 cajas perdidas, 0 tomas fallidas de los tres robots y 0 cajas de envío incompletas.
- La línea arranca vacía: la primera caja llega al palet cerca de los 2 min.
- **Guion:** 4,32 MB para 10 min (0,43 MB por minuto).
- **Precálculo:** 1067 s de reloj con cuatro corridas a la vez. Falta medirlo con la PC libre; el límite de F2 es de 15 min.
- **Repetición:** `linea-corto` precalculado dos veces da el mismo archivo, byte a byte.
- **Distancias** (sobre el guion, de 425 a 485 s, con la segunda capa del palet y el cambio): la herramienta del SCARA pasa a 20,9 mm de la caja de envío, 25 mm de C3 y 35,5 mm de C2. La del paletizador se acerca a 0,8 mm de las cajas, en sus ventosas, al tomarlas o dejarlas.
- **Cinemática:** ida y vuelta de IK y FK en 5000 poses por robot, 2e-15 de diferencia; Python y el navegador coinciden en 1e-16.

## Simplificaciones para mejorar después

- Las bandejas vacías desaparecen al final de C2 y aparecen al principio; las cajas de envío vacías aparecen en su puesto. Faltan el retorno de bandejas y el alimentador de cajas.
- El palet lleno se vacía cuando termina de salir, y el mismo palet vuelve.
- Los eslabones del SCARA y del paletizador se dibujan pero no están en MuJoCo; las herramientas están y no chocan. Las distancias se controlaron aparte sobre el guion.
- La cerradora no muestra cómo pliega las solapas: queda adentro del túnel.
- Las ventosas del SCARA son de largo fijo. Con una carrera propia por ventosa, las cajas de la capa de arriba no caerían.
- Faltan los tests, la auditoría y el volteador, el modo pack y la HMI completa.
